"""Learn (quizzes + flashcards from documents) and Write (clarity check)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models import Document, QuizAttempt, User
from app.services import learn, writing

router = APIRouter(tags=["learn"])


def _indexed(db: Session, doc_id: str) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    if doc.status != "indexed":
        raise HTTPException(409, "That document is still being processed — try again in a moment.")
    return doc


class MakeIn(BaseModel):
    document_id: str = Field(min_length=1, max_length=32)
    count: int = Field(default=5, ge=3, le=15)


@router.post("/learn/quiz")
def make_quiz(body: MakeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = _indexed(db, body.document_id)
    try:
        return {"document_id": doc.id, **learn.make_quiz(db, doc, body.count)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/learn/flashcards")
def make_flashcards(body: MakeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = _indexed(db, body.document_id)
    try:
        return {"document_id": doc.id, **learn.make_flashcards(db, doc, body.count)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class AttemptIn(BaseModel):
    document_id: str = Field(min_length=1, max_length=32)
    kind: str = Field(default="quiz", pattern="^(quiz|flashcards)$")
    score: int = Field(ge=0, le=100)
    total: int = Field(ge=1, le=100)


@router.post("/learn/attempts", status_code=201)
def record_attempt(body: AttemptIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.get(Document, body.document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    a = QuizAttempt(user_id=user.id, document_id=doc.id, document_title=doc.title[:255], kind=body.kind,
                    score=min(body.score, body.total), total=body.total)
    db.add(a)
    db.commit()
    return {"id": a.id, "score": a.score, "total": a.total}


@router.get("/learn/attempts")
def my_attempts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id)
                      .order_by(QuizAttempt.created_at.desc()).limit(50)).all()
    return [{"id": a.id, "document_id": a.document_id, "document_title": a.document_title, "kind": a.kind,
             "score": a.score, "total": a.total, "created_at": a.created_at.isoformat()} for a in rows]


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


@router.post("/writing/analyze")
def analyze_writing(body: TextIn, user: User = Depends(get_current_user)):
    return writing.analyze(body.text)


class RewriteIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


@router.post("/writing/rewrite")
def rewrite_writing(body: RewriteIn, user: User = Depends(get_current_user)):
    out = writing.rewrite(body.text)
    return {**out, "analysis": writing.analyze(out["text"])}
