"""Three-way matching: bill against order against goods received.

Ordinary code on purpose. The same bill must always give the same answer, so no
AI model is allowed to do the arithmetic.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from .models import Bill, Finding, Order, Policy, Receipt, Result, count, money

STATUS_OF = {
    "unclear_number": "needs_fix",
    "duplicate": "hold",
    "repeat": "hold",
    "over_quantity": "hold",
    "over_order": "hold",
    "over_price": "hold",
    "not_on_order": "hold",
    "no_order": "review",
    "possible_duplicate": "review",
    "total_mismatch": "review",
    "high_tax": "review",
    "future_date": "review",
    "not_received": "wait",
}
# The first status here that any finding asks for wins.
PRIORITY = ("needs_fix", "hold", "review", "wait")


def normal_number(number: str) -> str:
    """'mp 218', 'MP-218' and 'MP/২১৮' are the same bill number."""
    text = re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", number).upper())
    return "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)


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
    approved: Iterable[Bill] = (),
    waiting: Iterable[Bill] = (),
    today: date | None = None,
) -> Result:
    """Return what is wrong with a bill, and whether it can be paid.

    approved: other bills that will be paid. Their goods count as used, like those of paid bills.
    waiting: bills that came earlier and nobody has decided on yet.
    """
    if bill.unclear:
        return _result(
            [Finding("unclear_number", item, actual="/".join(map(str, options)))
             for item, options in bill.unclear.items()]
        )

    paid, approved, waiting = ([p for p in x if p.supplier == bill.supplier] for x in (paid, approved, waiting))
    number = normal_number(bill.id)
    for code, others in (("duplicate", paid), ("repeat", [*approved, *waiting])):
        for p in others:
            if number and normal_number(p.id) == number:
                return _result([Finding(code, expected=p.billed_on.isoformat(), extra=bill.total)])
    used = [*paid, *approved]

    findings: list[Finding] = []
    for p in [*used, *waiting]:
        if p.total == bill.total and abs((p.billed_on - bill.billed_on).days) <= policy.duplicate_days:
            findings.append(Finding("possible_duplicate", expected=p.id))
    if today and bill.billed_on > today + timedelta(days=1):  # one day of slack for time zones
        findings.append(Finding("future_date", actual=bill.billed_on.isoformat()))

    goods = sum((x.amount for x in bill.lines), Decimal(0))
    right_total = goods + bill.tax - bill.discount
    if right_total != bill.total:
        findings.append(Finding("total_mismatch", expected=str(right_total), actual=str(bill.total)))
    most_tax = max(money((goods - bill.discount) * policy.most_tax), Decimal(0))
    if bill.tax > most_tax + 1:  # one taka of slack for rounding
        findings.append(Finding("high_tax", expected=str(most_tax), actual=str(bill.tax)))

    order = next((o for o in orders if o.id == bill.order_id and o.supplier == bill.supplier), None)
    if order is None:
        return _result([*findings, Finding("no_order", actual=bill.order_id)])

    received = Counter()
    for r in receipts:
        if r.order_id == order.id:
            for x in r.lines:
                received[x.item] += x.quantity
    already_used = Counter()
    for p in used:
        if p.order_id == order.id:
            for x in p.lines:
                already_used[x.item] += x.quantity
    billed = Counter()
    for x in bill.lines:
        billed[x.item] += x.quantity
    ordered_price = {x.item: x.price for x in order.lines}
    ordered = Counter()
    for x in order.lines:
        ordered[x.item] += x.quantity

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
                                    money(over * x.quantity)))
        open_quantity = received[x.item] - already_used[x.item]
        if received and x.item not in seen and billed[x.item] > open_quantity:
            extra = billed[x.item] - max(open_quantity, 0)
            findings.append(Finding("over_quantity", x.item, count(max(open_quantity, 0)),
                                    count(billed[x.item]), money(extra * ordered_price[x.item])))
        # The goods may have arrived, or somebody typed 5000 for 5. Either way nobody ordered them.
        elif x.item not in seen and billed[x.item] > (left := max(ordered[x.item] - already_used[x.item], 0)):
            findings.append(Finding("over_order", x.item, count(left), count(billed[x.item]),
                                    money((billed[x.item] - left) * ordered_price[x.item])))
        seen.add(x.item)
    return _result(findings)


def _result(findings: list[Finding]) -> Result:
    wanted = {STATUS_OF[f.code] for f in findings}
    status = next((s for s in PRIORITY if s in wanted), "ready")
    return Result(status, tuple(findings))
