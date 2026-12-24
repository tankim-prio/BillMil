import json

from billmil.ask import understand
from eval.ask import NAMES, ROOT, main


def test_published_score_is_true():
    got = main()
    assert got == json.loads((ROOT / "eval" / "results" / "questions.json").read_text(encoding="utf-8"))
    assert got["tuned"]["right"] / got["tuned"]["questions"] >= 0.9


def test_says_when_it_does_not_know():
    for q in ("What is the weather today?", "আজকের আবহাওয়া কেমন?", "xyz", "Who won the match?"):
        assert understand(q, NAMES)["kind"] == "unknown", q
