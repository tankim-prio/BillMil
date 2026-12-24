import os

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api.main import create_app  # noqa: E402
from billmil import db  # noqa: E402

URL = os.environ.get("TEST_DATABASE_URL", "sqlite://")


class FakeModel:
    """Stands in for Qwen: picks one tool, then writes whatever the test wants."""

    name = "fake"

    def __init__(self, message):
        self.message, self.asked = message, 0

    def chat(self, messages, tools=None):
        if not tools:
            return {"content": self.message}
        self.asked += 1
        calls = [{"function": {"name": "get_receipts", "arguments": {}}}] if self.asked == 1 else []
        return {"content": "done", "tool_calls": calls}


@pytest.fixture
def client_for():
    open_clients = []

    def make(model=None):
        if URL != "sqlite://":  # start from an empty database
            with db.connect(URL).begin() as c:
                c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        c = TestClient(create_app(URL, model))
        c.__enter__()
        open_clients.append(c)
        return c

    yield make
    for c in open_clients:
        c.__exit__(None, None, None)


def by_number(c):
    return {b["id"]: b for b in c.get("/bills").json()}


def test_same_answers_as_the_static_demo(client_for):
    from scripts.build_demo import build

    c = client_for()
    got = by_number(c)
    for b in build()["bills"]:
        assert got[b["id"]]["result"] == b["result"] and got[b["id"]]["answers"] == b["answers"]
    assert c.get("/").text.startswith("<!doctype html>")
    assert c.get("/data.json").json()["server"] is True


def test_agent_looks_waits_and_records(client_for):
    c = client_for()
    key = by_number(c)["PT-1042"]["key"]
    found = c.post(f"/bills/{key}/investigate").json()
    assert [s["tool"] for s in found["seen"]] == ["find_order", "get_receipts", "search_policy"]
    assert found["seen"][2]["result"]["rules"][0]["number"] == 5
    assert "120" in found["message"] and "100" in found["message"] and found["written_by"] == "template"
    assert c.get(f"/bills/{key}").json()["log"] == []  # nothing is decided until a person says so
    after = c.post(f"/bills/{key}/decision", json={"action": "back", "by": "Rina"}).json()
    assert after["decision"] == "back" and [x["by"] for x in after["log"]] == ["Rina"]
    after = c.post(f"/bills/{key}/decision", json={"action": "undo", "by": "Rina"}).json()
    assert after["decision"] is None and len(after["log"]) == 2  # undo adds a row, it removes nothing


def test_taka_sign_is_fine_in_an_english_message(client_for):
    c = client_for(FakeModel("On bill KP-401 the A4 paper costs ৳550 each, but we ordered it at ৳520. Please correct it."))
    new = {"number": "KP-401", "supplier": "karnaphuli", "order_id": "PO-318", "billed_on": "2026-12-23", "total": "22000",
           "lines": [{"item": "paper", "quantity": 40, "price": "550"}]}
    key = c.post("/bills", json=new).json()["key"]
    assert c.post(f"/bills/{key}/investigate").json()["written_by"] == "model"


def test_bangla_message(client_for):
    c = client_for(FakeModel("MP-218 বিলটা আমি দেখেছি আপনাদের।"))  # Bangla never comes from the model
    message = c.post(f"/bills/{by_number(c)['MP-218']['key']}/investigate?lang=bn").json()["message"]
    assert "MP-218" in message and "বাতিল" in message


@pytest.mark.parametrize("text_from_model,by,why", [
    ("Hello, bill PT-1042 charges for 120 cones of sewing thread but we received 100. Please correct it.", "model", None),
    ("Hello, bill PT-1042 charges for 120 cones but we received 95. Please correct it.", "template", "95"),
    ("Please send us a corrected bill for the sewing thread, thank you.", "template", "bill number"),
    ("Bill PT-1042: you charged for 120 taka of thread, but we received 100 taka.", "template", "count was written as money"),
    ("It seems you have already paid bill PT-1042 for 120 items, not 100.", "template", "supplier paid"),
    ("We will pay bill PT-1042 in full, so please do not worry about it.", "template", "promise"),
])
def test_model_words_are_checked(client_for, text_from_model, by, why):
    c = client_for(FakeModel(text_from_model))
    found = c.post(f"/bills/{by_number(c)['PT-1042']['key']}/investigate").json()
    assert found["seen"][0]["tool"] == "get_receipts" and found["seen"][0]["chosen_by"] == "model"
    assert found["written_by"] == by and (why is None or why in found["why_template"])
    assert "120" in found["message"] and "100" in found["message"]


def test_broken_model_does_not_break_the_agent(client_for):
    class Broken:
        name = "broken"

        def chat(self, *a, **k):
            raise ConnectionError

    c = client_for(Broken())
    assert c.post(f"/bills/{by_number(c)['PT-1042']['key']}/investigate").json()["written_by"] == "template"


def test_unclear_number_must_be_confirmed_first(client_for):
    c = client_for()
    key = by_number(c)["JT-511"]["key"]
    assert c.post(f"/bills/{key}/decision", json={"action": "yes"}).status_code == 409
    assert c.patch(f"/bills/{key}/fields", json={"item": "pallet", "quantity": 31}).status_code == 422
    assert c.patch(f"/bills/{key}/fields", json={"item": "pallet", "quantity": 30}).json()["result"]["status"] == "ready"
    assert c.post(f"/bills/{key}/decision", json={"action": "yes"}).json()["decision"] == "yes"


def test_new_bill_and_questions(client_for):
    c = client_for()
    new = {"number": "MP 218", "supplier": "meghna", "order_id": "PO-296", "billed_on": "2026-12-22", "total": "17700",
           "lines": [{"item": "carton", "quantity": 300, "price": "45"}, {"item": "tape", "quantity": 60, "price": "70"}]}
    assert c.post("/bills", json=new).json()["result"]["findings"][0]["code"] == "duplicate"
    assert c.post("/bills", json={**new, "supplier": "x' OR 1=1"}).status_code == 422
    assert c.post("/bills", json={**new, "total": "-5"}).status_code == 422
    asked = c.post("/ask", json={"text": "How much do we owe Padma?"}).json()
    assert asked["kind"] == "supplier" and [b["id"] for b in asked["bills"]] == ["PT-1042"]
    asked = c.post("/ask", json={"text": "নষ্ট মাল কত দিনে ফেরত দিতে হয়?"}).json()
    assert asked["rules"][0]["number"] == 3 and "৭ দিনের" in asked["rules"][0]["text"]
    assert c.post("/ask", json={"text": "'; DROP TABLE bills; --"}).json()["kind"] == "unknown"
    assert c.get("/forecast").json()["tests"] == 16


def test_bad_files_are_refused(client_for):
    c = client_for()
    for data in (b"", b"not a picture", b"%PDF-1.4 broken"):
        assert c.post("/bills/read", files={"file": ("a.pdf", data)}).status_code == 422


@pytest.mark.skipif(URL == "sqlite://", reason="needs PostgreSQL")
def test_decisions_cannot_be_changed(client_for):
    c = client_for()
    c.post(f"/bills/{by_number(c)['KP-377']['key']}/decision", json={"action": "yes"})
    for sql in ("UPDATE decisions SET by = 'x'", "DELETE FROM decisions"):
        with pytest.raises(Exception, match="cannot be changed"), db.connect(URL).begin() as conn:
            conn.execute(text(sql))
