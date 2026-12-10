"""Sending transactional email.

Deliberately provider-agnostic and failure-tolerant, in the same spirit as the
LLM layer: configure a provider and real email goes out; configure nothing and
the message is logged instead, so the whole signup flow still works on a
laptop with no internet and no API key.

Set ONE of:
  * ``RESEND_API_KEY`` — best when you own a domain (verify it in Resend).
  * ``BREVO_API_KEY``  — works with no domain: verify a single sender address
    (your Gmail is fine) in Brevo; 300 emails/day free.
  * ``SMTP_HOST`` / ``SMTP_PORT`` / ``SMTP_USER`` / ``SMTP_PASSWORD``.
plus ``MAIL_FROM`` (the verified sender, e.g. ``K-OS <you@gmail.com>``).

Hosting note: Render's FREE plan blocks outbound SMTP (ports 25/465/587), so
on that plan use Resend or Brevo — both are plain HTTPS. SMTP works on paid
plans and everywhere else.
"""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger("eaios.mail")


def provider_name() -> str:
    """Which provider a message would go through — a name, never a secret."""
    if settings.RESEND_API_KEY:
        return "resend"
    if settings.BREVO_API_KEY:
        return "brevo"
    if settings.SMTP_HOST and settings.MAIL_FROM:
        return "smtp"
    return "none"


def is_configured() -> bool:
    return provider_name() != "none"


def _sender() -> tuple[str, str]:
    """Split ``MAIL_FROM`` ("Name <addr>" or "addr") into (name, address)."""
    from email.utils import parseaddr

    name, addr = parseaddr(settings.MAIL_FROM or "")
    return (name or "K-OS"), addr


def _send_brevo(to: str, subject: str, text: str, html: str) -> bool:
    import httpx

    name, addr = _sender()
    if not addr:
        raise RuntimeError("MAIL_FROM must be set to the sender address verified in Brevo")
    r = httpx.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": settings.BREVO_API_KEY, "accept": "application/json"},
        json={"sender": {"name": name, "email": addr}, "to": [{"email": to}],
              "subject": subject, "textContent": text, "htmlContent": html},
        timeout=15, trust_env=False,
    )
    r.raise_for_status()
    return True


def _send_resend(to: str, subject: str, text: str, html: str) -> bool:
    import httpx

    r = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
        json={"from": settings.MAIL_FROM or "K-OS <onboarding@resend.dev>",
              "to": [to], "subject": subject, "text": text, "html": html},
        timeout=15, trust_env=False,          # a host proxy must not break this
    )
    r.raise_for_status()
    return True


def _send_smtp(to: str, subject: str, text: str, html: str) -> bool:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.MAIL_FROM
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if settings.SMTP_PORT == 465:            # implicit TLS (e.g. Gmail on 465)
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as s:
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
        return True
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as s:
        s.starttls()
        if settings.SMTP_USER:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        s.send_message(msg)
    return True


_last_error: str = ""


def last_error() -> str:
    """Why the most recent send failed, safe to show an operator (no secrets)."""
    return _last_error


def send(to: str, subject: str, text: str, html: str = "") -> bool:
    """Best-effort send. Returns True if it left the building."""
    global _last_error
    html = html or f"<pre style='font:14px system-ui'>{text}</pre>"
    provider = provider_name()
    try:
        if provider == "resend":
            ok = _send_resend(to, subject, text, html)
        elif provider == "brevo":
            ok = _send_brevo(to, subject, text, html)
        elif provider == "smtp":
            ok = _send_smtp(to, subject, text, html)
        else:
            log.info("[no mail provider configured] would send to %s: %s", to, subject)
            _last_error = "No email provider is configured."
            return False
        _last_error = ""
        return ok
    except Exception as exc:  # noqa: BLE001 — never fail a signup because mail is down
        _last_error = _describe(exc, provider)
        log.warning("email send via %s failed to %s: %s", provider, to, _last_error)
        return False


def _describe(exc: Exception, provider: str) -> str:
    """Turn a provider failure into something an operator can act on."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    body = ""
    try:
        body = (exc.response.text or "")[:200]   # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    if status in (401, 403):
        return f"{provider} rejected the API key or the sender ({status}). {body}".strip()
    if status == 422 or status == 400:
        return f"{provider} refused the message ({status}) — usually an unverified sender/domain. {body}".strip()
    if isinstance(exc, (OSError, TimeoutError)) and provider == "smtp":
        return ("Could not reach the SMTP server. Render's free plan blocks SMTP ports; "
                "use RESEND_API_KEY or BREVO_API_KEY instead.")
    return f"{provider}: {type(exc).__name__}: {str(exc)[:200]}"


def send_verification_code(to: str, code: str, company: str) -> bool:
    subject = f"{code} is your K-OS verification code"
    text = (
        f"Your verification code for {company} is {code}.\n\n"
        "It expires in 15 minutes. If you didn't create this workspace, ignore this email."
    )
    html = f"""
    <div style="font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:480px">
      <h2 style="margin:0 0 4px">Verify your email</h2>
      <p style="color:#555;margin:0 0 18px">
        Enter this code to finish setting up <b>{company}</b> on K-OS.
      </p>
      <div style="font-size:32px;letter-spacing:8px;font-weight:700;
                  padding:14px 18px;background:#0b1020;color:#22d3ee;border-radius:12px;
                  text-align:center">{code}</div>
      <p style="color:#777;font-size:13px;margin-top:18px">
        The code expires in 15 minutes. If you didn't create this workspace you can ignore this email.
      </p>
    </div>"""
    return send(to, subject, text, html)


def send_password_reset_code(to: str, code: str) -> bool:
    subject = f"{code} is your K-OS password reset code"
    text = (
        f"Someone (hopefully you) asked to reset the password for {to} on K-OS.\n\n"
        f"Your code is {code}. It expires in 30 minutes.\n\n"
        "If you didn't ask for this, ignore this email — your password stays the same."
    )
    html = f"""
    <div style="font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:480px">
      <h2 style="margin:0 0 4px">Reset your password</h2>
      <p style="color:#555;margin:0 0 18px">Enter this code on the K-OS sign-in screen to choose a new password.</p>
      <div style="font-size:32px;letter-spacing:8px;font-weight:700;
                  padding:14px 18px;background:#0b1020;color:#22d3ee;border-radius:12px;
                  text-align:center">{code}</div>
      <p style="color:#777;font-size:13px;margin-top:18px">
        The code expires in 30 minutes. If you didn't ask for this, ignore this email — your password stays the same.
      </p>
    </div>"""
    return send(to, subject, text, html)
