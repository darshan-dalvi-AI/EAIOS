"""Getting back into an account after forgetting the password.

Two ways to receive a one-time code, one way to redeem it:

* **Email** — the person asks on the sign-in screen and the code goes to their
  inbox. Only possible when the deployment can send mail.
* **Admin** — a workspace admin issues a code for a member and hands it over
  (in person, chat, phone). Works with no mail provider at all, which is how a
  company with no email setup still never has a locked-out employee.

Either code is redeemed at ``POST /auth/password/reset``. Codes are stored only
as a salted PBKDF2 hash bound to the address, expire, allow a handful of
guesses, and are single-use. A successful reset signs the account out
everywhere, so whoever knew the old password loses access with it.
"""
import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import PasswordReset, User

log = logging.getLogger("eaios.reset")

EMAIL_TTL = timedelta(minutes=30)
ADMIN_TTL = timedelta(hours=24)
MAX_ATTEMPTS = 6
# Admin codes are read aloud or pasted, and live a day: longer, and from an
# alphabet with no look-alikes (no 0/O, 1/I/L).
_ADMIN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _hash(code: str, email: str) -> str:
    norm = code.strip().upper().replace("-", "").replace(" ", "")
    return hashlib.pbkdf2_hmac(
        "sha256", norm.encode(), (settings.SECRET_KEY + "|reset|" + email.lower()).encode(), 50_000
    ).hex()


def _new_code(channel: str) -> str:
    if channel == "admin":
        raw = "".join(secrets.choice(_ADMIN_ALPHABET) for _ in range(10))
        return f"{raw[:5]}-{raw[5:]}"
    return f"{secrets.randbelow(1_000_000):06d}"


def issue(db: Session, user: User, channel: str = "email", issued_by: str | None = None) -> str:
    """Create a fresh code for ``user`` (replacing any earlier one) and return
    the plaintext exactly once."""
    db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
    code = _new_code(channel)
    db.add(PasswordReset(
        user_id=user.id, code_hash=_hash(code, user.email), channel=channel, issued_by=issued_by,
        expires_at=datetime.now(timezone.utc) + (ADMIN_TTL if channel == "admin" else EMAIL_TTL),
    ))
    db.commit()
    return code


def redeem(db: Session, email: str, code: str, new_password: str) -> tuple[User | None, str]:
    """Set a new password if ``code`` is valid for ``email``.

    Returns ``(user, "")`` on success, else ``(None, reason)``. Reasons are safe
    to show: they never reveal whether the address has an account.
    """
    wrong = "That code isn't right, or it has expired. Request a new one."
    user = db.scalar(select(User).where(User.email == email.lower().strip()))
    if user is None or not user.is_active:
        return None, wrong
    row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id))
    if row is None:
        return None, wrong
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > expires or row.attempts >= MAX_ATTEMPTS:
        db.delete(row)
        db.commit()
        return None, wrong
    if not hmac.compare_digest(_hash(code, user.email), row.code_hash):
        row.attempts += 1
        if row.attempts >= MAX_ATTEMPTS:
            db.delete(row)            # burnt: a new code must be requested
        db.commit()
        return None, wrong

    user.hashed_password = hash_password(new_password)
    user.token_epoch = time.time()           # every existing session ends here
    if row.channel == "email":
        user.email_verified = True           # receiving the code proves the inbox
    db.delete(row)
    db.commit()
    log.info("password reset for %s via %s", user.email, row.channel)
    return user, ""
