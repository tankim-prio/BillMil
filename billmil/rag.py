"""Answers a question about the payment rules: search, then choose, then quote (RAG).

Search has three parts: words (BM25, see ask.py), example questions, and meaning
(vectors from bge-m3). The local model then chooses which sentences of the rule answer
the question. It does not write the answer. When it did, one of its answers said to
call the number on the request, which is the opposite of the rule
(docs/rag-first-answers.json).
"""
from __future__ import annotations

import json
import re

from . import ask

LIKE = 0.60  # rules or example questions less similar than this do not count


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

    def _known(self):
        """Vectors of all rules and example questions, made once."""
        if self.vectors is None:
            rules = ask.load_policy()
            examples = [(kind, q) for kind, questions in ask.settings()["examples"].items() for q in questions]
            found = self._embed([f"{r['title']}. {r['text']}" for r in rules] + [q for _, q in examples])
            if found:
                self.vectors = (list(zip(rules, found)), list(zip(examples, found[len(rules):])))
        return self.vectors

    def understand(self, question: str, names: dict) -> dict:
        """Like ask.understand, but a question it does not know is tried again by meaning."""
        first = ask.understand(question, names)
        if first["kind"] != "unknown" and first["kind"] != "policy":
            return first
        known = self._known()
        mine = self._embed([question]) if known else None
        if not mine:
            return first
        like = lambda v: sum(a * b for a, b in zip(mine[0], v))  # noqa: E731
        lang = ask.language(question)
        rules = sorted(((like(v), r["number"]) for r, v in known[0] if r["lang"] == lang), reverse=True)
        asked = max((like(v), kind) for (kind, _), v in known[1])
        if first["kind"] == "policy":  # both searches vote, words first
            order = [*first["rules"], *(n for s, n in rules[:2] if s >= LIKE)]
            return {**first, "rules": list(dict.fromkeys(order))[:2]}
        if max(asked[0], rules[0][0]) < LIKE:
            return first
        supplier = ask.find_supplier(question, names)
        if asked[0] >= rules[0][0]:
            return {"kind": asked[1], "supplier": supplier}
        return {"kind": "policy", "supplier": None, "rules": [rules[0][1]]}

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
