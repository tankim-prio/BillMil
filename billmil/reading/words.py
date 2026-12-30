"""Turns a photo or PDF into words with their places on the page."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, replace

WIDE, WIDE_TURNED = 1400, 1700  # small photos read better when enlarged to this width
BLUR = 0.8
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


def from_file(data: bytes, languages: str = "eng+ben") -> list[Word]:
    """A PDF with real text is read directly. Everything else goes through OCR."""
    if data[:5] == b"%PDF-":
        return _from_pdf(data, languages)
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(data))
        if image.width * image.height > MAX_PIXELS:
            raise CannotRead("The photo is too large.")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise CannotRead("The file is not a photo or PDF.") from e
    return from_image(image, languages)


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


def from_image(image, languages: str = "eng+ben") -> list[Word]:
    """Reads a photo, also when it is dark, slanted, tilted, on its side or upside down."""
    from .photo import flat

    image, tilted, on_side = straighten(flat(image))
    wide = WIDE_TURNED if tilted else WIDE
    words = _ocr(image, languages, wide)
    if on_side or _strange(words):
        turned = _ocr(image.rotate(180), languages, wide)
        if _sense(turned) > _sense(words):
            image, words = image.rotate(180), turned
    return look_again(image, words) if languages == "eng+ben" else words


BANGLA, LATIN = "০১২৩৪৫৬৭৮৯", "0123456789"
LINE = 46  # height of a number on the sheet for the second look
DATE_LIKE = re.compile(r"\d+[-/.]\d+[-/.]\d+")


def script_of(words: list[Word]) -> str:
    """Which digits this bill uses, judged by the words that OCR was sure of."""
    clean = "".join(w.text for w in words if w.confidence >= 80)
    return BANGLA if sum(c in BANGLA for c in clean) > sum(c in LATIN for c in clean) else LATIN


def look_again(image, words: list[Word]) -> list[Word]:
    """Reads every number a second time, and lets OCR answer with digits only.

    With letters allowed, OCR reads ৫৯২ as "GAR" and 8405 as "bsoa". All numbers go on
    one new sheet, so this costs one or two extra calls and not one for each number.
    """
    digits = script_of(words)
    left, right = min((w.x0 for w in words), default=0), max((w.x1 for w in words), default=0)
    pick = [i for i, w in enumerate(words) if re.search(r"\d", w.text) or (
        w.confidence < 70 and len(w.text) <= 4 and not w.text.endswith(":") and w.x0 > left + 0.3 * (right - left))]
    if not pick:
        return words
    seen = _sheet(image, [words[i] for i in pick], "ben" if digits is BANGLA else "eng", digits + ",./-")
    codes = [n for n, i in enumerate(pick) if "-" in words[i].text and not DATE_LIKE.search(words[i].text) and not words[i].text.endswith("-")]
    letters = _sheet(image, [words[pick[n]] for n in codes], "eng", "ABCDEFGHIJKLMNOPQRSTUVWXYZ-" + LATIN) if codes else []
    out = list(words)
    for n, i in enumerate(pick):
        out[i] = second_opinion(words[i], *seen[n], digits, letters[codes.index(n)][0] if n in codes else "")
    return out


def _digits(s: str) -> list[int]:
    return [int(c) for c in s if c.isdigit()]


def second_opinion(w: Word, text: str, sure: float, digits: str, code: str = "") -> Word:
    """Puts the two readings of one word together. demo/reader.js has the same code."""
    if code or ("-" in w.text and not DATE_LIKE.search(w.text) and not w.text.endswith("-")):  # a bill or order number, such as KP-380
        first = re.match(r"\W*([A-Z]{1,4})[-—]", w.text) or re.match(r"([A-Z]{1,4})-", code)
        number, old = text.rsplit("-", 1)[-1].strip(",./"), re.sub(r"\D", "", w.text.rsplit("-", 1)[-1])
        if not first or not number.isdigit():
            return w
        same = [int(c) for c in number] == [int(c) for c in old]
        return replace(w, text=f"{first.group(1)}-{number}", confidence=max(w.confidence, 80.0) if same else min(w.confidence, 60.0))
    text = text.strip(",./-")
    if not re.search(r"\d", text) or text == w.text:
        return w
    if DATE_LIKE.search(w.text):  # only a clear difference counts, because a person then has to look
        other = DATE_LIKE.search(text)
        return replace(w, other=text) if other and _digits(other[0]) != _digits(DATE_LIKE.search(w.text)[0]) else w
    clear = re.fullmatch(r"[^\w]*[\d,.]+(?:/-)?", w.text)
    if not clear:  # letters where a number should be
        return replace(w, text=text, confidence=min(sure, 70.0), other=w.text) if sure >= 40 else w
    mixed = any(c.isdigit() and c not in digits for c in w.text)
    if mixed or sure > w.confidence:
        return replace(w, text=text, other=w.text)
    return replace(w, other=text)


MOST_ON_SHEET = 150  # OCR refuses a picture that is too tall


def _sheet(image, words: list[Word], language: str, allowed: str) -> list[tuple[str, float]]:
    """Copies the words onto a white sheet, one below the other, and reads it."""
    if len(words) > MOST_ON_SHEET:
        return _sheet(image, words[:MOST_ON_SHEET], language, allowed) + _sheet(image, words[MOST_ON_SHEET:], language, allowed)
    import pytesseract
    from PIL import Image

    step, grey = LINE * 2, image.convert("L")
    sheet = Image.new("L", (1000, step * len(words) + 40), 255)
    for n, w in enumerate(words):
        h = w.y1 - w.y0
        cut = grey.crop((int(w.x0 - h * 0.15), int(w.y0 - h * 0.2), int(w.x1 + h * 0.15) + 1, int(w.y1 + h * 0.2) + 1))
        cut = cut.resize((min(max(round(cut.width * LINE / max(cut.height, 1)), 1), 900), LINE), Image.Resampling.BICUBIC)
        dark, light = cut.getextrema()
        sheet.paste(cut.point(lambda v: int(255 * (v - dark) / max(light - dark, 1))), (40, 20 + n * step + LINE // 2))
    d = pytesseract.image_to_data(sheet, lang=language, config=f"--psm 6 -c tessedit_char_whitelist={allowed}",
                                  output_type=pytesseract.Output.DICT)
    out = [("", 100.0)] * len(words)
    for text, conf, y, h in zip(d["text"], d["conf"], d["top"], d["height"]):
        n = int((y + h / 2 - 20) // step)
        if text.strip() and float(conf) >= 0 and 0 <= n < len(words):
            out[n] = (out[n][0] + text.strip(), min(out[n][1], float(conf)))
    return out


def _ocr(image, languages: str, wide: int) -> list[Word]:
    import pytesseract
    from PIL import ImageFilter

    scale = max(1.0, wide / image.width)
    if scale > 1:
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    # A little blur joins the dots of cheap printers. Real shop receipts need this.
    image = image.convert("L").filter(ImageFilter.GaussianBlur(BLUR))
    d = pytesseract.image_to_data(image, lang=languages, config="--psm 6 -c preserve_interword_spaces=1",
                                  output_type=pytesseract.Output.DICT)
    words = []
    for text, conf, x, y, w, h in zip(d["text"], d["conf"], d["left"], d["top"], d["width"], d["height"]):
        if text.strip() and float(conf) >= 0:
            words.append(Word(text.strip(), x / scale, y / scale, (x + w) / scale, (y + h) / scale, float(conf)))
    return words


def _from_pdf(data: bytes, languages: str) -> list[Word]:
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
                      for w in from_image(image, languages)]
            top += image.height
    except CannotRead:
        raise
    except Exception as e:  # the PDF libraries raise many different errors on broken files
        raise CannotRead("The PDF could not be opened.") from e
    return words
