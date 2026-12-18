"""Shared dependencies: DB session, current user, role guards."""
from collections.abc import Generator

from fastapi import BackgroundTasks, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import decode_token
from app.models import User


def get_db(background: BackgroundTasks) -> Generator[Session, None, None]:
    db = SessionLocal()
    # FastAPI closes this session only after the request's background tasks
    # have run - and building the reply often reopens a transaction (reading
    # a row the last commit expired). That transaction then held a pooled
    # connection for as long as the slow work took: on the live site every
    # uploaded file that was waiting to be indexed kept one, and the tenth
    # upload found the pool (5 + 5) empty. Queued first, this runs right after
    # the reply is sent and before any task the route added; no background
    # task uses the request's session.
    background.add_task(db.close)
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
) -> User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    payload = decode_token(authorization.removeprefix("Bearer ").strip())
    if payload is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.get(User, payload["sub"])
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or disabled")
    # Revocation: a token issued before the account's current epoch has been
    # retired (logout / "sign out everywhere"), even though its signature and
    # expiry are still valid.
    if payload.get("iat", 0) < (user.token_epoch or 0):
        raise HTTPException(status_code=401, detail="Session ended. Please sign in again.")
    # Every authenticated route must prove email ownership — not just the
    # role-guarded ones. The endpoints that finish verification (/auth/verify
    # and /auth/verify/resend) are unauthenticated by design, so they stay
    # reachable while an account is in this state.
    if settings.REQUIRE_EMAIL_VERIFICATION and not user.email_verified:
        raise HTTPException(
            status_code=403,
            detail="Verify your email address to finish setting up your workspace.",
            headers={"X-Verification-Required": "1"},
        )
    # Activate tenant isolation for the rest of this request: every ORM query on
    # this session is now auto-scoped to the caller's organization.
    db.info["org_id"] = user.org_id
    return user


def require_verified(user: User = Depends(get_current_user)) -> User:
    """Kept as an explicit name for routes that want to state the requirement.

    The check itself lives in ``get_current_user`` — applying it only to a
    subset of routes was a real gap: a token issued at signup is a genuine
    token, so an unverified account could still read and write documents by
    calling the API directly while the interface showed a verification screen.
    """
    return user


def require_role(*roles: str):
    def guard(user: User = Depends(require_verified)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail=f"Requires role: {' or '.join(roles)}")
        return user

    return guard


require_admin = require_role("admin")
# HR shares the people-management surface (hire/manage staff) but NOT system
# config (model keys, etc.), which stays admin-only.
require_admin_or_hr = require_role("admin", "hr")


def require_platform_owner(user: User = Depends(require_verified)) -> User:
    """For anything that changes the deployment itself, not one workspace.

    "admin" is a WORKSPACE role. Every self-serve signup and every anonymous
    demo visitor is the admin of their own workspace, so `require_admin` is
    the right guard for that workspace's users and documents and exactly the
    wrong guard for shared process state. The model switch was behind it:
    any stranger could repoint OPENAI_BASE_URL at their own server and
    receive every tenant's prompts — retrieved document text included — along
    with the platform's API key in the Authorization header.

    Closed when PLATFORM_OWNER_EMAILS is unset, so the fail-safe direction is
    "nobody", never "everybody".
    """
    if not settings.is_platform_owner(user.email):
        raise HTTPException(
            status_code=403,
            detail="Only the platform owner can change the AI model for this deployment.")
    return user
