"""Finds the supplier, numbers, items and prices among the words of a bill.

These are plain rules. They are the baseline that the trained model has to beat
(see training/). demo/reader.js is the same code for the browser, and a test
checks that both give the same answer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .words import Word

DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
LABELS = {
    "bill_no": ["bill", "invoice", "memo", "বিল", "চালান", "মেমো", "ইনভয়েস"],
    "order_no": ["order", "po", "purchase", "অর্ডার", "আদেশ"],
    "date": ["date", "dated", "তারিখ"],
    "total": ["total", "মোট", "সর্বমোট"],
    "vat": ["vat", "tax", "ভ্যাট", "কর"],
    "discount": ["discount", "ছাড়"],
    "qty_column": ["qty", "quantity", "পরিমাণ", "সংখ্যা"],
    "price_column": ["price", "rate", "দাম", "দর"],
    "part": ["subtotal", "sub", "উপমোট", "vat", "tax", "ভ্যাট", "কর", "discount", "ছাড়"],
    "title": ["invoice", "bill", "memo", "cash", "receipt", "বিল", "চালান", "ক্যাশ", "মেমো", "রসিদ"],
    "header": ["item", "description", "particulars", "qty", "quantity", "price", "rate", "unit", "amount", "total", "sl",
               "পণ্য", "বিবরণ", "পরিমাণ", "সংখ্যা", "দাম", "দর", "টাকা", "মূল্য", "ক্রম"],
}
LOOKALIKE = str.maketrans("8Gb9", "4587")  # Latin shapes read for the Bangla digits ৪ ৫ ৮ ৭
OTHERWAY = str.maketrans("৪৭", "89")  # and the other way round, on a bill with Latin digits
OR = "‖"  # between two readings of the same number
SURE = 75  # OCR confidence below this means a person must look
MONEY = re.compile(r"^\d[\d,]*(\.\d{1,2})?$")
DATE = [re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)"),
        re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?!\d)")]
DATE_WORDS = re.compile(r"(?<!\d)(\d{1,2}) ([a-z]{3})[a-z]* (\d{4})(?!\d)")


@dataclass
class ReadLine:
    item: str
    quantity: int | float  # 12.5 kg is possible
    price: int  # money is in paisa (1/100 taka) here, so it is always a whole number
    amount: int
    doubt: list[str] = field(default_factory=list)


@dataclass
class ReadBill:
    supplier: str = ""
    bill_no: str = ""
    order_no: str = ""
    date: str = ""
    total: int | None = None
    tax: int = 0
    discount: int = 0
    lines: list[ReadLine] = field(default_factory=list)
    doubt: list[str] = field(default_factory=list)  # fields a person must look at


def plain(text: str) -> str:
    """Lower case, Latin digits, no punctuation at the ends."""
    return text.translate(DIGITS).lower().strip(" .:;,#|-_()[]*'\"")


def distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def is_label(text: str, kind: str) -> bool:
    """True when a word is one of the labels, allowing one wrong letter in five."""
    t = plain(text)
    return any(t == w or (len(w) >= 5 and distance(t, w) <= len(w) // 5) for w in LABELS[kind])


def money(text: str) -> int | None:
    """'৳1,700.00', '1700/-' and '১,৭০০' are all 170000 paisa."""
    t = text.partition(OR)[0].translate(DIGITS).strip(" :;|")
    t = re.sub(r"^8?[টঠ৳](?=\d)", "", t)  # shapes that OCR gives for the taka sign
    t = re.sub(r"^(tk\.?|bdt|[xbv]|[^\w.])+", "", t, flags=re.IGNORECASE)
    t = re.sub(r"(/-|/|=|-)+$", "", t)
    if sum(c.isdigit() for c in t) * 2 >= len(t) > 0:
        t = t.replace("O", "0").replace("o", "0").replace("l", "1")
    if not MONEY.match(t):
        return None
    whole, _, cents = t.replace(",", "").partition(".")
    return int(whole) * 100 + int((cents + "00")[:2]) if len(whole) <= 10 else None


def choices(text: str) -> list[int]:
    """What a number may really be, best guess first.

    OCR often reads the taka sign as a 5, 6 or 8 in front of the number, and mixes
    up Bangla and Latin digits that look alike. Another value is only used when
    the sums on the bill prove it.
    """
    text, _, other_text = text.partition(OR)
    found = [money(text)]
    if other_text and money(other_text) is not None:
        found += choices(other_text)
    if re.search(r"[0-9A-Za-z]", text) and (other := money(text.translate(LOOKALIKE))) is not None:
        found.append(other)
    if re.search(r"[0-9]", text) and (other := money(text.translate(OTHERWAY))) is not None:
        found.append(other)
    if "০৪" in text and (other := money(text.replace("০৪", "৫"))) is not None:  # ৫ is often cut into two digits
        found.append(other)
    found += [short for v in found if (short := without_sign(v)) is not None]
    return list(dict.fromkeys(found))


def readings(w: Word) -> str:
    return f"{w.text}{OR}{w.other}" if w.other else w.text


def without_sign(v: int) -> int | None:
    """8500 -> 500, for when the 8 was a taka sign."""
    digits = str(v // 100)
    if len(digits) > 1 and digits[0] in "568" and digits[1] != "0":
        return int(digits[1:]) * 100 + v % 100
    return None


def rows_of(words: list[Word]) -> list[list[Word]]:
    """Groups words into lines of text, even if the photo is slightly turned."""
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.y0 + w.y1, w.x0)):
        middle, height = (w.y0 + w.y1) / 2, w.y1 - w.y0
        best = None
        for row in rows[-4:]:
            near = min(row, key=lambda o: abs((o.x0 + o.x1) - (w.x0 + w.x1)))
            gap = abs((near.y0 + near.y1) / 2 - middle)
            if gap < 0.55 * max(height, near.y1 - near.y0) and (best is None or gap < best[0]):
                best = (gap, row)
        if best:
            best[1].append(w)
        else:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w.x0)
    return rows


def find_date(text: str) -> str:
    t = plain(text)
    y = m = d = 0
    if hit := DATE[0].search(t):
        y, m, d = map(int, hit.groups())
    elif hit := DATE[1].search(t):
        d, m, y = map(int, hit.groups())
    elif (hit := DATE_WORDS.search(t)) and hit.group(2) in MONTHS:
        d, m, y = int(hit.group(1)), MONTHS.index(hit.group(2)) + 1, int(hit.group(3))
    return f"{y:04d}-{m:02d}-{d:02d}" if 1 <= m <= 12 and 1 <= d <= 31 else ""


def has(row: list[Word], kind: str) -> bool:
    """True when the row holds one of the labels, also inside 'VAT(15%):'."""
    return any(is_label(part, kind) for w in row for part in re.split(r"[^\w\u0980-\u09ff]+", w.text) if part)


def value_after(row: list[Word], kind: str) -> tuple[str, bool]:
    """The first word with a digit in it shortly after a label, and whether OCR was sure of it."""
    for i, w in enumerate(row):
        if is_label(w.text, kind):
            for v in row[i + 1:i + 5]:
                if v.text.endswith(":"):  # a misread "No:"
                    continue
                t = v.text.translate(DIGITS).strip(" .:;,#|")
                if re.search(r"\d", t) and not find_date(t):
                    # ৫ and ৭ look alike in a photo, and no sum can prove a bill number
                    bangla = v.confidence < 100 and re.search("[০-৯]", v.text)
                    return t.upper(), v.confidence >= SURE and not bangla
    return "", False


def split_times(words: list[Word]) -> list[Word]:
    """'12x75' is a quantity and a price that were printed close together."""
    out = []
    for w in words:
        if w.other and money(w.text) is None and money(w.other) is not None:  # "3.400", and the second look says 3,400
            w = replace(w, text=w.other, other="")
        if hit := re.match(r"^(\d+)[xX×%](৳?[\d,.]*(?:/-)?)$", w.text.translate(DIGITS)):
            cut = w.x0 + (w.x1 - w.x0) * (len(hit.group(1)) + 0.5) / len(w.text)
            out.append(replace(w, text=hit.group(1), x1=cut, other=""))
            if hit.group(2):
                out.append(replace(w, text=hit.group(2), x0=cut + 1, other=""))
        else:
            out.append(w)
    return out


def parse(words: list[Word]) -> ReadBill:
    rows = rows_of(split_times(words))
    bill = ReadBill()
    header = next((i for i, r in enumerate(rows)
                   if sum(is_label(w.text, "header") for w in r) >= (3 if any(money(w.text) for w in r) else 2)), None)
    last_fact = -1
    for i, row in enumerate(rows):
        if header is not None and i >= header:
            break
        text = " ".join(w.text for w in row)
        found = False
        if not bill.date and (d := find_date(text)):
            bill.date, found = d, True
        for name in ("order_no", "bill_no"):
            value, sure = value_after(row, name)
            if value and not getattr(bill, name) and value != bill.order_no:
                setattr(bill, name, value)
                found = True
                if not sure or re.search(r"[^A-Z0-9/-]", value) or not re.search(r"[A-Z]", value):
                    bill.doubt.append(name)
        if found:
            last_fact = i
    _codes_without_label(bill, rows[:header if header is not None else last_fact + 2])
    start = header + 1 if header is not None else last_fact + 1
    bill.supplier = _supplier(rows[:header if header is not None else max(start, 3)])

    end, totals, extras = len(rows), [], {"vat": None, "discount": None}
    for i in range(start, len(rows)):
        amounts = [readings(w) for w in rows[i] if money(w.text) is not None]
        part = has(rows[i], "part")
        if part or (amounts and has(rows[i], "total")):
            end = min(end, i)
        if not amounts:
            continue
        if not part and has(rows[i], "total"):
            totals.append(amounts[-1])
        for kind in extras:
            if extras[kind] is None and has(rows[i], kind) and not has(rows[i], "total"):
                extras[kind] = amounts[-1]

    table = _table(rows[start:end])
    swapped = _price_first(rows[header] if header is not None else [], rows[start:end])
    if swapped:
        table = [(item, [*t[:-3], t[-2], t[-3], t[-1]] if len(t) >= 3 else t) for item, t in table]
    bill.lines, signs = _solve(table)
    if swapped is None:  # 20 × 35 and 35 × 20 give the same amount, so a person must say which one is the price
        for x, (_, numbers) in zip(bill.lines, table):
            if len(numbers) >= 3 and x.quantity * 100 != x.price:
                x.doubt += [name for name in ("quantity", "price") if name not in x.doubt]
    if not _total(bill, totals, extras, signs):
        bill.doubt.append("total")
    for name in ("supplier", "bill_no", "date"):
        if not getattr(bill, name):
            bill.doubt.append(name)
    return bill


def _codes_without_label(bill: ReadBill, rows: list[list[Word]]) -> None:
    """When OCR could not read 'Order No', a number like PO-318 still tells what it is. A person must look."""
    for w in (w for row in rows for w in row):
        code = w.text.translate(DIGITS).strip(" .:;,#|").upper()
        if re.fullmatch(r"[A-Z]{2,4}-\d{2,8}", code) and code not in (bill.bill_no, bill.order_no):
            name = "order_no" if code.startswith("PO-") else "bill_no"
            if not getattr(bill, name):
                setattr(bill, name, code)
                bill.doubt.append(name)


def _total(bill: ReadBill, totals: list[str], extras: dict, signs: bool) -> bool:
    """Goods + VAT - discount must give the printed total. Returns False when a person must look."""
    read = _sign_first if signs else choices
    taxes, discounts = ([0] if extras[k] is None else read(extras[k]) for k in ("vat", "discount"))
    goods = sum(x.amount for x in bill.lines)
    for n, text in enumerate(reversed(totals)):
        for total in read(text):
            for tax in taxes:
                for discount in discounts:
                    if total == goods + tax - discount:
                        bill.total, bill.tax, bill.discount = total, tax, discount
                        # an earlier total fits, but the last one does not: something between them was missed
                        return n == 0 and total > 0
    bill.total = read(totals[-1])[0] if totals else None
    bill.tax, bill.discount = taxes[0], discounts[0]
    return False


def _supplier(rows: list[list[Word]]) -> str:
    """The largest text above the table that is not a title or a number."""
    best, size = "", 0.0
    for row in rows:
        if any(re.search(r"\d", w.text.translate(DIGITS)) for w in row):
            continue
        name = [w for w in row if not is_label(w.text, "title")]
        if not name:
            continue
        height = sum(w.y1 - w.y0 for w in name) / len(name)
        if height > size * 1.05 and sum(len(plain(w.text)) for w in name) >= 3:
            best, size = " ".join(w.text for w in name), height
    return best


def _price_first(header: list[Word], rows: list[list[Word]]) -> bool | None:
    """Some bills print the price before the quantity. None means that nothing on the bill tells which comes first."""
    qty, price = (next((w for w in header if is_label(w.text, k)), None) for k in ("qty_column", "price_column"))
    if qty and price:
        return price.x0 < qty.x0
    marked = lambda w: bool(re.search(r"৳|/-|\.\d\d$", w.text.translate(DIGITS)))  # noqa: E731
    votes = []
    for row in rows:
        places = [i for i, w in enumerate(row) if money(w.text) is not None][-3:]
        if len(places) < 3:
            continue
        a, b = row[places[0]], row[places[1]]
        if b.x0 - a.x1 < 1.5 or any(re.fullmatch(r"[xX×%]", w.text) or len(plain(w.text)) > 1 for w in row[places[0] + 1:places[1]]):
            votes.append(False)  # "20 x 35", or the name of the item stands between them
        elif marked(a) != marked(b):
            votes.append(marked(a))
        elif label := qty or price:
            near_a = abs(a.x1 - label.x1) < abs(b.x1 - label.x1)
            votes.append(near_a == (label is price))
    return votes.count(True) > votes.count(False) if votes else None


def _table(rows: list[list[Word]]) -> list[tuple[str, list[str]]]:
    """(item name, numbers as text) for each line of the bill."""
    out, name = [], ""
    for row in rows:
        numbers = [readings(w) for w in row if money(w.text) is not None]
        words = [w.text for w in row if money(w.text) is None and len(plain(w.text)) > 1]
        if len(numbers) >= 2:
            out.append((" ".join(words) or name, numbers))
            name = ""
        elif words:
            name = " ".join(words)
    return out


def _solve(table: list[tuple[str, list[str]]]) -> tuple[list[ReadLine], bool]:
    """Decides which number is the quantity, price and amount: quantity × price = amount."""
    solved = [_line(item, [choices(t) for t in texts]) for item, texts in table]
    # One proven taka sign means the other prices on this bill have one too.
    signs = any(line and used_sign for line, used_sign in solved)
    if signs:
        first = [[choices(texts[0])] + [_sign_first(t) for t in texts[1:]] for _, texts in table]
        solved = [_line(item, options, True) for (item, _), options in zip(table, first)]
    lines = []
    for (item, texts), (line, _) in zip(table, solved):
        if line is None:
            options = [_sign_first(t) if signs else choices(t) for t in texts]
            price, amount = options[-2][0], options[-1][0]
            if len(texts) >= 3 and (near := _nearest(choices(texts[-3]), options[-2], options[-1])):
                lines.append(ReadLine(item, *near))
                continue
            fits = [(amount // price, price, amount) for price in options[-2] for amount in options[-1]
                    if price and amount % price == 0 and 0 < amount // price <= 10_000]
            if fits:  # the quantity was misread or missing, but the other two agree
                line = ReadLine(item, *fits[0], ["quantity"])
            else:
                quantity = choices(texts[-3])[0] // 100 if len(texts) >= 3 else 1
                line = ReadLine(item, quantity or 1, price, amount, ["quantity", "price", "amount"])
        lines.append(line)
    return lines, signs


def _nearest(quantities: list[int], prices: list[int], amounts: list[int]) -> tuple | None:
    """One of the three numbers was misread. Finds the one that needs the fewest changed digits to make the sum right."""
    best = None
    for q in quantities:
        for p in prices:
            for a in amounts:
                for name, read, right in (
                    ("quantity", q, a * 100 / p if p else 0), ("price", p, a * 100 / q if q else 0), ("amount", a, q * p / 100)):
                    if right < 1 or right != int(right) or (name != "amount" and int(right) % (50 if name == "quantity" else 100)):
                        continue
                    cost = distance(str(read), str(int(right))), {"price": 0, "quantity": 1, "amount": 2}[name]
                    if cost[0] <= 1 and (best is None or cost < best[0]):
                        fixed = {"quantity": q, "price": p, "amount": a, name: int(right)}
                        best = (cost, fixed, name)
    if best is None:
        return None
    _, v, name = best
    q = v["quantity"]
    return q // 100 if q % 100 == 0 else q / 100, v["price"], v["amount"], [name]


def _sign_first(text: str) -> list[int]:
    values = choices(text)
    short = [s for v in values if (s := without_sign(v)) is not None]
    return list(dict.fromkeys(short + values))


def _line(item: str, options: list[list[int]], signs: bool = False) -> tuple[ReadLine | None, bool]:
    """Fewest corrections first, then the numbers closest to the amount.

    When other readings of the same numbers also fit, a person must look: 100 × 82 = 8,200
    is right, but so is 100 × 2 = 200 if each 8 was a taka sign.
    """
    best, fits = None, {}
    for j in range(len(options) - 2, 0, -1):
        for i in range(j - 1, -1, -1):
            for a, amount in enumerate(options[-1]):
                for p, price in enumerate(options[j]):
                    for q, quantity in enumerate(options[i]):
                        if quantity and price and (quantity * price * 2 + 100) // 200 == amount:
                            cost = (a + p + q, -j, -i)
                            fits.setdefault((j, i), set()).add((quantity, price, amount))
                            if best is None or cost < best[0]:
                                sign = any(v in map(without_sign, o) for v, o in ((amount, options[-1]), (price, options[j])))
                                best = (cost, (quantity, price, amount), sign, (j, i))
    if best is None:
        return None, False
    _, (quantity, price, amount), sign, place = best
    others = fits[place] - {(quantity, price, amount)}
    if signs:  # the signs are proven, so readings that keep them are not a real choice
        others = {o for o in others if (without_sign(o[1]), without_sign(o[2])) != (price, amount)}
    line = ReadLine(item, quantity // 100 if quantity % 100 == 0 else quantity / 100, price, amount, ["price"] if others else [])
    return line, sign
