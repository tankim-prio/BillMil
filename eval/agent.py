"""Runs the agent with a real local model on every sample bill that has a problem.

MODEL_URL=http://localhost:11434 python -m eval.agent
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.main import create_app  # noqa: E402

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
    with TestClient(create_app("sqlite://")) as c:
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
                             "written_by": r["written_by"], "refused_because": r["why_template"],
                             "message": r["message"], "seconds": round(time.time() - start, 1)})
                print(json.dumps(runs[-1], ensure_ascii=False), flush=True)
    share = lambda f, rs: f"{sum(map(f, rs))}/{len(rs)}"  # noqa: E731
    out = {"model": os.environ.get("MODEL_NAME", "qwen2.5:1.5b"), "runs": len(runs),
           "found_what_was_needed": share(lambda r: r["found_what_was_needed"], runs),
           "tools_used_on_average": round(statistics.mean(len(r["tools"]) for r in runs), 1),
           "model_message_accepted": share(lambda r: r["written_by"] == "model", [r for r in runs if r["lang"] == "en"]),
           "median_seconds": statistics.median(r["seconds"] for r in runs), "details": runs}
    (ROOT / "eval" / "results" / "agent.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
