"""Who may approve a bill, and when it counts as approved.

* A clerk adds bills and can send them back, but cannot approve.
* The person who added a bill cannot approve it.
* A bill above the limit needs two different people, and one must be the director.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from .models import Policy

ROLES = ("clerk", "manager", "director")


@dataclass(frozen=True)
class Step:
    action: str  # yes | back | reject | later | undo
    user: int
    role: str


def signers(steps: Iterable[Step]) -> list[Step]:
    """The approvals that still count. Any other decision cancels the ones before it."""
    out: list[Step] = []
    for s in steps:
        out = [*out, s] if s.action == "yes" else []
    return out


def state(total: Decimal, steps: list[Step], policy: Policy = Policy()) -> str | None:
    """None, back, reject, later, half (one more person must approve) or yes."""
    if not steps or steps[-1].action == "undo":
        return None
    if steps[-1].action != "yes":
        return steps[-1].action
    signed = signers(steps)
    if total <= policy.second_approval_above:
        return "yes"
    enough = len({s.user for s in signed}) >= 2 and any(s.role == "director" for s in signed)
    return "yes" if enough else "half"


def why_not(total: Decimal, steps: list[Step], user: int, role: str, added_by: int | None, policy: Policy = Policy()) -> str:
    """The reason this person cannot approve this bill, or an empty string."""
    if role not in ("manager", "director"):
        return "clerk"
    if added_by is not None and added_by == user:
        return "own_bill"
    signed = signers(steps)
    if any(s.user == user for s in signed):
        return "signed"
    if signed and total > policy.second_approval_above and role != "director" and not any(s.role == "director" for s in signed):
        return "director"
    return ""
