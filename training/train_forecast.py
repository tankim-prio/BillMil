"""How much will we pay in the next 4 weeks? Compares a small PyTorch model with simple averages.

Each test week is predicted using only the weeks before it. Whatever wins is what
the demo shows, even if it is a plain average.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

import torch
from torch import nn

ROOT = Path(__file__).resolve().parent.parent
LOOK, AHEAD, TESTS = 8, 4, 16


def next_total_nn(weeks: list[float]) -> float:
    """Trains on every 8-week window seen so far, then predicts the total of the next 4 weeks."""
    torch.manual_seed(7)
    x, y = [], []
    for i in range(LOOK, len(weeks) - AHEAD + 1):
        level = statistics.mean(weeks[i - LOOK:i])  # work in shares of the recent average
        x.append([w / level - 1 for w in weeks[i - LOOK:i]])
        y.append([sum(weeks[i:i + AHEAD]) / AHEAD / level - 1])
    model = nn.Sequential(nn.Linear(LOOK, 8), nn.Tanh(), nn.Linear(8, 1))
    optimiser = torch.optim.AdamW(model.parameters(), lr=1e-2, weight_decay=0.1)
    x, y = torch.tensor(x), torch.tensor(y)
    for _ in range(300):
        optimiser.zero_grad()
        nn.functional.smooth_l1_loss(model(x), y).backward()
        optimiser.step()
    level = statistics.mean(weeks[-LOOK:])
    with torch.inference_mode():
        out = model(torch.tensor([[w / level - 1 for w in weeks[-LOOK:]]])).item()
    return (1 + out) * level * AHEAD


METHODS = {
    "last_week": lambda w: w[-1] * AHEAD,
    "average_4": lambda w: statistics.mean(w[-4:]) * AHEAD,
    "average_8": lambda w: statistics.mean(w[-8:]) * AHEAD,
    "pytorch": next_total_nn,
}


def main():
    data = json.loads((ROOT / "data" / "spending" / "weekly.json").read_text())
    weeks = [float(v) for v in data["totals"]]
    ends = range(len(weeks) - AHEAD - TESTS + 1, len(weeks) - AHEAD + 1)
    errors = {}
    for name, predict in METHODS.items():
        errors[name] = [predict(weeks[:e]) / sum(weeks[e:e + AHEAD]) - 1 for e in ends]
        print(name, f"{100 * statistics.mean(abs(x) for x in errors[name]):.1f}%")
    score = {n: round(statistics.mean(abs(x) for x in e), 4) for n, e in errors.items()}
    best = min(score, key=score.get)
    guess = METHODS[best](weeks)
    off = sorted(abs(x) for x in errors[best])[int(0.8 * TESTS)]  # 8 of 10 past guesses were at least this close
    out = {"source": data["source"], "currency": data["currency"], "from": data["from"], "weeks": [round(w) for w in weeks],
           "tests": TESTS, "average_error": score, "used": best,
           "next_4_weeks": round(guess), "low": round(guess * (1 - off)), "high": round(guess * (1 + off))}
    (ROOT / "eval" / "results" / "forecast.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    sys.exit(main())
