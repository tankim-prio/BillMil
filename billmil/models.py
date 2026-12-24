"""Plain data types. Money is always Decimal, never float."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(v: Decimal) -> Decimal:
    return v.quantize(CENT, ROUND_HALF_UP)


def count(v) -> str:
    """100.000 is written as 100, and 12.500 as 12.5."""
    return f"{Decimal(v).normalize():f}"


@dataclass(frozen=True)
class Line:
    """One item on an order, a goods receipt or a bill."""

    item: str
    quantity: Decimal | int  # up to three decimals, for goods sold by weight or length
    price: Decimal = Decimal("0")

    @property
    def amount(self) -> Decimal:
        return money(Decimal(self.quantity) * self.price)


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
    tax: Decimal = Decimal("0")
    discount: Decimal = Decimal("0")


@dataclass(frozen=True)
class Policy:
    price_tolerance: Decimal = Decimal("0")  # allowed extra per unit
    duplicate_days: int = 7  # same amount within this many days is suspicious
    most_tax: Decimal = Decimal("0.15")  # VAT above this share of the goods needs a look
    second_approval_above: Decimal = Decimal("50000")  # larger bills need two people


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
