import io
import shutil
from pathlib import Path

import pytest

from billmil.reading.parse import parse
from billmil.reading.words import CannotRead, from_file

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
