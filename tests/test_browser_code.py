"""The browser has its own copy of two Python files. These tests keep them the same."""
import json
import random
import shutil
import subprocess
from dataclasses import asdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from billmil.matching import STATUS_OF, check_bill
from billmil.models import Bill, Line, Order, Receipt, money
from billmil.reading.parse import parse
from billmil.view import result_json
from eval.read_rules import rows, words

DEMO = Path(__file__).resolve().parent.parent / "demo"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def node(code: str, data):
    run = subprocess.run(["node", "-e", code], input=json.dumps(data), capture_output=True, text=True, cwd=DEMO)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_reader_gives_the_same_answer():
    pages = [words(r) for r in rows("test") + rows("hard") + rows("train")]
    js = node("const R=require('./reader.js');const d=JSON.parse(require('fs').readFileSync(0));"
              "console.log(JSON.stringify(d.map(R.parse)))", [[asdict(w) for w in p] for p in pages])
    for page, got in zip(pages, js):
        assert got == asdict(parse(page))


def test_second_look_gives_the_same_answer():
    from billmil.reading.words import Word, _whole, numbers_in, script_of, second_opinion

    rng, cases = random.Random(5), []
    texts = ["KP-380", "KP-৩৪০", "PO-bas", "GAR", "1,200", "১২০০/-", "৪8০", "৮১২০০", "12-05-2026", "Total", "—", "500-", "৳90", "x5", "12.", "5", "০.৫"]
    seen = ["KP-380", "1200", "৳১২০০", "", "৩৪০", "9.5", "12-05-2026", "১২/০৫/২০২৬", "-", "৳90/-", "60.5x16", "A/12/7"]
    for _ in range(800):
        w = Word(rng.choice(texts), 0, 0, 9, 9, float(rng.randint(5, 99)))
        cases.append([asdict(w), rng.choice(seen), float(rng.randint(5, 99)), rng.choice(seen), float(rng.randint(5, 99))])
    pages = [[Word(rng.choice(texts), 40 * i + rng.randint(0, 9), rng.choice([0, 0, 3, 30]), 40 * i + 34, 22, float(rng.randint(40, 99))) for i in range(12)] for _ in range(60)]
    js = node("const R=require('./reader.js');const d=JSON.parse(require('fs').readFileSync(0));console.log(JSON.stringify([d.c.map((x)=>R.secondOpinion(...x)),"
              "d.p.map((p)=>[R.whole(p),R.numbersIn(p),R.scriptOf(p)])]))", {"c": cases, "p": [[asdict(w) for w in p] for p in pages]})
    for (w, *rest), got in zip(cases, js[0]):
        assert got == asdict(second_opinion(Word(**w), *rest)), (w, rest)
    for p, got in zip(pages, js[1]):
        assert got == [[asdict(w) for w in _whole(p)], numbers_in(p), script_of(p)]


def test_the_network_gives_the_same_answer():
    import numpy as np

    from billmil.reading.numbers import LETTERS, decode, scores

    rng = np.random.default_rng(3)
    pictures = [np.clip(rng.random((32, int(w))) - 0.3, 0, 1).astype(np.float32).round(3) for w in (12, 40, 77, 160)]
    allowed = [LETTERS, "০১২৩৪৫৬৭৮৯৳.,/-:%()x", "0123456789৳.,/-:%()x"]
    js = node("const N=require('./numbers.js'),fs=require('fs'),b=fs.readFileSync('numbers/weights.bin');const d=JSON.parse(fs.readFileSync(0));"
              "N.unpack(JSON.parse(fs.readFileSync('numbers/layers.json')),new Uint16Array(b.buffer,b.byteOffset,b.length/2));"
              "console.log(JSON.stringify(d.p.map((p)=>{const s=N.look(Float32Array.from(p.flat()),p[0].length);return d.a.map((a)=>N.decode(s,a));})))",
              {"p": [p.tolist() for p in pictures], "a": allowed})
    for p, got in zip(pictures, js):
        for a, (text, sure) in zip(allowed, got):
            want = decode(scores(p), a)
            assert text == want[0] and abs(sure - want[1]) < 0.1


TODAY = date(2026, 12, 24)


def random_case(seed: int):
    rng = random.Random(seed)
    items = ["a", "b", "c", "d"]

    def lines(n):
        return tuple(Line(rng.choice(items), Decimal(rng.choice(["1", "5", "10", "2.5", "0.125"])),
                          Decimal(rng.choice(["2", "3", "4", "3.33"]))) for _ in range(n))

    day = date(2026, 12, 20)
    order = Order("PO-1", rng.choice(["s", "s", "t"]), tuple(Line(i, 10, Decimal(3)) for i in items[:3]))
    receipts = [Receipt("PO-1", day, lines(rng.randint(1, 5))) for _ in range(rng.randint(0, 2))]
    past = {"paid": [], "approved": [], "waiting": []}
    for n in range(rng.randint(0, 3)):
        x = lines(2)
        past[rng.choice(list(past))].append(
            Bill(rng.choice(["B 1", f"P-{n}", "বি-১"]), "s", rng.choice(["PO-1", "PO-2"]),
                 day - timedelta(days=rng.randint(0, 12)), sum(i.amount for i in x), x))
    x = lines(rng.randint(1, 3))
    goods = sum(i.amount for i in x)
    tax, discount = rng.choice([Decimal(0), money(goods * Decimal("0.15")), Decimal(9)]), Decimal(rng.choice([0, 0, 1]))
    return (Bill(rng.choice(["B-1", "বি-১", "?"]), "s", rng.choice(["PO-1", "PO-1", "PO-9"]), day + timedelta(days=rng.choice([0, 0, 5, 6])),
                 goods + tax - discount + rng.choice([0, 0, 0, 5]), x, {}, tax, discount), order, receipts, past)


def test_rules_give_the_same_answer():
    cases = [random_case(s) for s in range(1500)]

    def js_lines(ls):
        return [{"item": x.item, "quantity": float(x.quantity), "price": int(x.price * 100)} for x in ls]

    def js_bill(b):
        return {"id": b.id, "supplier": b.supplier, "order_id": b.order_id, "date": b.billed_on.isoformat(), "total": int(b.total * 100),
                "tax": int(b.tax * 100), "discount": int(b.discount * 100), "lines": js_lines(b.lines)}

    data = [{"bill": js_bill(b), "orders": [{"id": o.id, "supplier": o.supplier, "lines": js_lines(o.lines)}],
             "receipts": [{"order_id": r.order_id, "lines": js_lines(r.lines)} for r in rs],
             "past": {k: [js_bill(p) for p in ps] for k, ps in past.items()}} for b, o, rs, past in cases]
    js = node("const R=require('./rules.js');const d=JSON.parse(require('fs').readFileSync(0));"
              "console.log(JSON.stringify(d.map(c=>R.check(c.bill,c.orders,c.receipts,c.past,undefined,'2026-12-24'))))", data)
    seen = set()
    for (b, o, rs, past), got in zip(cases, js):
        want = result_json(check_bill(b, [o], rs, past["paid"], approved=past["approved"], waiting=past["waiting"], today=TODAY))
        assert (got["status"], got["at_risk"]) == (want["status"], want["at_risk"])
        for f, w in zip(got["findings"], want["findings"], strict=True):
            assert f["code"] == w["code"] and str(f.get("expected")) == str(w["expected"]) and str(f.get("actual")) == str(w["actual"])
        seen |= {f["code"] for f in want["findings"]}
    assert seen == set(STATUS_OF) - {"unclear_number"}  # the random cases reach every rule


def test_questions_get_the_same_answer():
    from billmil.ask import understand
    from scripts.build_demo import build

    root = DEMO.parent
    asked = [q["q"] for f in ("questions", "questions_new", "questions_unseen", "questions_unseen_2") for q in json.loads((root / "eval" / f"{f}.json").read_text(encoding="utf-8"))]
    asked += ["Pay padma?", "পদ্মার বিল আটকে আছে কেন", "returned items", "xyz", "late late late", "ছবি রাখতে হবে?"]
    data = build()
    js = node("const A=require('./ask.js');const d=JSON.parse(require('fs').readFileSync(0));"
              "console.log(JSON.stringify(d.q.map(q=>A.understand(q,d.data))))", {"q": asked, "data": data})
    assert js == [understand(q, data["names"]["suppliers"]) for q in asked]


def test_names_and_orders_link_the_same_way():
    from billmil.link import closest, find_order
    from scripts.build_demo import build

    data = build()
    items, ids = data["names"]["items"], [o["id"] for o in data["orders"]]
    texts = ["Sewing thread", "সেলাই সুতা", "Shirt buttns", "শার্টের বোতাম", "Printer tone", "zzz", "", "paper", "LED"]
    orders = ["PO-311", "P0-311", "9O-318", "po 296", "311", "999", ""]
    js = node("const R=require('./rules.js');const d=JSON.parse(require('fs').readFileSync(0));console.log(JSON.stringify("
              "[d.t.map(x=>R.closest(x,d.items)),d.o.map(x=>R.findOrder(x,d.ids))]))", {"t": texts, "items": items, "o": orders, "ids": ids})
    assert js == [[closest(x, items) for x in texts], [find_order(x, ids) for x in orders]]
