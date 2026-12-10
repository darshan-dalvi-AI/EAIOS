"""Turning company documents into quizzes and flashcards.

Onboarding and compliance training usually means "read the handbook". This
makes the handbook check you: multiple-choice questions and flashcards built
from one document, every question answerable from that document alone.

With a model configured the questions are written by it, from the document's
own text, and validated before use. Without one — or if the model returns
something unusable — a deterministic generator builds fill-in-the-blank
questions from the document's own sentences, so the feature always works.
"""
from __future__ import annotations

import json
import random
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk, Document

_STOP = set("""a an and are as at be been but by can could did do does for from had has have he her his
how i if in into is it its may me more most my no not of on or our out over she should so some such than
that the their them then there these they this those to up us was we were what when where which who why
will with would you your also any each per via all only other""".split())
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")


def document_text(db: Session, doc: Document, limit: int = 9000) -> str:
    rows = db.scalars(select(Chunk.text).where(Chunk.document_id == doc.id).order_by(Chunk.ord)).all()
    return "\n".join(rows)[:limit]


def _sentences(text: str) -> list[str]:
    out = []
    for s in _SENT.split(text):
        s = s.strip(" -•*#\t")
        if 7 <= len(s.split()) <= 40 and not s.lower().startswith(("source:", "feed:", "published:")):
            out.append(s)
    return out


def _json_block(raw: str):
    m = re.search(r"(\[.*\]|\{.*\})", raw, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


# ── quiz ────────────────────────────────────────────────────────────────
def _valid_questions(data, text: str) -> list[dict]:
    out = []
    if not isinstance(data, list):
        return out
    for q in data:
        try:
            opts = [str(o).strip() for o in q["options"]][:4]
            ans = int(q["answer_index"])
            if len(opts) == 4 and 0 <= ans < 4 and len(set(o.lower() for o in opts)) == 4 and str(q["question"]).strip():
                out.append({"question": str(q["question"]).strip()[:300], "options": [o[:160] for o in opts],
                            "answer_index": ans, "explanation": str(q.get("explanation", ""))[:400]})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _key_terms(sentence: str) -> list[str]:
    nums = re.findall(r"\b\d[\d,.]*(?:\s?(?:%|days?|weeks?|months?|years?|hours?|USD|INR|M|K|k|pts))?", sentence)
    caps = [w for w in re.findall(r"\b[A-Z][a-zA-Z]{2,}(?:\s[A-Z][a-zA-Z]{2,})?\b", sentence)
            if w.lower() not in _STOP and not sentence.startswith(w)]
    longs = sorted({w for w in re.findall(r"\b[a-z]{7,}\b", sentence) if w not in _STOP}, key=len, reverse=True)
    return [t.strip() for t in nums] + caps + longs


def rules_quiz(text: str, count: int, seed: str) -> list[dict]:
    rng = random.Random(seed)
    sents = _sentences(text)
    pool_nums = sorted({n for s in sents for n in re.findall(r"\b\d[\d,.]*\b", s)})
    pool_words = sorted({w for s in sents for w in _key_terms(s) if not w[0].isdigit()})
    out, used = [], set()
    for s in sents:
        if len(out) >= count:
            break
        terms = [t for t in _key_terms(s) if t and t not in used]
        if not terms:
            continue
        answer = terms[0]
        is_num = answer[0].isdigit()
        if is_num:
            base = re.match(r"[\d,.]+", answer).group(0)
            suffix = answer[len(base):]
            try:
                v = float(base.replace(",", ""))
                fmt = (lambda x: f"{int(x)}" if float(x).is_integer() else f"{x:.1f}")
                cands = [fmt(v * f) + suffix for f in (0.5, 1.5, 2, 0.75, 1.25, 3)]
            except ValueError:
                cands = []
            cands += [n + suffix for n in pool_nums if n != base]
        else:
            # Same kind of word as the answer: a proper noun among proper
            # nouns, so the right option doesn't stand out by its shape.
            same = [w for w in pool_words if w.lower() != answer.lower() and w[0].isupper() == answer[0].isupper()]
            cands = same if len(same) >= 3 else [w for w in pool_words if w.lower() != answer.lower()]
        distractors = []
        for c in rng.sample(cands, len(cands)):
            if c != answer and c not in distractors:
                distractors.append(c)
            if len(distractors) == 3:
                break
        if len(distractors) < 3:
            continue
        options = distractors + [answer]
        rng.shuffle(options)
        blanked = s.replace(answer, "_____", 1)
        out.append({"question": f"Fill in the blank: {blanked}", "options": options,
                    "answer_index": options.index(answer), "explanation": s})
        used.add(answer)
    return out


def make_quiz(db: Session, doc: Document, count: int = 5) -> dict:
    from app.llm.provider import get_llm, safe_complete

    text = document_text(db, doc)
    if len(text) < 120:
        raise ValueError("This document is too short to make a quiz from.")
    if get_llm().name != "mock":
        raw = safe_complete(
            "You write training quizzes. Use ONLY facts stated in the document. Return a JSON array of "
            f"{count} objects: {{\"question\": str, \"options\": [4 distinct short strings], "
            "\"answer_index\": 0-3, \"explanation\": one sentence quoting or paraphrasing the document}. "
            "No prose outside the JSON.",
            f"DOCUMENT: {doc.title}\n\n{text}",
        )
        qs = _valid_questions(_json_block(raw), text)
        if len(qs) >= max(2, count // 2):
            return {"title": doc.title, "engine": "ai", "questions": qs[:count]}
    qs = rules_quiz(text, count, doc.id)
    if not qs:
        raise ValueError("Couldn't find enough distinct facts in this document for a quiz.")
    return {"title": doc.title, "engine": "rules", "questions": qs}


# ── flashcards ──────────────────────────────────────────────────────────
def rules_cards(text: str, count: int) -> list[dict]:
    cards = []
    for line in text.splitlines():
        m = re.match(r"\s*[#*\-•]*\s*([A-Z][^:]{2,60}):\s+(.{10,300})$", line)
        if m:
            cards.append({"front": m.group(1).strip(), "back": m.group(2).strip()})
    for s in _sentences(text):
        if len(cards) >= count:
            break
        m = re.match(r"(.{3,60}?)\s+(is|are|means|refers to|must|includes?)\s+(.{8,240})", s)
        if m and m.group(1).lower() not in _STOP:
            front = f"{m.group(1).strip()} {m.group(2)} …?"
            if all(c["front"] != front for c in cards):
                cards.append({"front": front, "back": s})
    if len(cards) < count:
        for s in _sentences(text):
            if len(cards) >= count:
                break
            if any(c["back"] == s for c in cards):
                continue
            nums = re.findall(r"\b\d[\d,.]*(?:\s?(?:%|days?|weeks?|months?|years?|hours?))?", s)
            if nums:
                cards.append({"front": s.replace(nums[0], "___", 1).rstrip(".") + "?",
                              "back": f"{nums[0]} — {s}"})
    return cards[:count]


def make_flashcards(db: Session, doc: Document, count: int = 8) -> dict:
    from app.llm.provider import get_llm, safe_complete

    text = document_text(db, doc)
    if len(text) < 120:
        raise ValueError("This document is too short to make flashcards from.")
    if get_llm().name != "mock":
        raw = safe_complete(
            "You write study flashcards. Use ONLY the document. Return a JSON array of "
            f"{count} objects {{\"front\": a short question or term, \"back\": a 1-2 sentence answer}}. "
            "No prose outside the JSON.",
            f"DOCUMENT: {doc.title}\n\n{text}",
        )
        data = _json_block(raw)
        cards = [{"front": str(c["front"])[:200], "back": str(c["back"])[:500]}
                 for c in (data if isinstance(data, list) else [])
                 if isinstance(c, dict) and c.get("front") and c.get("back")]
        if len(cards) >= max(3, count // 2):
            return {"title": doc.title, "engine": "ai", "cards": cards[:count]}
    cards = rules_cards(text, count)
    if not cards:
        raise ValueError("Couldn't find enough material in this document for flashcards.")
    return {"title": doc.title, "engine": "rules", "cards": cards}
