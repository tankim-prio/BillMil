"""Runs the agent with a real local model on every sample bill that has a problem.

MODEL_URL=http://localhost:11434 python -m eval.agent
"""
from __future__ import annotations

import json
import os
import secrets
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.main import create_app  # noqa: E402
from billmil import ask, rag  # noqa: E402
from billmil.llm import from_environment  # noqa: E402
from eval.ask import SETS, score  # noqa: E402

# without one of these the problem cannot be explained
NEEDED = {"duplicate": {"find_similar_bills"}, "over_quantity": {"get_receipts"}, "not_received": {"get_receipts"},
          "over_price": {"find_order"}, "no_order": {"find_order"}, "total_mismatch": {"find_order"}}
EXTRA = [  # two more problems that the sample bills do not have
    {"number": "KP-401", "supplier": "karnaphuli", "order_id": "PO-318", "billed_on": "2026-12-23", "total": "28800",
     "lines": [{"item": "paper", "quantity": 40, "price": "550"}, {"item": "toner", "quantity": 2, "price": "3400"}]},
    {"number": "TC-90", "supplier": "titas", "order_id": "PO-999", "billed_on": "2026-12-23", "total": "8200",
     "lines": [{"item": "dye", "quantity": 20, "price": "410"}]},
]


def main():
    runs = []
    with TestClient(create_app("sqlite://"), base_url="http://localhost") as c:
        assert c.post("/setup", json={"name": "Test", "username": "test", "password": secrets.token_hex(12)}).status_code == 201
        for x in EXTRA:
            assert c.post("/bills", json=x).status_code == 201
        for b in c.get("/bills").json():
            codes = [f["code"] for f in b["result"]["findings"]]
            if not codes or b["result"]["status"] == "needs_fix":
                continue
            for lang in ("en", "bn"):
                start = time.time()
                r = c.post(f"/bills/{b['key']}/investigate?lang={lang}").json()
                tools = [s["tool"] for s in r["seen"]]
                runs.append({"bill": b["id"], "lang": lang, "problems": codes, "tools": tools,
                             "chosen_by": sorted({s["chosen_by"] for s in r["seen"]}),
                             "found_what_was_needed": all(NEEDED[x] & set(tools) for x in codes if x in NEEDED),
                             "message": r["message"], "seconds": round(time.time() - start, 1)})
                print(json.dumps(runs[-1], ensure_ascii=False), flush=True)
        found = questions()
    share = lambda f, rs: f"{sum(map(f, rs))}/{len(rs)}"  # noqa: E731
    out = {"model": os.environ.get("MODEL_NAME", "qwen2.5:3b"), "runs": len(runs),
           "found_what_was_needed": share(lambda r: r["found_what_was_needed"], runs),
           "tools_used_on_average": round(statistics.mean(len(r["tools"]) for r in runs), 1),
           "median_seconds": statistics.median(r["seconds"] for r in runs), "details": runs}
    save("agent", out)
    save("rag", found)


def questions() -> dict:
    """The same questions as eval/ask.py, now with search by meaning, and the sentences that the model chooses."""
    answers = rag.Answers(from_environment())
    out = {"embedder": answers.model.embedder, **{short: score(name, answers.understand) for short, name in SETS.items()}}
    rows, seconds = [], []
    for q in json.loads((ROOT / "eval" / "questions_unseen.json").read_text(encoding="utf-8")):
        if "sentences" in q:
            rule = next(p for p in ask.load_policy() if p["number"] == q["rule"] and p["lang"] == ask.language(q["q"]))
            parts, start = rag.sentences(rule["text"]), time.time()
            got = [parts.index(x) + 1 for x in answers.pick(q["q"], rule)]
            seconds.append(time.time() - start)
            rows.append({"question": q["q"], "picked": got, "right": set(q["sentences"]) <= set(got) <= set(q["sentences"] + q["also_fits"])})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    return {**out, "picked_right": f"{sum(x['right'] for x in rows)}/{len(rows)}", "median_seconds": round(statistics.median(seconds), 1), "picked": rows}


def save(name: str, out: dict) -> None:
    (ROOT / "eval" / "results" / f"{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
