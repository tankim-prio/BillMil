"""PostgreSQL tables (SQLite works too, for tests)."""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import DDL, JSON, Date, DateTime, ForeignKey, Numeric, String, create_engine, event, inspect, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from . import approval
from .models import Bill, Line, Order, Receipt

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample"
Money = Numeric(14, 2)
Count = Numeric(14, 3)


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(10))  # clerk | manager | director
    password: Mapped[str] = mapped_column(String(200))  # salt and scrypt hash
    active: Mapped[bool] = mapped_column(default=True)


class SessionRow(Base):
    __tablename__ = "sessions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)  # a hash, so a stolen backup opens nothing
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ends: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SupplierRow(Base):
    __tablename__ = "suppliers"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    names: Mapped[list] = mapped_column(JSON)  # English, Bangla, place in English, place in Bangla


class ItemRow(Base):
    __tablename__ = "items"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    names: Mapped[list] = mapped_column(JSON)


class OrderRow(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    supplier: Mapped[str] = mapped_column(ForeignKey("suppliers.key"))
    lines: Mapped[list[OrderLine]] = relationship(order_by="OrderLine.id")


class OrderLine(Base):
    __tablename__ = "order_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    item: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[Decimal] = mapped_column(Count)
    price: Mapped[Decimal] = mapped_column(Money)


class ReceiptRow(Base):
    __tablename__ = "receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    received_on: Mapped[date] = mapped_column(Date)
    by: Mapped[str] = mapped_column(String(80), default="sample")
    lines: Mapped[list[ReceiptLine]] = relationship(order_by="ReceiptLine.id")


class ReceiptLine(Base):
    __tablename__ = "receipt_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id"), index=True)
    item: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[Decimal] = mapped_column(Count)


class BillRow(Base):
    __tablename__ = "bills"
    key: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(60), index=True)
    supplier: Mapped[str] = mapped_column(ForeignKey("suppliers.key"), index=True)
    order_id: Mapped[str | None] = mapped_column(String(40))
    billed_on: Mapped[date] = mapped_column(Date)
    due: Mapped[date | None] = mapped_column(Date)
    paid_on: Mapped[date | None] = mapped_column(Date, index=True)
    total: Mapped[Decimal] = mapped_column(Money)
    tax: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    unclear: Mapped[dict] = mapped_column(JSON, default=dict)
    sample: Mapped[str | None] = mapped_column(String(20))
    removed: Mapped[bool] = mapped_column(default=False)  # typed by mistake; kept, but no longer used
    lines: Mapped[list[BillLine]] = relationship(order_by="BillLine.id", cascade="all, delete-orphan")
    decisions: Mapped[list[DecisionRow]] = relationship(order_by="DecisionRow.id")


class BillLine(Base):
    __tablename__ = "bill_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_key: Mapped[int] = mapped_column(ForeignKey("bills.key"), index=True)
    item: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[Decimal] = mapped_column(Count)
    price: Mapped[Decimal] = mapped_column(Money)


class DecisionRow(Base):
    """A record of who decided what. Rows are added, never changed or removed."""

    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_key: Mapped[int] = mapped_column(ForeignKey("bills.key"), index=True)
    action: Mapped[str] = mapped_column(String(20))  # yes | back | reject | later | undo | edit | remove | paid
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(10))
    by: Mapped[str] = mapped_column(String(80))
    note: Mapped[str] = mapped_column(String(500), default="")
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # what this approval covers, see approval.py
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


event.listen(DecisionRow.__table__, "after_create", DDL("""
CREATE FUNCTION decisions_are_final() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'decisions cannot be changed or removed'; END $$ LANGUAGE plpgsql;
CREATE TRIGGER decisions_are_final BEFORE UPDATE OR DELETE ON decisions
FOR EACH ROW EXECUTE FUNCTION decisions_are_final();
""").execute_if(dialect="postgresql"))


def connect(url: str | None = None):
    url = url or os.environ.get("DATABASE_URL", "sqlite:///billmil.db")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    options = {}
    if url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if url == "sqlite://":
            from sqlalchemy.pool import StaticPool

            options["poolclass"] = StaticPool
    engine = create_engine(url, pool_pre_ping=True, **options)
    if url.startswith("sqlite"):  # SQLite ignores foreign keys unless asked
        event.listen(engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    return engine


def set_up(engine) -> None:
    """Creates the tables, and adds the sample data to an empty database."""
    Base.metadata.create_all(engine)
    if "removed" not in {c["name"] for c in inspect(engine).get_columns("bills")}:
        raise RuntimeError("This database is from an older version. Remove it with: docker compose down -v")
    with Session(engine) as s, s.begin():
        if s.scalar(select(SupplierRow).limit(1)):
            return
        import json

        read = lambda name: json.loads((SAMPLE / f"{name}.json").read_text(encoding="utf-8"))  # noqa: E731
        names = read("names")
        s.add_all(SupplierRow(key=k, names=v) for k, v in names["suppliers"].items())
        s.add_all(ItemRow(key=k, names=v) for k, v in names["items"].items())
        s.flush()
        for o in read("orders"):
            s.add(OrderRow(id=o["id"], supplier=o["supplier"], lines=[
                OrderLine(item=x["item"], quantity=x["quantity"], price=Decimal(x["price"])) for x in o["lines"]]))
        s.flush()
        for r in read("receipts"):
            s.add(ReceiptRow(order_id=r["order_id"], received_on=date.fromisoformat(r["received_on"]), lines=[
                ReceiptLine(item=x["item"], quantity=x["quantity"]) for x in r["lines"]]))
        for b in read("paid") + read("bills"):
            day = lambda k: date.fromisoformat(b[k]) if b.get(k) else None  # noqa: E731, B023
            s.add(BillRow(number=b["id"], supplier=b["supplier"], order_id=b["order_id"], billed_on=day("billed_on"),
                          due=day("due"), paid_on=day("paid_on"), total=Decimal(b["total"]),
                          unclear=b.get("unclear", {}), sample=b.get("sample"), lines=[
                              BillLine(item=x["item"], quantity=x["quantity"], price=Decimal(x["price"]))
                              for x in b["lines"]]))


def to_bill(b: BillRow) -> Bill:
    return Bill(b.number, b.supplier, b.order_id, b.billed_on, Decimal(b.total),
                tuple(Line(x.item, x.quantity, Decimal(x.price)) for x in b.lines),
                {k: tuple(v) for k, v in (b.unclear or {}).items()}, Decimal(b.tax), Decimal(b.discount))


def orders_and_receipts(s: Session, order_id: str | None) -> tuple[list[Order], list[Receipt]]:
    if not order_id:
        return [], []
    orders = [Order(o.id, o.supplier, tuple(Line(x.item, x.quantity, Decimal(x.price)) for x in o.lines))
              for o in s.scalars(select(OrderRow).where(OrderRow.id == order_id))]
    receipts = [Receipt(r.order_id, r.received_on, tuple(Line(x.item, x.quantity) for x in r.lines))
                for r in s.scalars(select(ReceiptRow).where(ReceiptRow.order_id == order_id))]
    return orders, receipts


def paid_bills(s: Session, supplier: str) -> list[tuple[Bill, str]]:
    rows = s.scalars(select(BillRow).where(BillRow.supplier == supplier, BillRow.paid_on.is_not(None)))
    return [(to_bill(b), b.paid_on.isoformat()) for b in rows]


def steps(b: BillRow) -> list[approval.Step]:
    return [approval.Step(d.action, d.user_id, d.role, Decimal(d.amount or 0)) for d in b.decisions if d.action != "paid"]


def state(b: BillRow) -> str | None:
    return approval.state(Decimal(b.total), steps(b))


def other_bills(s: Session, bill: BillRow) -> tuple[list[Bill], list[Bill]]:
    """Unpaid bills of the same supplier: (approved ones, earlier ones that still wait)."""
    approved, waiting = [], []
    for b in s.scalars(select(BillRow).where(BillRow.supplier == bill.supplier, BillRow.paid_on.is_(None), ~BillRow.removed,
                                             BillRow.key != bill.key).order_by(BillRow.key)):
        now = state(b)
        if now in ("yes", "half"):
            approved.append(to_bill(b))
        elif now not in ("reject", "back") and b.key < bill.key:
            waiting.append(to_bill(b))
    return approved, waiting


def authors(b: BillRow) -> set[int]:
    """Everyone who typed or changed this bill."""
    return {u for u in (b.added_by, *(d.user_id for d in b.decisions if d.action == "edit")) if u is not None}


def covered(s: Session, bill: BillRow) -> Decimal:
    """This bill plus the approved and paid bills for the same order.

    Bills without an order count together when they are at most 30 days apart.
    """
    amount = Decimal(bill.total)
    for b in s.scalars(select(BillRow).where(BillRow.supplier == bill.supplier, BillRow.key != bill.key, ~BillRow.removed)):
        if b.order_id != bill.order_id or (not bill.order_id and abs((b.billed_on - bill.billed_on).days) > 30):
            continue
        if b.paid_on or state(b) in ("yes", "half"):
            amount += Decimal(b.total)
    return amount
