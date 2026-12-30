"""Runs OCR on the made-up bills and saves the words with labels.

python training/read_words.py   (needs Tesseract with Bangla; about 25 minutes)

It writes 400 training bills with three layouts, 500 with a new layout each, 150 test bills and 100 test bills that are badly
photographed: tilted, seen from an angle, dark, on their side or upside down.
"""
from __future__ import annotations

import gzip
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

from billmil.reading.words import from_image  # noqa: E402
from training.make_bills import badly_photographed, bill  # noqa: E402


def label_of(w, gold) -> str:
    """The label of the true word that covers the middle of an OCR word."""
    x, y = (w.x0 + w.x1) / 2, (w.y0 + w.y1) / 2
    near = min(gold, key=lambda g: max(g.box[0] - x, x - g.box[2], 0) + 2 * max(g.box[1] - y, y - g.box[3], 0))
    off = max(near.box[0] - x, x - near.box[2], 0) + 2 * max(near.box[1] - y, y - near.box[3], 0)
    return near.label if off < 12 else "O"


def one(job):
    seed, test = job
    d = bill(seed, test)
    words = [[w.text, round(w.x0), round(w.y0), round(w.x1), round(w.y1), round(w.confidence), label_of(w, d.words), w.other]
             for w in from_image(d.image)]
    return {"size": d.image.size, "words": words, "truth": d.truth}


def varied(seed: int):
    return one((10_000 + seed, "R"))


def hard(seed: int):
    d = bill(1000 + seed, True)
    words = [[w.text, round(w.x0), round(w.y0), round(w.x1), round(w.y1), round(w.confidence), "O", w.other]
             for w in from_image(badly_photographed(d, random.Random(seed)))]
    return {"size": d.image.size, "words": words, "truth": d.truth}


if __name__ == "__main__":
    with ProcessPoolExecutor() as pool:
        for name, count in (("test", 150), ("hard", 100), ("train", 400), ("varied", 500)):
            work = {"hard": hard, "varied": varied}.get(name, one)
            jobs = range(count) if work is not one else [(s, name == "test") for s in range(count)]
            rows = list(pool.map(work, jobs, chunksize=5))
            out = ROOT / "training" / "data" / f"made_up_{name}.jsonl.gz"
            out.parent.mkdir(exist_ok=True)
            with gzip.GzipFile(out, "wb", mtime=0) as f:
                f.write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows).encode())
            print(out.name, len(rows), out.stat().st_size)
