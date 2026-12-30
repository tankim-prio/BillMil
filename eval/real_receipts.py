"""Scores the reader on real scanned shop receipts from Malaysia (SROIE, ICDAR 2019, CC BY 4.0).

git clone --depth 1 https://github.com/zzzDavid/ICDAR-2019-SROIE
python -m eval.real_receipts ICDAR-2019-SROIE/data          (needs Tesseract; about 25 minutes)

The receipts are split in two by their name. The first half was used to improve the
rules. The second half was scored only once before and once after, so its score is the honest one.
The receipts are not copied into this project. Only the totals below are saved.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from billmil.link import likeness  # noqa: E402
from billmil.reading.parse import parse  # noqa: E402
from billmil.reading.words import from_file  # noqa: E402

RESULT = Path(__file__).resolve().parent / "results" / "real_receipts.json"
FORMS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y", "%d %b %Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %y",
         "%Y-%m-%d", "%Y/%m/%d", "%d/%b/%Y", "%d %B %Y", "%d%b%Y", "%m/%d/%Y", "%d%m%Y", "(%d/%m/%Y)", "%b %d, %Y", "%d %b, %Y", "%Y%m%d")


def half(name: str) -> str:
    return "tuning" if int(hashlib.sha256(name.encode()).hexdigest(), 16) % 2 else "unseen"


def true_date(text: str) -> str:
    for form in FORMS:
        try:
            return datetime.strptime(text.strip().title(), form).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"cannot read the date {text!r}")


def true_total(text: str) -> int:
    return round(float(re.search(r"\d[\d,]*\.?\d*", text)[0].replace(",", "")) * 100)


def score(rows: list[tuple[dict, object]]) -> dict:
    """rows: (the right answers, what the reader found)"""
    n = {"receipts": len(rows)}
    for field, right in (("supplier", lambda t, b: likeness(b.supplier, t["company"]) >= 0.8),
                         ("date", lambda t, b: b.date == true_date(t["date"])), ("total", lambda t, b: b.total == true_total(t["total"]))):
        n[field] = sum(right(t, b) for t, b in rows)
        if field != "supplier":
            n[f"{field}_wrong_without_warning"] = sum(not right(t, b) and field not in b.doubt for t, b in rows)
    return n


def read(job: tuple[Path, str]) -> tuple[dict, object]:
    folder, name = job
    return json.loads((folder / "key" / f"{name}.json").read_text(encoding="utf-8")), parse(from_file((folder / "img" / f"{name}.jpg").read_bytes()))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    names = sorted(p.stem for p in (folder / "key").glob("*.json") if (folder / "img" / f"{p.stem}.jpg").exists())
    with ProcessPoolExecutor() as pool:
        rows = list(pool.map(read, [(folder, n) for n in names]))
    # one receipt has no total among the right answers
    out = {part: score([r for n, r in zip(names, rows) if half(n) == part and r[0]["total"]]) for part in ("tuning", "unseen")}
    out["unseen_before"] = json.loads(RESULT.read_text())["unseen_before"] if RESULT.exists() else None
    RESULT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
