"""Draws the two made-up bill photos that the demo offers under "Use my own bill"."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from training.make_bills import draw_bill, photograph  # noqa: E402

BILLS = {
    # the price of thread is higher than on order PO-311
    "en": ("A", {"supplier": ("Padma Thread Traders", ""), "place": ("Narayanganj", ""), "bill_no": "PT-1050", "order_no": "PO-311",
                 "date": (2026, 12, 23), "lines": [("Sewing thread", 100, 90), ("Shirt buttons", 500, 4)]}),
    # one toner more than what arrived for order PO-318
    "bn": ("B", {"supplier": ("", "কর্ণফুলী পেপার হাউস"), "place": ("", "চট্টগ্রাম"), "bill_no": "KP-380", "order_no": "PO-318",
                 "date": (2026, 12, 22), "lines": [("কাগজ রিম", 40, 520), ("প্রিন্টার টোনার", 3, 3400)]}),
}

if __name__ == "__main__":
    for lang, (layout, f) in BILLS.items():
        rng = random.Random(11)
        f["lines"] = [{"name": (n, n), "quantity": q, "price": p, "amount": q * p} for n, q, p in f["lines"]]
        f["total"] = sum(x["amount"] for x in f["lines"])
        image = photograph(draw_bill(f, layout, lang, rng), rng)
        out = ROOT / "demo" / "samples" / f"bill-{lang}.jpg"
        image.save(out, quality=72)
        print(out.name, image.size, out.stat().st_size)
