"""Collects what a small local model answers, so that models can be compared later without running them again.

MODEL_URL=http://localhost:11434 python -m eval.compare_models chat qwen2.5:3b
MODEL_URL=http://localhost:11434 python -m eval.compare_models embed bge-m3
"""
import json
import os
import statistics
import sys
import time
from pathlib import Path

from billmil import ask, rag
from billmil.llm import LocalModel

ROOT = Path(__file__).resolve().parent.parent
SETS = {n: json.loads((ROOT / "eval" / f"{n}.json").read_text(encoding="utf-8")) for n in ("questions", "questions_new", "questions_unseen")}


def chat(model: LocalModel) -> dict:
    kinds, rows, seconds = {}, [], []
    model.chat([{"role": "user", "content": "Hello"}])  # loads the model, so that this is not part of the timing
    for name, asked in SETS.items():
        kinds[name] = []
        for q in asked:
            start = time.time()
            kinds[name].append(rag.Answers(model).sort_out(q["q"]))
            seconds.append(time.time() - start)
        print(name, sum(got == wanted(q) or got in wanted(q) for got, q in zip(kinds[name], asked)), len(asked), flush=True)
    writing = []
    for name in ("questions_new", "questions_unseen"):
        for q in SETS[name]:
            if q["kind"] == "policy" and ask.language(q["q"]) == "en":
                rules = [p for p in ask.load_policy() if p["number"] == q["rule"] and p["lang"] == "en"]
                start = time.time()
                tries, first = [], model.chat
                model.chat = lambda *a, **k: (tries.append(first(*a, **k)["content"]), {"content": tries[-1]})[1]  # keeps what was refused too
                said, why = rag.Answers(model).write(q["q"], rules)
                model.chat = first
                writing.append(time.time() - start)
                rows.append({"question": q["q"], "rule": q["rule"], "answer": said, "why_not": why, "tries": tries})
                print(json.dumps(rows[-1]), flush=True)
    return {"kinds": kinds, "seconds_to_sort": round(statistics.median(seconds), 1), "seconds_to_write": round(statistics.median(writing), 1), "written": rows}


def wanted(q: dict) -> list[str]:
    kinds = [q["kind"]] if isinstance(q["kind"], str) else q["kind"]
    return [f"rule-{q['rule']}" if k == "policy" and "rule" in q else k for k in kinds]


def embed(model: LocalModel) -> dict:
    texts = sorted({q["q"] for asked in SETS.values() for q in asked} | {q for qs in ask.settings()["examples"].values() for q in qs}
                   | {f"{p['title']}. {p['text']}" for p in ask.load_policy()})
    vectors = []
    for i in range(0, len(texts), 32):
        vectors += model.embed(texts[i:i + 32])
    return {"vectors": {t: [round(x, 4) for x in v] for t, v in zip(texts, vectors)}}


if __name__ == "__main__":
    job, name = sys.argv[1:]
    model = LocalModel(os.environ["MODEL_URL"], name=name, embedder=name, timeout=300)
    out = {"model": name, **{"chat": chat, "embed": embed}[job](model)}
    folder = ROOT / "eval" / "results" / "models"
    folder.mkdir(exist_ok=True)
    (folder / f"{name.replace(':', '-')}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1 if job == "chat" else None) + "\n", encoding="utf-8")
