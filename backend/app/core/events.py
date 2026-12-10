"""Realtime event hub — WebSocket presence + live platform events.

Design:
- A single in-process ``Hub`` (Redis pub/sub can replace `_broadcast` for
  multi-replica deployments; the interface stays the same).
- Agents/pipeline/workflows run in FastAPI's threadpool (sync code), so
  ``publish`` is thread-safe: it schedules the async broadcast onto the main
  event loop captured at connect time.
- A ring buffer of recent events lets late joiners (and the REST fallback
  ``GET /api/events/recent``) replay history.

Event shape: {"type": "...", "ts": iso8601, ...payload}

Tenancy: every event belongs to ONE workspace and is delivered only to that
workspace's sockets, replayed only from that workspace's history, and counted
only in that workspace's presence. It used to be one global stream: every
company's online users, workflow names and the first 160 characters of every
AI answer went to every connected browser, and ``GET /api/events/recent``
handed the last 50 events to anyone without even a token. An event published
without an ``org_id`` now goes nowhere.

Within a workspace, personal events (``only_user``) reach only that person:
a colleague's chat question and the AI's answer to it are theirs, not a
line in everyone's activity feed.
Types: presence | agent.step | chat.message | doc.status | workflow.run | system
"""
import asyncio
import json
import logging
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

log = logging.getLogger("eaios.events")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Hub:
    def __init__(self) -> None:
        self._clients: dict[int, dict[str, Any]] = {}  # id(ws) → {ws, user_id, org_id, name, hue, role}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._recent: dict[str, deque[dict]] = {}       # org_id → its last 100 events
        # Cross-instance fan-out. With one instance this stays None and every
        # broadcast is a local loop, exactly as before. With REDIS_URL set, each
        # instance publishes to a channel and re-broadcasts what it receives, so
        # two users on different instances still see each other.
        self._redis: Any = None
        self._redis_task: asyncio.Task | None = None
        self._instance_id = uuid.uuid4().hex[:12]

    CHANNEL = "k-os:events"

    async def start_redis(self) -> bool:
        """Attach the hub to Redis pub/sub if one is configured. Never fatal —
        without it the hub simply remains single-instance."""
        from app.core.config import settings

        if not settings.REDIS_URL or self._redis is not None:
            return False
        try:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(settings.REDIS_URL, socket_timeout=2)
            await self._redis.ping()
            self._redis_task = asyncio.create_task(self._redis_listener())
            log.info("realtime hub: Redis fan-out active (instance %s)", self._instance_id)
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("realtime hub: Redis unavailable, staying single-instance (%s)", exc)
            self._redis = None
            return False

    async def _redis_listener(self) -> None:
        """Re-broadcast events published by OTHER instances to our own sockets."""
        try:
            pubsub = self._redis.pubsub()
            await pubsub.subscribe(self.CHANNEL)
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    envelope = json.loads(message["data"])
                except Exception:  # noqa: BLE001
                    continue
                if envelope.get("src") == self._instance_id:
                    continue          # our own publish, already delivered locally
                await self._broadcast_local(envelope.get("event") or {})
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — a dropped subscription must not kill the app
            log.exception("realtime hub: Redis listener stopped")

    # ── connection lifecycle (async, called from the ws route) ──────────
    async def connect(self, ws: WebSocket, user: dict) -> None:
        await ws.accept()
        self._loop = asyncio.get_running_loop()
        with self._lock:
            self._clients[id(ws)] = {"ws": ws, **user}
        org = user.get("org_id")
        await self._broadcast(self._presence_event(org))
        # replay a short history so a fresh window isn't empty — this
        # workspace's history only
        for ev in self.recent_for(org, user.get("user_id"))[-20:]:
            try:
                await ws.send_text(json.dumps(ev))
            except Exception:  # noqa: BLE001
                break

    async def disconnect(self, ws: WebSocket) -> None:
        with self._lock:
            gone = self._clients.pop(id(ws), None)
        if gone:
            await self._broadcast(self._presence_event(gone.get("org_id")))

    def presence(self, org_id: str | None) -> list[dict]:
        with self._lock:
            seen: dict[str, dict] = {}
            for c in self._clients.values():
                if org_id is None or c.get("org_id") != org_id:
                    continue
                seen[c["user_id"]] = {
                    "id": c["user_id"], "name": c["name"], "hue": c["hue"], "role": c["role"],
                }
            return list(seen.values())

    def _presence_event(self, org_id: str | None) -> dict:
        return {"type": "presence", "ts": _now_iso(), "_org": org_id, "users": self.presence(org_id)}

    def recent_for(self, org_id: str | None, user_id: str | None = None) -> list[dict]:
        """This workspace's recent events that this person may see, ready to
        send (internal keys removed)."""
        if not org_id:
            return []
        with self._lock:
            events = list(self._recent.get(org_id, ()))
        return [_public(e) for e in events if e.get("_user") in (None, user_id)]

    # ── publishing (thread-safe; callable from sync agent code) ─────────
    def publish(self, type_: str, *, org_id: str | None = None, only_user: str | None = None,
                **payload: Any) -> None:
        """Send an event to ONE workspace — or, with ``only_user``, to one person
        in it. Without an org_id it is dropped: an event that doesn't say whose
        it is can't be shown to anyone."""
        if not org_id:
            log.debug("dropping %s event with no workspace", type_)
            return
        event = {"type": type_, "ts": _now_iso(), "_org": org_id, "_user": only_user, **payload}
        if type_ != "presence":
            with self._lock:
                self._recent.setdefault(org_id, deque(maxlen=100)).append(event)
        loop = self._loop
        if loop is None or loop.is_closed():
            return  # no realtime clients yet — REST replay still works
        try:
            asyncio.run_coroutine_threadsafe(self._broadcast(event), loop)
        except RuntimeError:
            pass

    async def _broadcast(self, event: dict) -> None:
        """Deliver locally, then hand to Redis so other instances deliver too."""
        await self._broadcast_local(event)
        if self._redis is not None:
            try:
                await self._redis.publish(self.CHANNEL, json.dumps(
                    {"src": self._instance_id, "event": event}))
            except Exception:  # noqa: BLE001 — local delivery already happened
                pass

    async def _broadcast_local(self, event: dict) -> None:
        org = event.get("_org")
        if not org:
            return
        only = event.get("_user")
        data = json.dumps(_public(event))
        with self._lock:
            targets = [c["ws"] for c in self._clients.values()
                       if c.get("org_id") == org and (only is None or c.get("user_id") == only)]
        for ws in targets:
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                with self._lock:
                    self._clients.pop(id(ws), None)

    # ── targeted delivery (WebRTC signaling relay) ───────────────────────
    async def send_to_user(self, user_id: str, event: dict, org_id: str | None = None) -> int:
        """Deliver an event to every socket a specific user has open — in the
        sender's workspace only, so nobody can ring a stranger's browser.
        Returns the number of sockets reached (0 → offline). NOT added to
        the ring buffer: signaling traffic is point-to-point and private."""
        data = json.dumps(event)
        with self._lock:
            targets = [c["ws"] for c in self._clients.values()
                       if c["user_id"] == user_id and org_id and c.get("org_id") == org_id]
        sent = 0
        for ws in targets:
            try:
                await ws.send_text(data)
                sent += 1
            except Exception:  # noqa: BLE001
                with self._lock:
                    self._clients.pop(id(ws), None)
        return sent


def _public(event: dict) -> dict:
    """The event as a browser should see it: internal keys removed."""
    return {k: v for k, v in event.items() if not k.startswith("_")}


hub = Hub()
