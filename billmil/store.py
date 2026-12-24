"""Reads the sample JSON files. Used to build the static demo. The server uses db.py."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from .models import Bill, Line, Order, Receipt


def _lines(rows: list[dict]) -> tuple[Line, ...]:
    return tuple(Line(r["item"], r["quantity"], Decimal(r.get("price", "0"))) for r in rows)


def load(folder: Path) -> dict:
    def read(name: str):
        return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))

    def bill(b: dict) -> Bill:
        return Bill(b["id"], b["supplier"], b.get("order_id"), date.fromisoformat(b["billed_on"]),
                    Decimal(b["total"]), _lines(b["lines"]),
                    {k: tuple(v) for k, v in b.get("unclear", {}).items()})

    return {
        "orders": [Order(o["id"], o["supplier"], _lines(o["lines"])) for o in read("orders")],
        "receipts": [Receipt(r["order_id"], date.fromisoformat(r["received_on"]), _lines(r["lines"]))
                     for r in read("receipts")],
        "bills": [bill(b) for b in read("bills")],
        "paid": [bill(b) for b in read("paid")],
        "bill_rows": read("bills"),
        "paid_rows": read("paid"),
        "names": read("names"),
    }
