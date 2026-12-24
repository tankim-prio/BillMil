"""Runs the Python checks on the sample bills and writes demo/data.json."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from billmil.ask import load_policy, settings  # noqa: E402
from billmil.store import load  # noqa: E402
from billmil.view import bill_json, number, paisa  # noqa: E402

TODAY = date(2026, 12, 24)  # the day of the sample data
RESULTS = ROOT / "eval" / "results"


def build() -> dict:
    db = load(ROOT / "data" / "sample")
    paid = list(zip(db["paid"], (p["paid_on"] for p in db["paid_rows"])))
    lines = lambda xs: [{"item": x.item, "quantity": number(x.quantity), "price": paisa(x.price)} for x in xs]  # noqa: E731
    return {
        "bills": [bill_json(b, db["orders"], db["receipts"], paid, waiting=db["bills"][:n], today=TODAY,
                            key=row["id"], due=row["due"], sample=row.get("sample"))
                  for n, (b, row) in enumerate(zip(db["bills"], db["bill_rows"]))],
        "names": db["names"],
        # the browser needs these to check a bill that you read yourself
        "orders": [{"id": o.id, "supplier": o.supplier, "lines": lines(o.lines)} for o in db["orders"]],
        "receipts": [{"order_id": r.order_id, "lines": lines(r.lines)} for r in db["receipts"]],
        "paid": [{"id": b.id, "supplier": b.supplier, "order_id": b.order_id, "date": b.billed_on.isoformat(),
                  "paid_on": day, "total": paisa(b.total), "lines": lines(b.lines)} for b, day in paid],
        "results": {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"))},
        "policy": load_policy(),
        "ask": settings(),
    }


if __name__ == "__main__":
    out = ROOT / "demo" / "data.json"
    out.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({out.stat().st_size} bytes)")
