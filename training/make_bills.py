"""Draws made-up supplier bills in Bangla and English, with the right answers.

Real bills are private and few, so training uses these. Every word is drawn on
its own, which gives its exact place and label. Layouts "D" and "E", the last four
suppliers and the last six items are kept for testing only, so a score on the test
set says how well reading works on bills that look new.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import groupby
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(__file__).resolve().parent / "fonts"
FAMILIES = ("hind-siliguri", "anek-bangla", "noto-sans-bengali")
TRAIN_LAYOUTS, TEST_LAYOUTS = ("A", "B", "C"), ("D", "E")

SUPPLIERS = [
    ("Padma Thread Traders", "পদ্মা থ্রেড ট্রেডার্স"), ("Karnaphuli Paper House", "কর্ণফুলী পেপার হাউস"),
    ("Meghna Packaging", "মেঘনা প্যাকেজিং"), ("Jamuna Transport", "যমুনা ট্রান্সপোর্ট"),
    ("Titas Chemicals", "তিতাস কেমিক্যালস"), ("Surma Electric", "সুরমা ইলেকট্রিক"),
    ("Rupsha Hardware", "রূপসা হার্ডওয়্যার"), ("Teesta Fabrics", "তিস্তা ফেব্রিক্স"),
    ("Shitalakshya Dyes", "শীতলক্ষ্যা ডাইস"), ("Gomti Food Supply", "গোমতী ফুড সাপ্লাই"),
    ("Halda Stationery", "হালদা স্টেশনারি"), ("Turag Machinery", "তুরাগ মেশিনারি"),
    ("Buriganga Metals", "বুড়িগঙ্গা মেটালস"), ("Kapotaksha Plastics", "কপোতাক্ষ প্লাস্টিক"),
    ("Madhumati Agro", "মধুমতি এগ্রো"), ("Brahmaputra Medical", "ব্রহ্মপুত্র মেডিকেল"),
]
ITEMS = [
    ("Sewing thread", "সেলাই সুতা", 85), ("Shirt buttons", "শার্টের বোতাম", 4), ("A4 paper", "কাগজ রিম", 520),
    ("Printer toner", "প্রিন্টার টোনার", 3400), ("Carton box", "কার্টন বক্স", 45), ("Packing tape", "প্যাকিং টেপ", 70),
    ("Pallet hire", "প্যালেট ভাড়া", 150), ("Fabric dye", "কাপড়ের রং", 410), ("LED light", "এলইডি লাইট", 1690),
    ("Cotton fabric", "সুতি কাপড়", 230), ("Zipper", "জিপার", 12), ("Steel rod", "স্টিল রড", 95),
    ("Cement bag", "সিমেন্ট বস্তা", 540), ("Hand gloves", "হাত মোজা", 35), ("Face mask", "মাস্ক", 6),
    ("Rice sack", "চালের বস্তা", 2900), ("Cooking oil", "রান্নার তেল", 185), ("Notebook", "খাতা", 60),
    ("Ball pen", "কলম", 10), ("Power cable", "বিদ্যুতের তার", 75), ("Ceiling fan", "সিলিং ফ্যান", 3100),
    ("Plastic chair", "প্লাস্টিক চেয়ার", 650), ("Water bottle", "পানির বোতল", 20), ("Sticker label", "স্টিকার লেবেল", 2),
]
W = {  # words for printed labels: (English choices, Bangla choices)
    "title": (("INVOICE", "BILL", "CASH MEMO"), ("বিল", "চালান", "ক্যাশ মেমো")),
    "bill_no": (("Bill No:", "Invoice No:", "Invoice #"), ("বিল নং:", "চালান নং:", "বিল নম্বর:")),
    "order_no": (("Order No:", "PO No:", "Purchase Order:"), ("অর্ডার নং:", "ক্রয় আদেশ নং:")),
    "date": (("Date:", "Bill Date:"), ("তারিখ:",)),
    "item": (("Item", "Description", "Particulars"), ("পণ্য", "বিবরণ")),
    "qty": (("Qty", "Quantity"), ("পরিমাণ", "সংখ্যা")),
    "price": (("Price", "Rate", "Unit price"), ("দাম", "দর")),
    "amount": (("Amount", "Total"), ("টাকা", "মূল্য")),
    "total": (("Total", "Grand Total", "Total Amount"), ("মোট", "সর্বমোট", "মোট টাকা")),
    "sub": (("Subtotal",), ("উপমোট",)),
    "vat": (("VAT", "VAT (15%)", "Tax"), ("ভ্যাট",)),
    "discount": (("Discount",), ("ছাড়",)),
    "thanks": (("Thank you for your business", "Goods once sold are not returned"),
               ("আমাদের সাথে থাকার জন্য ধন্যবাদ", "বিক্রীত মাল ফেরত হয় না")),
    "sign": (("Authorised signature",), ("অনুমোদিত স্বাক্ষর",)),
}
PLACES = [("Narayanganj", "নারায়ণগঞ্জ"), ("Chattogram", "চট্টগ্রাম"), ("Gazipur", "গাজীপুর"), ("Dhaka", "ঢাকা"),
          ("Khulna", "খুলনা"), ("Sylhet", "সিলেট")]
BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


@lru_cache(maxsize=None)
def _font(name: str, size: int):
    return ImageFont.truetype(str(FONTS / name), size)


@dataclass
class Word:
    text: str
    box: tuple[float, float, float, float]
    label: str = "O"


@dataclass
class Drawn:
    image: Image.Image
    words: list[Word]
    truth: dict = field(default_factory=dict)


class Page:
    def __init__(self, rng: random.Random, lang: str, width: int, height: int):
        self.rng, self.lang, self.words = rng, lang, []
        self.image = Image.new("RGB", (width, height), tuple(rng.randint(244, 255) for _ in range(3)))
        self.draw = ImageDraw.Draw(self.image)
        self.family, self.ink = rng.choice(FAMILIES), (rng.randint(0, 50),) * 3
        self.bn_digits = lang == "bn" and rng.random() < 0.7

    def runs(self, word: str, size: int, bold: bool):
        """Splits a word by script, because each font file covers only one."""
        for bengali, part in groupby(word, lambda c: "\u0980" <= c <= "\u09ff"):
            script = "bengali" if bengali else "latin"
            yield "".join(part), _font(f"{self.family}-{script}-{700 if bold else 400}.ttf", size)

    def width(self, text: str, size: int, bold=False) -> float:
        words = text.split()
        return (sum(f.getlength(r) for w in words for r, f in self.runs(w, size, bold))
                + size * 0.28 * (len(words) - 1))

    def text(self, x, y, text, size=24, label="O", bold=False, right=False, centre=False) -> float:
        """Draws text with its baseline at y. Returns where it ends."""
        if self.bn_digits:
            text = text.translate(BN)
        total = self.width(text, size, bold)
        x = x - total if right else x - total / 2 if centre else x
        for w in text.split():
            boxes = []
            for run, f in self.runs(w, size, bold):
                self.draw.text((x, y), run, font=f, fill=self.ink, anchor="ls")
                boxes.append(self.draw.textbbox((x, y), run, font=f, anchor="ls"))
                x += f.getlength(run)
            xs0, ys0, xs1, ys1 = zip(*boxes)
            self.words.append(Word(w, (min(xs0), min(ys0), max(xs1), max(ys1)), label))
            x += size * 0.28
        return x

    def say(self, key: str) -> str:
        return self.rng.choice(W[key][self.lang == "bn"])

    def line(self, y, x0=60, x1=None):
        self.draw.line((x0, y, x1 or self.image.width - 60, y), fill=self.ink, width=2)


def money(n: int, rng: random.Random, style: int) -> str:
    return f"{n:,}.00" if style == 0 else f"{n:,}" if style == 1 else f"{n}/-" if style == 2 else str(n)


def facts(rng: random.Random, test: bool) -> dict:
    s = rng.choice(SUPPLIERS[12:] if test else SUPPLIERS[:12])
    pool = ITEMS[18:] if test else ITEMS[:18]
    lines = []
    for en, bn, price in rng.sample(pool, rng.randint(1, 5)):
        q = rng.choice([1, 2, 5, 8, 10, 12, 20, 25, 30, 40, 50, 60, 75, 100, 120, 200, 250, 500])
        p = max(1, round(price * rng.uniform(0.8, 1.2)))
        if rng.random() < 0.08:
            q, p = q + 0.5, 2 * p  # goods sold by weight or length
        lines.append({"name": (en, bn), "quantity": q, "price": p, "amount": round(q * p)})
    d = (2026, rng.randint(1, 12), rng.randint(1, 28))
    prefix = "".join(rng.sample("ABCDEFGHJKLMNPRSTUVW", 2))
    goods = sum(x["amount"] for x in lines)
    discount = round(goods * rng.choice([0.02, 0.05])) if rng.random() < 0.12 else 0
    tax = round((goods - discount) * rng.choice([0.05, 0.075, 0.15])) if rng.random() < 0.3 else 0
    return {"supplier": s, "place": rng.choice(PLACES), "bill_no": f"{prefix}-{rng.randint(10, 9999)}",
            "order_no": f"PO-{rng.randint(100, 999)}", "date": d, "lines": lines,
            "goods": goods, "discount": discount, "tax": tax, "total": goods - discount + tax}


def date_text(d, rng) -> str:
    y, m, day = d
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return rng.choice([f"{day:02d}/{m:02d}/{y}", f"{day:02d}-{m:02d}-{y}", f"{y}-{m:02d}-{day:02d}", f"{day} {months[m - 1]} {y}"])


def random_layout(pg: Page, f: dict, k: int, dt: str, cash, pair, extras: list, rng: random.Random) -> float:
    """A new arrangement every time, for training only.

    It never numbers the lines and never puts the quantity first, because those are
    what the test layouts "D" and "E" look like.
    """
    left = rng.randint(50, 180)
    right = 1000 - rng.randint(50, 180)
    middle, y = (left + right) / 2, rng.randint(70, 100)
    side = rng.choice(["left", "centre", "right"])
    x = {"left": left, "centre": middle, "right": right}[side]
    put = {"centre": side == "centre", "right": side == "right"}
    big = rng.randint(30, 42)
    if rng.random() < 0.3:  # the title may come before the name
        pg.text(x, y, pg.say("title"), 26, bold=True, **put)
        y += 50
        pg.text(x, y, f["supplier"][k], big, "SUPPLIER", bold=True, **put)
    else:
        pg.text(x, y, f["supplier"][k], big, "SUPPLIER", bold=True, **put)
        if rng.random() < 0.7:
            y += 46
            pg.text(x, y, pg.say("title"), 26, bold=True, **put)
    if rng.random() < 0.8:
        y += 34
        pg.text(x, y, f["place"][k], 21, **put)
    meta = [("bill_no", f["bill_no"], "BILL_NO"), ("order_no", f["order_no"], "ORDER_NO"), ("date", dt, "DATE")]
    rng.shuffle(meta)
    y += rng.randint(50, 70)
    two, row = rng.random() < 0.6, 0
    for n, (key, value, label) in enumerate(meta):
        pair(right if two and n % 2 else left, y + row * 40, key, value, label, right=bool(two and n % 2))
        row += not two or n % 2
    y += (row + 1) * 40 + rng.randint(5, 25)
    wide = right - left
    second, third = right - wide * rng.uniform(0.36, 0.44), right - wide * rng.uniform(0.18, 0.24)
    order = [("quantity", "qty", "QTY"), ("price", "price", "PRICE")]
    if rng.random() < 0.4:
        order.reverse()
    size = rng.choice([22, 24, 26])
    if rng.random() < 0.75:
        pg.text(left, y, pg.say("item"), size, bold=True)
        for at, (_, key, _) in zip((second, third), order):
            pg.text(at, y, pg.say(key), size, bold=True, right=True)
        pg.text(right, y, pg.say("amount"), size, bold=True, right=True)
    if rng.random() < 0.7:
        pg.line(y + 14, left, right)
    step = rng.randint(46, 66)
    for x in f["lines"]:
        y += step
        pg.text(left, y, x["name"][k], size, "ITEM")
        for at, (name, _, label) in zip((second, third), order):
            pg.text(at, y, str(x["quantity"]) if name == "quantity" else cash(x["price"]), size, label, right=True)
        pg.text(right, y, cash(x["amount"]), size, "AMOUNT", right=True)
    if rng.random() < 0.7:
        pg.line(y + 20, left, right)
    y += rng.randint(56, 76)
    apart = rng.random() < 0.4  # labels at the left edge or next to the amounts
    for key, amount in [*extras, ("total", None)]:
        last, bold = amount is None, amount is None and rng.random() < 0.7
        pg.text(left if apart else third, y, pg.say(key), size + 3 * last, bold=bold, right=not apart)
        pg.text(right, y, cash(f["total"] if last else amount), size + 3 * last, "TOTAL" if last else "O", bold=bold, right=True)
        y += 46
    return y - 46


def draw_bill(f: dict, layout: str, lang: str, rng: random.Random) -> Drawn:
    k = int(lang == "bn")
    pg = Page(rng, lang, 1000, 620 + 74 * len(f["lines"]) + 46 * 3 * bool(f.get("tax") or f.get("discount")))
    style, taka = rng.randrange(4), rng.random() < 0.3
    cash = lambda n: ("৳" if taka else "") + money(n, rng, style)  # noqa: E731
    extras = [(k, f[k2]) for k, k2 in (("sub", "goods"), ("discount", "discount"), ("vat", "tax")) if f.get(k2) and (f.get("tax") or f.get("discount"))]
    dt = date_text(f["date"], rng)
    if k:
        dt = dt if dt[-3:].isdigit() and not any(c.isalpha() for c in dt) else f"{f['date'][2]:02d}/{f['date'][1]:02d}/{f['date'][0]}"

    def pair(x, y, key, value, label, right=False):
        text = pg.say(key)
        if right:
            start = x - pg.width(value.translate(BN) if pg.bn_digits else value, 24) - 12 - pg.width(text, 24)
            end = pg.text(start, y, text, 24)
        else:
            end = pg.text(x, y, text, 24)
        pg.text(end + 5, y, value, 24, label)

    if layout == "R":
        y = random_layout(pg, f, k, dt, cash, pair, extras, rng)
    elif layout in "ABD":
        if layout == "A":
            pg.text(60, 90, f["supplier"][k], 38, "SUPPLIER", bold=True)
            pg.text(60, 128, f["place"][k], 22)
            pg.text(940, 90, pg.say("title"), 34, bold=True, right=True)
            pair(940, 170, "bill_no", f["bill_no"], "BILL_NO", right=True)
            pair(940, 208, "date", dt, "DATE", right=True)
            pair(60, 208, "order_no", f["order_no"], "ORDER_NO")
            y, cols = 280, (60, 600, 760, 940)
        elif layout == "B":
            pg.text(500, 80, f["supplier"][k], 40, "SUPPLIER", bold=True, centre=True)
            pg.text(500, 116, f["place"][k], 22, centre=True)
            pg.text(500, 164, pg.say("title"), 28, bold=True, centre=True)
            pair(60, 220, "bill_no", f["bill_no"], "BILL_NO")
            pair(940, 220, "date", dt, "DATE", right=True)
            pair(60, 258, "order_no", f["order_no"], "ORDER_NO")
            y, cols = 320, (60, 560, 740, 940)
        else:
            pg.text(60, 80, pg.say("title"), 34, bold=True)
            pair(60, 130, "date", dt, "DATE")
            pair(500, 130, "bill_no", f["bill_no"], "BILL_NO")
            pair(60, 170, "order_no", f["order_no"], "ORDER_NO")
            pg.text(60, 226, f["supplier"][k], 32, "SUPPLIER", bold=True)
            pg.text(60, 260, f["place"][k], 20)
            y, cols = 320, (120, 580, 760, 940)
            pg.text(60, y, "ক্রম" if k else "Sl", 24, bold=True)
        pg.text(cols[0], y, pg.say("item"), 24, bold=True)
        for c, key in zip(cols[1:], ("qty", "price", "amount")):
            pg.text(c, y, pg.say(key), 24, bold=True, right=True)
        pg.line(y + 14)
        for n, x in enumerate(f["lines"], 1):
            y += 62
            if layout == "D":
                pg.text(60, y, str(n), 24)
            pg.text(cols[0], y, x["name"][k], 25, "ITEM")
            pg.text(cols[1], y, str(x["quantity"]), 25, "QTY", right=True)
            pg.text(cols[2], y, cash(x["price"]), 25, "PRICE", right=True)
            pg.text(cols[3], y, cash(x["amount"]), 25, "AMOUNT", right=True)
        pg.line(y + 20)
        y += 72
        if not extras and layout == "B" and rng.random() < 0.5:
            extras = [("sub", f["total"])]
        for key, amount in extras:
            pg.text(740, y, pg.say(key), 24, right=True)
            pg.text(940, y, cash(amount), 24, right=True)
            y += 46
        pg.text(740, y, pg.say("total"), 29, bold=True, right=True)
        pg.text(940, y, cash(f["total"]), 29, "TOTAL", bold=True, right=True)
    else:
        pg.text(500, 80, f["supplier"][k], 36, "SUPPLIER", bold=True, centre=True)
        pg.text(500, 114, f["place"][k], 22, centre=True)
        pair(200, 172, "bill_no", f["bill_no"], "BILL_NO")
        pair(200, 210, "order_no", f["order_no"], "ORDER_NO")
        pair(200, 248, "date", dt, "DATE")
        y = 268
        pg.line(y, 200, 800)
        for x in f["lines"]:
            y += 50
            if layout == "C":
                pg.text(200, y, x["name"][k], 25, "ITEM")
                y += 34
                end = pg.text(230, y, str(x["quantity"]), 24, "QTY")
                end = pg.text(end, y, "x", 24)
                pg.text(end, y, cash(x["price"]), 24, "PRICE")
                pg.text(800, y, cash(x["amount"]), 24, "AMOUNT", right=True)
            else:
                pg.text(200, y, str(x["quantity"]), 24, "QTY")
                pg.text(280, y, x["name"][k], 24, "ITEM")
                pg.text(640, y, cash(x["price"]), 24, "PRICE", right=True)
                pg.text(800, y, cash(x["amount"]), 24, "AMOUNT", right=True)
        pg.line(y + 20, 200, 800)
        y += 70
        for key, amount in extras:
            pg.text(200, y, pg.say(key), 24)
            pg.text(800, y, cash(amount), 24, right=True)
            y += 44
        pg.text(200, y, pg.say("total"), 28, bold=True)
        pg.text(800, y, cash(f["total"]), 28, "TOTAL", bold=True, right=True)
    pg.text(60, y + 90, pg.say("thanks"), 20)
    if rng.random() < 0.5:
        pg.text(940, y + 130, pg.say("sign"), 20, right=True)

    truth = {"supplier": f["supplier"][k], "bill_no": f["bill_no"], "order_no": f["order_no"],
             "tax": str(f.get("tax", 0)), "discount": str(f.get("discount", 0)),
             "date": "{:04d}-{:02d}-{:02d}".format(*f["date"]), "total": str(f["total"]),
             "lines": [{"item": x["name"][k], "quantity": x["quantity"], "price": str(x["price"]),
                        "amount": str(x["amount"])} for x in f["lines"]], "lang": lang, "layout": layout}
    return Drawn(pg.image, pg.words, truth)


def photograph(d: Drawn, rng: random.Random) -> Image.Image:
    """Makes a clean page look like a phone photo: slightly turned, soft and noisy."""
    img = d.image.rotate(rng.uniform(-0.8, 0.8), resample=Image.Resampling.BICUBIC, fillcolor=(235, 235, 235))
    if rng.random() < 0.6:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.1)))
    shade = rng.uniform(0.75, 1.0)
    noise = Image.effect_noise(img.size, rng.uniform(4, 16)).convert("RGB")
    return Image.blend(img.point(lambda v: int(v * shade)), noise, rng.uniform(0.02, 0.10))


def badly_photographed(d: Drawn, rng: random.Random) -> Image.Image:
    """Tilted up to 10 degrees, seen from an angle, sometimes dark, on its side or upside down."""
    img = photograph(d, rng)
    w, h = img.size
    table = tuple(rng.randint(60, 140) for _ in range(3))
    big = Image.new("RGB", (int(w * 1.16), int(h * 1.16)), table)
    big.paste(img, (int(w * 0.08), int(h * 0.08)))
    w, h = big.size
    lean = [rng.uniform(0, 0.05) for _ in range(4)]
    big = big.transform((w, h), Image.Transform.QUAD, (lean[0] * w, lean[1] * h, 0, h * (1 - lean[2]), w * (1 - lean[3]), h, w, 0),
                        resample=Image.Resampling.BICUBIC, fillcolor=table)
    big = big.rotate(rng.uniform(-10, 10), expand=True, resample=Image.Resampling.BICUBIC, fillcolor=table)
    if rng.random() < 0.3:
        shade = rng.uniform(0.35, 0.6)
        big = big.point(lambda v: int(v * shade))
    return big.rotate(rng.choice([0, 0, 0, 90, 180, 270]), expand=True)


def use_fonts(folder: Path) -> None:
    """Draws the next bills with other fonts: files named <family>-<bengali|latin>-<400|700>.ttf."""
    global FONTS, FAMILIES
    FONTS, FAMILIES = folder, tuple(sorted({p.name.rsplit("-", 2)[0] for p in folder.glob("*.ttf")}))
    _font.cache_clear()


def bill(seed: int, test: bool | str) -> Drawn:
    """test: True for the test layouts, False for the three training layouts, "R" for a new training layout each time."""
    rng = random.Random(f"{'varied' if test == 'R' else 'test' if test else 'train'}-{seed}")
    d = draw_bill(facts(rng, test is True), "R" if test == "R" else rng.choice(TEST_LAYOUTS if test else TRAIN_LAYOUTS), rng.choice(("en", "bn")), rng)
    d.image = photograph(d, rng)
    return d
