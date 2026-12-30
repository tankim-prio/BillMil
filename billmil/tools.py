"""What the agent is allowed to do. Every tool only reads. None can pay, approve or send."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db
from .ask import load_policy, search
from .view import number, paisa


def _bill(s: Session, key: int) -> db.BillRow:
    return s.get(db.BillRow, key)


def find_order(s: Session, key: int) -> dict:
    """What was ordered, and at what price."""
    order = s.get(db.OrderRow, _bill(s, key).order_id or "")
    if not order:
        return {"found": False}
    return {"found": True, "order": order.id,
            "lines": [{"item": x.item, "quantity": number(x.quantity), "price": paisa(x.price)} for x in order.lines]}


def get_receipts(s: Session, key: int) -> dict:
    """Which goods arrived, and when."""
    found = s.scalars(select(db.ReceiptRow).where(db.ReceiptRow.order_id == _bill(s, key).order_id)
                      .order_by(db.ReceiptRow.received_on))
    return {"deliveries": [{"date": r.received_on.isoformat(),
                            "lines": [{"item": x.item, "quantity": number(x.quantity)} for x in r.lines]} for r in found]}


def find_similar_bills(s: Session, key: int) -> dict:
    """Other bills from this supplier with the same number, order or total."""
    b = _bill(s, key)
    from .matching import normal_number

    same = [{"number": p.number, "date": p.billed_on.isoformat(), "paid_on": p.paid_on.isoformat() if p.paid_on else None, "total": paisa(p.total)}
            for p in s.scalars(select(db.BillRow).where(db.BillRow.supplier == b.supplier, db.BillRow.key != key, ~db.BillRow.removed))
            if normal_number(p.number) == normal_number(b.number) or p.total == b.total or p.order_id == b.order_id]
    return {"bills": same}


def supplier_history(s: Session, key: int) -> dict:
    """How many bills this supplier sent before, and how many were sent back."""
    b = _bill(s, key)
    earlier = list(s.scalars(select(db.BillRow).where(db.BillRow.supplier == b.supplier, db.BillRow.key != key, ~db.BillRow.removed)))
    return {"earlier_bills": len(earlier), "sent_back": sum(any(d.action in ("back", "reject") for d in x.decisions) for x in earlier)}


RULE_WORDS = {"over_quantity": "missing goods pay only for what arrived", "over_order": "new written order", "over_price": "price higher than the order",
              "not_received": "never pay before the goods arrive", "no_order": "new written order", "not_on_order": "new written order",
              "total_mismatch": "supplier must send a corrected bill", "high_tax": "supplier must send a corrected bill",
              "future_date": "supplier must send a corrected bill"}


def search_policy(s: Session, key: int, words: str = "") -> dict:
    """The payment rule that covers this problem."""
    found = search(words, [p for p in load_policy() if p["lang"] == "en"])
    return {"rules": [{"number": p["number"], "title": p["title"], "text": p["text"]} for score, p in found[:1] if score > 0]}


TOOLS = {f.__name__: f for f in (find_order, get_receipts, find_similar_bills, supplier_history, search_policy)}

SCHEMA = [{"type": "function", "function": {"name": n, "description": f.__doc__.split("\n")[0], "parameters": {
    "type": "object", "properties": {"words": {"type": "string", "description": "what to look for"}} if n == "search_policy" else {},
    "required": ["words"] if n == "search_policy" else []}}} for n, f in TOOLS.items()]
