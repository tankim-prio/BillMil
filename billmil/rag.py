"""Answers a question about the payment rules: search, then choose, then quote (RAG).

Search compares a question with the rules and with example questions, by meaning (vectors
from bge-m3) and by spelling. Without a model it uses ask.py. The local model then chooses which sentences of the rule answer
the question. It does not write the answer. When it did, one of its answers said to
call the number on the request, which is the opposite of the rule
(docs/rag-first-answers.json).
"""
from __future__ import annotations

import json
import re

import numpy as np

from . import ask

LIKE, SPELLING = 0.45, 0.5  # the least similarity, and how much spelling counts next to meaning (chosen on the tuning questions)


def sentences(text: str) -> list[str]:
    return [x.strip() for x in re.findall(r"[^.।]+(?:[.।]|$)", text) if x.strip()]


class Answers:
    def __init__(self, model=None):
        self.model, self.vectors = model, None

    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        try:
            return self.model.embed(texts) if self.model else None
        except Exception:  # noqa: BLE001  without the model, words alone still work
            return None

    def _known(self) -> tuple | None:
        """All example questions and rules, with their vectors, made once."""
        if self.vectors is None:
            known = [(kind, q) for kind, questions in ask.settings()["examples"].items() for q in questions]
            known += [(f"rule-{r['number']}", f"{r['title']}. {r['text']}") for r in ask.load_policy()]
            found = self._embed([q for _, q in known])
            if found:
                self.vectors = known, np.array(found, dtype=np.float32), ask.compare_with([q for _, q in known])
        return self.vectors

    def understand(self, question: str, names: dict) -> dict:
        """The five most similar examples and rules vote, by meaning and a little by spelling. Without the model: ask.understand."""
        known = self._known()
        mine = self._embed([question]) if known else None
        if not mine:
            return ask.understand(question, names)
        kinds, vectors, spelling = known
        like = vectors @ np.array(mine[0], dtype=np.float32) + SPELLING * np.array(spelling(question))
        votes: dict[str, float] = {}
        nearest = np.argsort(-like, kind="stable")[:5]
        for i in nearest:
            votes[kinds[i][0]] = votes.get(kinds[i][0], 0.0) + float(like[i])
        best = max(votes, key=votes.get)
        out = ask.answer_for(best if like[nearest[0]] >= LIKE else "unknown", ask.find_supplier(question, names))
        if out["kind"] == "policy":  # a second rule is shown too when it got nearly as many votes
            out["rules"] += [int(k[5:]) for k, v in votes.items() if k != best and k.startswith("rule-") and v >= 0.7 * votes[best]][:1]
        return out

    def pick(self, question: str, rule: dict) -> list[str]:
        """The sentences of the rule that answer the question, word for word. Empty when the model gives no usable choice."""
        parts = sentences(rule["text"])
        if not self.model or len(parts) < 2:
            return []
        listed = "\n".join(f"{n}. {x}" for n, x in enumerate(parts, 1))
        try:
            said = self.model.chat([
                {"role": "system", "content": "You are given the numbered sentences of a payment rule and a question. Choose the fewest sentences that answer the question."},
                {"role": "user", "content": f"Rule: {rule['title']}\n{listed}\n\nQuestion: {question}"}],
                form={"type": "object", "properties": {"sentences": {"type": "array", "minItems": 1, "items": {"type": "integer", "minimum": 1, "maximum": len(parts)}}},
                      "required": ["sentences"]})["content"]
            chosen = {n for n in json.loads(said)["sentences"] if isinstance(n, int) and 1 <= n <= len(parts)}
        except Exception:  # noqa: BLE001  without the model, the whole rule is the answer
            return []
        return [x for n, x in enumerate(parts, 1) if n in chosen]
