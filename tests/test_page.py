"""Uses the page like a person would, in a real browser: the static demo and the server."""
import functools
import http.server
import io
import mimetypes
import os
import re
import secrets
import threading
import time
from pathlib import Path

import pytest

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
ROOT = Path(__file__).resolve().parent.parent
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
CDN = os.environ.get("CDN_FOLDER")  # a node_modules folder, for computers that cannot reach the CDN
pytestmark = pytest.mark.skipif(not Path(CHROME).exists(), reason="needs Chrome")


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        yield b
        b.close()


@pytest.fixture
def open_page(browser):
    pages = []

    def go(url, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.wrong = []
        page.on("pageerror", lambda e: page.wrong.append(str(e)))
        page.on("console", lambda m: page.wrong.append(m.text) if "Content Security Policy" in m.text or "Refused" in m.text else None)
        if CDN:
            page.route("**/cdn.jsdelivr.net/**", from_folder)
        page.goto(url)
        page.wait_for_selector("h1")
        pages.append(page)
        return page

    yield go
    for page in pages:
        assert page.wrong == []
        page.close()


def from_folder(route):
    name, path = re.match(r"((?:@[^/]+/)?[^/@]+)(?:@[^/]+)?/([^?]*)", route.request.url.split("/npm/")[1]).groups()
    kind = "text/javascript" if path.endswith("js") else mimetypes.guess_type(path)[0] or "application/octet-stream"
    route.fulfill(body=(Path(CDN) / name / path).read_bytes(), headers={"access-control-allow-origin": "*", "content-type": kind})


@pytest.fixture(scope="module")
def demo():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "demo"))
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/"
    s.shutdown()


@pytest.fixture
def server(tmp_path):
    import uvicorn

    from api.main import create_app

    s = uvicorn.Server(uvicorn.Config(create_app(f"sqlite:///{tmp_path / 'x.db'}"), port=0, log_level="error"))
    t = threading.Thread(target=s.run, daemon=True)
    t.start()
    while not s.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{s.servers[0].sockets[0].getsockname()[1]}/"
    s.should_exit = True
    t.join(5)


def verdict(page):
    return page.inner_text(".verdict h2")


def read_sample(page, label):
    page.click("text=Use my own bill")
    page.click(f"text={label}")
    page.wait_for_selector(".form", timeout=120_000)


def test_sample_bills(open_page, demo):
    page = open_page(demo)
    assert verdict(page) == "Do not pay yet: ৳1,700 extra"
    page.click("text=Approve anyway")
    assert page.query_selector(".done") is None  # a reason is needed first
    page.fill("#note", "Agreed on the phone")
    page.press("#note", "Enter")
    assert "Approved" in page.inner_text(".done")
    page.click("text=Undo")
    page.click("text=Hard to read")
    page.click("text=It says 80")
    assert "adds up to ৳12,000" in page.inner_text(".verdict")
    page.click("#lang")
    assert "হিসাবে মোট হয় ৳১২,০০০" in page.inner_text(".verdict")


@pytest.mark.parametrize("page_name", ["check", "bills", "ask", "how"])
@pytest.mark.parametrize("bangla", [False, True])
def test_fits_on_a_phone(open_page, demo, page_name, bangla):
    page = open_page(f"{demo}#{page_name}", 360)
    if bangla:
        page.click("#lang")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    assert "undefined" not in page.inner_text("main") and "NaN" not in page.inner_text("main")


def test_own_photo_twice(open_page, demo):
    page = open_page(demo)
    read_sample(page, "English bill")
    assert page.input_value("[data-f=total]") == "11000" and page.input_value("[data-f=order]") == "PO-311"
    page.click("text=Check this bill")
    assert verdict(page) == "Do not pay yet: ৳500 extra"
    read_sample(page, "English bill")
    page.click("text=Check this bill")
    assert verdict(page) == "Do not pay: this bill is already in the list"


def test_correct_and_remove_an_own_bill(open_page, demo):
    page = open_page(demo)
    read_sample(page, "English bill")
    page.click("text=Check this bill")
    page.click("text=Correct this bill")
    page.fill("[data-f=price-0]", "85")
    page.fill("[data-f=total]", "10500")
    page.click("text=Save and check again")
    assert verdict(page) == "Safe to pay: ৳10,500"
    page.click("text=Take off the list")
    page.fill("#note", "typed twice")
    page.press("#note", "Enter")
    page.wait_for_selector("h1:has-text('need')")
    assert page.locator("tbody th", has_text="Padma").count() == 1


def test_bangla_photo_on_its_side(open_page, demo, tmp_path):
    from PIL import Image

    out = io.BytesIO()
    Image.open(ROOT / "demo" / "samples" / "bill-bn.jpg").rotate(94, expand=True, fillcolor=(120, 110, 100)).save(out, "PNG")
    page = open_page(demo)
    page.click("text=Use my own bill")
    page.set_input_files("#file", {"name": "side.png", "mimeType": "image/png", "buffer": out.getvalue()})
    page.wait_for_selector(".form", timeout=120_000)
    assert [page.input_value(f"[data-f={k}]") for k in ("quantity-0", "price-0", "quantity-1", "price-1")] == ["40", "520", "3", "3400"]


def test_large_own_bill_with_vat_needs_two(open_page, demo):
    page = open_page(demo)
    read_sample(page, "English bill")
    page.select_option("[data-f=order]", "own")
    for name, value in {"number": "BIG-1", "quantity-0": "1000.5", "received-0": "1000.5", "agreed-0": "90", "received-1": "500",
                        "agreed-1": "4", "tax": "13806.75", "total": "105851.75"}.items():
        page.fill(f"[data-f={name}]", value)
    page.click("text=Check this bill")
    assert verdict(page) == "Safe to pay: ৳105,851.75"
    page.click("text=Approve payment")
    assert "two people must approve" in page.inner_text(".done")
    page.click("text=Approve as the finance director")
    assert "Approved" in page.inner_text(".done") and "two people" not in page.inner_text(".done")


def test_pdf_and_wrong_file(open_page, demo):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for x, y, text in [(60, 780, "Rupsha Hardware"), (60, 740, "Bill No: RH-55"), (300, 740, "Date: 2026-12-10"), (60, 700, "Item"), (250, 700, "Qty"),
                       (350, 700, "Price"), (450, 700, "Amount"), (60, 680, "Steel rod"), (250, 680, "10"), (350, 680, "95.00"), (450, 680, "950.00"),
                       (60, 650, "VAT"), (450, 650, "142.50"), (60, 620, "Total"), (450, 620, "1,092.50")]:
        c.drawString(x, y, text)
    c.save()
    page = open_page(demo)
    page.click("text=Use my own bill")
    page.set_input_files("#file", {"name": "x.png", "mimeType": "image/png", "buffer": b"junk"})
    page.wait_for_selector("[role=alert]")
    page.set_input_files("#file", {"name": "bill.pdf", "mimeType": "application/pdf", "buffer": out.getvalue()})
    page.wait_for_selector(".form", timeout=60_000)
    assert [page.input_value(f"[data-f={k}]") for k in ("number", "tax", "total")] == ["RH-55", "142.5", "1092.5"]


def test_code_in_a_bill_does_not_run(open_page, demo):
    page = open_page(demo)
    read_sample(page, "English bill")
    evil = "<img src=x onerror=window.HIT=1>"
    page.fill("[data-f=number]", evil + "1")
    page.fill("[data-f=supplier]", evil)
    page.fill("[data-f=item-0]", evil)
    page.select_option("[data-f=order]", "none")
    page.click("text=Check this bill")
    for where in ("#bills", "#ask", "#check"):
        page.evaluate(f"location.hash = '{where}'")
        page.wait_for_timeout(200)
    assert page.evaluate("window.HIT") is None and "<img" in page.inner_text(".paper")


def test_questions(open_page, demo):
    page = open_page(f"{demo}#ask")
    for asked, wanted in (("How much do we owe Padma?", "Padma Thread Traders: ৳12,200"), ("মাল কম এলে কী হবে?", "যতটুকু এসেছে"), ("Who won the match?", "I do not know that")):
        page.fill("#q", asked)
        page.press("#q", "Enter")
        assert wanted in page.inner_text("section.card")


def test_office_day(open_page, server):
    word = secrets.token_hex(8)
    page = open_page(server)
    page.fill("[data-g='setup.name']", "Dina")
    page.fill("[data-g='setup.username']", "dina")
    page.fill("[data-g='setup.password']", word)
    page.click("button.main")
    page.wait_for_selector(".verdict")
    page.click("nav >> text=Records")
    page.wait_for_selector("#person")
    for who, role in (("mita", "manager"),):
        page.fill("[data-g='person.name']", who.title())
        page.fill("[data-g='person.username']", who)
        page.select_option("[data-g='person.role']", role)
        page.fill("[data-g='person.password']", word)
        page.click("#person button.main")
        page.wait_for_selector(f"td:has-text('{who}')")
    page.fill("[data-g='supplier.name']", "Rupsha Hardware")
    page.click("#supplier button.main")
    page.wait_for_selector("#supplier .good")
    page.fill("[data-g='order.id']", "PO-77")
    page.select_option("[data-g='order.supplier']", label="Rupsha Hardware")
    for k, v in {"item": "Steel rod", "quantity": "10", "price": "95"}.items():
        page.fill(f"[data-g='order.lines.0.{k}']", v)
    page.click("#order button.main")
    page.wait_for_selector("#order .good")
    page.select_option("[data-g='receipt.order_id']", "PO-77")
    page.fill("[data-g='receipt.lines.Steel rod']", "10")
    page.click("#receipt button.main")
    page.wait_for_selector("#receipt .good")
    page.click("nav >> text=Check")
    page.click("text=Let the AI agent look into it")
    page.wait_for_selector("text=What the AI agent looked into")
    page.click("text=Everything matches")
    page.click("text=Approve payment")
    page.wait_for_selector("text=Mark as paid")
    page.click("text=Mark as paid")
    page.wait_for_selector("h1:has-text('need')")
    assert "Karnaphuli" not in page.inner_text("table")
    page.click("nav >> text=Records")
    page.fill("[data-g='mine.old']", word)
    page.fill("[data-g='mine.new']", word + "2")
    page.click("#mine button.main")
    page.wait_for_selector("#mine .good")
    page.click("nav >> text=Check")
    page.click("text=Correct this bill")
    page.fill("[data-f=number]", "PT-1042B")
    page.click("text=Save and check again")
    page.wait_for_selector(".paper >> text=PT-1042B")
    page.click("#me button")
    page.wait_for_selector("[data-g='login.username']")
    page.fill("[data-g='login.username']", "mita")
    page.fill("[data-g='login.password']", "wrong-password")
    page.click("button.main")
    page.wait_for_selector("[role=alert]")
    page.fill("[data-g='login.password']", word)
    page.click("button.main")
    page.wait_for_selector(".verdict")
    assert "Mita, accounts manager" in page.inner_text("#me")
    page.click("nav >> text=Ask")
    page.fill("#q", "What happens to damaged goods?")
    page.press("#q", "Enter")
    page.wait_for_selector("text=7 days")
