"""News feeds API — follow RSS/Atom feeds into the knowledge base."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core import safe_http
from app.core.database import SessionLocal
from app.models import Feed, FeedItem, User
from app.services import audit, feeds

router = APIRouter(prefix="/feeds", tags=["feeds"])


def _out(f: Feed) -> dict:
    return {"id": f.id, "url": f.url, "title": f.title or f.url, "item_count": f.item_count,
            "last_fetched_at": f.last_fetched_at.isoformat() if f.last_fetched_at else None,
            "last_error": f.last_error}


def _sync_in_background(feed_id: str) -> None:
    with SessionLocal() as db:
        feed = db.get(Feed, feed_id)
        if feed is not None:
            db.info["org_id"] = feed.org_id
            feeds.sync(db, feed)


@router.get("")
def list_feeds(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.scalars(select(Feed).order_by(Feed.created_at.desc())).all()
    return [_out(f) for f in rows]


class FeedIn(BaseModel):
    url: str = Field(min_length=4, max_length=1000)


@router.post("", status_code=201)
def add_feed(body: FeedIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    if (db.scalar(select(func.count(Feed.id))) or 0) >= feeds.MAX_FEEDS_PER_WORKSPACE:
        raise HTTPException(409, f"A workspace can follow up to {feeds.MAX_FEEDS_PER_WORKSPACE} feeds.")
    try:
        url, title = feeds.probe(body.url)
    except (safe_http.UnsafeURL, feeds.FeedError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, "Couldn't read that feed. Check the address and try again.") from exc
    if db.scalar(select(Feed).where(Feed.url == url)):
        raise HTTPException(409, "This workspace already follows that feed.")
    f = Feed(owner_id=user.id, url=url, title=title[:300])
    db.add(f)
    db.commit()
    db.refresh(f)
    audit.log(db, "feed.add", user.id, url[:200])
    tasks.add_task(_sync_in_background, f.id)
    return _out(f)


@router.post("/{feed_id}/sync")
def sync_feed(feed_id: str, tasks: BackgroundTasks, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    f = db.get(Feed, feed_id)
    if f is None:
        raise HTTPException(404, "Feed not found")
    tasks.add_task(_sync_in_background, f.id)
    return {**_out(f), "queued": True}


@router.delete("/{feed_id}", status_code=204)
def remove_feed(feed_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Stop following. Articles already saved stay in the knowledge base."""
    f = db.get(Feed, feed_id)
    if f is None:
        raise HTTPException(404, "Feed not found")
    if f.owner_id != user.id and user.role != "admin":
        raise HTTPException(403, "Only whoever added the feed, or an admin, can remove it")
    db.query(FeedItem).filter(FeedItem.feed_id == f.id).delete(synchronize_session=False)
    db.delete(f)
    db.commit()
    audit.log(db, "feed.remove", user.id, f.url[:200])
