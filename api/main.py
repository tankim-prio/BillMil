"""The server. It serves the same page as the static demo, with sign-in and a real database behind it."""
from __future__ import annotations

import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from billmil import agent, approval, ask, auth, db, link, llm, rag
from billmil.matching import normal_number
from billmil.models import count
from billmil.view import bill_json, number, paisa

ROOT = Path(__file__).resolve().parent.parent
MOST_BYTES = 10_000_000
RESULTS = ROOT / "eval" / "results"
COOKIE = "billmil"

Money = Annotated[Decimal, Field(ge=0, le=10_000_000_000, decimal_places=2)]
Count = Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=3)]
Name = Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")]
Password = Annotated[str, Field(min_length=10, max_length=200)]
Username = Annotated[str, Field(pattern=r"^[a-z0-9._-]{2,40}$")]


class LineIn(BaseModel):
    item: Name
    quantity: Count
    price: Money


class BillIn(BaseModel):
    number: Annotated[str, Field(min_length=1, max_length=60)]
    supplier: Name
    order_id: str | None = Field(None, max_length=40)
    billed_on: date
    due: date | None = None
    total: Money
    tax: Money = Decimal(0)
    discount: Money = Decimal(0)
    lines: list[LineIn] = Field(min_length=1, max_length=200)


class SupplierIn(BaseModel):
    name: Name
    name_bn: str = Field("", max_length=120)
    place: str = Field("", max_length=120)


class OrderIn(BaseModel):
    id: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[^/\s]+$")]
    supplier: Name
    lines: list[LineIn] = Field(min_length=1, max_length=200)


class ReceivedLine(BaseModel):
    item: Name
    quantity: Count


class ReceiptIn(BaseModel):
    order_id: str
    received_on: date
    lines: list[ReceivedLine] = Field(min_length=1, max_length=200)


class Answer(BaseModel):
    item: str
    quantity: int


class Decision(BaseModel):
    action: Literal["yes", "back", "reject", "later", "undo"]
    note: str = Field("", max_length=500)
    seen: str | None = None  # the status the person saw, so nobody approves a bill that changed meanwhile


class Question(BaseModel):
    text: str = Field(min_length=2, max_length=300)


class LoginIn(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


class UserIn(BaseModel):
    username: Username
    name: Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
    role: Literal["clerk", "manager", "director"]
    password: Password


class SetupIn(BaseModel):
    username: Username
    name: Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
    password: Password


class NewPassword(BaseModel):
    old: str = Field(max_length=200)
    new: Password


class GivenPassword(BaseModel):
    password: Password


class Reason(BaseModel):
    note: Annotated[str, Field(min_length=5, max_length=500, pattern=r"\S")]


class Me(BaseModel):
    id: int
    name: str
    role: str


def me(request: Request, billmil: Annotated[str | None, Cookie()] = None) -> Me:
    """The person who is signed in. Every route that takes a User is closed to everyone else."""
    with Session(request.app.state.engine) as s:
        user = auth.who(s, billmil)
        if not user:
            raise HTTPException(401, "Please sign in")
        return Me(id=user.id, name=user.name, role=user.role)


User = Annotated[Me, Depends(me)]


def create_app(url: str | None = None, model=None) -> FastAPI:
    engine = db.connect(url)
    model = model or llm.from_environment()
    answers = rag.Answers(model)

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

    app = FastAPI(title="BillMil", version="2.0", lifespan=life)
    app.state.engine = engine

    @app.middleware("http")
    async def headers(request: Request, go):
        r = await go(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["X-Frame-Options"] = "DENY"
        r.headers["Referrer-Policy"] = "same-origin"
        return r

    # ---- who is asking

    def need(user: Me, *roles: str) -> None:
        if user.role not in roles:
            raise HTTPException(403, "Your role cannot do this")

    def give_cookie(response: Response, request: Request, token: str) -> None:
        response.set_cookie(COOKIE, token, max_age=auth.HOURS * 3600, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")

    # ---- helpers

    def names(s: Session) -> dict:
        return {"suppliers": {r.key: r.names for r in s.scalars(select(db.SupplierRow))},
                "items": {r.key: r.names for r in s.scalars(select(db.ItemRow))}}

    def get(s: Session, key: int) -> db.BillRow:
        row = s.get(db.BillRow, key)
        if not row or row.removed:
            raise HTTPException(404, "No such bill")
        return row

    def show(s: Session, row: db.BillRow, user: Me | None = None) -> dict:
        orders, receipts = db.orders_and_receipts(s, row.order_id)
        paid = [] if row.paid_on else db.paid_bills(s, row.supplier)
        approved, waiting = ([], []) if row.paid_on else db.other_bills(s, row)
        steps = db.steps(row)
        out = bill_json(db.to_bill(row), orders, receipts, paid, approved=approved, waiting=waiting, today=date.today(), key=row.key,
                        due=row.due.isoformat() if row.due else None, sample=row.sample, decision=db.state(row),
                        signed=[d.by for d in row.decisions[-len(approval.signers(steps)):]] if approval.signers(steps) else [],
                        why_not=approval.why_not(db.covered(s, row), steps, user.id, user.role, db.authors(row)) if user else "")
        return {**out, "paid_on": row.paid_on.isoformat()} if row.paid_on else out

    def thread(row: db.BillRow, shown: dict, lang: str) -> dict:
        """One saved run per bill, per decision and per result, so an old run is never continued."""
        now = hashlib.sha256(json.dumps(shown["result"], sort_keys=True).encode()).hexdigest()[:12]
        return {"configurable": {"thread_id": f"bill-{row.key}-{len(row.decisions)}-{now}-{lang}"}}

    def item_key(s: Session, name: str) -> str:
        """The item we know under this name, or a new one."""
        rows = list(s.scalars(select(db.ItemRow)))
        for r in rows:
            if name == r.key or any(link._key(name) == link._key(n) for n in r.names[:2]):
                return r.key
        s.add(db.ItemRow(key=name.strip(), names=[name.strip()] * 2))
        s.flush()
        return name.strip()

    def lock(s: Session, supplier: str) -> None:
        """One decision at a time for each supplier, so two copies cannot be approved together."""
        s.scalar(select(db.SupplierRow).where(db.SupplierRow.key == supplier).with_for_update())

    # ---- sign-in

    @app.get("/health")
    def health():
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return {"ok": True, "database": engine.dialect.name, "model": model.name if model else None}

    @app.post("/setup", status_code=201)
    def setup(new: SetupIn, request: Request, response: Response):
        """Makes the first account. It works only while there is none."""
        with Session(engine) as s, s.begin():
            if s.scalar(select(db.UserRow).limit(1)):
                raise HTTPException(409, "There is an account already")
            user = db.UserRow(id=1, username=new.username, name=new.name.strip(), role="director", password=auth.hash_password(new.password))
            s.add(user)
            s.flush()
            if engine.dialect.name == "postgresql":  # id 1 was set by hand, so two setups cannot both succeed
                s.execute(text("SELECT setval(pg_get_serial_sequence('users', 'id'), 1)"))
            give_cookie(response, request, auth.start(s, user))
            return {"name": user.name, "role": user.role}

    @app.post("/login")
    def login(who: LoginIn, request: Request, response: Response):
        name = who.username.strip().lower()
        if auth.must_wait(name):
            raise HTTPException(429, "Too many tries. Wait a minute")
        with Session(engine) as s, s.begin():
            token = auth.sign_in(s, name, who.password)
        if not token:
            raise HTTPException(401, "Wrong name or password")
        give_cookie(response, request, token)
        return {"ok": True}

    @app.post("/logout")
    def logout(response: Response, billmil: Annotated[str | None, Cookie()] = None):
        with Session(engine) as s, s.begin():
            auth.sign_out(s, billmil)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/users")
    def users(user: User):
        need(user, "director")
        with Session(engine) as s:
            return [{"id": u.id, "username": u.username, "name": u.name, "role": u.role, "active": u.active}
                    for u in s.scalars(select(db.UserRow).order_by(db.UserRow.id))]

    @app.post("/users", status_code=201)
    def add_user(new: UserIn, user: User):
        need(user, "director")
        with Session(engine) as s, s.begin():
            if s.scalar(select(db.UserRow).where(db.UserRow.username == new.username)):
                raise HTTPException(409, "This name is taken")
            s.add(db.UserRow(username=new.username, name=new.name.strip(), role=new.role, password=auth.hash_password(new.password)))
        return users(user)

    @app.post("/me/password")
    def change_password(new: NewPassword, user: User, billmil: Annotated[str | None, Cookie()] = None):
        with Session(engine) as s, s.begin():
            row = s.get(db.UserRow, user.id)
            if auth.must_wait(row.username):
                raise HTTPException(429, "Too many tries. Wait a minute")
            if not auth.check(row, new.old):
                raise HTTPException(409, "The old password is wrong")
            auth.set_password(s, row, new.new, keep=billmil)
        return {"ok": True}

    @app.post("/users/{key}/password")
    def reset_password(key: int, new: GivenPassword, user: User):
        """The director gives a new password to someone who forgot it."""
        need(user, "director")
        with Session(engine) as s, s.begin():
            row = s.get(db.UserRow, key)
            if not row or key == user.id:
                raise HTTPException(409, "Use your own password form")
            auth.set_password(s, row, new.password)
        return users(user)

    @app.post("/users/{key}/{state}")
    def switch_user(key: int, state: Literal["on", "off"], user: User):
        need(user, "director")
        if key == user.id:
            raise HTTPException(409, "You cannot switch off your own account")
        with Session(engine) as s, s.begin():
            row = s.get(db.UserRow, key)
            if not row:
                raise HTTPException(404, "No such person")
            row.active = state == "on"
        return users(user)

    # ---- bills

    @app.get("/bills")
    def bills(user: User):
        with Session(engine) as s:
            return [show(s, b, user) for b in s.scalars(select(db.BillRow).where(db.BillRow.paid_on.is_(None), ~db.BillRow.removed).order_by(db.BillRow.key))]

    @app.get("/bills/{key}")
    def bill(key: int, user: User):
        with Session(engine) as s:
            row = get(s, key)
            log = [{"action": d.action, "by": d.by, "role": d.role, "note": d.note, "at": d.at.isoformat()} for d in row.decisions]
            return {**show(s, row, user), "log": log}

    @app.post("/bills/read")
    def read(file: UploadFile, user: User):
        """Reads a photo or PDF. Nothing is saved until a person has checked the values."""
        from billmil.reading.parse import parse
        from billmil.reading.words import CannotRead, from_file

        data = file.file.read(MOST_BYTES + 1)
        if len(data) > MOST_BYTES:
            raise HTTPException(413, "The file is larger than 10 MB")
        try:
            words = from_file(data)
        except CannotRead as e:
            raise HTTPException(415, str(e)) from e
        found = parse(words)
        return {"supplier": found.supplier, "bill_no": found.bill_no, "order_no": found.order_no, "date": found.date, "total": found.total,
                "tax": found.tax, "discount": found.discount, "doubt": found.doubt,
                "lines": [{"item": x.item, "quantity": x.quantity, "price": x.price, "amount": x.amount, "doubt": x.doubt} for x in found.lines]}

    @app.post("/bills", status_code=201)
    def add(new: BillIn, user: User):
        if not normal_number(new.number):
            raise HTTPException(422, "The bill number needs a letter or a digit")
        with Session(engine) as s, s.begin():
            if not s.get(db.SupplierRow, new.supplier):
                raise HTTPException(409, "Unknown supplier")
            row = db.BillRow(number=new.number.strip(), supplier=new.supplier, order_id=new.order_id, billed_on=new.billed_on, due=new.due,
                             total=new.total, tax=new.tax, discount=new.discount, unclear={}, added_by=user.id,
                             lines=[db.BillLine(item=item_key(s, x.item), quantity=x.quantity, price=x.price) for x in new.lines])
            s.add(row)
            s.flush()
            return show(s, row, user)

    def changeable(s: Session, key: int) -> db.BillRow:
        lock(s, get(s, key).supplier)
        row = get(s, key)
        s.refresh(row)
        if row.paid_on or db.state(row) in ("yes", "half"):
            raise HTTPException(409, "Undo the approval first")
        return row

    @app.put("/bills/{key}")
    def change(key: int, new: BillIn, user: User):
        """Corrects a bill that was typed wrong. The old values stay in the record."""
        if not normal_number(new.number):
            raise HTTPException(422, "The bill number needs a letter or a digit")
        with Session(engine) as s, s.begin():
            row = changeable(s, key)
            if not s.get(db.SupplierRow, new.supplier):
                raise HTTPException(409, "Unknown supplier")
            say = lambda: {"number": row.number, "supplier": row.supplier, "order": row.order_id, "date": str(row.billed_on),  # noqa: E731
                           "total": f"{row.total:.2f}", "VAT": f"{row.tax:.2f}", "discount": f"{row.discount:.2f}",
                           "items": ", ".join(f"{x.item} {count(x.quantity)} x {x.price:.2f}" for x in row.lines)}
            before = say()
            for name in ("supplier", "order_id", "billed_on", "due", "total", "tax", "discount"):
                if name != "due" or new.due:
                    setattr(row, name, getattr(new, name))
            row.number, row.unclear = new.number.strip(), {}
            row.lines = [db.BillLine(item=item_key(s, x.item), quantity=x.quantity, price=x.price) for x in new.lines]
            s.flush()
            note = "; ".join(f"{k}: {before[k]} -> {v}" for k, v in say().items() if v != before[k])
            if note:
                s.add(db.DecisionRow(bill_key=key, action="edit", note=note[:500], by=user.name, user_id=user.id, role=user.role))
            s.flush()
            s.refresh(row)
            return show(s, row, user)

    @app.post("/bills/{key}/remove")
    def remove(key: int, why: Reason, user: User):
        """Takes a bill off the list. It stays in the database with the reason."""
        with Session(engine) as s, s.begin():
            changeable(s, key).removed = True
            s.add(db.DecisionRow(bill_key=key, action="remove", note=why.note.strip(), by=user.name, user_id=user.id, role=user.role))
        return {"ok": True}

    @app.patch("/bills/{key}/fields")
    def confirm(key: int, answer: Answer, user: User):
        """A person tells what an unclear number says."""
        with Session(engine) as s, s.begin():
            row = get(s, key)
            if answer.quantity not in (row.unclear or {}).get(answer.item, []):
                raise HTTPException(409, "Not one of the possible numbers")
            for x in row.lines:
                if x.item == answer.item:
                    x.quantity = answer.quantity
            row.unclear = {k: v for k, v in row.unclear.items() if k != answer.item}
            s.flush()
            return show(s, row, user)

    @app.post("/bills/{key}/investigate")
    def investigate(key: int, user: User, lang: Literal["en", "bn"] = "en"):
        """Runs the agent. It stops and waits for a decision."""
        with Session(engine) as s:
            row = get(s, key)
            shown = show(s, row)
            where = thread(row, shown, lang)
            known = names(s)["items"]
        if shown["result"]["status"] == "needs_fix":
            raise HTTPException(409, "Confirm the unclear number first")
        shown["names"] = {k: v[lang == "bn"] for k, v in known.items()}
        graph = app.state.graph
        if not graph.get_state(where).values:
            graph.invoke({"key": key, "bill": shown, "lang": lang}, where)
        now = graph.get_state(where).values
        return {k: now.get(k) for k in ("seen", "message")}

    @app.post("/bills/{key}/decision")
    def decide(key: int, d: Decision, user: User):
        with Session(engine) as s:
            lock(s, get(s, key).supplier)
            row = get(s, key)
            s.refresh(row)
            if row.paid_on:
                raise HTTPException(409, "This bill is already paid")
            if d.action == "undo" and db.state(row) in ("yes", "half"):
                need(user, "manager", "director")
            shown = show(s, row, user)
            if d.action == "yes":
                if row.unclear:
                    raise HTTPException(409, "Confirm the unclear number first")
                if shown["why_not"]:
                    raise HTTPException(403, shown["why_not"])
                if d.seen and d.seen != shown["result"]["status"]:
                    raise HTTPException(409, "changed")
                if shown["result"]["status"] != "ready" and len(d.note.strip()) < 5:
                    raise HTTPException(422, "Say why you approve a bill that has a problem")
            done = {"action": d.action, "note": d.note.strip(), "by": user.name, "user_id": user.id, "role": user.role,
                    "amount": float(db.covered(s, row)) if d.action == "yes" else 0}
            for lang in ("en", "bn"):  # continue the agent if it is waiting for this answer
                where = thread(row, shown, lang)
                if app.state.graph.get_state(where).next:
                    agent.resume(app.state.graph, where, done)
                    break
            else:
                s.add(db.DecisionRow(bill_key=key, **done))
            s.commit()
        return bill(key, user)

    @app.post("/bills/{key}/paid")
    def paid(key: int, user: User):
        """Records that the bank has paid. BillMil itself moves no money."""
        need(user, "manager", "director")
        with Session(engine) as s, s.begin():
            lock(s, get(s, key).supplier)
            row = get(s, key)
            s.refresh(row)
            if row.paid_on or db.state(row) != "yes":
                raise HTTPException(409, "Only an approved bill can be marked as paid")
            row.paid_on = date.today()
            s.add(db.DecisionRow(bill_key=key, action="paid", by=user.name, user_id=user.id, role=user.role))
        return bill(key, user)

    # ---- suppliers, orders and goods received

    @app.post("/suppliers", status_code=201)
    def add_supplier(new: SupplierIn, user: User):
        need(user, "manager", "director")
        with Session(engine) as s, s.begin():
            known = names(s)["suppliers"]
            if any(link._key(new.name) == link._key(n) for v in known.values() for n in v[:2]):
                raise HTTPException(409, "This supplier is already there")
            key = re.sub(r"\W+", "-", new.name.strip().lower()).strip("-")[:100] or "supplier"
            while key in known:
                key += "-2"
            name = new.name.strip()
            s.add(db.SupplierRow(key=key, names=[name, new.name_bn.strip() or name, new.place.strip(), new.place.strip()]))
        return {"key": key}

    @app.post("/orders", status_code=201)
    def add_order(new: OrderIn, user: User):
        need(user, "manager", "director")
        with Session(engine) as s, s.begin():
            if not s.get(db.SupplierRow, new.supplier):
                raise HTTPException(409, "Unknown supplier")
            if any(normal_number(o) == normal_number(new.id) for o in s.scalars(select(db.OrderRow.id))):
                raise HTTPException(409, "This order number is taken")
            items = [item_key(s, x.item) for x in new.lines]
            if len(set(items)) < len(items):
                raise HTTPException(422, "Each item may appear once on an order")
            s.add(db.OrderRow(id=new.id, supplier=new.supplier, lines=[
                db.OrderLine(item=i, quantity=x.quantity, price=x.price) for i, x in zip(items, new.lines)]))
        return {"id": new.id}

    @app.post("/receipts", status_code=201)
    def add_receipt(new: ReceiptIn, user: User):
        with Session(engine) as s, s.begin():
            order = s.get(db.OrderRow, new.order_id)
            if not order:
                raise HTTPException(409, "Unknown order")
            if new.received_on > date.today():
                raise HTTPException(422, "Goods cannot arrive in the future")
            if any(x.item not in {o.item for o in order.lines} for x in new.lines):
                raise HTTPException(422, "This item is not on the order")
            came = {}
            for r in s.scalars(select(db.ReceiptRow).where(db.ReceiptRow.order_id == order.id)):
                for x in r.lines:
                    came[x.item] = came.get(x.item, 0) + x.quantity
            for x in new.lines:
                came[x.item] = came.get(x.item, 0) + x.quantity
            if over := [o.item for o in order.lines if came.get(o.item, 0) > o.quantity]:
                raise HTTPException(409, f"More than ordered: {', '.join(over)}")
            s.add(db.ReceiptRow(order_id=order.id, received_on=new.received_on, by=user.name,
                                lines=[db.ReceiptLine(item=x.item, quantity=x.quantity) for x in new.lines]))
        return {"ok": True}

    # ---- questions and forecast

    @app.post("/ask")
    def question(q: Question, user: User):
        with Session(engine) as s:
            found = answers.understand(q.text, names(s)["suppliers"])
            if found["kind"] == "policy":
                lang = ask.language(q.text)
                rules = [p for n in found["rules"] for p in ask.load_policy() if p["number"] == n and p["lang"] == lang]
                said, why = answers.write(q.text, rules)
                return {**found, "rules": rules, "said": said, "why_not": why, "bills": []}
            if found["kind"] == "unknown":
                return {**found, "bills": []}
            keys = ask.bill_keys(s, found["kind"], found["supplier"])
            return {**found, "bills": [show(s, s.get(db.BillRow, k), user) for k in keys]}

    @app.get("/forecast")
    def forecast(user: User):
        return json.loads((RESULTS / "forecast.json").read_text(encoding="utf-8"))

    @app.get("/data.json", include_in_schema=False)
    def page_data(billmil: Annotated[str | None, Cookie()] = None):
        """What the page loads. On GitHub Pages this is a file made by scripts/build_demo.py."""
        with Session(engine) as s:
            user = auth.who(s, billmil)
            if not user:
                return {"server": True, "me": None, "first": s.scalar(select(db.UserRow).limit(1)) is None}
            user = Me(id=user.id, name=user.name, role=user.role)
            lines = lambda xs: [{"item": x.item, "quantity": number(x.quantity), "price": paisa(getattr(x, "price", 0))} for x in xs]  # noqa: E731
            return {
                "server": True, "me": {"name": user.name, "role": user.role}, "bills": bills(user), "names": names(s),
                "policy": ask.load_policy(), "ask": ask.settings(),
                "orders": [{"id": o.id, "supplier": o.supplier, "lines": lines(o.lines)} for o in s.scalars(select(db.OrderRow))],
                "receipts": [{"order_id": r.order_id, "date": r.received_on.isoformat(), "lines": lines(r.lines)}
                             for r in s.scalars(select(db.ReceiptRow))],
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
