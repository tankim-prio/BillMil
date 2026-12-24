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
from billmil import ask  # noqa: E402
from billmil import rag as rag_module  # noqa: E402
from billmil.llm import from_environment  # noqa: E402
from eval.ask import NAMES, score  # noqa: E402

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
            for lang in ("en", "bn"):  # the model writes only English, but it chooses the tools for both
                start = time.time()
                r = c.post(f"/bills/{b['key']}/investigate?lang={lang}").json()
                tools = [s["tool"] for s in r["seen"]]
                runs.append({"bill": b["id"], "lang": lang, "problems": codes, "tools": tools,
                             "chosen_by": sorted({s["chosen_by"] for s in r["seen"]}),
                             "found_what_was_needed": all(NEEDED[x] & set(tools) for x in codes if x in NEEDED),
                             "written_by": r["written_by"], "why_template": r["why_template"],
                             "message": r["message"], "seconds": round(time.time() - start, 1)})
                print(json.dumps(runs[-1], ensure_ascii=False), flush=True)
        rag = questions(c)
    share = lambda f, rs: f"{sum(map(f, rs))}/{len(rs)}"  # noqa: E731
    english = [r for r in runs if r["lang"] == "en"]
    out = {"model": os.environ.get("MODEL_NAME", "qwen2.5:3b"), "runs": len(runs),
           "found_what_was_needed": share(lambda r: r["found_what_was_needed"], runs),
           "tools_used_on_average": round(statistics.mean(len(r["tools"]) for r in runs), 1),
           "lines_accepted": share(lambda r: r["written_by"] == "model" and not r["why_template"], english),
           "median_seconds": statistics.median(r["seconds"] for r in runs), "details": runs}
    save("agent", out)
    save("rag", rag)


def questions(c) -> dict:
    """The same questions as eval/ask.py, with search by meaning added, and the answers that the model writes."""
    answers = rag_module.Answers(from_environment())
    # The limit for "similar enough" is chosen on the tuning questions with word search switched off.
    known, names = answers._known(), NAMES
    words_only, best = ask.understand, None
    ask.understand = lambda q, n: {"kind": "unknown", "supplier": None}
    for limit in [x / 100 for x in range(40, 81, 2)]:
        rag_module.LIKE = limit
        right_now = score("questions", answers.understand)["right"]
        if best is None or right_now > best[0]:
            best = (right_now, limit)
        print("limit", limit, right_now, flush=True)
    rag_module.LIKE = best[1]
    meaning_only = score("questions_new", answers.understand)
    ask.understand = words_only
    out = {"embedder": answers.model.embedder, "vectors": len(known[0]) + len(known[1]), "limit": best[1],
           "meaning_only_new": meaning_only["right"], "tuned": score("questions", answers.understand), "new": score("questions_new", answers.understand)}
    said = []
    for q in json.loads((ROOT / "eval" / "questions_new.json").read_text(encoding="utf-8")):
        if q["kind"] == "policy" and ask.language(q["q"]) == "en":
            found = answers.understand(q["q"], names)
            rules = [p for n in found.get("rules", []) for p in ask.load_policy() if p["number"] == n and p["lang"] == "en"]
            text, why = answers.write(q["q"], rules)
            said.append({"question": q["q"], "right_rule": q["rule"], "found": found.get("rules", []), "answer": text, "why_not": why})
            print(json.dumps(said[-1], ensure_ascii=False), flush=True)
    return {**out, "written": {"accepted": f"{sum(bool(x['answer']) for x in said)}/{len(said)}", "answers": said}}


def save(name: str, out: dict) -> None:
    (ROOT / "eval" / "results" / f"{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
