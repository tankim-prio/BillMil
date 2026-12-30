"""Trains the bill reader: a plain PyTorch loop, no Trainer class.

python training/train_reader.py            full run (about 2 hours on 4 CPUs)

It trains twice, once without LoRA and once with it, and compares both with the
rules on made-up bills whose layouts never appear in training. The training bills are
840 pictures read by OCR and 2,000 pages that are drawn with a new layout each time and
get made-up reading mistakes, because running OCR on them would take hours.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch
from torch import nn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from billmil.reading.model import BASE, LABELS, Extractor, encode, predict, to_bill, together  # noqa: E402
from billmil.reading.parse import parse  # noqa: E402
from billmil.reading.words import Word  # noqa: E402
from eval.read_rules import flagged, rows  # noqa: E402
from eval.score import Score, facts, true_facts  # noqa: E402
from training.make_bills import draw_bill  # noqa: E402
from training.make_bills import facts as facts_of  # noqa: E402

CORD = {"menu.nm": "ITEM", "menu.cnt": "QTY", "menu.unitprice": "PRICE", "menu.price": "AMOUNT",
        "total.total_price": "TOTAL"}


def made_up(name: str) -> list[tuple[list[Word], list[str]]]:
    return [([Word(*w[:6], *w[7:]) for w in r["words"]], [w[6] for w in r["words"]]) for r in rows(name)]


LETTERS = "ABCDEFGHJKLMNPRSTUVWabcdefghiklmnoprstuvwy"
BANGLA = "কখগচজটডতদনপবমযরলসহািীুেো"


def misread(word: str, rng: random.Random) -> str:
    """What OCR might make of a word."""
    if word[0] == "৳":
        word = rng.choice(["৳", "৮", "8", "5", "6", "ট", ""]) + word[1:]
    if any(c in BANGLA for c in word) and rng.random() < 0.12:  # Bangla read as Latin letters
        return "".join(rng.choice(LETTERS) for _ in range(rng.randint(2, 7)))
    out = []
    for c in word:
        if rng.random() < 0.03:
            c = rng.choice("0123456789" if c in "0123456789" else "০১২৩৪৫৬৭৮৯" if c in "০১২৩৪৫৬৭৮৯" else BANGLA if c in BANGLA else LETTERS)
        if rng.random() > 0.01:
            out.append(c)
    return "".join(out)


def drawn(count: int) -> list[tuple[list[Word], list[str]]]:
    """Pages with a new layout each time, straight from the drawing, with made-up reading mistakes."""
    out = []
    for seed in range(count):
        rng = random.Random(f"drawn-{seed}")
        page = draw_bill(facts_of(rng, False), "R" if rng.random() < 0.85 else rng.choice("ABC"), rng.choice(("en", "bn")), rng)
        words, labels, tilt = [], [], rng.uniform(-0.012, 0.012)
        for w in page.words:
            text = misread(w.text, rng)
            if text and rng.random() > 0.02:
                x0, y0, x1, y1 = (v + rng.uniform(-2, 2) for v in w.box)
                words.append(Word(text, x0, y0 + tilt * x0, x1, y1 + tilt * x1))
                labels.append(w.label)
        out.append((words, labels))
    return out


def cord(split: str) -> list[tuple[list[Word], list[str]]]:
    """Real shop receipts from the CORD dataset (CC BY 4.0). Only the text is downloaded."""
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem

    fs, out = HfFileSystem(), []
    for path in sorted(fs.glob(f"datasets/naver-clova-ix/cord-v2/data/{split}-*.parquet")):
        with fs.open(path) as f:
            texts = pq.read_table(f, columns=["ground_truth"])["ground_truth"].to_pylist()
        for text in texts:
            words, labels = [], []
            for line in json.loads(text)["valid_line"]:
                for w in line["words"]:
                    if w["text"].strip():
                        q = w["quad"]
                        xs, ys = [q[f"x{i}"] for i in range(1, 5)], [q[f"y{i}"] for i in range(1, 5)]
                        words.append(Word(w["text"], min(xs), min(ys), max(xs), max(ys)))
                        labels.append("O" if w.get("is_key") else CORD.get(line["category"], "O"))
            if words:
                out.append((words, labels))
    return out


def batches(data, size: int, rng: random.Random):
    """Pages of similar length together, so little work is spent on padding."""
    order = sorted(range(len(data)), key=lambda i: len(data[i][0]) + rng.random() * 40)
    groups = [order[i:i + size] for i in range(0, len(order), size)]
    rng.shuffle(groups)
    for g in groups:
        long = max(len(data[i][0]) for i in g)
        pad = lambda row, fill: row + [fill] * (long - len(row))  # noqa: E731
        yield (torch.tensor([pad(data[i][0], 1) for i in g]),
               torch.tensor([pad([1] * len(data[i][0]), 0) for i in g]),
               torch.tensor([pad(data[i][1], [0.0] * 6) for i in g]),
               torch.tensor([pad(data[i][2], -100) for i in g]))


def prepare(tokenizer, pages):
    out = []
    for words, labels in pages:
        ids, boxes, first = encode(tokenizer, words, 400)
        target = [-100] * len(ids)  # only the first token of a word is scored
        for w, n in first.items():
            target[n] = LABELS.index(labels[w])
        out.append((ids, boxes, target))
    return out


@torch.inference_mode()
def word_f1(model, data) -> float:
    """F1 over all words that carry a label."""
    model.eval()
    right = found = wanted = 0
    for ids, mask, boxes, target in batches(data, 16, random.Random(0)):
        got = model(ids, mask, boxes).argmax(-1)
        seen = target >= 0
        right += int(((got == target) & (target > 0)).sum())
        found += int(((got > 0) & seen).sum())
        wanted += int((target > 0).sum())
    return 2 * right / max(found + wanted, 1)


def train(model, data, check, epochs: int, lr: float, batch: int, log=print) -> list[dict]:
    rng, history = random.Random(7), []
    parts = [p for p in model.parameters() if p.requires_grad]
    optimiser = torch.optim.AdamW(parts, lr=lr, weight_decay=0.01)
    steps = epochs * -(-len(data) // batch)
    # Warm up for the first 10% of steps, then slow down in a straight line.
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimiser, lambda s: min((s + 1) / max(steps * 0.1, 1), max((steps - s) / (steps * 0.9), 0.0)))
    loss_of = nn.CrossEntropyLoss(ignore_index=-100)
    best, keep = -1.0, None
    for epoch in range(1, epochs + 1):
        model.train()
        start, total, count = time.time(), 0.0, 0
        for ids, mask, boxes, target in batches(data, batch, rng):
            loss = loss_of(model(ids, mask, boxes).flatten(0, 1), target.flatten())
            optimiser.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(parts, 1.0)
            optimiser.step()
            schedule.step()
            total, count = total + loss.item(), count + 1
        f1 = word_f1(model, check)
        history.append({"epoch": epoch, "loss": round(total / count, 4), "check_f1": round(f1, 4)})
        log(history[-1], f"{time.time() - start:.0f}s", flush=True)
        if f1 > best:  # keep the best epoch, not the last one
            best, keep = f1, {n: p.detach().clone() for n, p in model.named_parameters() if p.requires_grad}
    model.load_state_dict(keep, strict=False)
    return history


def score_bills(read, name: str) -> dict:
    """Field scores on made-up bills, for any function that turns words into a ReadBill."""
    out = {}
    for lang in ("all", "en", "bn"):
        s, missed = Score(), 0
        for r in rows(name):
            if lang in ("all", r["truth"]["lang"]):
                bill, before = read([Word(*w[:6], *w[7:]) for w in r["words"]]), s.perfect
                s.add(facts(bill), true_facts(r["truth"]))
                missed += s.perfect == before and not flagged(bill)
        out[lang] = {**s.report(), "wrong_without_warning": missed}
    return out


def main():
    from safetensors.torch import save_file
    from transformers import AutoModel, AutoTokenizer

    args = argparse.ArgumentParser()
    args.add_argument("--epochs", type=int, default=5)
    args.add_argument("--batch", type=int, default=8)
    args.add_argument("--rank", type=int, default=8)
    args.add_argument("--drawn", type=int, default=2000)
    a = args.parse_args()
    torch.manual_seed(7)
    tokenizer = AutoTokenizer.from_pretrained(BASE)
    varied, receipts = made_up("varied"), cord("train")
    ours, extra = made_up("train") + varied[60:], drawn(a.drawn)
    data = prepare(tokenizer, ours + extra + receipts)
    check = prepare(tokenizer, varied[:60] + cord("validation"))  # pages with layouts that training has not seen
    cord_test = prepare(tokenizer, cord("test"))
    print(len(data), "training pages,", len(check), "to pick the best epoch,", len(cord_test), "CORD test pages", flush=True)

    result = {"base": BASE, "training_pages": {"made_up": len(ours), "drawn": len(extra), "cord": len(receipts)},
              "test": {"rules": score_bills(parse, "test")}, "hard": {"rules": score_bills(parse, "hard")}, "cord_test_word_f1": {}, "history": {}, "trained_numbers": {}}
    for name, rank in (("no_lora", 0), ("lora", a.rank)):
        torch.manual_seed(7)
        model = Extractor(AutoModel.from_pretrained(BASE), rank)
        result["trained_numbers"][name] = sum(p.numel() for p in model.parameters() if p.requires_grad)
        print(name, result["trained_numbers"][name], "numbers to train", flush=True)
        result["history"][name] = train(model, data, check, a.epochs, 1e-3, a.batch)
        model.eval()
        result["cord_test_word_f1"][name] = round(word_f1(model, cord_test), 4)
        for part in ("test", "hard"):
            result[part][name] = score_bills(lambda w, m=model: to_bill(w, *predict(m, tokenizer, w)), part)
            if rank:
                result[part]["together"] = score_bills(lambda w, m=model: together(parse(w), to_bill(w, *predict(m, tokenizer, w))), part)
                print("together", part, json.dumps(result[part]["together"]["all"]), flush=True)
            print(name, part, json.dumps(result[part][name]["all"]), flush=True)
    result["all_numbers"] = sum(p.numel() for p in model.parameters())
    folder = ROOT / "models" / "reader"
    folder.mkdir(parents=True, exist_ok=True)
    save_file({k: v.contiguous() for k, v in model.trained().items()}, folder / "weights.safetensors")
    (folder / "config.json").write_text(json.dumps({"base": BASE, "rank": a.rank}) + "\n")
    out = ROOT / "eval" / "results" / "reading_model.json"
    out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
