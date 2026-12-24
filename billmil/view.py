"""The one JSON shape that the web page understands, for the static demo and for the server."""
from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal

from .matching import check_bill, confirm, normal_number
from .models import Bill, Order, Policy, Receipt, Result

MONEY = ("over_price", "total_mismatch", "high_tax")  # findings where expected and actual are money, not a count or a name


def paisa(v: Decimal) -> int:
    return int((Decimal(v) * 100).to_integral_value())


def number(q) -> int | float:
    """A quantity as JSON: 100 or 12.5. Three decimals at most, so a float is exact enough."""
    return int(q) if q == int(q) else float(q)


def result_json(result: Result) -> dict:
    return {
        "status": result.status, "at_risk": paisa(result.at_risk),
        "findings": [{"code": f.code, "item": f.item, **({"expected": paisa(Decimal(f.expected)), "actual": paisa(Decimal(f.actual))}
                      if f.code in MONEY else {"expected": f.expected, "actual": f.actual}), "extra": paisa(f.extra)}
                     for f in result.findings],
    }


def bill_json(bill: Bill, orders: list[Order], receipts: list[Receipt], paid: list[tuple[Bill, str]], *, approved: list[Bill] = (),
              waiting: list[Bill] = (), today: date | None = None, policy: Policy = Policy(), **extra) -> dict:
    """paid holds (bill, day it was paid). extra is added as it is: key, due, sample, decision, ..."""
    history = [p for p, _ in paid]

    def check(b: Bill) -> dict:
        found = check_bill(b, orders, receipts, history, policy, approved, waiting, today)
        return {**result_json(found), "lines_total": paisa(sum((x.amount for x in b.lines), Decimal(0)) + b.tax - b.discount)}

    order = next((o for o in orders if o.id == bill.order_id), None)
    came: Counter = Counter()
    for r in receipts:
        if r.order_id == bill.order_id:
            for x in r.lines:
                came[x.item] += x.quantity
    ordered = {x.item: x.quantity for x in order.lines} if order else {}
    paid_on = next((day for p, day in paid
                    if p.supplier == bill.supplier and normal_number(p.id) == normal_number(bill.id)), None)
    return {
        "id": bill.id, "supplier": bill.supplier, "order_id": bill.order_id, "date": bill.billed_on.isoformat(),
        "total": paisa(bill.total), "tax": paisa(bill.tax), "discount": paisa(bill.discount), "paid_on": paid_on,
        "lines": [{"item": x.item, "ordered": number(ordered.get(x.item, 0)), "received": number(came[x.item]),
                   "billed": number(x.quantity), "price": paisa(x.price)} for x in bill.lines],
        "result": check(bill),
        "answers": {str(n): check(confirm(bill, item, n)) for item, options in bill.unclear.items() for n in options},
        **extra,
    }
