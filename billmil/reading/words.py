"""Turns a photo or PDF into words with their places on the page."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, replace

# How Tesseract is asked to read: its page mode, a little blur that joins the dots of cheap printers, and the width in
# pixels to which small photos are enlarged. The later ones are used when the first gives no date or no total.
TRIES = ((6, 0.8, 1400), (4, 0.8, 1400), (6, 0.0, 1000))
MAX_PAGES = 5
MAX_PIXELS = 40_000_000


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = 100.0  # 0 to 100, from the OCR engine
    other: str = ""  # what a second look at a number gave, when it was different


class CannotRead(ValueError):
    """The file is not a readable photo or PDF."""


def from_file(data: bytes, attempt: int = 0) -> list[Word]:
    """A PDF with real text is read directly. Everything else goes through OCR. attempt: see TRIES."""
    if data[:5] == b"%PDF-":
        return _from_pdf(data, attempt)
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(data))
        if image.width * image.height > MAX_PIXELS:
            raise CannotRead("The photo is too large.")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise CannotRead("The file is not a photo or PDF.") from e
    return from_image(image, attempt)


def straighten(image) -> tuple[object, bool, bool]:
    """Turns the photo so that the lines of text are level. Also says whether it was turned, and whether it lay on its side.

    Level lines of text make rows of the picture either full of ink or empty, so the
    right angle is the one where neighbouring rows differ most.
    """
    from PIL import Image, ImageChops

    small = image.convert("L")
    small.thumbnail((500, 500), Image.Resampling.BOX)
    paper = small.resize((max(small.width // 16, 1), max(small.height // 16, 1)), Image.Resampling.BOX).resize(small.size, Image.Resampling.BILINEAR)
    ink = ImageChops.subtract(paper, small).point(lambda v: 255 if v > 14 else 0)  # darker than the paper around it

    def level(angle: float, ink) -> int:
        w, h = ink.size
        part = ink.rotate(angle, resample=Image.Resampling.BILINEAR).crop((w // 10, h // 10, w - w // 10, h - h // 10))
        rows = part.resize((1, part.height), Image.Resampling.BOX).tobytes()
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    def best(ink) -> tuple[int, float]:
        rough = max(range(-12, 13), key=lambda a: level(a, ink))
        fine = max((rough + d / 4 for d in range(-3, 4)), key=lambda a: level(a, ink))
        return level(fine, ink), fine

    (up, angle), (side, turned) = best(ink), best(ink.rotate(90, expand=True))
    on_side = side > up * 1.3
    if on_side:
        image, angle = image.rotate(90, expand=True), turned
    tilted = abs(angle) >= 0.5
    if tilted:
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=image.resize((1, 1)).getpixel((0, 0)))
    return image, tilted, on_side


def _sense(words: list[Word]) -> float:
    """How much readable text was found."""
    return sum(w.confidence for w in words if len(w.text) >= 3 and w.confidence >= 60)


def _strange(words: list[Word]) -> bool:
    """Text that is upside down still gives words, but OCR is not sure of them."""
    return _sense(words) < 600 or sum(w.confidence for w in words) < 75 * len(words)


def from_image(image, attempt: int = 0) -> list[Word]:
    """Reads a photo, also when it is dark, slanted, tilted, on its side or upside down."""
    from .photo import flat

    image, tilted, on_side = straighten(flat(image))
    more = 300 if tilted else 0  # pixels, because turning a photo makes it less sharp
    words = _ocr(image, attempt, more)
    if on_side or _strange(words):
        turned = _ocr(image.rotate(180), attempt, more)
        if _sense(turned) > _sense(words):
            image, words = image.rotate(180), turned
    return look_again(image, words)


BANGLA, LATIN = "০১২৩৪৫৬৭৮৯", "0123456789"
SIGNS, CAPITALS = "৳.,/-:%()x", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DATE_LIKE = re.compile(r"\d+[-/.]\d+[-/.]\d+")
CODE = re.compile(r"([A-Z]{1,4})([-/][\d/-]*\d)")  # KP-380
NUMBER = re.compile(r"[^\w]*[\d,.]+(?:/-)?")
OR = "‖"  # between two readings of the same number


def script_of(words: list[Word]) -> str:
    """Which digits this bill uses, judged by the words that OCR was sure of."""
    clean = "".join(w.text for w in words if w.confidence >= 80)
    return BANGLA if sum(c in BANGLA for c in clean) > sum(c in LATIN for c in clean) else LATIN


def look_again(image, words: list[Word]) -> list[Word]:
    """Reads every number a second time, with the network in numbers.py that knows nothing but numbers.

    Tesseract reads ৫৯২ as "GAR" and 8405 as "bsoa", and takes ৳ for an 8. The network does not,
    but it needs Tesseract to find the places.
    """
    from . import numbers

    words, digits = _whole(words), script_of(words)
    pick = numbers_in(words)
    seen = numbers.read(image.convert("L"), [(words[i].x0, words[i].y0, words[i].x1, words[i].y1) for i in pick], (digits + SIGNS, digits + SIGNS + CAPITALS))
    out = list(words)
    for i, (number, code) in zip(pick, seen):
        out[i] = second_opinion(words[i], *number, *code)
    return out


def _whole(words: list[Word]) -> list[Word]:
    """'12.' and '5' are one number when they stand close together."""
    out: list[Word] = []
    for w in words:
        a = out[-1] if out else None
        if a and re.fullmatch(r"\W?[\d,]*\d[.,]", a.text) and re.fullmatch(r"\d{1,3}\W?", w.text) and 0 <= w.x0 - a.x1 < 0.7 * (a.y1 - a.y0) and abs(w.y0 - a.y0) < 0.6 * (a.y1 - a.y0):
            out[-1] = replace(a, text=a.text + w.text, x1=w.x1, y0=min(a.y0, w.y0), y1=max(a.y1, w.y1), confidence=min(a.confidence, w.confidence))
        else:
            out.append(w)
    return out


def numbers_in(words: list[Word]) -> list[int]:
    """Which words the network looks at: numbers, codes, and short unsure words where numbers usually stand."""
    left, right = min((w.x0 for w in words), default=0), max((w.x1 for w in words), default=0)
    return [i for i, w in enumerate(words) if re.search(r"\d", w.text) or re.match(r"[A-Z]{1,4}-\w", w.text) or (
        w.confidence < 85 and len(w.text) <= 4 and not w.text.endswith(":") and w.x0 > left + 0.3 * (right - left))]


def _digits(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def second_opinion(w: Word, text: str, sure: float, code: str, code_sure: float) -> Word:
    """Puts the two readings of one word together. demo/reader.js has the same code.

    text: what the network read when only digits were allowed. code: with capital letters allowed.
    """
    dates = DATE_LIKE.search(text), DATE_LIKE.search(w.text)
    if (c := CODE.fullmatch(code)) and not any(dates):  # a bill or order number
        first = re.match(r"\W*([A-Z]{1,4})[-—]", w.text)
        head = first.group(1) if first and w.confidence >= 75 and code_sure < 90 else c.group(1)
        same = _digits(w.text.rsplit("-", 1)[-1]) == _digits(c.group(2)) and (not first or first.group(1) == head)
        return replace(w, text=head + c.group(2), confidence=max(w.confidence, 80.0) if same else code_sure if code_sure >= 97 else min(code_sure, 70.0))
    if any(dates):  # no sum can prove a date, so two different readings mean that a person looks
        if not dates[0]:
            return w
        if dates[1] and _digits(dates[0][0]) == _digits(dates[1][0]):
            return replace(w, confidence=max(w.confidence, 80.0))
        return replace(w, text=dates[0][0], other=w.text, confidence=min(sure, 70.0)) if not dates[1] or sure >= 80 else replace(w, other=dates[0][0])
    text = text.strip(" .,:%()")
    text = text if text.endswith("/-") else text.rstrip("-/")
    was_number = NUMBER.fullmatch(w.text)
    if not re.search(r"\d", text) or sure < (20 if re.search(r"\d", w.text) else 60):
        return w
    if was_number and _digits(w.text) == _digits(text):
        return replace(w, text=text, confidence=max(w.confidence, sure))
    # Tesseract's reading is kept too, but not when it only took the taka sign for a digit
    keep = was_number and not (text[0] == "৳" and _digits(w.text)[1:] == _digits(text))
    return replace(w, text=text, other=w.text if keep else "", confidence=sure)


def _ocr(image, attempt: int, more: int) -> list[Word]:
    import pytesseract
    from PIL import ImageFilter

    mode, blur, wide = TRIES[attempt]
    scale = max(1.0, (wide + more) / image.width)
    if scale > 1:
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    image = image.convert("L").filter(ImageFilter.GaussianBlur(blur))
    d = pytesseract.image_to_data(image, lang="eng+ben", config=f"--psm {mode} -c preserve_interword_spaces=1",
                                  output_type=pytesseract.Output.DICT)
    words = []
    for text, conf, x, y, w, h in zip(d["text"], d["conf"], d["left"], d["top"], d["width"], d["height"]):
        if text.strip() and float(conf) >= 0:
            words.append(Word(text.strip(), x / scale, y / scale, (x + w) / scale, (y + h) / scale, float(conf)))
    return words


def _from_pdf(data: bytes, attempt: int) -> list[Word]:
    import pdfplumber
    import pypdfium2

    words, top = [], 0.0
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages[:MAX_PAGES]:
                words += [Word(w["text"], w["x0"], w["top"] + top, w["x1"], w["bottom"] + top)
                          for w in page.extract_words()]
                top += float(page.height)
        if len(words) >= 5:
            return words
        words, top = [], 0.0
        document = pypdfium2.PdfDocument(data)
        for n in range(min(len(document), MAX_PAGES)):
            image = document[n].render(scale=2.5).to_pil().convert("RGB")
            words += [Word(w.text, w.x0, w.y0 + top, w.x1, w.y1 + top, w.confidence, w.other)
                      for w in from_image(image, attempt)]
            top += image.height
    except CannotRead:
        raise
    except Exception as e:  # the PDF libraries raise many different errors on broken files
        raise CannotRead("The PDF could not be opened.") from e
    return words
