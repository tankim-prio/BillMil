import json
from pathlib import Path

from scripts.build_demo import build

DEMO = Path(__file__).resolve().parent.parent / "demo"


def test_sample_results():
    got = {b["id"]: (b["result"]["status"], b["result"]["at_risk"]) for b in build()["bills"]}
    assert got == {"PT-1042": ("hold", 170000), "KP-377": ("ready", 0), "MP-218": ("hold", 1770000),
                   "JT-511": ("needs_fix", 0), "TC-67": ("ready", 0), "SE-90": ("wait", 0)}


def test_both_answers_to_the_unclear_bill():
    bill = next(b for b in build()["bills"] if b["id"] == "JT-511")
    assert bill["answers"]["30"]["status"] == "ready"
    assert bill["answers"]["80"]["status"] == "hold"


def test_published_data_is_up_to_date():
    assert json.loads((DEMO / "data.json").read_text(encoding="utf-8")) == build()


def test_first_page_stays_under_one_megabyte():
    assert sum(f.stat().st_size for f in DEMO.iterdir()) < 1_000_000
