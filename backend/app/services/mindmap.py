"""A document as a mind map: its main ideas, branching.

Shape: ``{"topic", "children": [...]}`` — the document at the root, its
sections (or, without headings, its passages) as branches, and each branch's
key terms as leaves. Built from the document's own structure, so it needs no
model; with one configured, the model proposes a tidier tree which is
validated (depth ≤ 3, ≤ 8 branches) before use.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, Document
from app.services.learn import _STOP

MAX_BRANCHES = 8
MAX_LEAVES = 4


def _terms(text: str, k: int, avoid: set[str]) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]{3,}", text)]
    words = [w for w in words if w not in _STOP and w not in avoid]
    bigrams = Counter(f"{a} {b}" for a, b in zip(words, words[1:]) if a != b)
    uni = Counter(words)
    picked: list[str] = []
    for phrase, n in bigrams.most_common(10):
        if n >= 2 and len(picked) < k // 2:
            picked.append(phrase)
    for w, _n in uni.most_common(30):
        if len(picked) >= k:
            break
        if not any(w in p.split() for p in picked):
            picked.append(w)
    return [p.title() if len(p) < 4 else p.capitalize() for p in picked[:k]]


def _first_words(text: str, n: int = 6) -> str:
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    out = " ".join(words[:n])
    return out + ("…" if len(words) > n else "")


def rules_tree(doc: Document, chunks: list[Chunk]) -> dict:
    groups: dict[str, list[str]] = {}
    order: list[str] = []
    for c in chunks:
        key = (c.section or "").strip()
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(c.text)
    named = [k for k in order if k]
    if len(named) >= 2:
        branches = [(k, " ".join(groups[k])) for k in named[:MAX_BRANCHES]]
    else:
        branches = [(_first_words(c.text), c.text) for c in chunks[:MAX_BRANCHES]]
    title_words = {w.lower() for w in re.findall(r"[A-Za-z]+", doc.title)}
    children = []
    for name, text in branches:
        avoid = title_words | {w.lower() for w in re.findall(r"[A-Za-z]+", name)}
        children.append({"topic": name[:60], "children": [{"topic": t} for t in _terms(text, MAX_LEAVES, avoid)]})
    return {"topic": doc.title, "children": children}


def _valid(node, depth: int = 0) -> dict | None:
    if not isinstance(node, dict) or not str(node.get("topic", "")).strip() or depth > 3:
        return None
    kids = []
    for c in (node.get("children") or [])[:MAX_BRANCHES]:
        v = _valid(c, depth + 1)
        if v:
            kids.append(v)
    out = {"topic": str(node["topic"]).strip()[:60]}
    if kids:
        out["children"] = kids
    return out


def build(db: Session, doc: Document) -> dict:
    from app.llm.provider import get_llm, safe_complete

    chunks = list(db.scalars(select(Chunk).where(Chunk.document_id == doc.id).order_by(Chunk.ord).limit(60)))
    if not chunks:
        raise ValueError("This document has no indexed text yet.")
    if get_llm().name != "mock":
        text = "\n".join(c.text for c in chunks)[:8000]
        raw = safe_complete(
            "You turn a document into a mind map. Return JSON only: "
            "{\"topic\": title, \"children\": [{\"topic\": main idea (≤5 words), \"children\": "
            "[{\"topic\": detail (≤5 words)}]}]} with 3-7 main ideas and 2-4 details each, "
            "using only the document's content.",
            f"DOCUMENT: {doc.title}\n\n{text}",
        )
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                tree = _valid(json.loads(m.group(0)))
            except json.JSONDecodeError:
                tree = None
            if tree and len(tree.get("children", [])) >= 2:
                return {"title": doc.title, "engine": "ai", "root": tree}
    return {"title": doc.title, "engine": "rules", "root": rules_tree(doc, chunks)}
