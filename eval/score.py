"""One way to score a reader, used for the rules and for the trained model."""
from __future__ import annotations

import re

FIELDS = ("supplier", "bill_no", "order_no", "date", "total", "item", "quantity", "price", "amount")


def _same(s) -> str:
    return re.sub(r"[^\w\u0980-\u09ff]", "", str(s)).lower()


def facts(bill) -> dict[str, list[str]]:
    """Every value on a ReadBill, by field. Money is in paisa."""
    out = {f: [_same(v)] if (v := getattr(bill, f)) not in ("", None) else [] for f in FIELDS[:5]}
    for f in FIELDS[5:]:
        out[f] = [f"{x.quantity:g}" if f == "quantity" else _same(getattr(x, f)) for x in bill.lines]
    return out


def true_facts(t: dict) -> dict[str, list[str]]:
    paisa = lambda s: str(int(s) * 100)  # noqa: E731
    out = {f: [_same(t[f])] for f in FIELDS[:4]}
    out["total"] = [paisa(t["total"])]
    out["item"] = [_same(x["item"]) for x in t["lines"]]
    out["quantity"] = [f"{x['quantity']:g}" for x in t["lines"]]
    out["price"] = [paisa(x["price"]) for x in t["lines"]]
    out["amount"] = [paisa(x["amount"]) for x in t["lines"]]
    return out


class Score:
    """F1 for each field: how many values were found, and how many found values were right."""

    def __init__(self):
        self.n = {f: [0, 0, 0] for f in FIELDS}  # right, found, wanted
        self.perfect = self.bills = 0

    def add(self, got: dict, want: dict, need=("bill_no", "total", "quantity", "price")):
        ok = True
        for f in FIELDS:
            if f not in want:
                continue
            left, right = list(want[f]), 0
            for v in got.get(f, []):
                if v in left:
                    left.remove(v)
                    right += 1
            self.n[f][0] += right
            self.n[f][1] += len(got.get(f, []))
            self.n[f][2] += len(want[f])
            if f in need and (left or right != len(got.get(f, []))):
                ok = False
        self.bills += 1
        self.perfect += ok

    def f1(self, f: str) -> float | None:
        right, found, wanted = self.n[f]
        return round(2 * right / (found + wanted), 4) if wanted else None

    def report(self) -> dict:
        used = [f for f in FIELDS if self.n[f][2]]
        total = [sum(self.n[f][i] for f in used) for i in range(3)]
        return {"bills": self.bills, "f1": round(2 * total[0] / (total[1] + total[2]), 4),
                "bills_fully_right": round(self.perfect / self.bills, 4), "fields": {f: self.f1(f) for f in used}}
