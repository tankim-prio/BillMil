"""The server. It serves the same page as the static demo, with a real database behind it.

It has no sign-in, so docker-compose opens it only on your own computer.
"""
from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from billmil import agent, ask, db, link, llm
from billmil.view import bill_json, paisa

ROOT = Path(__file__).resolve().parent.parent
MOST_BYTES = 10_000_000
RESULTS = ROOT / "eval" / "results"


class LineIn(BaseModel):
    item: str = Field(min_length=1, max_length=120)
    quantity: int = Field(gt=0, le=10_000_000)
    price: Decimal = Field(ge=0, le=100_000_000, decimal_places=2)


class BillIn(BaseModel):
    number: str = Field(min_length=1, max_length=60)
    supplier: str
    order_id: str | None = Field(None, max_length=40)
    billed_on: date
    due: date | None = None
    total: Decimal = Field(gt=0, le=10_000_000_000, decimal_places=2)
    lines: list[LineIn] = Field(min_length=1, max_length=200)


class Answer(BaseModel):
    item: str
    quantity: int


class Decision(BaseModel):
    action: Literal["yes", "back", "reject", "later", "undo"]
    by: str = Field("demo user", min_length=1, max_length=80)
    note: str = Field("", max_length=500)


class Question(BaseModel):
    text: str = Field(min_length=2, max_length=300)


def create_app(url: str | None = None, model=None) -> FastAPI:
    engine = db.connect(url)
    model = model or llm.from_environment()

    @asynccontextmanager
    async def life(app: FastAPI):
        db.set_up(engine)
        if engine.dialect.name == "postgresql":
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            address = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
            with ConnectionPool(address, kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}) as pool:
                saver = PostgresSaver(pool)
                saver.setup()
                app.state.graph = agent.build(engine, model, saver)
                yield
        else:
            from langgraph.checkpoint.memory import InMemorySaver

            app.state.graph = agent.build(engine, model, InMemorySaver())
            yield

    app = FastAPI(title="BillMil", version="1.0", lifespan=life)

    def names(s: Session) -> dict:
        return {"suppliers": {r.key: r.names for r in s.scalars(select(db.SupplierRow))},
                "items": {r.key: r.names for r in s.scalars(select(db.ItemRow))}}

    def get(s: Session, key: int) -> db.BillRow:
        row = s.get(db.BillRow, key)
        if not row:
            raise HTTPException(404, "No such bill")
        return row

    def show(s: Session, row: db.BillRow) -> dict:
        orders, receipts = db.orders_and_receipts(s, row.order_id)
        paid = [] if row.paid_on else db.paid_bills(s, row.supplier)
        return bill_json(db.to_bill(row), orders, receipts, paid, key=row.key,
                         due=row.due.isoformat() if row.due else None, sample=row.sample, decision=db.last_decision(row))

    def thread(s: Session, row: db.BillRow) -> dict:
        """One saved run per bill and per change of mind."""
        return {"configurable": {"thread_id": f"bill-{row.key}-{len(row.decisions)}"}}

    @app.get("/health")
    def health():
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return {"ok": True, "database": engine.dialect.name, "model": model.name if model else None}

    @app.get("/bills")
    def bills():
        with Session(engine) as s:
            return [show(s, b) for b in s.scalars(select(db.BillRow).where(db.BillRow.paid_on.is_(None)).order_by(db.BillRow.key))]

    @app.get("/bills/{key}")
    def bill(key: int):
        with Session(engine) as s:
            row = get(s, key)
            log = [{"action": d.action, "by": d.by, "note": d.note, "at": d.at.isoformat()} for d in row.decisions]
            return {**show(s, row), "log": log}

    @app.post("/bills/read")
    def read(file: UploadFile):
        """Reads a photo or PDF. Nothing is saved until a person has checked the values."""
        from billmil.reading.parse import parse
        from billmil.reading.words import CannotRead, from_file

        data = file.file.read(MOST_BYTES + 1)
        if len(data) > MOST_BYTES:
            raise HTTPException(413, "The file is larger than 10 MB")
        try:
            words = from_file(data)
        except CannotRead as e:
            raise HTTPException(422, str(e)) from e
        found = parse(words)
        with Session(engine) as s:
            known = names(s)
            return {
                "number": found.bill_no, "date": found.date, "total": found.total, "doubt": found.doubt,
                "supplier": link.closest(found.supplier, known["suppliers"]), "supplier_text": found.supplier,
                "order_id": link.find_order(found.order_no, list(s.scalars(select(db.OrderRow.id)))) if found.order_no else None,
                "lines": [{"item": link.closest(x.item, known["items"]), "item_text": x.item, "quantity": x.quantity,
                           "price": x.price, "doubt": x.doubt} for x in found.lines],
            }

    @app.post("/bills", status_code=201)
    def add(new: BillIn):
        with Session(engine) as s, s.begin():
            if not s.get(db.SupplierRow, new.supplier):
                raise HTTPException(422, "Unknown supplier")
            row = db.BillRow(number=new.number, supplier=new.supplier, order_id=new.order_id, billed_on=new.billed_on,
                             due=new.due, total=new.total, unclear={},
                             lines=[db.BillLine(item=x.item, quantity=x.quantity, price=x.price) for x in new.lines])
            s.add(row)
            s.flush()
            return show(s, row)

    @app.patch("/bills/{key}/fields")
    def confirm(key: int, answer: Answer):
        """A person tells what an unclear number says."""
        with Session(engine) as s, s.begin():
            row = get(s, key)
            if answer.quantity not in (row.unclear or {}).get(answer.item, []):
                raise HTTPException(422, "Not one of the possible numbers")
            for x in row.lines:
                if x.item == answer.item:
                    x.quantity = answer.quantity
            row.unclear = {k: v for k, v in row.unclear.items() if k != answer.item}
            s.flush()
            return show(s, row)

    @app.post("/bills/{key}/investigate")
    def investigate(key: int, lang: Literal["en", "bn"] = "en"):
        """Runs the agent. It stops and waits for a decision."""
        with Session(engine) as s:
            row = get(s, key)
            shown, where = show(s, row), thread(s, row)
            known = names(s)["items"]
        if shown["result"]["status"] == "needs_fix":
            raise HTTPException(409, "Confirm the unclear number first")
        shown["names"] = {k: v[lang == "bn"] for k, v in known.items()}
        where["configurable"]["thread_id"] += f"-{lang}"
        graph = app.state.graph
        if not graph.get_state(where).values:
            graph.invoke({"key": key, "bill": shown, "lang": lang}, where)
        now = graph.get_state(where).values
        return {k: now.get(k) for k in ("seen", "message", "written_by", "why_template")}

    @app.post("/bills/{key}/decision")
    def decide(key: int, d: Decision):
        with Session(engine) as s:
            row = get(s, key)
            if row.paid_on:
                raise HTTPException(409, "This bill is already paid")
            if d.action == "yes" and row.unclear:
                raise HTTPException(409, "Confirm the unclear number first")
            where = thread(s, row)["configurable"]["thread_id"]
        for lang in ("en", "bn"):  # continue the agent if it is waiting for this answer
            t = {"configurable": {"thread_id": f"{where}-{lang}"}}
            if app.state.graph.get_state(t).next:
                agent.resume(app.state.graph, t, d.model_dump())
                break
        else:
            with Session(engine) as s, s.begin():
                s.add(db.DecisionRow(bill_key=key, action=d.action, by=d.by, note=d.note))
        return bill(key)

    @app.post("/ask")
    def question(q: Question):
        with Session(engine) as s:
            found = ask.understand(q.text, names(s)["suppliers"])
            if found["kind"] == "policy":
                lang = "bn" if any("\u0980" <= c <= "\u09f1" for c in q.text) else "en"
                rules = [p for n in found["rules"] for p in ask.load_policy() if p["number"] == n and p["lang"] == lang]
                return {**found, "rules": rules, "bills": []}
            if found["kind"] == "unknown":
                return {**found, "bills": []}
            keys = ask.bill_keys(s, found["kind"], found["supplier"])
            return {**found, "bills": [show(s, s.get(db.BillRow, k)) for k in keys]}

    @app.get("/forecast")
    def forecast():
        return json.loads((RESULTS / "forecast.json").read_text(encoding="utf-8"))

    @app.get("/data.json", include_in_schema=False)
    def page_data():
        """What the page loads. On GitHub Pages this is a file made by scripts/build_demo.py."""
        with Session(engine) as s:
            lines = lambda xs: [{"item": x.item, "quantity": x.quantity, "price": paisa(getattr(x, "price", 0))} for x in xs]  # noqa: E731
            return {
                "server": True, "bills": bills(), "names": names(s), "policy": ask.load_policy(), "ask": ask.settings(),
                "orders": [{"id": o.id, "supplier": o.supplier, "lines": lines(o.lines)} for o in s.scalars(select(db.OrderRow))],
                "receipts": [{"order_id": r.order_id, "lines": lines(r.lines)} for r in s.scalars(select(db.ReceiptRow))],
                "paid": [{"id": b.number, "supplier": b.supplier, "order_id": b.order_id, "date": b.billed_on.isoformat(),
                          "paid_on": b.paid_on.isoformat(), "total": paisa(b.total), "lines": lines(b.lines)}
                         for b in s.scalars(select(db.BillRow).where(db.BillRow.paid_on.is_not(None)))],
                "results": {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"))},
            }

    app.mount("/", StaticFiles(directory=ROOT / "demo", html=True))
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
