"""Typed questions in Bangla and English.

A question about bills becomes one of a few fixed, read-only SQL queries. Any
other question searches the payment rules and answers with the matching rule.
If nothing fits, it says so. demo/ask.js holds the same matching for the browser.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Date, String, bindparam, text

from .link import _key, likeness

DATA = Path(__file__).resolve().parent.parent / "data"
EDGE = "[^\\w\u09bc-\u09cd\u0981-\u0983\u09d7]"  # not part of a word; Python does not count Bangla vowel signs as word characters
LEAST = 3.2  # a rule scoring lower than this is not an answer


@lru_cache
def settings() -> dict:
    return json.loads((DATA / "ask.json").read_text(encoding="utf-8"))


@lru_cache
def _policy() -> tuple:
    out = []
    for lang in ("en", "bn"):
        body = (DATA / "policy" / f"{lang}.md").read_text(encoding="utf-8")
        for number, title, words in re.findall(r"^## (\d+)\. (.+)\n(.+)$", body, re.M):
            out.append({"lang": lang, "number": int(number), "title": title.strip(), "text": words.strip()})
    return tuple(out)


def load_policy() -> list[dict]:
    return [dict(p) for p in _policy()]


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s).lower()).strip()


def tokens(s: str) -> list[str]:
    """Whole words, plus the first four letters, so 'returned' meets 'return' and 'ব্যাংকের' meets 'ব্যাংক'."""
    words = [w for w in ("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in clean(s))).split()
             if w not in settings()["stop"]]
    return words + ["^" + w[:4] for w in words if len(w) >= 4]


def language(text: str) -> str:
    return "bn" if re.search("[\u0980-\u09f1]", text) else "en"


def usual_words(question: str) -> str:
    """Replaces words like 'vendor' or 'broken' with the words that the rules use."""
    q = f" {clean(question)} "
    for word, others in settings()["same"].items():
        for o in others:
            # a Bangla word may carry an ending, a Latin word may not
            q = re.sub(f"(?<={EDGE}){re.escape(o)}" + ("" if language(o) == "bn" else f"(?={EDGE})"), word, q)
    return q.strip()


def search(question: str, policy: list[dict]) -> list[tuple[float, dict]]:
    """BM25 over the payment rules, best first."""
    docs = [Counter(tokens(p["title"]) * 2 + tokens(p["text"])) for p in policy]
    if not docs:
        return []
    average = sum(sum(d.values()) for d in docs) / len(docs)
    scores = []
    for d, p in zip(docs, policy):
        score = 0.0
        for w in dict.fromkeys(tokens(question)):
            seen = sum(w in x for x in docs)
            if d[w]:
                rare = math.log(1 + (len(docs) - seen + 0.5) / (seen + 0.5))
                score += rare * d[w] * 2.2 / (d[w] + 1.2 * (0.25 + 0.75 * sum(d.values()) / average))
        scores.append((round(score, 4), p))
    return sorted(scores, key=lambda x: -x[0])


def covered(question: str, rule: dict) -> float:
    """The share of words in the question that this rule also uses (first four letters are enough)."""
    words = {w[:4] for w in tokens(question) if not w.startswith("^")}
    return len(words & {w[:4] for w in tokens(rule["title"] + " " + rule["text"])}) / max(len(words), 1)


def find_supplier(question: str, names: dict[str, list[str]]) -> str | None:
    """Matches on the first word of the name: 'Padma' is enough."""
    words = [w for w in re.split(r"[\s,.?!।]+", clean(question)) if len(_key(w)) >= 4]
    best, score = None, 0.79
    for key, options in names.items():
        for name in options[:2]:
            first = clean(name).split()[0]
            for w in words:
                s = 1.0 if _key(w).startswith(_key(first)) else likeness(w, first)
                if s > score:
                    best, score = key, s
    return best


def understand(question: str, names: dict[str, list[str]]) -> dict:
    """{kind, supplier} or {kind: 'policy', rules} or {kind: 'unknown'}."""
    q, supplier = clean(question), find_supplier(question, names)
    for intent in settings()["intents"]:
        if all(any((supplier if w == "{supplier}" else w in q) for w in group) for group in intent["groups"]):
            return {"kind": intent["id"], "supplier": supplier}
    words = usual_words(question)
    found = search(words, [p for p in _policy() if p["lang"] == language(question)])
    if found and found[0][0] >= LEAST and covered(words, found[0][1]) >= 0.4:
        return {"kind": "policy", "supplier": None, "rules": [p["number"] for s, p in found[:2] if s >= found[0][0] * 0.7]}
    return {"kind": "unknown", "supplier": None}


# The only SQL that a question can run. Values are always bound, never pasted into the text.
_SUPPLIER = "(CAST(:supplier AS VARCHAR) IS NULL OR supplier = :supplier)"
SQL = {
    "open": text(f"SELECT key FROM bills WHERE paid_on IS NULL AND removed IS NOT TRUE AND {_SUPPLIER} ORDER BY due, key")
    .bindparams(bindparam("supplier", type_=String)),
    "due": text("SELECT key FROM bills WHERE paid_on IS NULL AND removed IS NOT TRUE AND due <= :until ORDER BY due, key")
    .bindparams(bindparam("until", type_=Date)),
    "paid": text(f"SELECT key FROM bills WHERE paid_on IS NOT NULL AND {_SUPPLIER} ORDER BY paid_on DESC, key")
    .bindparams(bindparam("supplier", type_=String)),
}


def bill_keys(session, kind: str, supplier: str | None = None, today: date | None = None) -> list[int]:
    if kind == "due":
        return list(session.scalars(SQL["due"], {"until": (today or date.today()) + timedelta(days=7)}))
    return list(session.scalars(SQL["paid" if kind == "paid" else "open"], {"supplier": supplier}))
