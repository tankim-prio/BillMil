"""Plain data types. Money is always Decimal, never float."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Line:
    """One item on an order, a goods receipt or a bill."""

    item: str
    quantity: int
    price: Decimal = Decimal("0")

    @property
    def amount(self) -> Decimal:
        return self.quantity * self.price


@dataclass(frozen=True)
class Order:
    id: str
    supplier: str
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Receipt:
    """Goods that arrived for an order on one day."""

    order_id: str
    received_on: date
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Bill:
    id: str
    supplier: str
    order_id: str | None
    billed_on: date
    total: Decimal
    lines: tuple[Line, ...]
    # item -> the numbers it could be, when the photo is hard to read
    unclear: dict[str, tuple[int, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Policy:
    price_tolerance: Decimal = Decimal("0")  # allowed extra per unit
    duplicate_days: int = 7  # same amount within this many days is suspicious


@dataclass(frozen=True)
class Finding:
    code: str
    item: str | None = None
    expected: str | None = None
    actual: str | None = None
    extra: Decimal = Decimal("0")  # money at risk


@dataclass(frozen=True)
class Result:
    status: str  # ready | hold | review | wait | needs_fix
    findings: tuple[Finding, ...]

    @property
    def at_risk(self) -> Decimal:
        return sum((f.extra for f in self.findings), Decimal("0"))
