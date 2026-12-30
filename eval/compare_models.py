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
    kinds, rows, seconds, picking = {}, [], [], []
    model.chat([{"role": "user", "content": "Hello"}])  # loads the model, so that this is not part of the timing
    for name, asked in SETS.items():
        kinds[name] = []
        for q in asked:
            start = time.time()
            kinds[name].append(sort_out(model, q["q"]))
            seconds.append(time.time() - start)
        print(name, sum(got == wanted(q) or got in wanted(q) for got, q in zip(kinds[name], asked)), len(asked), flush=True)
    for q in SETS["questions_unseen"]:
        if "sentences" in q:
            rule = next(p for p in ask.load_policy() if p["number"] == q["rule"] and p["lang"] == ask.language(q["q"]))
            parts, start = rag.sentences(rule["text"]), time.time()
            got = [parts.index(x) + 1 for x in rag.Answers(model).pick(q["q"], rule)]
            picking.append(time.time() - start)
            rows.append({"question": q["q"], "picked": got, "right": set(q["sentences"]) <= set(got) <= set(q["sentences"] + q["also_fits"])})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    return {"kinds": kinds, "seconds_to_sort": round(statistics.median(seconds), 1), "seconds_to_pick": round(statistics.median(picking), 1), "picked": rows}


KINDS = {  # what a model may answer when it sorts a question
    "stuck": "bills that have a problem, are blocked or do not match", "pay": "bills that are correct and can be paid now",
    "risk": "which bill or supplier charges too much or could lose us money", "due": "bills or money that must be paid soon",
    "paid": "bills and payments that are already done", "supplier": "the bills of one supplier that is named", "unknown": "anything else, not about bills or buying"}


def sort_out(model: LocalModel, question: str) -> str:
    """The model picks the kind of a question from a fixed list. The app does not do this, because search by meaning does it better."""
    choices = {**KINDS, **{f"rule-{p['number']}": p["title"].lower() + ": " + p["text"] for p in ask.load_policy() if p["lang"] == "en"}}
    listed = "\n".join(f"{name} = {what}" for name, what in choices.items())
    said = model.chat([
        {"role": "system", "content": f"Sort a question from the accounts office. The question is in English or Bangla. Choose the one name that fits best.\n{listed}"},
        {"role": "user", "content": question}],
        form={"type": "object", "properties": {"name": {"type": "string", "enum": list(choices)}}, "required": ["name"]})["content"]
    try:
        return json.loads(said)["name"]
    except (ValueError, KeyError, TypeError):
        return "unknown"


def wanted(q: dict) -> list[str]:
    kinds = [q["kind"]] if isinstance(q["kind"], str) else q["kind"]
    return [f"rule-{q['rule']}" if k == "policy" and "rule" in q else k for k in kinds]


def embed(model: LocalModel) -> dict:
    texts = sorted({q["q"] for asked in SETS.values() for q in asked} | {q for qs in ask.settings()["examples"].values() for q in qs}
                   | {f"{p['title']}. {p['text']}" for p in ask.load_policy()}
                   | {x for p in ask.load_policy() for x in rag.sentences(p["text"])})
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
