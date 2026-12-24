import json
from pathlib import Path

from billmil.ask import understand

ROOT = Path(__file__).resolve().parent.parent
NAMES = json.loads((ROOT / "data" / "sample" / "names.json").read_text(encoding="utf-8"))["suppliers"]


def right(q: dict) -> bool:
    got = understand(q["q"], NAMES)
    return got["kind"] == q["kind"] and (q.get("rule") in (None, *got.get("rules", [])[:1])) and q.get("supplier") in (None, got["supplier"])


def questions() -> list[dict]:
    return json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))


def test_questions():
    wrong = [q["q"] for q in questions() if not right(q)]
    assert len(wrong) <= len(questions()) * 0.1, wrong


def test_says_when_it_does_not_know():
    for q in ("What is the weather today?", "আজকের আবহাওয়া কেমন?", "xyz", "Who won the match?"):
        assert understand(q, NAMES)["kind"] == "unknown", q
