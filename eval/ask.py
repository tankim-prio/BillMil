"""python -m eval.ask : how many questions are understood.

questions.json, questions_new.json and questions_unseen.json were used to choose the words,
examples and limits. questions_unseen_2.json was written before that and never used for it, so its score is the
honest one. The same person wrote all of them, so questions from others may score lower.
"""
import json
from pathlib import Path

from billmil.ask import understand

ROOT = Path(__file__).resolve().parent.parent
NAMES = json.loads((ROOT / "data" / "sample" / "names.json").read_text(encoding="utf-8"))["suppliers"]


SETS = {"tuned": "questions", "tuned_later": "questions_new", "tuned_last": "questions_unseen", "new": "questions_unseen_2"}


def right(q: dict, how=understand) -> bool:
    got = how(q["q"], NAMES)
    kinds = [q["kind"]] if isinstance(q["kind"], str) else q["kind"]
    return (got["kind"] in kinds and q.get("supplier") in (None, got["supplier"])
            and q.get("rule") in (None, *got.get("rules", [])[:1]))


def score(name: str, how=understand) -> dict:
    asked = json.loads((ROOT / "eval" / f"{name}.json").read_text(encoding="utf-8"))
    return {"questions": len(asked), "right": sum(right(q, how) for q in asked), "wrong": [q["q"] for q in asked if not right(q, how)]}


def main() -> dict:
    return {short: score(name) for short, name in SETS.items()}


if __name__ == "__main__":
    out = main()
    (ROOT / "eval" / "results" / "questions.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print({k: (v["right"], v["questions"]) for k, v in out.items()})
