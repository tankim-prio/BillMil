"""Runs the Python checks on the sample bills and writes demo/data.json.

The web page only shows these results. It never decides anything itself.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from billmil.matching import check_bill, confirm  # noqa: E402
from billmil.store import load  # noqa: E402


def result_json(result) -> dict:
    return {
        "status": result.status,
        "at_risk": int(result.at_risk),
        "findings": [{"code": f.code, "item": f.item, "expected": f.expected, "actual": f.actual,
                      "extra": int(f.extra)} for f in result.findings],
    }


def build() -> dict:
    db = load(ROOT / "data" / "sample")
    rows = []
    for bill, row in zip(db["bills"], db["bill_rows"]):
        def check(b):
            return result_json(check_bill(b, db["orders"], db["receipts"], db["paid"]))

        order = next((o for o in db["orders"] if o.id == bill.order_id), None)
        got: dict[str, int] = {}
        for r in db["receipts"]:
            if r.order_id == bill.order_id:
                for x in r.lines:
                    got[x.item] = got.get(x.item, 0) + x.quantity
        ordered = {x.item: x.quantity for x in order.lines} if order else {}
        answers = {}
        for item, options in bill.unclear.items():
            for n in options:
                fixed = confirm(bill, item, n)
                answers[str(n)] = {**check(fixed), "lines_total": int(sum(x.amount for x in fixed.lines))}
        rows.append({
            "id": bill.id, "supplier": bill.supplier, "order_id": bill.order_id,
            "date": row["billed_on"], "due": row["due"], "total": int(bill.total), "sample": row.get("sample"),
            "lines": [{"item": x.item, "ordered": ordered.get(x.item, 0), "received": got.get(x.item, 0),
                       "billed": x.quantity, "price": int(x.price)} for x in bill.lines],
            "result": check(bill), "answers": answers,
        })
    paid_on = {p["id"]: p["paid_on"] for p in
               json.loads((ROOT / "data/sample/paid.json").read_text(encoding="utf-8"))}
    return {"bills": rows, "names": db["names"], "paid_on": paid_on}


if __name__ == "__main__":
    out = ROOT / "demo" / "data.json"
    out.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size} bytes)")
