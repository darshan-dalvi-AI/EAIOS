"""Emails K-OS sends on its own: task due-date reminders and the morning digest.

Both run from the scheduler tick (every minute) and are cheap when there is
nothing to do. Neither sends anything unless a mail provider is configured,
and neither writes to anyone who has not proven their address, has switched
it off, belongs to a throwaway demo workspace or a suspended one.

* **Reminders** — once per task: when it is due tomorrow, today, or already
  overdue and has never been reminded. One email per person per pass, listing
  all of their tasks that qualify.
* **Digest** — once a day after ``DIGEST_HOUR_UTC``: tasks due or overdue,
  documents added since the last digest, and how many tasks the team closed.
  Nothing to report → nothing sent.
"""
from __future__ import annotations

import html
import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Document, Organization, Task, User, UserSetting

log = logging.getLogger("eaios.digest")

MAX_EMAILS_PER_RUN = 200        # Brevo's free tier is 300/day


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _prefs(db: Session, user: User) -> UserSetting:
    row = db.get(UserSetting, user.id)
    if row is None:
        row = UserSetting(user_id=user.id, org_id=user.org_id)
        db.add(row)
        db.flush()
    return row


def _eligible_users(db: Session) -> list[User]:
    """Active people in active, non-demo workspaces — and, where this
    deployment verifies addresses, only proven ones: an unverified address may
    be a typo, and the mail would go to a stranger."""
    q = (select(User).join(Organization, Organization.id == User.org_id)
         .where(User.is_active.is_(True), Organization.is_demo.is_not(True),
                Organization.status == "active"))
    if settings.REQUIRE_EMAIL_VERIFICATION:
        q = q.where(User.email_verified.is_(True))
    return list(db.scalars(q))


def _layout(heading: str, body_html: str) -> str:
    from app.llm.provider import public_url

    url = public_url()
    return f"""
    <div style="font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:560px;color:#16213e">
      <h2 style="margin:0 0 12px">{html.escape(heading)}</h2>
      {body_html}
      <p style="margin:22px 0 0"><a href="{url}" style="background:#0b1020;color:#22d3ee;padding:10px 16px;
         border-radius:10px;text-decoration:none;font-weight:600">Open K-OS</a></p>
      <p style="color:#888;font-size:12px;margin-top:22px">Turn these emails off in K-OS → Settings → Notifications.</p>
    </div>"""


def _task_line(t: Task, today: date) -> str:
    if t.due_date is None:
        when = ""
    elif t.due_date < today:
        when = f" — overdue since {t.due_date.isoformat()}"
    elif t.due_date == today:
        when = " — due today"
    else:
        when = f" — due {t.due_date.isoformat()}"
    return f"{t.title}{when}"


# ── reminders ───────────────────────────────────────────────────────────
def send_due_reminders(db: Session, today: date | None = None) -> int:
    """Email each person their tasks that are due soon and not yet reminded."""
    from app.services import emailer

    if not emailer.is_configured():
        return 0
    today = today or _now().date()
    tomorrow = today + timedelta(days=1)
    tasks = list(db.scalars(
        select(Task).where(Task.status != "done", Task.due_date.is_not(None),
                           Task.due_date <= tomorrow, Task.reminded_at.is_(None))
        .limit(1000)))
    if not tasks:
        return 0
    eligible = {u.id: u for u in _eligible_users(db)}
    by_person: dict[str, list[Task]] = {}
    for t in tasks:
        who = t.assignee_id or t.owner_id
        by_person.setdefault(who, []).append(t)

    sent = 0
    stamp = _now()
    for user_id, items in by_person.items():
        user = eligible.get(user_id)
        if user is not None and _prefs(db, user).reminders_enabled and sent < MAX_EMAILS_PER_RUN:
            lines = [_task_line(t, today) for t in sorted(items, key=lambda t: t.due_date)]
            subject = (f"Reminder: “{items[0].title[:60]}” is due"
                       if len(items) == 1 else f"Reminder: {len(items)} tasks are due")
            text = "These tasks need you:\n\n" + "\n".join(f"• {line}" for line in lines)
            body = "<ul>" + "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>"
            if emailer.send(user.email, subject, text, _layout("Tasks due", body)):
                sent += 1
        # Stamp even when not sent (opted out, ineligible): a reminder is a
        # one-time event, not something to retry every minute forever.
        for t in items:
            t.reminded_at = stamp
    db.commit()
    if sent:
        log.info("sent %d task reminder email(s)", sent)
    return sent


# ── digest ──────────────────────────────────────────────────────────────
def build(db: Session, user: User, now: datetime | None = None) -> dict:
    """What this person's digest says right now."""
    now = now or _now()
    today = now.date()
    prefs = _prefs(db, user)
    since = _aware(prefs.last_digest_at) or (now - timedelta(days=1))

    mine = list(db.scalars(
        select(Task).where(Task.org_id == user.org_id, Task.status != "done",
                           or_(Task.assignee_id == user.id,
                               (Task.owner_id == user.id) & Task.assignee_id.is_(None)))
        .order_by(Task.due_date.is_(None), Task.due_date).limit(50)))
    due = [t for t in mine if t.due_date is not None and t.due_date <= today + timedelta(days=1)]
    open_count = len(mine)

    # documents.created_at / tasks.updated_at are naive-UTC columns.
    since_naive = since.astimezone(timezone.utc).replace(tzinfo=None)
    new_docs = list(db.scalars(
        select(Document).where(Document.org_id == user.org_id, Document.created_at >= since_naive)
        .order_by(Document.created_at.desc()).limit(6)))
    new_doc_count = db.scalar(select(func.count(Document.id)).where(
        Document.org_id == user.org_id, Document.created_at >= since_naive)) or 0
    closed = db.scalar(select(func.count(Task.id)).where(
        Task.org_id == user.org_id, Task.status == "done", Task.updated_at >= since_naive)) or 0

    empty = not due and not new_doc_count and not closed
    # A demo persona's "name" is a job title ("System Administrator"), which
    # made the digest open "Good morning, System."
    from app.services.demo import is_persona_name

    first = user.full_name.split(" ")[0] if user.full_name and not is_persona_name(user.full_name) else "there"
    parts_text, parts_html = [], []
    if due:
        lines = [_task_line(t, today) for t in due]
        parts_text.append("Due soon:\n" + "\n".join(f"• {line}" for line in lines))
        parts_html.append("<h3 style='margin:16px 0 6px'>Due soon</h3><ul>" +
                          "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>")
    if open_count:
        parts_text.append(f"You have {open_count} open task(s) in total.")
        parts_html.append(f"<p>You have <b>{open_count}</b> open task(s) in total.</p>")
    if new_doc_count:
        titles = [d.title for d in new_docs[:5]]
        more = f" and {new_doc_count - len(titles)} more" if new_doc_count > len(titles) else ""
        parts_text.append("New in the knowledge base:\n" + "\n".join(f"• {t}" for t in titles) + more)
        parts_html.append("<h3 style='margin:16px 0 6px'>New in the knowledge base</h3><ul>" +
                          "".join(f"<li>{html.escape(t)}</li>" for t in titles) + "</ul>" +
                          (f"<p style='color:#666'>…and {new_doc_count - len(titles)} more.</p>" if more else ""))
    if closed:
        parts_text.append(f"Your team closed {closed} task(s) since the last digest.")
        parts_html.append(f"<p>Your team closed <b>{closed}</b> task(s) since the last digest.</p>")

    subject = (f"Your K-OS morning: {len(due)} due, {new_doc_count} new" if not empty
               else "Your K-OS morning: all quiet")
    text = f"Good morning, {first}.\n\n" + ("\n\n".join(parts_text) if parts_text else "Nothing new since yesterday.")
    return {
        "subject": subject, "text": text,
        "html": _layout(f"Good morning, {first}", "".join(parts_html) or "<p>Nothing new since yesterday.</p>"),
        "empty": empty, "due": len(due), "open_tasks": open_count,
        "new_documents": new_doc_count, "closed_tasks": closed,
    }


def send(db: Session, user: User, content: dict, force: bool = False) -> bool:
    from app.services import emailer

    if not emailer.is_configured():
        return False
    if content.get("empty") and not force:
        return False
    return emailer.send(user.email, content["subject"], content["text"], content["html"])


def run_due(db: Session, now: datetime | None = None) -> int:
    """Send today's digests if it is past the hour and they haven't gone."""
    from app.services import emailer

    if not settings.DIGEST_ENABLED or not emailer.is_configured():
        return 0
    now = now or _now()
    if now.hour < settings.DIGEST_HOUR_UTC:
        return 0
    start_of_window = now.replace(hour=settings.DIGEST_HOUR_UTC, minute=0, second=0, microsecond=0)
    sent = 0
    for user in _eligible_users(db):
        prefs = _prefs(db, user)
        last = _aware(prefs.last_digest_at)
        if not prefs.digest_enabled or (last is not None and last >= start_of_window):
            continue
        if sent >= MAX_EMAILS_PER_RUN:
            break
        content = build(db, user, now)
        if send(db, user, content):
            sent += 1
        prefs.last_digest_at = now
        db.commit()
    if sent:
        log.info("sent %d morning digest email(s)", sent)
    return sent
