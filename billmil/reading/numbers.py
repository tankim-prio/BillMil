"""A small neural network that reads one number, with its own weights and only numpy.

It is trained with PyTorch in training/train_numbers.py. demo/numbers.js does the same
in the browser. Tesseract finds where the words are; this network is asked what each
number says, so that two readers with different mistakes can be compared.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).resolve().parents[2] / "demo" / "numbers"
LETTERS = "0123456789০১২৩৪৫৬৭৮৯৳.,/-:%()xABCDEFGHIJKLMNOPQRSTUVWXYZ"  # class 0 is "nothing here"
HIGH, WIDEST = 32, 320
MARGIN = 0.2  # of the height of a word, added above and below


@lru_cache
def _weights() -> list[dict]:
    layers = json.loads((FOLDER / "layers.json").read_text())
    flat = np.fromfile(FOLDER / "weights.bin", dtype="<f2").astype(np.float32)
    at = 0
    for x in layers:
        for name in ("w", "b"):
            size = int(np.prod(x[name]))
            x[name] = flat[at:at + size].reshape(x[name])
            at += size
    return layers


def crop(grey, box: tuple[float, float, float, float]) -> np.ndarray:
    """The word as a picture of 32 rows, dark letters near 1 and paper near 0. grey is a PIL picture."""
    from PIL import Image

    x0, y0, x1, y1 = box
    m = (y1 - y0) * MARGIN
    cut = grey.crop((int(x0 - m), int(y0 - m), int(x1 + m) + 1, int(y1 + m) + 1))
    wide = min(max(round(cut.width * HIGH / max(cut.height, 1)), 8), WIDEST)
    return clean(np.asarray(cut.resize((wide, HIGH), Image.Resampling.BILINEAR, reducing_gap=2.0), dtype=np.float32))


def clean(a: np.ndarray) -> np.ndarray:
    dark, light = np.percentile(a, 2), np.percentile(a, 90)
    return np.clip((light - a) / max(light - dark, 20.0), 0, 1).astype(np.float32)


def _conv(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    """x: channels, rows, columns. w: out, in, kernel rows, kernel columns. Same size out as in."""
    kh, kw = w.shape[2:]
    x = np.pad(x, ((0, 0), (kh // 2, kh // 2), (kw // 2, kw // 2)))
    parts = np.lib.stride_tricks.sliding_window_view(x, (kh, kw), axis=(1, 2))
    return np.tensordot(w, parts, axes=((1, 2, 3), (0, 3, 4))) + b[:, None, None]


def scores(x: np.ndarray) -> np.ndarray:
    """log-probabilities: one row for each step from left to right"""
    x = x[None]
    for n, layer in enumerate(_weights()):
        x = _conv(x, layer["w"], layer["b"])
        if n < len(_weights()) - 1:
            x = np.maximum(x, 0)
        ph, pw = layer["pool"]
        if ph * pw > 1:
            c, h, w = x.shape
            x = x[:, : h // ph * ph, : w // pw * pw].reshape(c, h // ph, ph, w // pw, pw).max((2, 4))
        if layer.get("flatten"):
            x = x.reshape(-1, 1, x.shape[2])
    x = x[:, 0].T
    x = x - x.max(1, keepdims=True)
    return x - np.log(np.exp(x).sum(1, keepdims=True))


TWINS = {"০": "0O", "৪": "8", "0": "০O", "8": "৪", "1": "I"}  # shapes that look the same in two scripts


def decode(logp: np.ndarray, allowed: str = LETTERS) -> tuple[str, float]:
    """The best text and how sure the network is, from 0 to 100. A forbidden letter counts for its allowed twin."""
    p = np.exp(logp)
    for c, others in TWINS.items():
        if c in allowed:
            for o in others:
                if o not in allowed:
                    p[:, LETTERS.index(c) + 1] += p[:, LETTERS.index(o) + 1]
    keep = np.array([True, *(c in allowed for c in LETTERS)])
    best = np.where(keep, p, -1.0).argmax(1)
    text, sure, last = "", 1.0, 0
    for step, k in enumerate(best):
        if k and k != last:
            text += LETTERS[k - 1]
        last = k
        sure = min(sure, float(p[step, k]))
    return text, 100 * sure


def read(grey, boxes: list[tuple[float, float, float, float]], allowed: tuple[str, ...]) -> list[list[tuple[str, float]]]:
    """For each box, one reading for each set of allowed letters."""
    seen = [scores(crop(grey, b)) for b in boxes]
    return [[decode(s, a) for a in allowed] for s in seen]
