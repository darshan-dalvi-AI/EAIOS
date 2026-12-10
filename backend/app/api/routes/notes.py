"""Notes — personal notes and saved web links (the Notes app).

Private by default: a note is visible to its owner only — not to admins, not
to the AI. Sharing one puts a copy into the workspace knowledge base, where
search and chat can cite it; unsharing removes that copy again.
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core import safe_http
from app.models import Document, Note, User
from app.services import audit, textdocs

router = APIRouter(prefix="/notes", tags=["notes"])

MAX_NOTES = 2000


def _out(n: Note) -> dict:
    return {"id": n.id, "title": n.title, "body": n.body, "source_url": n.source_url,
            "pinned": n.pinned, "shared": n.shared, "document_id": n.document_id,
            "created_at": n.created_at.isoformat(), "updated_at": n.updated_at.isoformat()}


def _own(db: Session, user: User, note_id: str) -> Note:
    n = db.get(Note, note_id)
    if n is None or n.owner_id != user.id:
        raise HTTPException(404, "Note not found")
    return n


def _kb_text(n: Note) -> str:
    head = f"{n.title}\n\n" + (f"Source: {n.source_url}\n\n" if n.source_url else "")
    return head + n.body


def _share(db: Session, n: Note, tasks: BackgroundTasks) -> None:
    """Create or refresh the knowledge-base copy of a shared note."""
    doc = db.get(Document, n.document_id) if n.document_id else None
    if doc is None:
        doc, path = textdocs.create(db, n.owner_id, f"Note — {n.title or 'Untitled'}", _kb_text(n),
                                    "note", f"note_{n.id}.txt")
        n.document_id = doc.id
        db.commit()
    else:
        path = textdocs.replace_text(db, doc, f"Note — {n.title or 'Untitled'}", _kb_text(n))
    tasks.add_task(textdocs.index, doc.id, path)


def _unshare(db: Session, n: Note) -> None:
    doc = db.get(Document, n.document_id) if n.document_id else None
    if doc is not None:
        textdocs.remove(db, doc)
    n.document_id = None
    db.commit()


@router.get("")
def list_notes(q: str = Query("", max_length=200), db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    stmt = select(Note).where(Note.owner_id == user.id)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Note.title.ilike(like), Note.body.ilike(like), Note.source_url.ilike(like)))
    rows = db.scalars(stmt.order_by(Note.pinned.desc(), Note.updated_at.desc()).limit(500)).all()
    return [_out(n) for n in rows]


class NoteIn(BaseModel):
    title: str = Field(default="", max_length=200)
    body: str = Field(default="", max_length=100_000)
    shared: bool = False


@router.post("", status_code=201)
def create_note(body: NoteIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    count = len(db.scalars(select(Note.id).where(Note.owner_id == user.id).limit(MAX_NOTES + 1)).all())
    if count >= MAX_NOTES:
        raise HTTPException(409, f"You have {MAX_NOTES} notes — delete some before adding more.")
    n = Note(owner_id=user.id, title=body.title.strip() or "Untitled", body=body.body, shared=body.shared)
    db.add(n)
    db.commit()
    db.refresh(n)
    if n.shared:
        _share(db, n, tasks)
    return _out(n)


class NotePatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)
    pinned: bool | None = None
    shared: bool | None = None


@router.patch("/{note_id}")
def update_note(note_id: str, body: NotePatch, tasks: BackgroundTasks, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    n = _own(db, user, note_id)
    content_changed = False
    if body.title is not None:
        n.title = body.title.strip() or "Untitled"
        content_changed = True
    if body.body is not None:
        n.body = body.body
        content_changed = True
    if body.pinned is not None:
        n.pinned = body.pinned
    was_shared = n.shared
    if body.shared is not None:
        n.shared = body.shared
    db.commit()
    if n.shared and (not was_shared or content_changed):
        _share(db, n, tasks)
        audit.log(db, "note.share", user.id, n.title[:120])
    elif was_shared and not n.shared:
        _unshare(db, n)
    db.refresh(n)
    return _out(n)


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    n = _own(db, user, note_id)
    if n.document_id:
        _unshare(db, n)
    db.delete(n)
    db.commit()


class ClipIn(BaseModel):
    url: str = Field(min_length=4, max_length=1000)


@router.post("/clip", status_code=201)
def clip_link(body: ClipIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Save a web page as a private note: its title and readable text."""
    try:
        final, ctype, raw = safe_http.fetch(body.url, accept="text/html,text/plain;q=0.9,*/*;q=0.5")
    except safe_http.UnsafeURL as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — network trouble
        raise HTTPException(400, "Couldn't reach that page. Check the address and try again.") from exc
    text = raw.decode("utf-8", errors="replace")
    if "html" in ctype or "<html" in text[:500].lower():
        title, content = safe_http.html_to_text(text)
    elif ctype.startswith("text/"):
        title, content = "", text
    else:
        raise HTTPException(415, "That link isn't a web page or text — save the file in Knowledge instead.")
    n = Note(owner_id=user.id, title=(title or final)[:200], body=content[:50_000], source_url=final[:1000])
    db.add(n)
    db.commit()
    db.refresh(n)
    audit.log(db, "note.clip", user.id, final[:200])
    return _out(n)
