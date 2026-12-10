"""Compliance endpoints — GDPR-style self-service: export everything the
platform holds about the signed-in user, or erase it (account stays)."""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete as sqldelete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models import (
    AuditLog, Conversation, Document, MemoryEntry, Message, Note, QuizAttempt, SavedChart, Task,
    UsageEvent, User, UserSetting,
)
from app.services import audit

router = APIRouter(prefix="/me", tags=["compliance"])


@router.get("/export")
def export_my_data(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    convs = db.scalars(select(Conversation).where(Conversation.user_id == user.id)).all()
    conv_out = []
    for c in convs:
        msgs = db.scalars(select(Message).where(Message.conversation_id == c.id).order_by(Message.created_at)).all()
        conv_out.append({"title": c.title, "created_at": c.created_at.isoformat(),
                         "messages": [{"role": m.role, "content": m.content, "agent": m.agent,
                                       "citations": json.loads(m.citations or "[]"), "at": m.created_at.isoformat()} for m in msgs]})
    docs = db.scalars(select(Document).where(Document.owner_id == user.id)).all()
    tasks = db.scalars(select(Task).where(Task.owner_id == user.id)).all()
    charts = db.scalars(select(SavedChart).where(SavedChart.owner_id == user.id)).all()
    logs = db.scalars(select(AuditLog).where(AuditLog.user_id == user.id).order_by(AuditLog.created_at.desc()).limit(500)).all()
    memories = db.scalars(select(MemoryEntry).where(MemoryEntry.user_id == user.id)
                          .order_by(MemoryEntry.created_at.desc())).all()
    notes = db.scalars(select(Note).where(Note.owner_id == user.id)).all()
    attempts = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id)).all()
    audit.log(db, "compliance.export", user.id, "self-service data export")
    return {
        "notes": [{"title": n.title, "body": n.body, "source_url": n.source_url, "shared": n.shared,
                   "created_at": n.created_at.isoformat()} for n in notes],
        "quiz_results": [{"document": a.document_title, "kind": a.kind, "score": a.score, "total": a.total,
                          "at": a.created_at.isoformat()} for a in attempts],
        "user": {"email": user.email, "full_name": user.full_name, "role": user.role,
                 "created_at": user.created_at.isoformat()},
        "conversations": conv_out,
        "documents": [{"title": d.title, "filename": d.filename, "doc_type": d.doc_type,
                       "status": d.status, "tags": d.tags, "created_at": d.created_at.isoformat()} for d in docs],
        "tasks": [{"title": t.title, "status": t.status, "source": t.source, "created_at": t.created_at.isoformat()} for t in tasks],
        "pinned_charts": [{"question": c.question, "created_at": c.created_at.isoformat()} for c in charts],
        "audit_trail": [{"action": a.action, "detail": a.detail, "at": a.created_at.isoformat()} for a in logs],
        # What the assistant has learned about this person. Omitted until now,
        # which made the export incomplete in precisely the category an access
        # request is most interested in.
        "memories": [{"kind": m.kind, "content": m.content, "created_at": m.created_at.isoformat()}
                     for m in memories],
    }


@router.delete("/data")
def delete_my_data(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Erase the user's conversational and personal artifacts. The account and
    uploaded documents remain (documents may be shared knowledge — admins
    delete those explicitly via the Knowledge app)."""
    conv_ids = [c.id for c in db.scalars(select(Conversation).where(Conversation.user_id == user.id)).all()]
    removed = {"conversations": len(conv_ids)}
    if conv_ids:
        db.execute(sqldelete(Message).where(Message.conversation_id.in_(conv_ids)))
        db.execute(sqldelete(Conversation).where(Conversation.id.in_(conv_ids)))
    removed["tasks"] = db.execute(sqldelete(Task).where(Task.owner_id == user.id)).rowcount or 0
    removed["pinned_charts"] = db.execute(sqldelete(SavedChart).where(SavedChart.owner_id == user.id)).rowcount or 0
    removed["usage_events"] = db.execute(sqldelete(UsageEvent).where(UsageEvent.user_id == user.id)).rowcount or 0
    # The assistant's remembered facts about the person are personal data by
    # any definition. Erase left them behind until now.
    removed["memories"] = db.execute(sqldelete(MemoryEntry).where(MemoryEntry.user_id == user.id)).rowcount or 0
    # Notes are personal; one that was shared lives on as a knowledge-base
    # document, which (like other uploads) only an admin removes.
    removed["notes"] = db.execute(sqldelete(Note).where(Note.owner_id == user.id)).rowcount or 0
    removed["quiz_results"] = db.execute(sqldelete(QuizAttempt).where(QuizAttempt.user_id == user.id)).rowcount or 0
    db.commit()
    audit.log(db, "compliance.erase", user.id, f"self-service erase: {removed}")
    return {"removed": removed, "note": "Account and shared documents kept. Ask an admin to delete uploads or the account itself."}


# ── What the assistant remembers about you ───────────────────────────────
# Settings used to show three hard-coded sample memories in every real
# workspace while the chat told people to "review everything I know in
# Settings". So the one place a person could check what the AI had stored
# about them showed fiction, and the real entries could not be seen or
# removed. These two routes are that view, for real.

@router.get("/memories")
def my_memories(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(MemoryEntry).where(MemoryEntry.user_id == user.id)
                      .order_by(MemoryEntry.created_at.desc()).limit(200)).all()
    return [{"id": m.id, "kind": m.kind, "content": m.content,
             "created_at": m.created_at.isoformat()} for m in rows]


@router.delete("/memories/{memory_id}", status_code=204)
def forget_memory(memory_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(MemoryEntry, memory_id)
    # Someone else's memory answers exactly like a missing one: existence of
    # another person's entry is not something to confirm.
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Memory not found")
    kind = row.kind            # read before the delete expires the instance
    db.delete(row)
    db.commit()
    audit.log(db, "memory.forget", user.id, f"forgot a {kind} memory")


# ── Change password ──────────────────────────────────────────────────────
from pydantic import BaseModel, Field  # noqa: E402


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


@router.post("/password")
def change_password(body: PasswordChangeIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Change your own password. Signs out every other session (a fresh token
    for this one is returned), because the usual reason to change a password
    is suspecting someone else knows it."""
    import time

    from app.core.security import create_token, hash_password, verify_password

    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(400, "Your current password isn't right. "
                                 "Signed up with Google? Use “Forgot password?” on the sign-in screen to set one.")
    if body.new_password == body.current_password:
        raise HTTPException(400, "Choose a password different from the current one.")
    user.hashed_password = hash_password(body.new_password)
    user.token_epoch = time.time()
    db.commit()
    audit.log(db, "auth.password.changed", user.id, user.email)
    return {"detail": "Password changed. Other sessions have been signed out.",
            "token": {"access_token": create_token(user.id, user.role), "token_type": "bearer"}}


# ── Notification preferences + digest preview ────────────────────────────
class PrefsIn(BaseModel):
    digest_enabled: bool | None = None
    reminders_enabled: bool | None = None


def _prefs(db: Session, user: User) -> UserSetting:
    row = db.get(UserSetting, user.id)
    if row is None:
        row = UserSetting(user_id=user.id)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("/preferences")
def get_preferences(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    from app.services import emailer

    p = _prefs(db, user)
    return {"digest_enabled": p.digest_enabled, "reminders_enabled": p.reminders_enabled,
            "email_available": emailer.is_configured(),
            "last_digest_at": p.last_digest_at.isoformat() if p.last_digest_at else None}


@router.put("/preferences")
def set_preferences(body: PrefsIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = _prefs(db, user)
    if body.digest_enabled is not None:
        p.digest_enabled = body.digest_enabled
    if body.reminders_enabled is not None:
        p.reminders_enabled = body.reminders_enabled
    db.commit()
    return get_preferences(db, user)


@router.post("/digest/preview")
def digest_preview(send: bool = False, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """What this morning's digest would say — and, with ?send=true, email it now."""
    from app.services import digest

    content = digest.build(db, user)
    sent = False
    if send:
        sent = digest.send(db, user, content, force=True)
    return {**content, "sent": sent}
