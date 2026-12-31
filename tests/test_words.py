import io
import shutil
from pathlib import Path

import pytest

from billmil.reading.parse import parse
from billmil.reading.words import CannotRead, Word, from_file

SAMPLES = Path(__file__).resolve().parent.parent / "demo" / "samples"
needs_ocr = pytest.mark.skipif(not shutil.which("tesseract"), reason="needs Tesseract")


@needs_ocr
def test_reads_an_english_photo():
    bill = parse(from_file((SAMPLES / "bill-en.jpg").read_bytes()))
    assert (bill.supplier, bill.bill_no, bill.total) == ("Padma Thread Traders", "PT-1050", 1100000)
    assert [(x.quantity, x.price) for x in bill.lines] == [(100, 9000), (500, 400)]


@needs_ocr
def test_reads_a_bangla_photo_or_asks_a_person():
    # Tesseract versions read Bangla differently. A wrong value is fine only if a person is asked to look.
    bill = parse(from_file((SAMPLES / "bill-bn.jpg").read_bytes()))
    assert bill.date == "2026-12-22"
    assert bill.total == 3100000 or "total" in bill.doubt
    assert bill.bill_no == "KP-380" or "bill_no" in bill.doubt
    assert [(x.quantity, x.price) for x in bill.lines] == [(40, 52000), (3, 340000)] or "total" in bill.doubt


def test_reads_the_text_inside_a_pdf():
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for x, y, text in [(60, 780, "Rupsha Hardware"), (60, 740, "Bill No: RH-55"), (300, 740, "Date: 2026-12-10"), (60, 700, "Item"),
                       (250, 700, "Qty"), (350, 700, "Price"), (450, 700, "Amount"), (60, 680, "Steel rod"), (250, 680, "10"),
                       (350, 680, "95.00"), (450, 680, "950.00"), (60, 650, "Total"), (450, 650, "950.00")]:
        c.drawString(x, y, text)
    c.save()
    bill = parse(from_file(out.getvalue()))
    assert (bill.supplier, bill.bill_no, bill.date, bill.total) == ("Rupsha Hardware", "RH-55", "2026-12-10", 95000)


@pytest.mark.parametrize("data", [b"", b"not a picture", b"%PDF-1.4 broken"])
def test_refuses_other_files(data):
    with pytest.raises(CannotRead):
        from_file(data)


def page(*rows):
    """Words of a bill, from rows of (x, text)."""
    from billmil.reading.words import Word

    return [Word(t, x, y * 40, x + 12 * len(t), y * 40 + 22) for y, row in enumerate(rows) for x, t in row]


HEAD = [[(0, "Titas"), (90, "Chemicals")], [(0, "Bill"), (60, "No:"), (110, "TC-9")], [(0, "Date:"), (90, "2026-12-20")],
        [(0, "Item"), (300, "Qty"), (400, "Rate"), (550, "Amount")]]


def test_vat_discount_and_part_quantity():
    bill = parse(page(*HEAD, [(0, "Dye"), (300, "12.5"), (400, "410.00"), (550, "5,125.00")], [(0, "Subtotal"), (550, "5,125.00")],
                      [(0, "Discount"), (550, "125.00")], [(0, "VAT(15%):"), (550, "750.00")], [(0, "Grand"), (80, "Total"), (550, "5,750.00")]))
    assert (bill.total, bill.tax, bill.discount, bill.doubt) == (575000, 75000, 12500, [])
    assert [(x.quantity, x.price, x.amount) for x in bill.lines] == [(12.5, 41000, 512500)]


def test_a_total_that_ignores_later_rows_is_doubted():
    bill = parse(page(*HEAD, [(0, "Dye"), (300, "10"), (400, "410"), (550, "4100")], [(0, "Total"), (550, "4100")], [(0, "Grand"), (80, "total"), (550, "4715")]))
    assert "total" in bill.doubt


@pytest.mark.parametrize("numbers", [("100", "82", "8200"), ("200", "৮39", "৮7৪০০")])
def test_numbers_that_fit_in_two_ways_are_doubted(numbers):
    bill = parse(page(*HEAD, [(0, "Labels"), *zip((300, 400, 550), numbers)], [(0, "Total"), (550, numbers[2])]))
    assert "price" in bill.lines[0].doubt


@needs_ocr
@pytest.mark.parametrize("how", ["dark table and slanted", "upside down", "shadow"])
def test_reads_a_bad_photo(how):
    from PIL import Image, ImageChops

    from billmil.reading.words import from_image

    paper = Image.open(SAMPLES / "bill-en.jpg").convert("RGB")
    if how == "upside down":
        photo = paper.rotate(180)
    elif how == "shadow":
        shade = Image.linear_gradient("L").rotate(90).resize(paper.size).point(lambda v: 90 + v * 165 // 255)
        photo = ImageChops.multiply(paper, Image.merge("RGB", [shade] * 3))
    else:
        w, h = paper.size
        photo = Image.new("RGB", (w + 200, h + 200), (45, 40, 38))
        turned = paper.convert("RGBA").transform((w + 200, h + 200), Image.Transform.QUAD, (-90, -60, -140, h + 100, w + 120, h + 130, w + 70, -80), Image.Resampling.BICUBIC)
        photo.paste(turned, (0, 0), turned)
    bill = parse(from_image(photo))
    assert (bill.bill_no, bill.total) == ("PT-1050", 1100000)
    assert [(x.quantity, x.price) for x in bill.lines] == [(100, 9000), (500, 400)]


def test_a_plain_scan_is_left_alone():
    from PIL import Image

    from billmil.reading.photo import even_light, find_paper

    scan = Image.new("RGB", (600, 800), "white")
    assert find_paper(scan) is None and even_light(scan) is scan


def test_the_network_corrects_tesseract():
    from billmil.reading.words import second_opinion

    look = lambda text, sure, read, conf, code="": second_opinion(Word(text, 0, 0, 9, 9, sure), read, conf, code, conf)  # noqa: E731
    assert look("GAR", 50, "৫৯২", 99).text == "৫৯২"
    assert look("the", 50, "7", 30).text == "the"  # not sure enough to turn a word into a number
    signed = look("৮১,২০০", 90, "৳১,২০০", 95)
    assert (signed.text, signed.other) == ("৳১,২০০", "")  # the 8 was a taka sign
    both = look("৪৮০", 90, "৪৬০", 80)
    assert (both.text, both.other) == ("৪৬০", "৪৮০")
    assert look("KP-৩৪০", 90, "-৩৮০", 90, "KP-৩৮০").confidence < 75  # they do not agree, so a person looks
    assert look("20-380", 90, "-380", 99, "PO-380").text == "PO-380"
    assert look("05/11/2026", 90, "06/11/2026", 60).other == "06/11/2026"


def test_the_network_reads_a_font_it_knows():
    from PIL import Image, ImageDraw, ImageFont

    from billmil.reading.numbers import LETTERS, read

    font = ImageFont.truetype(str(SAMPLES.parents[1] / "training" / "fonts" / "hind-siliguri-bengali-400.ttf"), 30)
    page = Image.new("L", (400, 80), 240)
    ImageDraw.Draw(page).text((20, 60), "৳১২৩৪৫", font=font, fill=20, anchor="ls")
    assert read(page, [ImageDraw.Draw(page).textbbox((20, 60), "৳১২৩৪৫", font=font, anchor="ls")], (LETTERS,))[0][0][0] == "৳১২৩৪৫"


def test_a_missing_date_comes_from_another_try_but_stays_marked():
    from billmil.reading import fill_in
    from billmil.reading.parse import ReadBill

    bill = ReadBill(total=500, doubt=["date"])
    fill_in(bill, [ReadBill(date="2026-05-01", total=900), ReadBill(date="2026-05-01")])
    assert (bill.date, bill.total, bill.doubt) == ("2026-05-01", 500, ["date"])


def test_a_misread_digit_is_repaired_and_doubted():
    bill = parse(page([(60, "Item"), (300, "Qty"), (400, "Price"), (500, "Amount")], [(60, "Thread"), (300, "20"), (400, "35"), (500, "720")], [(60, "Total"), (500, "720")]))
    assert (bill.lines[0].quantity, bill.lines[0].price, bill.lines[0].doubt) == (20, 3600, ["price"])


def test_a_shop_receipt_with_cash_change_and_rounding():
    rows = [[(60, "Padma"), (140, "Store"), (220, "Ltd")], [(60, "Soap"), (300, "2"), (400, "20.01"), (500, "40.02")], [(60, "Sub"), (100, "Total"), (500, "40.02")],
            [(60, "Rounding"), (500, "-0.02")], [(60, "TOTAL"), (500, "40.00")], [(60, "CASH"), (500, "50.00")], [(60, "CHANGE"), (500, "10.00")],
            [(60, "18-11-26"), (200, "13:50")], [(60, "Total"), (300, "37.70"), (400, "2.30")]]
    bill = parse(page(*rows))
    assert (bill.supplier, bill.date, bill.total) == ("Padma Store Ltd", "2026-11-18", 4000)


def test_cash_minus_change_corrects_a_misread_total():
    bill = parse(page([(60, "NET"), (100, "TOTAL"), (500, "1.40‖7.40")], [(60, "CASH"), (500, "10.00")], [(60, "CHANGE"), (500, "2.60")]))
    assert bill.total == 740 or "total" in bill.doubt


def test_an_item_may_have_tax_or_cash_in_its_name():
    bill = parse(page([(60, "Item"), (300, "Qty"), (400, "Price"), (500, "Amount")], [(60, "Tax"), (110, "stamp"), (300, "2"), (400, "500"), (500, "1000")],
                      [(60, "Cash"), (110, "box"), (300, "4"), (400, "250"), (500, "1000")], [(60, "Total"), (500, "2000")]))
    assert [(x.quantity, x.price) for x in bill.lines] == [(2, 50000), (4, 25000)] and "total" not in bill.doubt


def test_service_charge_is_not_change():
    bill = parse(page([(60, "Total"), (120, "Amount"), (500, "49.60")], [(60, "Serv"), (120, "Charge"), (500, "4.90")], [(60, "TOTAL"), (500, "57.80")]))
    assert bill.total == 5780


def test_what_contradicts_the_bill_is_marked():
    def bill(*rows):
        return parse([Word(w, 100 * i, 40 * y, 100 * i + 80, 40 * y + 20, 95) for y, row in enumerate(rows) for i, w in enumerate(row.split())])

    goods = ("Item Qty Price Amount", "Rope 2 50 100", "Total 100")
    assert "date" not in bill("Date 05/01/2026", *goods, "Due 05/02/2026").doubt
    assert "date" in bill("Date 05/01/2026", *goods, "Printed 07/01/2026").doubt
    assert "total" not in bill("Date 05/01/2026", *goods, "Cash 150", "Change 50").doubt
    assert "total" in bill("Date 05/01/2026", *goods, "Cash 150", "Change 48").doubt


def test_price_may_come_before_quantity():
    bill = parse(page([(60, "Item"), (300, "Rate"), (400, "Qty"), (500, "Amount")], [(60, "Zipper"), (300, "12"), (400, "75"), (500, "900")], [(60, "Total"), (500, "900")]))
    assert (bill.lines[0].quantity, bill.lines[0].price) == (75, 1200)
