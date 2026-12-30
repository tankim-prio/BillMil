"""Answers a question about the payment rules: search, then write, then check (RAG).

Search has two parts: words (BM25, see ask.py) and meaning (vectors from bge-m3).
The local model writes an English answer from the rules that were found. The answer is
used only if one of those rules holds every number and most of the words in it.
Otherwise, and always in Bangla, the rule itself is the answer.
"""
from __future__ import annotations

import json
import re

from . import ask

LIKE = 0.60  # rules or example questions less similar than this do not count
DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text.translate(DIGITS))}


LINKING = set("yes no not so than more less because must only any this that these those they their there then also as at by or but from may cannot he she him her your us them was were been being would could which whether since".split())
PROMPT = ("You explain a company's payment rules to its staff. Say in one or two short sentences what the rule means for the question. "
          "Start with yes or no if the question asks for that. Keep the words and numbers of the rule and add nothing else.")


def wrong_with(said: str, question: str, rule: dict) -> str:
    """Why an answer must not be shown. An answer may only use words and numbers from the rule or the question."""
    if not said or len(said) > 400:
        return "the answer is empty or too long"
    text = f"{rule['title']} {rule['text']}"
    extra = numbers(said) - numbers(f"{text} {question}")
    if extra:
        return f"these numbers are not in the rule: {', '.join(sorted(extra))}"
    plain = " ".join(w for w in re.findall(r"[\w,.%-]+", said) if w.lower().strip(",.") not in LINKING)
    if ask.covered(plain, {"title": question, "text": text}) < 0.7 or ask.covered(plain, rule) < 0.4:
        return "too many words are not in the rule"
    return ""


KINDS = {  # what the local model may answer when it sorts a question
    "stuck": "bills that have a problem, are blocked or do not match", "pay": "bills that are correct and can be paid now",
    "risk": "which bill or supplier charges too much or could lose us money", "due": "bills or money that must be paid soon",
    "paid": "bills and payments that are already done", "supplier": "the bills of one supplier that is named", "unknown": "anything else, not about bills or buying"}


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

    def sort_out(self, question: str) -> str:
        """The local model picks the kind of a question from a fixed list. Its answer can only be one of the names."""
        rules = {f"rule-{p['number']}": p["title"].lower() + ": " + p["text"] for p in ask.load_policy() if p["lang"] == "en"}
        choices = {**KINDS, **rules}
        listed = "\n".join(f"{name} = {what}" for name, what in choices.items())
        said = self.model.chat([
            {"role": "system", "content": f"Sort a question from the accounts office. The question is in English or Bangla. Choose the one name that fits best.\n{listed}"},
            {"role": "user", "content": question}],
            form={"type": "object", "properties": {"name": {"type": "string", "enum": list(choices)}}, "required": ["name"]})["content"]
        try:
            name = json.loads(said)["name"]
        except (ValueError, KeyError, TypeError):
            return "unknown"
        return name if name in choices else "unknown"

    def write(self, question: str, rules: list[dict]) -> tuple[str | None, str]:
        """(answer, why there is none). Only for English questions. The model gets one chance to correct itself."""
        if not self.model or not rules or rules[0]["lang"] != "en":
            return None, ""
        rule = rules[0]
        talk = [{"role": "system", "content": PROMPT},
                {"role": "user", "content": f"Rule: {rule['title']}. {rule['text']}\n\nQuestion: {question}"}]
        why = ""
        for _ in range(2):
            try:
                said = self.model.chat(talk)["content"].strip()
            except Exception:  # noqa: BLE001
                return None, "the model did not answer"
            why = wrong_with(said, question, rule)
            if not why:
                return f"{said} [{rule['number']}]", ""
            talk += [{"role": "assistant", "content": said}, {"role": "user", "content": f"Not good: {why}. Answer again with the words and numbers of the rule."}]
        return None, why
