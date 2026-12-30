"""Scores OCR + rules on made-up bills the rules were not tuned on.

python eval/read_rules.py   writes eval/results/reading_rules.json
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from billmil.reading.parse import parse  # noqa: E402
from billmil.reading.words import Word  # noqa: E402
from eval.score import Score, facts, true_facts  # noqa: E402


def rows(name: str) -> list[dict]:
    with gzip.open(ROOT / "training" / "data" / f"made_up_{name}.jsonl.gz", "rt", encoding="utf-8") as f:
        return [json.loads(x) for x in f]


def words(row: dict) -> list[Word]:
    return [Word(*w[:6], *w[7:]) for w in row["words"]]


def flagged(bill) -> bool:
    """Did the reader ask a person to look at anything on this bill?"""
    return bool(bill.doubt or any(x.doubt for x in bill.lines))


def score(data) -> dict:
    out = {}
    for lang in ("all", "en", "bn"):
        s, missed = Score(), 0
        for r in data:
            if lang in ("all", r["truth"]["lang"]):
                bill, before = parse(words(r)), s.perfect
                s.add(facts(bill), true_facts(r["truth"]))
                missed += s.perfect == before and not flagged(bill)
        if not s.bills:
            continue
        out[lang] = {**s.report(), "wrong_without_warning": missed}
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["train"]:
        print(json.dumps(score(rows("train")), indent=1))
    else:
        result = {name: score(rows(name)) for name in ("test", "hard", "fonts")}
        out = ROOT / "eval" / "results" / "reading_rules.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(result, indent=1) + "\n")
        print(json.dumps(result, indent=1))
