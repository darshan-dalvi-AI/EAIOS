"""Hybrid retrieval: dense vectors + BM25 lexical search, fused with
Reciprocal Rank Fusion (RRF). Returns citation-ready results.

Scale. BM25 runs in-process, so it needs the candidate chunks in memory. A
workspace small enough to fit under ``MAX_CORPUS`` is scored whole, exactly as
before. A larger one used to be cut at an arbitrary ``LIMIT`` with no ordering:
everything past the first 5,000 chunks the database happened to return was
invisible to search, and nothing said so — a customer's newest uploads simply
stopped being findable. Now a large workspace is narrowed in the database
first, to the chunks that contain the query's rarest meaningful terms, plus
whatever the vector index found; BM25 then scores those candidates against
corpus-wide statistics, so a term's rarity is judged across the whole
workspace, not across the shortlist that was selected *because* it contains it.
"""
import math
import re
from dataclasses import dataclass

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.models import Chunk, Document
from app.rag.embeddings import embed_query, embed_texts
from app.rag.vectorstore import get_vectorstore

TOKEN = re.compile(r"[a-z0-9]+")
MAX_CORPUS = 5000      # chunks scored in-process per query
PREFILTER_TERMS = 8    # query terms considered when narrowing a large corpus
RRF_K = 60
BACKFILL_PER_QUERY = 400  # missing vectors rebuilt per query (after a redeploy)

# Words that match nearly every chunk. In a large corpus they would flood the
# shortlist and push the chunks that actually answer the question out of it.
_STOP = frozenset(
    "a about all also an and any are as at be been but by can could did do does "
    "for from had has have how i if in into is it its may me more most my no not "
    "of on or our out over per she should so some such than that the their them "
    "then there these they this those to up us was we were what when where which "
    "who whom why will with would you your".split()
)

_COLS = (Chunk.id, Chunk.document_id, Chunk.text, Chunk.section, Chunk.page)


@dataclass
class Retrieved:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    page: int
    text: str
    score: float


def hybrid_search(db: Session, query: str, k: int = 6) -> list[Retrieved]:
    # Every SELECT below goes through the ORM, so the tenant filter applies:
    # vector hits from another workspace never resolve to a row here.
    total = db.scalar(select(func.count(Chunk.id))) or 0
    if not total:
        return []

    store = get_vectorstore()
    qvec = embed_query(query)
    # A store that can be told which chunks to consider is searched among the
    # caller's own candidates (below). One that cannot (Qdrant) is filtered by
    # workspace and searched first, so its hits can widen a large shortlist.
    vector_ids: list[str] = []
    if not getattr(store, "scoped_by_ids", False):
        vector_ids = [cid for cid, _s, _p in store.search(qvec, k=k * 3, org_id=db.info.get("org_id"))]

    if total <= MAX_CORPUS:
        rows = db.execute(select(*_COLS)).all()
        lexical_rank = _bm25_rank(query, rows, titles=_titles(db, rows))
    else:
        rows, n_docs, df, terms = _large_corpus_candidates(db, query, vector_ids, total)
        lexical_rank = _bm25_rank(" ".join(terms), rows, n_docs=n_docs, df=df, titles=_titles(db, rows))

    if not rows:
        return []
    by_id = {r[0]: r for r in rows}
    if getattr(store, "scoped_by_ids", False):
        # Rebuild vectors lost with the container, lexically promising chunks
        # first and a bounded number per query; the rest follow on later ones.
        ranked = set(lexical_rank[:BACKFILL_PER_QUERY])
        prioritized = [by_id[c] for c in lexical_rank[:BACKFILL_PER_QUERY]] + [r for r in rows if r[0] not in ranked]
        try:
            store.ensure(prioritized, embed_texts, limit=BACKFILL_PER_QUERY)
        except Exception:  # noqa: BLE001 — lexical ranking still answers
            pass
        vector_ids = [cid for cid, _s, _p in store.search(qvec, k=k * 3, among=by_id.keys())]
    vector_rank = [cid for cid in vector_ids if cid in by_id]

    # Reciprocal Rank Fusion. The built-in "hash" embedder measures word
    # overlap - common words included - so it mostly repeats the lexical
    # signal with more noise; at equal weight it outvoted BM25's correct first
    # pick (the CloudNova invoice) with passages that merely share words like
    # "invoice" and "November". Real embedding models keep an equal vote.
    from app.rag.embeddings import _resolve as _embedder

    weak_vectors = _embedder() == "hash"
    vector_weight = 0.5 if weak_vectors else 1.0
    # A smaller constant keeps BM25's first places apart; at 60, rank 1 and
    # rank 3 differed by 3% and any vector vote reordered them.
    lexical_k = 10 if weak_vectors else RRF_K
    fused: dict[str, float] = {}
    for weight, k_const, rank_list in ((1.0, lexical_k, lexical_rank), (vector_weight, RRF_K, vector_rank)):
        for rank, chunk_id in enumerate(rank_list):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + weight / (k_const + rank + 1)

    top = sorted(fused.items(), key=lambda x: x[1], reverse=True)[:k]
    if not top:
        return []

    doc_ids = {by_id[cid][1] for cid, _ in top}
    titles = dict(db.execute(select(Document.id, Document.title).where(Document.id.in_(doc_ids))).all())
    max_score = top[0][1]
    return [
        Retrieved(
            chunk_id=cid,
            doc_id=by_id[cid][1],
            title=titles.get(by_id[cid][1], "Unknown document"),
            section=by_id[cid][3] or "",
            page=by_id[cid][4] or 0,
            text=by_id[cid][2],
            score=round(score / max_score, 3),  # normalized 0-1
        )
        for cid, score in top
    ]


def _titles(db: Session, rows: list) -> dict[str, str]:
    doc_ids = {r[1] for r in rows}
    if not doc_ids:
        return {}
    return dict(db.execute(select(Document.id, Document.title).where(Document.id.in_(doc_ids))).all())


def _query_terms(query: str) -> list[str]:
    seen: dict[str, None] = {}
    for t in TOKEN.findall(query.lower()):
        if len(t) > 2 and t not in _STOP:
            seen.setdefault(t, None)
    return list(seen)[:PREFILTER_TERMS]


def _large_corpus_candidates(db: Session, query: str, vector_ids: list[str], total: int):
    """Shortlist for a corpus too large to score whole.

    Document frequencies come from one scan in the database (a substring match,
    so "leave" also counts "leaves" — close enough for ranking, and far better
    than frequencies measured on a shortlist chosen for containing the term).
    Terms join the shortlist rarest-first while it still fits; the rarest is
    always included, because that is the one most likely to name the answer.
    """
    terms = _query_terms(query)
    df: dict[str, int] = {}
    if terms:
        counts = db.execute(
            select(*[func.sum(case((Chunk.text.ilike(f"%{t}%"), 1), else_=0)) for t in terms])
        ).one()
        df = {t: int(c or 0) for t, c in zip(terms, counts)}

    chosen: list[str] = []
    budget = 0
    for t in sorted((t for t in terms if df.get(t)), key=lambda t: df[t]):
        if chosen and budget + df[t] > MAX_CORPUS:
            break
        chosen.append(t)
        budget += df[t]

    rows: list = []
    if chosen:
        rows = db.execute(
            select(*_COLS).where(or_(*[Chunk.text.ilike(f"%{t}%") for t in chosen])).limit(MAX_CORPUS)
        ).all()
    if vector_ids:
        have = {r[0] for r in rows}
        missing = [cid for cid in vector_ids if cid not in have]
        if missing:
            rows += db.execute(select(*_COLS).where(Chunk.id.in_(missing))).all()
    if not rows:
        # Nothing distinctive in the question and no vector hits: score a
        # bounded slice rather than nothing at all.
        rows = db.execute(select(*_COLS).limit(MAX_CORPUS)).all()
    return rows, total, df, terms


def _bm25_rank(query: str, rows: list, k1: float = 1.5, b: float = 0.75,
               n_docs: int | None = None, df: dict[str, int] | None = None,
               titles: dict[str, str] | None = None) -> list[str]:
    # A chunk is scored with its document's title and its section heading, not
    # only its body. Asked about "the CloudNova invoice", search used to rank
    # the MSA first: the invoice's line items never repeat the vendor's name,
    # while the MSA says "invoice" and "billed" a dozen times. The title
    # ("CloudNova Invoice ...") and a heading like "Exclusions (out of scope)"
    # say what a passage is about better than any word inside it.
    titles = titles or {}
    corpus = {
        r[0]: TOKEN.findall(f"{titles.get(r[1], '')} {r[3] if len(r) > 3 and r[3] else ''} {r[2]}".lower())
        for r in rows
    }
    avg_len = sum(len(t) for t in corpus.values()) / max(len(corpus), 1)

    if df is None or n_docs is None:
        n_docs = len(corpus)
        df = {}
        for tokens in corpus.values():
            for term in set(tokens):
                df[term] = df.get(term, 0) + 1

    # Words like "is", "the" and "for" match nearly every chunk; long passages
    # collected points for them and outranked the one passage that named the
    # thing asked about.
    query_terms = [t for t in TOKEN.findall(query.lower()) if t not in _STOP] or TOKEN.findall(query.lower())
    scores: dict[str, float] = {}
    for chunk_id, tokens in corpus.items():
        if not tokens:
            continue
        term_freq: dict[str, int] = {}
        for token in tokens:
            term_freq[token] = term_freq.get(token, 0) + 1
        score = 0.0
        for term in query_terms:
            if term not in term_freq:
                continue
            d = df.get(term, 0)
            idf = math.log((n_docs - d + 0.5) / (d + 0.5) + 1)
            tf = term_freq[term]
            score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * len(tokens) / avg_len))
        if score > 0:
            scores[chunk_id] = score

    return [cid for cid, _ in sorted(scores.items(), key=lambda x: x[1], reverse=True)]
