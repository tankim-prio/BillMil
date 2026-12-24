"""Answers a question about the payment rules: search, then write, then check (RAG).

Search has two parts: words (BM25, see ask.py) and meaning (vectors from bge-m3).
The local model writes an English answer from the rules that were found. The answer
is used only if it names its rule and every number in it stands in that rule.
Otherwise, and always in Bangla, the rule itself is the answer.
"""
from __future__ import annotations

import re

from . import ask

LIKE = 0.60  # rules or example questions less similar than this do not count
DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text.translate(DIGITS))}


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
            examples = [(i["id"], q) for i in ask.settings()["intents"] for q in i.get("examples", [])]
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

    def write(self, question: str, rules: list[dict]) -> tuple[str | None, str]:
        """(answer, why there is none). Only for English questions."""
        if not self.model or not rules or rules[0]["lang"] != "en":
            return None, ""
        text = "\n".join(f"[{r['number']}] {r['title']}. {r['text']}" for r in rules)
        try:
            said = self.model.chat([
                {"role": "system", "content": "Answer the question in one or two short sentences, using only the payment rules given. "
                 "End with the number of the rule in square brackets, like [3]. If the rules do not answer it, reply: not in the rules."},
                {"role": "user", "content": f"Payment rules:\n{text}\n\nQuestion: {question}"}])["content"].strip()
        except Exception:  # noqa: BLE001
            return None, "the model did not answer"
        cited = {int(n) for n in re.findall(r"\[(\d+)\]", said)}
        source = " ".join(r["title"] + " " + r["text"] for r in rules if r["number"] in cited)
        if not cited or not cited <= {r["number"] for r in rules}:
            return None, "the answer does not name a rule that was found"
        extra = numbers(re.sub(r"\[\d+\]", "", said)) - numbers(source)
        if extra:
            return None, f"numbers that are not in the rule: {', '.join(sorted(extra))}"
        if len(said) > 500:
            return None, "too long"
        return said, ""
