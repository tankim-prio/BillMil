"""Turns a photo or PDF into words with their places on the page."""
from __future__ import annotations

import io
from dataclasses import dataclass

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


def from_image(image, languages: str = "eng+ben") -> list[Word]:
    import pytesseract

    scale = max(1.0, 1400 / image.width)  # small photos read better when enlarged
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
