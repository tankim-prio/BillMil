"""Makes a photo of a bill look more like a scan, before OCR reads it.

demo/own.js does the same in the browser.
"""
from __future__ import annotations

import numpy as np
from PIL import Image


def flat(image: Image.Image) -> Image.Image:
    """Cuts out the sheet of paper, undoes the slant of the camera and evens out the light."""
    corners = find_paper(image)
    return even_light(unslant(image, corners) if corners is not None else image)


def find_paper(image: Image.Image) -> np.ndarray | None:
    """The four corners of the sheet, clockwise from the top left. None when there is no clear sheet on a darker table."""
    small = image.convert("L")
    small.thumbnail((300, 300), Image.Resampling.BOX)
    a = np.asarray(small, dtype=np.float32)
    bright = a > _threshold(a)
    if not 0.3 < bright.mean() < 0.97:
        return None
    y, x = np.nonzero(bright)
    points = np.stack([x, y], 1).astype(np.float64)
    add, take = x + y, x - y
    corners = points[[add.argmin(), take.argmax(), add.argmax(), take.argmin()]]
    inside = _inside(corners, a.shape)
    # The sheet must fill its outline, and what lies outside must really be darker.
    if inside.mean() < 0.3 or inside.mean() > 0.97 or bright[inside].mean() < 0.8 or bright[~inside].mean() > 0.12:
        return None
    if np.median(a[inside]) < 1.25 * np.median(a[~inside]) + 5:
        return None
    return (corners + 0.5) * (image.width / small.width)


def _threshold(a: np.ndarray) -> float:
    """Otsu: the grey value that splits the picture best into dark and bright."""
    n = np.histogram(a, 256, (0, 256))[0].astype(np.float64)
    below, value = n.cumsum(), (n * np.arange(256)).cumsum()
    above = below[-1] - below
    with np.errstate(divide="ignore", invalid="ignore"):
        gap = below * above * (value / below - (value[-1] - value) / above) ** 2
    return float(np.nanargmax(gap)) if np.isfinite(gap).any() else 0.0  # one plain colour has no dark part


def _inside(corners: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    y, x = np.mgrid[: shape[0], : shape[1]]
    ok = np.ones(shape, bool)
    for (x0, y0), (x1, y1) in zip(corners, np.roll(corners, -1, 0)):
        ok &= (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0) >= -1e-9
    return ok


def unslant(image: Image.Image, corners: np.ndarray) -> Image.Image:
    """Stretches the sheet back to a rectangle."""
    side = [float(np.hypot(*(corners[i] - corners[(i + 1) % 4]))) for i in range(4)]
    w, h = round((side[0] + side[2]) / 2), round((side[1] + side[3]) / 2)
    rows, right = [], []
    for (u, v), (x, y) in zip(((0, 0), (w, 0), (w, h), (0, h)), corners):
        rows += [[u, v, 1, 0, 0, 0, -u * x, -v * x], [0, 0, 0, u, v, 1, -u * y, -v * y]]
        right += [x, y]
    map_back = np.linalg.solve(np.array(rows), np.array(right))
    return image.transform((w, h), Image.Transform.PERSPECTIVE, tuple(map_back), Image.Resampling.BICUBIC)


def even_light(image: Image.Image) -> Image.Image:
    """Makes the paper white everywhere, when the photo is dark or has a shadow."""
    grey = image.convert("L")
    tiny = grey.resize((max(grey.width // 40, 1), max(grey.height // 40, 1)), Image.Resampling.BOX)
    t = np.asarray(tiny, dtype=np.float32)
    low, high = np.percentile(t, 10), np.percentile(t, 90)
    if low > 0.8 * high and high > 170:
        return image
    paper = np.asarray(tiny.resize(grey.size, Image.Resampling.BILINEAR), dtype=np.float32)
    return Image.fromarray(np.clip(np.asarray(grey, dtype=np.float32) * 235 / np.maximum(paper, 1), 0, 255).astype(np.uint8)).convert("RGB")
