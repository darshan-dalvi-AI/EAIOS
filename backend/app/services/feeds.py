"""News feeds (RSS 2.0 and Atom) flowing into the knowledge base.

Follow an industry blog, a regulator's announcements or a competitor's press
page, and each new article becomes a searchable, citable document — so "what
changed in the GST rules this month?" can be answered from sources the team
never had to save by hand.

Safety: the feed URL is the user's, so it is fetched through ``safe_http``
(public addresses only, redirects re-checked, size-capped). The XML is parsed
with entity declarations refused outright — that is the "billion laughs"
expansion bomb, and no real feed needs one.
"""
from __future__ import annotations

import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import safe_http
from app.models import Feed, FeedItem
from app.services import textdocs

log = logging.getLogger("eaios.feeds")

SYNC_EVERY = timedelta(hours=6)
MAX_ITEMS_PER_SYNC = 10
MAX_FEEDS_PER_TICK = 3
MAX_FEEDS_PER_WORKSPACE = 20


class FeedError(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child(el, *names):
    for c in el:
        if _local(c.tag) in names:
            return c
    return None


def _pick(el, *names):
    """First child matching the names in PRIORITY order. (An Element with no
    children is falsy, so ``a or b`` silently skips a text-only element.)"""
    for name in names:
        c = _child(el, name)
        if c is not None:
            return c
    return None


def _text(el) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


def parse(body: bytes) -> tuple[str, list[dict]]:
    """(feed title, items) from RSS 2.0 or Atom XML."""
    head = body[:4096].lower()
    if b"<!entity" in head or b"<!doctype" in head:
        raise FeedError("That feed declares XML entities, which aren't accepted.")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise FeedError("That address didn't return a valid RSS or Atom feed.") from exc

    items: list[dict] = []
    kind = _local(root.tag)
    if kind == "rss" or kind == "rdf":
        channel = _child(root, "channel")
        if channel is None:
            channel = root
        title = _text(_child(channel, "title"))
        nodes = [c for c in (channel if kind == "rss" else root) if _local(c.tag) == "item"]
        for it in nodes:
            link = _text(_child(it, "link"))
            content = _pick(it, "encoded", "description")
            items.append({
                "title": _text(_child(it, "title")) or link or "Untitled",
                "link": link,
                "guid": _text(_child(it, "guid")) or link or _text(_child(it, "title")),
                "published": _text(_pick(it, "pubdate", "date")),
                "summary": _text(content),
            })
    elif kind == "feed":
        title = _text(_child(root, "title"))
        for it in (c for c in root if _local(c.tag) == "entry"):
            link_el = None
            for c in it:
                if _local(c.tag) == "link" and c.get("rel", "alternate") == "alternate":
                    link_el = c
                    break
            link = link_el.get("href", "") if link_el is not None else ""
            content = _pick(it, "content", "summary")
            items.append({
                "title": _text(_child(it, "title")) or link or "Untitled",
                "link": link,
                "guid": _text(_child(it, "id")) or link,
                "published": _text(_pick(it, "published", "updated")),
                "summary": _text(content),
            })
    else:
        raise FeedError("That address didn't return a valid RSS or Atom feed.")
    return title or "News feed", items


def _plain(html_or_text: str) -> str:
    if "<" in html_or_text and ">" in html_or_text:
        return safe_http.html_to_text(html_or_text)[1]
    return re.sub(r"\s+", " ", html_or_text).strip()


def probe(url: str) -> tuple[str, str]:
    """Check a URL is a readable feed. Returns (normalised url, feed title)."""
    final, _ctype, body = safe_http.fetch(url, accept="application/rss+xml, application/atom+xml, application/xml, text/xml, */*")
    title, _items = parse(body)
    return final, title


def sync(db: Session, feed: Feed, max_items: int = MAX_ITEMS_PER_SYNC) -> int:
    """Ingest new items from one feed. Returns how many were added."""
    feed.last_fetched_at = datetime.now(timezone.utc)
    try:
        _final, _ctype, body = safe_http.fetch(feed.url)
        title, items = parse(body)
    except (safe_http.UnsafeURL, FeedError) as exc:
        feed.last_error = str(exc)[:500]
        db.commit()
        return 0
    except Exception as exc:  # noqa: BLE001 — network trouble is routine for feeds
        feed.last_error = f"Couldn't fetch the feed: {type(exc).__name__}"
        db.commit()
        return 0

    if title and not feed.title:
        feed.title = title[:300]
    added = 0
    for it in items[:50]:
        if added >= max_items:
            break
        guid_hash = hashlib.sha256((it["guid"] or it["title"]).encode()).hexdigest()
        seen = db.scalar(select(FeedItem.id).where(FeedItem.feed_id == feed.id, FeedItem.guid_hash == guid_hash))
        if seen:
            continue
        summary = _plain(it["summary"])[:20_000]
        text = (f"{it['title']}\n\nSource: {it['link']}\nFeed: {feed.title or feed.url}\n"
                f"Published: {it['published'] or 'unknown'}\n\n{summary}")
        doc, path = textdocs.create(db, feed.owner_id, f"News — {it['title']}"[:255], text,
                                    "feed,rss", f"feed_{feed.id}_{guid_hash[:10]}.txt", org_id=feed.org_id)
        db.add(FeedItem(feed_id=feed.id, guid_hash=guid_hash, document_id=doc.id,
                        title=it["title"][:300], link=it["link"][:1000], org_id=feed.org_id))
        db.commit()
        try:
            textdocs.index(doc.id, path)
        except Exception:  # noqa: BLE001 — one bad article must not stop the feed
            log.exception("indexing feed item %s failed", doc.id)
        added += 1
    feed.item_count = (feed.item_count or 0) + added
    feed.last_error = ""
    db.commit()
    return added


def sync_due(db: Session) -> int:
    """Scheduler hook: refresh feeds not fetched for SYNC_EVERY."""
    cutoff = datetime.now(timezone.utc) - SYNC_EVERY
    due = list(db.scalars(
        select(Feed).where((Feed.last_fetched_at.is_(None)) | (Feed.last_fetched_at < cutoff))
        .order_by(Feed.last_fetched_at.is_not(None), Feed.last_fetched_at).limit(MAX_FEEDS_PER_TICK)))
    total = 0
    for feed in due:
        total += sync(db, feed)
    if total:
        log.info("news feeds: %d new item(s)", total)
    return total
