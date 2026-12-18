"""Bulk uploads must not starve the app of database connections.

Found on the live site: uploading the 19-file Cobaltline pack started 19
indexing jobs at once; they held every pooled connection and the 14th upload
request failed with "QueuePool limit of size 5 overflow 5 reached" (HTTP 500).
Indexing now runs a bounded number of documents at a time.
"""
import threading
import time

from app.rag import pipeline


def test_only_a_few_documents_index_at_once(monkeypatch):
    running, peak, lock = 0, 0, threading.Lock()

    def slow_ingest(doc_id, path):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1

    monkeypatch.setattr(pipeline, "_ingest", slow_ingest)
    threads = [threading.Thread(target=pipeline.ingest_document, args=(f"d{i}", "x")) for i in range(19)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)

    assert running == 0
    assert 1 <= peak <= pipeline._INDEX_SLOTS._initial_value <= 3


def test_a_failing_document_frees_its_slot(monkeypatch):
    def boom(doc_id, path):
        raise RuntimeError("parser crashed")

    monkeypatch.setattr(pipeline, "_ingest", boom)
    for _ in range(pipeline._INDEX_SLOTS._initial_value + 2):
        try:
            pipeline.ingest_document("d", "x")
        except RuntimeError:
            pass
    assert pipeline._INDEX_SLOTS.acquire(timeout=1)
    pipeline._INDEX_SLOTS.release()
