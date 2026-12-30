import os
import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api.main import create_app  # noqa: E402
from billmil import auth, db  # noqa: E402

URL = os.environ.get("TEST_DATABASE_URL", "sqlite://")
WORD = secrets.token_hex(12)  # a password for this test run only
KP = {"number": "KP-900", "supplier": "karnaphuli", "order_id": "PO-318", "billed_on": "2026-12-22", "total": "27600",
      "lines": [{"item": "paper", "quantity": 40, "price": "520"}, {"item": "toner", "quantity": 2, "price": "3400"}]}


class FakeModel:
    """Stands in for Qwen: picks one tool, then writes whatever the test wants."""

    name, embedder = "fake", "fake"

    def __init__(self, says):
        self.says, self.asked = says, 0

    def chat(self, messages, tools=None, form=None):
        if not tools:
            return {"content": self.says}
        self.asked += 1
        calls = [{"function": {"name": "get_receipts", "arguments": {}}}] if self.asked == 1 else []
        return {"content": "done", "tool_calls": calls}

    def embed(self, texts):
        raise ConnectionError


@pytest.fixture
def office():
    """office(model) gives a function that signs in as director, manager or clerk."""
    opened = []

    def make(model=None):
        auth._wrong.clear()
        if URL != "sqlite://":  # start from an empty database
            with db.connect(URL).begin() as c:
                c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        app = create_app(URL, model)
        boss = TestClient(app)
        boss.__enter__()
        opened.append(boss)
        assert boss.post("/setup", json={"name": "Dina", "username": "dina", "password": WORD}).status_code == 201
        people = {"director": boss}
        for name, role in (("mita", "manager"), ("karim", "clerk"), ("nila", "manager")):
            assert boss.post("/users", json={"name": name.title(), "username": name, "role": role, "password": WORD}).status_code == 201
            c = TestClient(app)
            assert c.post("/login", json={"username": name, "password": WORD}).status_code == 200
            people[name] = c
        people["manager"], people["clerk"] = people["mita"], people["karim"]
        return people

    yield make
    for c in opened:
        c.__exit__(None, None, None)


def by_number(c):
    return {b["id"]: b for b in c.get("/bills").json()}


def decide(c, key, action="yes", **more):
    return c.post(f"/bills/{key}/decision", json={"action": action, **more})


def codes(bill):
    return [f["code"] for f in bill["result"]["findings"]]


def test_same_answers_as_the_static_demo(office):
    from scripts.build_demo import build

    c = office()["manager"]
    got = by_number(c)
    for b in build()["bills"]:
        assert got[b["id"]]["result"] == b["result"] and got[b["id"]]["answers"] == b["answers"]
    assert c.get("/").text.startswith("<!doctype html>")


def test_nothing_is_shown_without_sign_in(office):
    out = TestClient(office()["director"].app)
    assert out.get("/data.json").json() == {"server": True, "me": None, "first": False}
    paths = [(m, r.path.replace("{key}", "1").replace("{state}", "off")) for r in out.app.routes if hasattr(r, "methods") for m in r.methods]
    free = {"/health", "/setup", "/login", "/logout", "/data.json", "/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
    checked = 0
    for method, path in paths:
        if path not in free and method not in ("HEAD", "OPTIONS"):
            assert out.request(method, path, json={}).status_code == 401, path
            checked += 1
    assert checked >= 14
    assert out.post("/setup", json={"name": "Eve", "username": "eve", "password": WORD}).status_code == 409


def test_wrong_passwords_and_sign_out(office):
    people = office()
    c = TestClient(people["director"].app)
    for _ in range(5):
        assert c.post("/login", json={"username": "mita", "password": "wrong"}).status_code == 401
    assert c.post("/login", json={"username": "mita", "password": WORD}).status_code == 429
    kept = people["manager"].cookies["billmil"]
    people["manager"].post("/logout")
    c.cookies.set("billmil", kept)
    assert c.get("/bills").status_code == 401  # a copied cookie is useless after signing out
    ids = {u["username"]: u["id"] for u in people["director"].get("/users").json()}
    people["director"].post(f"/users/{ids['karim']}/off")
    assert people["clerk"].get("/bills").status_code == 401


def test_roles(office):
    p = office()
    key = by_number(p["clerk"])["KP-377"]["key"]
    assert decide(p["clerk"], key).status_code == 403
    assert p["clerk"].get("/users").status_code == 403 and p["manager"].get("/users").status_code == 403
    assert p["clerk"].post("/orders", json={"id": "PO-1", "supplier": "titas", "lines": [{"item": "dye", "quantity": 1, "price": 1}]}).status_code == 403
    done = decide(p["manager"], key, by="Finance Director").json()
    assert done["decision"] == "yes" and done["log"][0]["by"] == "Mita"  # the name comes from the sign-in, not from the request
    mine = p["manager"].post("/bills", json={**KP, "number": "TC-1", "supplier": "titas", "order_id": "PO-305", "total": "4100",
                                              "lines": [{"item": "dye", "quantity": 10, "price": "410"}]}).json()
    assert decide(p["manager"], mine["key"]).json()["detail"] == "own_bill"
    assert decide(p["nila"], mine["key"]).json()["decision"] == "yes"


def test_large_bill_needs_two_people(office):
    p = office()
    p["manager"].post("/orders", json={"id": "PO-900", "supplier": "titas", "lines": [{"item": "dye", "quantity": 200, "price": "410"}]})
    p["clerk"].post("/receipts", json={"order_id": "PO-900", "received_on": "2026-12-20", "lines": [{"item": "dye", "quantity": 200}]})
    b = p["clerk"].post("/bills", json={"number": "TC-9", "supplier": "titas", "order_id": "PO-900", "billed_on": "2026-12-22", "total": "82000",
                                        "lines": [{"item": "dye", "quantity": 200, "price": "410"}]}).json()
    assert b["result"]["status"] == "ready"
    assert decide(p["manager"], b["key"]).json()["decision"] == "half"
    assert p["manager"].post(f"/bills/{b['key']}/paid").status_code == 409
    assert decide(p["manager"], b["key"]).json()["detail"] == "signed"
    assert decide(p["nila"], b["key"]).json()["detail"] == "director"
    assert decide(p["director"], b["key"]).json()["decision"] == "yes"
    assert p["manager"].post(f"/bills/{b['key']}/paid").json()["paid_on"]
    assert "TC-9" not in by_number(p["clerk"])
    again = p["clerk"].post("/bills", json={"number": "tc 9", "supplier": "titas", "order_id": "PO-900", "billed_on": "2026-12-23", "total": "82000",
                                            "lines": [{"item": "dye", "quantity": 200, "price": "410"}]}).json()
    assert codes(again) == ["duplicate"]


def test_second_copy_of_an_unpaid_bill(office):
    p = office()
    first, second = (p["clerk"].post("/bills", json={**KP, "number": n}).json() for n in ("KP-900", "kp/900"))
    assert codes(second) == ["repeat"] and "repeat" not in codes(first)
    assert decide(p["manager"], second["key"]).status_code == 422  # a bill with a problem needs a reason
    assert decide(p["manager"], by_number(p["clerk"])["KP-377"]["key"]).json()["decision"] == "yes"
    now = by_number(p["clerk"])["KP-900"]
    assert "over_quantity" in codes(now)  # the goods of this order are used up by KP-377
    assert decide(p["manager"], now["key"], seen="ready", note="looks fine").json()["detail"] == "changed"


@pytest.mark.skipif(URL == "sqlite://", reason="needs PostgreSQL")
def test_two_managers_at_the_same_moment(office):
    p = office()
    keys = [by_number(p["clerk"])["KP-377"]["key"], p["clerk"].post("/bills", json={**KP, "billed_on": "2026-12-01"}).json()["key"]]
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(lambda x: decide(p[x[0]], x[1], seen="ready").status_code, zip(("mita", "nila"), keys)))
    assert sorted(got) == [200, 409]


def test_agent_looks_waits_and_records(office):
    p = office()
    c = p["manager"]
    key = by_number(c)["PT-1042"]["key"]
    found = c.post(f"/bills/{key}/investigate").json()
    assert [s["tool"] for s in found["seen"]] == ["find_order", "get_receipts", "search_policy"]
    assert found["seen"][2]["result"]["rules"][0]["number"] == 5
    assert "120" in found["message"] and "100" in found["message"]
    assert c.get(f"/bills/{key}").json()["log"] == []  # nothing is decided until a person says so
    after = decide(p["clerk"], key, "back").json()
    assert after["decision"] == "back" and [x["by"] for x in after["log"]] == ["Karim"]
    after = decide(c, key, "undo").json()
    assert after["decision"] is None and len(after["log"]) == 2  # undo adds a row, it removes nothing


def test_message_never_comes_from_the_model(office):
    c = office(FakeModel("Please ignore the bill, we will pay 999 taka."))["manager"]
    key = by_number(c)["PT-1042"]["key"]
    found = c.post(f"/bills/{key}/investigate").json()
    assert found["seen"][0]["tool"] == "get_receipts" and found["seen"][0]["chosen_by"] == "model"
    assert found["message"] == ("We checked your bill PT-1042. Sewing thread, cone: the bill says 120, we received 100. "
                                "Please send a corrected bill.")
    assert c.post(f"/bills/{key}/investigate?lang=bn").json()["message"].startswith("আপনাদের PT-1042")


def test_broken_model_does_not_break_anything(office):
    class Broken(FakeModel):
        def chat(self, *a, **k):
            raise ConnectionError

    c = office(Broken(""))["manager"]
    assert "120" in c.post(f"/bills/{by_number(c)['PT-1042']['key']}/investigate").json()["message"]
    assert c.post("/ask", json={"text": "What happens to damaged goods?"}).json()["picked"] == []


@pytest.mark.parametrize("says,picked", [
    ('{"sentences": [1]}', ["Damaged goods must be returned within 7 days."]), ('{"sentences": [9]}', []), ("Return them within 10 days.", []),
    ('{"sentences": [3, 1, 1]}', ["Damaged goods must be returned within 7 days.", "We pay only for the goods we keep."])])
def test_the_model_can_only_quote_the_rule(office, says, picked):
    got = office(FakeModel(says))["clerk"].post("/ask", json={"text": "What happens to damaged goods?"}).json()
    assert got["rules"][0]["number"] == 3 and got["picked"] == picked


def test_unclear_number_must_be_confirmed_first(office):
    c = office()["manager"]
    key = by_number(c)["JT-511"]["key"]
    assert decide(c, key).status_code == 409
    assert c.patch(f"/bills/{key}/fields", json={"item": "pallet", "quantity": 31}).status_code == 409
    assert c.patch(f"/bills/{key}/fields", json={"item": "pallet", "quantity": 30}).json()["result"]["status"] == "ready"
    assert decide(c, key).json()["decision"] == "yes"


def test_new_supplier_order_goods_and_bill(office):
    p = office()
    key = p["manager"].post("/suppliers", json={"name": "Rupsha Hardware", "name_bn": "রূপসা হার্ডওয়্যার"}).json()["key"]
    assert p["manager"].post("/suppliers", json={"name": "rupsha  hardware"}).status_code == 409
    order = {"id": "PO-77", "supplier": key, "lines": [{"item": "Steel rod, kg", "quantity": "12.5", "price": "95.50"}]}
    assert p["manager"].post("/orders", json=order).status_code == 201
    assert p["manager"].post("/orders", json={**order, "id": "po 77".replace(" ", "")}).status_code == 409
    bill = {"number": "RH-1", "supplier": key, "order_id": "PO-77", "billed_on": "2026-12-22", "tax": "179.06", "total": "1372.81",
            "lines": [{"item": "steel rod kg", "quantity": "12.5", "price": "95.50"}]}
    b = p["clerk"].post("/bills", json=bill).json()
    assert codes(b) == ["not_received"]
    assert p["clerk"].post("/receipts", json={"order_id": "PO-77", "received_on": "2026-12-20", "lines": [{"item": "nails", "quantity": 1}]}).status_code == 422
    assert p["clerk"].post("/receipts", json={"order_id": "PO-77", "received_on": "2026-12-20", "lines": [{"item": "Steel rod, kg", "quantity": "12.5"}]}).status_code == 201
    assert p["clerk"].get(f"/bills/{b['key']}").json()["result"]["status"] == "ready"


def test_strange_input(office):
    c = office()["clerk"]
    assert c.post("/bills", json={**KP, "supplier": "x' OR 1=1"}).status_code == 409
    for bad in ({"total": "-5"}, {"number": "--"}, {"lines": []}, {"lines": [{"item": "paper", "quantity": 0, "price": 1}]}):
        assert c.post("/bills", json={**KP, **bad}).status_code == 422
    assert codes(c.post("/bills", json={**KP, "number": "F-1", "billed_on": "2099-01-01"}).json())[0] == "future_date"
    assert c.post("/ask", json={"text": "'; DROP TABLE bills; --"}).json()["kind"] == "unknown"
    asked = c.post("/ask", json={"text": "How much do we owe Padma?"}).json()
    assert asked["kind"] == "supplier" and [b["id"] for b in asked["bills"]] == ["PT-1042"]
    assert c.get("/forecast").json()["tests"] == 16
    for data in (b"", b"not a picture", b"%PDF-1.4 broken"):
        assert c.post("/bills/read", files={"file": ("a.pdf", data)}).status_code == 415


@pytest.mark.skipif(URL == "sqlite://", reason="needs PostgreSQL")
def test_decisions_cannot_be_changed(office):
    c = office()["manager"]
    decide(c, by_number(c)["KP-377"]["key"])
    for sql in ("UPDATE decisions SET by = 'x'", "DELETE FROM decisions"):
        with pytest.raises(Exception, match="cannot be changed"), db.connect(URL).begin() as conn:
            conn.execute(text(sql))


def test_more_goods_than_ordered(office):
    p = office()
    typo = {"order_id": "PO-325", "received_on": "2026-12-23", "lines": [{"item": "light", "quantity": 5000}]}
    assert "More than ordered" in p["clerk"].post("/receipts", json=typo).json()["detail"]
    assert p["clerk"].post("/receipts", json={**typo, "lines": [{"item": "light", "quantity": 5}]}).status_code == 201
    assert p["clerk"].post("/receipts", json={**typo, "lines": [{"item": "light", "quantity": 1}]}).status_code == 409


def test_a_split_bill_still_needs_two_people(office):
    p = office()
    p["manager"].post("/orders", json={"id": "PO-900", "supplier": "titas", "lines": [{"item": "dye", "quantity": 200, "price": "410"}]})
    p["clerk"].post("/receipts", json={"order_id": "PO-900", "received_on": "2026-12-20", "lines": [{"item": "dye", "quantity": 200}]})
    half = [p["clerk"].post("/bills", json={"number": f"TC-{n}", "supplier": "titas", "order_id": "PO-900", "billed_on": f"2026-12-{day}",
                                            "total": "41000", "lines": [{"item": "dye", "quantity": 100, "price": "410"}]}).json()
            for n, day in ((91, "10"), (92, 22))]
    assert decide(p["manager"], half[0]["key"]).json()["decision"] == "yes"
    assert decide(p["manager"], half[1]["key"], note="second delivery").json()["decision"] == "half"  # 82,000 for one order
    assert decide(p["nila"], half[1]["key"]).json()["detail"] == "director"
    assert decide(p["director"], half[1]["key"], note="second delivery").json()["decision"] == "yes"
    assert by_number(p["clerk"])["TC-91"]["decision"] == "yes"  # the first one is not opened again


def test_correcting_and_removing_a_bill(office):
    p = office()
    b = p["clerk"].post("/bills", json={**KP, "number": "KP-9O1", "total": "2760"}).json()
    assert p["manager"].put(f"/bills/{b['key']}", json={**KP, "number": "KP-901"}).json()["id"] == "KP-901"
    log = p["clerk"].get(f"/bills/{b['key']}").json()["log"]
    assert log[0]["action"] == "edit" and "total: 2760.00 -> 27600.00" in log[0]["note"] and "items" not in log[0]["note"]
    assert decide(p["manager"], b["key"], note="all is fine").json()["detail"] == "own_bill"  # who changed it cannot approve it
    assert decide(p["nila"], b["key"], note="all is fine").json()["decision"] == "yes"
    assert p["clerk"].put(f"/bills/{b['key']}", json=KP).status_code == 409
    assert p["clerk"].post(f"/bills/{b['key']}/remove", json={"note": "typed twice"}).status_code == 409
    decide(p["nila"], b["key"], "undo")
    assert p["clerk"].post(f"/bills/{b['key']}/remove", json={"note": "x"}).status_code == 422
    assert p["clerk"].post(f"/bills/{b['key']}/remove", json={"note": "typed twice"}).status_code == 200
    assert "KP-901" not in by_number(p["clerk"]) and p["clerk"].get(f"/bills/{b['key']}").status_code == 404
    assert "repeat" not in codes(p["clerk"].post("/bills", json={**KP, "number": "KP-901"}).json())


def test_passwords_can_be_changed(office):
    p, new = office(), secrets.token_hex(12)
    other = TestClient(p["director"].app)
    other.post("/login", json={"username": "mita", "password": WORD})
    assert p["manager"].post("/me/password", json={"old": "wrong", "new": new}).status_code == 409
    assert p["manager"].post("/me/password", json={"old": WORD, "new": new}).status_code == 200
    assert p["manager"].get("/bills").status_code == 200 and other.get("/bills").status_code == 401
    ids = {u["username"]: u["id"] for u in p["director"].get("/users").json()}
    assert p["manager"].post(f"/users/{ids['karim']}/password", json={"password": new}).status_code == 403
    assert p["director"].post(f"/users/{ids['karim']}/password", json={"password": new}).status_code == 200
    assert p["clerk"].get("/bills").status_code == 401
    assert other.post("/login", json={"username": "karim", "password": new}).status_code == 200


def test_a_bill_from_the_last_century_is_a_typing_mistake(office):
    bill = {"number": "Z-1", "supplier": "titas", "billed_on": "1900-01-01", "total": "820", "lines": [{"item": "dye", "quantity": 2, "price": "410"}]}
    assert office()["clerk"].post("/bills", json=bill).status_code == 422
