"""Vector store abstraction: Qdrant when configured, in-process store otherwise.

The in-process store is what production runs on, and it had three faults that
only show up with many workspaces on one server:

1. **Global top-k, then the tenant filter.** ``search`` returned the k nearest
   vectors across *every* workspace and retrieval then discarded the ones that
   were not the caller's. Every demo workspace is seeded with the same starter
   documents, so the nearest k were almost always somebody else's copies — the
   vector half of hybrid search contributed nothing for nearly everyone.
   ``search(..., among=ids)`` now scores only the caller's candidate chunks.
2. **Vectors lived in a container-local file.** A redeploy wiped them while the
   chunks survived in PostgreSQL, so vector search went blind for every
   document indexed before the deploy. Vectors are a pure function of chunk
   text, so ``ensure`` now rebuilds any that are missing, on first use.
3. **Cost.** Each vector was a Python list of 384 floats (~10 KB) and every
   upsert rewrote the whole JSON file. Vectors are now unit-normalised
   ``array('f')`` (~1.5 KB), scored by a dot product over the query's non-zero
   dimensions, and the file is written at most every few seconds.
"""
import atexit
import json
import logging
import math
import os
import threading
import time
from array import array

from app.core.config import settings

log = logging.getLogger("eaios.vectors")
COLLECTION = "eaios_chunks"


def _unit(vec) -> array:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return array("f", (x / norm for x in vec))


class MemoryVectorStore:
    """Cosine-similarity store, tenant-scoped by the caller's candidate ids."""

    backend_name = "in-memory"
    scoped_by_ids = True
    _SAVE_EVERY = 10.0  # seconds

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path = os.path.join(settings.UPLOAD_DIR, ".vectors.json")
        self._items: dict[str, tuple[array, dict]] = {}
        self._dirty = False
        self._saved_at = 0.0
        self._load()
        atexit.register(self.flush)

    def __len__(self) -> int:
        return len(self._items)

    def upsert(self, ids: list[str], vectors: list[list[float]], payloads: list[dict], persist: bool = True) -> None:
        with self._lock:
            for id_, vec, payload in zip(ids, vectors, payloads):
                self._items[id_] = (_unit(vec), payload)
            if persist:
                self._dirty = True
        if persist:
            self._maybe_save()

    def missing(self, ids) -> list[str]:
        return [i for i in ids if i not in self._items]

    def ensure(self, rows, embed, limit: int | None = None) -> int:
        """Embed and store any of ``rows`` (id, doc_id, text, …) that have no
        vector yet, at most ``limit`` per call so one query never pays to
        rebuild a whole large workspace. Returns how many were added."""
        todo = [r for r in rows if r[0] not in self._items]
        if limit is not None:
            todo = todo[:limit]
        if not todo:
            return 0
        vectors = embed([r[2] for r in todo])
        self.upsert([r[0] for r in todo], vectors,
                    [{"doc_id": r[1], "preview": (r[2] or "")[:160]} for r in todo], persist=False)
        return len(todo)

    def search(self, vector: list[float], k: int = 8, among=None, org_id=None) -> list[tuple[str, float, dict]]:
        q = _unit(vector)
        nz = [(i, x) for i, x in enumerate(q) if x]
        items = self._items
        if among is None:
            pool = items.items()
        else:
            pool = ((i, items[i]) for i in among if i in items)
        scored = []
        for id_, (vec, payload) in pool:
            if len(vec) != len(q):
                continue
            scored.append((id_, sum(x * vec[i] for i, x in nz), payload))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]

    def delete_document(self, doc_id: str) -> None:
        with self._lock:
            self._items = {i: it for i, it in self._items.items() if it[1].get("doc_id") != doc_id}
            self._dirty = True
        self._maybe_save()

    # ── persistence (a cache: everything here can be rebuilt from chunk text)
    def _maybe_save(self) -> None:
        if time.monotonic() - self._saved_at >= self._SAVE_EVERY:
            self.flush()

    def flush(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            snapshot = {i: {"v": list(v), "p": p} for i, (v, p) in self._items.items()}
            self._dirty = False
            self._saved_at = time.monotonic()
        try:
            os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(snapshot, f)
            os.replace(tmp, self._path)
        except OSError as exc:
            log.warning("could not persist vectors (they will be rebuilt on demand): %s", exc)

    def _load(self) -> None:
        if not os.path.exists(self._path):
            return
        try:
            with open(self._path) as f:
                raw = json.load(f)
            self._items = {i: (_unit(it["v"]), it.get("p", {})) for i, it in raw.items()}
        except (json.JSONDecodeError, OSError, KeyError, TypeError, AttributeError):
            self._items = {}


class QdrantVectorStore:
    backend_name = "qdrant"

    def __init__(self) -> None:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        self.client = QdrantClient(url=settings.QDRANT_URL, timeout=10)
        existing = {c.name for c in self.client.get_collections().collections}
        if COLLECTION not in existing:
            self.client.create_collection(
                COLLECTION,
                vectors_config=VectorParams(size=settings.EMBEDDING_DIM, distance=Distance.COSINE),
            )

    def upsert(self, ids: list[str], vectors: list[list[float]], payloads: list[dict]) -> None:
        from qdrant_client.models import PointStruct

        points = [
            PointStruct(id=_uuid_from(id_), vector=vec, payload={**payload, "chunk_id": id_})
            for id_, vec, payload in zip(ids, vectors, payloads)
        ]
        self.client.upsert(COLLECTION, points=points)

    scoped_by_ids = False

    def ensure(self, rows, embed, limit=None) -> int:  # vectors live in Qdrant, which persists them
        return 0

    def search(self, vector: list[float], k: int = 8, among=None, org_id=None) -> list[tuple[str, float, dict]]:
        query_filter = None
        if org_id:
            from qdrant_client.models import FieldCondition, Filter, MatchValue

            query_filter = Filter(must=[FieldCondition(key="org_id", match=MatchValue(value=org_id))])
        hits = self.client.search(COLLECTION, query_vector=vector, limit=k, query_filter=query_filter)
        return [(h.payload.get("chunk_id", str(h.id)), float(h.score), dict(h.payload)) for h in hits]

    def delete_document(self, doc_id: str) -> None:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        self.client.delete(
            COLLECTION,
            points_selector=FilterSelector(
                filter=Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))])
            ),
        )


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return dot / (na * nb)


def _uuid_from(chunk_id: str) -> str:
    import uuid

    return str(uuid.uuid5(uuid.NAMESPACE_OID, chunk_id))


_store = None
_store_lock = threading.Lock()


def get_vectorstore():
    global _store
    with _store_lock:
        if _store is None:
            if settings.QDRANT_URL:
                try:
                    _store = QdrantVectorStore()
                    log.info("Vector store: Qdrant @ %s", settings.QDRANT_URL)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Qdrant unavailable (%s) — using in-memory store", exc)
                    _store = MemoryVectorStore()
            else:
                _store = MemoryVectorStore()
        return _store
