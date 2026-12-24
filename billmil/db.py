"""PostgreSQL tables (SQLite works too, for tests)."""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import DDL, JSON, Date, DateTime, ForeignKey, Numeric, String, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from .models import Bill, Line, Order, Receipt

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample"
Money = Numeric(14, 2)


class Base(DeclarativeBase):
    pass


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
    quantity: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Money)


class ReceiptRow(Base):
    __tablename__ = "receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    received_on: Mapped[date] = mapped_column(Date)
    lines: Mapped[list[ReceiptLine]] = relationship(order_by="ReceiptLine.id")


class ReceiptLine(Base):
    __tablename__ = "receipt_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id"), index=True)
    item: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int]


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
    unclear: Mapped[dict] = mapped_column(JSON, default=dict)
    sample: Mapped[str | None] = mapped_column(String(20))
    lines: Mapped[list[BillLine]] = relationship(order_by="BillLine.id")
    decisions: Mapped[list[DecisionRow]] = relationship(order_by="DecisionRow.id")


class BillLine(Base):
    __tablename__ = "bill_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_key: Mapped[int] = mapped_column(ForeignKey("bills.key"), index=True)
    item: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int]
    price: Mapped[Decimal] = mapped_column(Money)


class DecisionRow(Base):
    """A record of who decided what. Rows are added, never changed or removed."""

    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_key: Mapped[int] = mapped_column(ForeignKey("bills.key"), index=True)
    action: Mapped[str] = mapped_column(String(20))  # yes | back | reject | later | undo
    by: Mapped[str] = mapped_column(String(80))
    note: Mapped[str] = mapped_column(String(500), default="")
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
    return create_engine(url, pool_pre_ping=True, **options)


def set_up(engine) -> None:
    """Creates the tables, and adds the sample data to an empty database."""
    Base.metadata.create_all(engine)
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
                {k: tuple(v) for k, v in (b.unclear or {}).items()})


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


def last_decision(b: BillRow) -> str | None:
    return b.decisions[-1].action if b.decisions and b.decisions[-1].action != "undo" else None
