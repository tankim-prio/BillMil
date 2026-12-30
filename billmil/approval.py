"""Who may approve a bill, and when it counts as approved.

* A clerk adds bills and can send them back, but cannot approve.
* A person who added or changed a bill cannot approve it.
* Above the limit, two different people must approve, and one must be the director. All
  approved bills for the same order count together, so splitting a bill does not avoid this.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from .models import Policy

ROLES = ("clerk", "manager", "director")


@dataclass(frozen=True)
class Step:
    action: str  # yes | back | reject | later | undo | edit
    user: int
    role: str
    amount: Decimal = Decimal(0)  # this bill and the approved bills for its order, at that moment


def signers(steps: Iterable[Step]) -> list[Step]:
    """The approvals that still count. Any other decision cancels the ones before it."""
    out: list[Step] = []
    for s in steps:
        out = [*out, s] if s.action == "yes" else []
    return out


def state(total: Decimal, steps: list[Step], policy: Policy = Policy()) -> str | None:
    """None, back, reject, later, half (one more person must approve) or yes."""
    if not steps or steps[-1].action in ("undo", "edit"):
        return None
    if steps[-1].action != "yes":
        return steps[-1].action
    signed = signers(steps)
    if max(total, *(s.amount for s in signed)) <= policy.second_approval_above:
        return "yes"
    enough = len({s.user for s in signed}) >= 2 and any(s.role == "director" for s in signed)
    return "yes" if enough else "half"


def why_not(total: Decimal, steps: list[Step], user: int, role: str, authors: set[int], policy: Policy = Policy()) -> str:
    """The reason this person cannot approve this bill, or an empty string."""
    if role not in ("manager", "director"):
        return "clerk"
    if user in authors:
        return "own_bill"
    signed = signers(steps)
    if any(s.user == user for s in signed):
        return "signed"
    if signed and total > policy.second_approval_above and role != "director" and not any(s.role == "director" for s in signed):
        return "director"
    return ""
