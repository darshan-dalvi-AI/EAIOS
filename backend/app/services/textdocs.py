"""Turning a piece of text into a knowledge-base document, and back out.

Notes shared to the knowledge base and articles from news feeds are text the
platform already holds, not uploaded files. They go through the same pipeline
as uploads — chunked, embedded, entity-linked, citable — by writing the text
to the upload store first, exactly as a connector sync does.
"""
from __future__ import annotations

import logging
import os

from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import settings
from app.core.database import best_effort
from app.models import Document

log = logging.getLogger("eaios.textdocs")


def _write(doc: Document, text: str) -> str:
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    dest = os.path.join(settings.UPLOAD_DIR, f"{doc.id}.txt")
    with open(dest, "w", encoding="utf-8") as f:
        f.write(text)
    return dest


def create(db: Session, owner_id: str, title: str, text: str, tags: str, filename: str,
           org_id: str | None = None) -> tuple[Document, str]:
    """Create the Document row and its stored text. Returns (doc, path); the
    caller runs ``index(doc.id, path)`` — now, or as a background task.
    ``org_id`` is required from unscoped contexts (the scheduler); in a request
    the session stamps it."""
    doc = Document(filename=filename[:255], title=(title or "Untitled")[:255], doc_type="txt",
                   owner_id=owner_id, status="queued", tags=tags[:500])
    if org_id:
        doc.org_id = org_id
    db.add(doc)
    db.commit()
    db.refresh(doc)
    path = _write(doc, text)
    doc.size_bytes = os.path.getsize(path)
    db.commit()
    return doc, path


def replace_text(db: Session, doc: Document, title: str, text: str) -> str:
    """Overwrite a document's text (an edited note). Returns the path to index."""
    doc.title = (title or "Untitled")[:255]
    doc.status = "queued"
    path = _write(doc, text)
    doc.size_bytes = os.path.getsize(path)
    db.commit()
    return path


def index(doc_id: str, path: str) -> None:
    """Run the ingestion pipeline and mirror the file to storage."""
    from app.rag import pipeline

    pipeline.ingest_document(doc_id, path)
    storage.put(f"{doc_id}.txt", path)


def remove(db: Session, doc: Document) -> None:
    """Delete a document and everything derived from it."""
    from app.rag import pipeline

    pipeline.delete_document_vectors(doc.id)
    with best_effort(db, "dropping extracted tables"):
        from app.rag import tables as dtables

        dtables.drop_for_document(db, doc.id)
    with best_effort(db, "forgetting graph entities"):
        from app.services import kgraph

        kgraph.forget_document(db, doc.id)
    with best_effort(db, "removing the stored file"):
        storage.remove(f"{doc.id}.txt")
    db.delete(doc)
    db.commit()
