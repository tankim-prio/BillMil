"""Three-way matching: bill against order against goods received.

Ordinary code on purpose. The same bill must always give the same answer, so no
AI model is allowed to do the arithmetic.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

from .models import Bill, Finding, Order, Policy, Receipt, Result

STATUS_OF = {
    "unclear_number": "needs_fix",
    "duplicate": "hold",
    "over_quantity": "hold",
    "over_price": "hold",
    "not_on_order": "hold",
    "no_order": "review",
    "possible_duplicate": "review",
    "total_mismatch": "review",
    "not_received": "wait",
}
# The first status here that any finding asks for wins.
PRIORITY = ("needs_fix", "hold", "review", "wait")


def normal_number(number: str) -> str:
    """'mp 218', 'MP-218' and 'MP/218' are the same bill number."""
    return re.sub(r"[^0-9A-Z]", "", number.upper())


def confirm(bill: Bill, item: str, quantity: int) -> Bill:
    """A person read the unclear number. Only a listed option is accepted."""
    if quantity not in bill.unclear.get(item, ()):
        raise ValueError(f"{quantity} is not one of the options for {item}")
    lines = tuple(replace(x, quantity=quantity) if x.item == item else x for x in bill.lines)
    rest = {k: v for k, v in bill.unclear.items() if k != item}
    return replace(bill, lines=lines, unclear=rest)


def check_bill(
    bill: Bill,
    orders: Iterable[Order],
    receipts: Iterable[Receipt],
    paid: Iterable[Bill] = (),
    policy: Policy = Policy(),
) -> Result:
    """Return what is wrong with a bill, and whether it can be paid."""
    if bill.unclear:
        return _result(
            [Finding("unclear_number", item, actual="/".join(map(str, options)))
             for item, options in bill.unclear.items()]
        )

    earlier = [p for p in paid if p.supplier == bill.supplier]
    for p in earlier:
        if normal_number(p.id) == normal_number(bill.id):
            return _result([Finding("duplicate", expected=p.billed_on.isoformat(), extra=bill.total)])

    findings: list[Finding] = []
    for p in earlier:
        if p.total == bill.total and abs((p.billed_on - bill.billed_on).days) <= policy.duplicate_days:
            findings.append(Finding("possible_duplicate", expected=p.id))

    lines_total = sum(x.amount for x in bill.lines)
    if lines_total != bill.total:
        findings.append(Finding("total_mismatch", expected=str(lines_total), actual=str(bill.total)))

    order = next((o for o in orders if o.id == bill.order_id and o.supplier == bill.supplier), None)
    if order is None:
        return _result([*findings, Finding("no_order", actual=bill.order_id)])

    received = Counter()
    for r in receipts:
        if r.order_id == order.id:
            for x in r.lines:
                received[x.item] += x.quantity
    already_paid = Counter()
    for p in earlier:
        if p.order_id == order.id:
            for x in p.lines:
                already_paid[x.item] += x.quantity
    billed = Counter()
    for x in bill.lines:
        billed[x.item] += x.quantity
    ordered_price = {x.item: x.price for x in order.lines}

    if not received:
        findings.append(Finding("not_received"))
    seen = set()
    for x in bill.lines:
        if x.item not in ordered_price:
            findings.append(Finding("not_on_order", x.item, extra=x.amount))
            continue
        over = x.price - ordered_price[x.item]
        if over > policy.price_tolerance:
            findings.append(Finding("over_price", x.item, str(ordered_price[x.item]), str(x.price),
                                    over * x.quantity))
        open_quantity = received[x.item] - already_paid[x.item]
        if received and x.item not in seen and billed[x.item] > open_quantity:
            extra = billed[x.item] - max(open_quantity, 0)
            findings.append(Finding("over_quantity", x.item, str(max(open_quantity, 0)),
                                    str(billed[x.item]), extra * ordered_price[x.item]))
        seen.add(x.item)
    return _result(findings)


def _result(findings: list[Finding]) -> Result:
    wanted = {STATUS_OF[f.code] for f in findings}
    status = next((s for s in PRIORITY if s in wanted), "ready")
    return Result(status, tuple(findings))
