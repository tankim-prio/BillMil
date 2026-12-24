"""Connects the words read from a bill to the orders and items we know.

demo/rules.js holds the same code for the browser (Rules.link).
"""
from __future__ import annotations

import re
import unicodedata

from .matching import normal_number
from .reading.parse import distance


def _key(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFC", text).lower() if unicodedata.category(c)[0] in "LMN")


def likeness(a: str, b: str) -> float:
    a, b = _key(a), _key(b)
    if not a or not b:
        return 0.0
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return 0.9
    return 1 - distance(a, b) / max(len(a), len(b))


def closest(text: str, names: dict[str, list[str]], least: float = 0.6) -> str | None:
    """The key whose English or Bangla name is most like the text."""
    best, score = None, least
    for key, options in names.items():
        for name in options[:2]:
            s = likeness(text, name)
            if s > score or (s == score and best is None):
                best, score = key, s
    return best


def find_order(order_no: str, order_ids: list[str]) -> str | None:
    """OCR often misreads the letters, so an order also matches on its digits if only one fits."""
    wanted = normal_number(order_no)
    exact = [o for o in order_ids if normal_number(o) == wanted]
    if exact:
        return exact[0]
    digits = re.sub(r"\D", "", wanted)
    same = [o for o in order_ids if digits and re.sub(r"\D", "", o) == digits]
    return same[0] if len(same) == 1 else None
