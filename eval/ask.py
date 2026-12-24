"""python -m eval.ask : how many of the questions in questions.json are understood."""
import json
from pathlib import Path

from billmil.ask import understand

ROOT = Path(__file__).resolve().parent.parent
NAMES = json.loads((ROOT / "data" / "sample" / "names.json").read_text(encoding="utf-8"))["suppliers"]


def right(q: dict) -> bool:
    got = understand(q["q"], NAMES)
    return (got["kind"] == q["kind"] and q.get("supplier") in (None, got["supplier"])
            and q.get("rule") in (None, *got.get("rules", [])[:1]))


def main() -> dict:
    asked = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
    return {"questions": len(asked), "right": sum(map(right, asked)), "wrong": [q["q"] for q in asked if not right(q)]}


if __name__ == "__main__":
    out = main()
    (ROOT / "eval" / "results" / "questions.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(out)
