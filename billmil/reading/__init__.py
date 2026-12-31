"""Reads a photo or PDF of a bill."""
from __future__ import annotations

from collections import Counter

from .parse import ReadBill, parse
from .words import TRIES, from_file


def read_bill(data: bytes) -> tuple[ReadBill, list]:
    """The bill and its words. A photo is read again in other ways when the date or the total was not found."""
    words = from_file(data)
    bill = parse(words)
    if (not bill.date or bill.total is None) and data[:5] != b"%PDF-":
        others = [parse(from_file(data, n)) for n in range(1, len(TRIES))]
        fill_in(bill, others)
    return bill, words


def fill_in(bill: ReadBill, others: list[ReadBill]) -> None:
    """Takes a missing date or total from the other readings. It stays marked, so that a person looks."""
    for field in ("date", "total"):
        if not getattr(bill, field):
            found = Counter(v for o in others if (v := getattr(o, field)))
            if found:
                setattr(bill, field, found.most_common(1)[0][0])
