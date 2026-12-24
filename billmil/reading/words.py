"""Turns a photo or PDF into words with their places on the page."""
from __future__ import annotations

import io
from dataclasses import dataclass

WIDE, WIDE_TURNED = 1400, 1700  # small photos read better when enlarged to this width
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


def from_image(image, languages: str = "eng+ben") -> list[Word]:
    """Reads a photo, also when it is tilted, on its side or upside down."""
    image, tilted, on_side = straighten(image)
    wide = WIDE_TURNED if tilted else WIDE
    words = _ocr(image, languages, wide)
    if on_side or _sense(words) < 600:
        turned = _ocr(image.rotate(180), languages, wide)
        if _sense(turned) > _sense(words):
            return turned
    return words


def _ocr(image, languages: str, wide: int) -> list[Word]:
    import pytesseract

    scale = max(1.0, wide / image.width)
    if scale > 1:
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    d = pytesseract.image_to_data(image, lang=languages, config="--psm 4 -c preserve_interword_spaces=1",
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
            words += [Word(w.text, w.x0, w.y0 + top, w.x1, w.y1 + top, w.confidence)
                      for w in from_image(image, languages)]
            top += image.height
    except CannotRead:
        raise
    except Exception as e:  # the PDF libraries raise many different errors on broken files
        raise CannotRead("The PDF could not be opened.") from e
    return words
