"""Writing clarity: how hard a piece of text is to read, and where.

Deterministic, so it works with no model and gives the same answer twice:
Flesch-Kincaid grade per sentence and overall, sentences flagged hard (grade
10+) or very hard (14+), passive voice, -ly adverbs, and wordy phrases with a
plainer alternative. Every issue carries character offsets so the interface
can highlight it in place. An optional AI rewrite keeps meaning, names and
numbers and only changes the wording.
"""
from __future__ import annotations

import re

_SENT = re.compile(r"[^.!?\n]+(?:[.!?]+|\n|$)")
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*|\d[\d,.]*")

_IRREGULAR = (
    "known made given taken seen done written built sent found held kept left paid told thought "
    "brought bought caught taught chosen driven eaten fallen forgotten gotten hidden ridden risen "
    "shaken spoken stolen sworn thrown woken worn shown grown drawn begun run won lost met put set "
    "cut read led sold"
).split()
_PASSIVE = re.compile(
    r"\b(am|is|are|was|were|be|been|being)\s+(?:\w+ly\s+)?(\w+ed|" + "|".join(_IRREGULAR) + r")\b", re.I)
_NOT_ADVERBS = {
    "only", "family", "apply", "reply", "supply", "early", "likely", "daily", "weekly", "monthly",
    "yearly", "quarterly", "friendly", "july", "italy", "rely", "ally", "fly", "holy", "ugly",
    "assembly", "anomaly", "comply", "multiply", "imply", "silly", "belly", "bully", "lily",
}
_ADVERB = re.compile(r"\b(\w{3,}ly)\b", re.I)
PHRASES = {
    "in order to": "to", "due to the fact that": "because", "at this point in time": "now",
    "a number of": "several", "prior to": "before", "subsequent to": "after", "in the event that": "if",
    "with regard to": "about", "with respect to": "about", "in spite of the fact that": "although",
    "for the purpose of": "for", "it is important to note that": "", "utilize": "use",
    "utilise": "use", "commence": "start", "facilitate": "help", "leverage": "use",
    "approximately": "about", "assistance": "help", "endeavor": "try", "endeavour": "try",
    "sufficient": "enough", "numerous": "many", "demonstrate": "show", "terminate": "end",
    "additional": "more", "in the near future": "soon", "at the present time": "now",
    "has the ability to": "can", "is able to": "can", "on a daily basis": "daily",
    "make a decision": "decide", "take into consideration": "consider", "in close proximity": "near",
}
_PHRASE_RE = re.compile(r"\b(" + "|".join(re.escape(p) for p in sorted(PHRASES, key=len, reverse=True)) + r")\b", re.I)


def _syllables(word: str) -> int:
    w = word.lower().strip("'’-")
    if not w or w[0].isdigit():
        return 1
    w = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", w) or w
    groups = re.findall(r"[aeiouy]+", w)
    return max(1, len(groups))


def _grade(words: int, sentences: int, syllables: int) -> float:
    if not words or not sentences:
        return 0.0
    return round(0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59, 1)


def analyze(text: str) -> dict:
    sentences = []
    total_words = total_syll = 0
    for m in _SENT.finditer(text):
        raw = m.group(0)
        if not raw.strip():
            continue
        words = _WORD.findall(raw)
        if not words:
            continue
        syl = sum(_syllables(w) for w in words)
        total_words += len(words)
        total_syll += syl
        g = _grade(len(words), 1, syl)
        level = "very_hard" if (g >= 14 and len(words) > 14) else "hard" if (g >= 10 and len(words) > 10) else "ok"
        lead = len(raw) - len(raw.lstrip())
        sentences.append({"start": m.start() + lead, "end": m.end(), "words": len(words),
                          "grade": g, "level": level})
    n_sent = len(sentences)
    grade = _grade(total_words, n_sent, total_syll) if n_sent else 0.0
    ease = round(206.835 - 1.015 * (total_words / n_sent) - 84.6 * (total_syll / total_words), 1) if n_sent else 0.0

    issues = []
    for m in _PASSIVE.finditer(text):
        issues.append({"start": m.start(), "end": m.end(), "kind": "passive", "text": m.group(0),
                       "suggestion": "Passive voice — say who does it."})
    for m in _ADVERB.finditer(text):
        if m.group(1).lower() not in _NOT_ADVERBS:
            issues.append({"start": m.start(), "end": m.end(), "kind": "adverb", "text": m.group(1),
                           "suggestion": "Adverb — a stronger verb usually does the job."})
    for m in _PHRASE_RE.finditer(text):
        alt = PHRASES[m.group(1).lower()]
        issues.append({"start": m.start(), "end": m.end(), "kind": "phrase", "text": m.group(1),
                       "suggestion": f"Try “{alt}”." if alt else "Usually safe to delete."})
    issues.sort(key=lambda i: i["start"])

    hard = sum(1 for s in sentences if s["level"] == "hard")
    very = sum(1 for s in sentences if s["level"] == "very_hard")
    label = "Good" if grade <= 9 else "OK" if grade <= 12 else "Hard"
    return {
        "grade": grade, "reading_ease": ease, "label": label,
        "words": total_words, "sentences": n_sent,
        "reading_time_s": round(total_words / 238 * 60),
        "counts": {"hard": hard, "very_hard": very,
                   "passive": sum(1 for i in issues if i["kind"] == "passive"),
                   "adverb": sum(1 for i in issues if i["kind"] == "adverb"),
                   "phrase": sum(1 for i in issues if i["kind"] == "phrase")},
        "sentence_marks": sentences, "issues": issues,
    }


def _rules_rewrite(text: str) -> str:
    def swap(m: re.Match) -> str:
        alt = PHRASES[m.group(1).lower()]
        if alt and m.group(1)[0].isupper():
            alt = alt[0].upper() + alt[1:]
        return alt
    out = _PHRASE_RE.sub(swap, text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    # Split very long sentences at a clause boundary.
    pieces = []
    for m in _SENT.finditer(out):
        s = m.group(0)
        if len(_WORD.findall(s)) > 28:
            s = re.sub(r",\s+(and|but|so|which)\s+", lambda k: ". " + k.group(1).capitalize() + " ", s, count=1)
        pieces.append(s)
    return "".join(pieces).strip() or text


def rewrite(text: str) -> dict:
    from app.llm.provider import get_llm, safe_complete

    if get_llm().name != "mock":
        out = safe_complete(
            "You edit business writing for clarity. Rewrite the user's text with short sentences, "
            "active voice and plain words. Keep every fact, number, name and the meaning exactly. "
            "Keep the same language and roughly the same length or shorter. Return ONLY the rewritten text.",
            text,
        ).strip()
        if out and not out.startswith("Based on the indexed"):
            return {"text": out, "engine": "ai"}
    return {"text": _rules_rewrite(text), "engine": "rules"}
