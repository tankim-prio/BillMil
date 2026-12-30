"""Trains the small network that reads numbers (billmil/reading/numbers.py) with a plain PyTorch loop.

python training/train_numbers.py FONTS [RECEIPTS]        about 1 hour on 2 CPUs

FONTS: a folder with .ttf files named <family>-<bengali|latin>-<weight>.ttf. The published network
used about 45 free families: training/fonts, 20 from npm (@fontsource), and SiyamRupali, Mukti,
Lohit and others from github.com/maateen/bangla-web-fonts and Debian's fonts-beng-extra. Only
fonts with a free licence were used, and they are not copied into this project. SolaimanLipi and
Kalpurush, common in Bangladesh, were left out on purpose, to test on fonts it has never seen.
RECEIPTS: SROIE's data folder. Only the half named "tuning" in eval/real_receipts.py is used.
"""
from __future__ import annotations

import csv
import io
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from torch import nn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from billmil.reading.numbers import FOLDER, HIGH, LETTERS, WIDEST, crop  # noqa: E402

BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


@lru_cache(maxsize=400)
def font(path: str, size: int):
    return ImageFont.truetype(path, size)


def some_text(rng: random.Random) -> str:
    n = int(10 ** rng.uniform(0, 6.3))
    kind = rng.random()
    if kind < 0.42:
        t = rng.choice([f"{n:,}", str(n), f"{n:,}.00", f"{n / 100:,.2f}", f"{n / 100:.2f}", f"{n}/-", f"{n:,}/-"])
        return rng.choice(["৳", "৳", "", "", "", "RM", "TK"]) + t
    if kind < 0.6:
        return rng.choice([str(rng.randint(1, 999)), str(rng.randint(1, 20)), f"{rng.randint(1, 300)}.5", f"{rng.randint(1, 99)}x", f"{rng.randint(1, 500)}%", f"({n})"])
    if kind < 0.76:
        d, m, y = rng.randint(1, 31), rng.randint(1, 12), rng.randint(2010, 2032)
        s = rng.choice("/-.")
        return rng.choice([f"{d:02d}{s}{m:02d}{s}{y}", f"{y}{s}{m:02d}{s}{d:02d}", f"{d:02d}{s}{m:02d}{s}{y % 100}", f"{d}{s}{m}{s}{y}", f"{d:02d}:{rng.randint(0, 59):02d}"])
    letters = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(rng.randint(1, 4)))
    return rng.choice([f"{letters}-{rng.randint(10, 99999)}", f"PO-{rng.randint(100, 9999)}", f"{letters}{rng.randint(1, 9999)}", f"{letters}/{rng.randint(1, 99)}/{rng.randint(10, 9999)}"])


def draw(seed: int, folder: str) -> tuple[np.ndarray, str]:
    """One number the way a phone or a cheap printer shows it, cut out as roughly as OCR does."""
    rng = random.Random(f"number-{seed}")
    bengali = _fonts(folder, "bengali")
    latin = _fonts(folder, "latin")
    text = some_text(rng)
    b = rng.choice(bengali)
    if rng.random() < 0.65:
        text = text.translate(BN)
    pair = b.replace("-bengali-", "-latin-")
    if text[0] == "৳" or text != text.translate({v: k for k, v in BN.items()}):
        l = pair if Path(pair).exists() else rng.choice(latin)  # noqa: E741
    else:
        l = rng.choice(latin)  # noqa: E741
    size = rng.randint(16, 46)
    paper, ink = rng.randint(150, 255), rng.randint(0, 90)
    im = Image.new("L", (size * (len(text) + 6), size * 4), paper)
    d = ImageDraw.Draw(im)
    x, y, boxes = size * 2.0, size * 2.4, []
    for c in text:
        f = font(b if c in "৳০১২৩৪৫৬৭৮৯" else l, size)
        boxes.append(d.textbbox((x, y), c, font=f, anchor="ls"))
        d.text((x, y), c, font=f, fill=ink, anchor="ls")
        x += f.getlength(c) + (rng.uniform(-0.3, 1.2) if rng.random() < 0.3 else 0)
    x0, y0, x1, y1 = min(q[0] for q in boxes), min(q[1] for q in boxes), max(q[2] for q in boxes), max(q[3] for q in boxes)
    if rng.random() < 0.25:  # a line of the table
        at = rng.choice([y1 + rng.uniform(2, size * 0.4), y0 - rng.uniform(2, size * 0.4)])
        d.line((0, at, im.width, at), fill=ink, width=rng.randint(1, 3))
    if rng.random() < 0.2:  # a neighbour
        d.text((x1 + size * rng.uniform(0.25, 0.5), y), rng.choice("|)x5SR-।"), font=font(l, size), fill=ink, anchor="ls")
    if rng.random() < 0.6:
        im = im.rotate(rng.uniform(-2, 2), resample=Image.Resampling.BICUBIC, center=((x0 + x1) / 2, (y0 + y1) / 2), fillcolor=paper)
    if rng.random() < 0.35:  # dots or gaps of a cheap printer
        a = np.asarray(im).copy()
        holes = np.random.default_rng(seed).random(a.shape) < rng.uniform(0.05, 0.3)
        a[holes] = paper
        im = Image.fromarray(a)
    im = im.filter(ImageFilter.GaussianBlur(rng.uniform(0, size / 22)))
    a = np.asarray(im, dtype=np.float32) + np.random.default_rng(seed + 1).normal(0, rng.uniform(0, 14), (im.height, im.width))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    if rng.random() < 0.5:
        out = io.BytesIO()
        im.save(out, "JPEG", quality=rng.randint(35, 90))
        im = Image.open(out)
    h = y1 - y0
    j = lambda k: rng.gauss(0, k) * h  # noqa: E731
    cut = crop(im, (x0 + j(0.06), y0 + j(0.07), x1 + j(0.06), y1 + j(0.07)))
    if rng.random() < 0.4:  # wide and narrow letters
        wide = min(max(round(cut.shape[1] * rng.uniform(0.8, 1.25)), 8), WIDEST)
        cut = np.asarray(Image.fromarray(cut).resize((wide, HIGH), Image.Resampling.BILINEAR))
    return cut, text


@lru_cache
def _fonts(folder: str, script: str) -> list[str]:
    return sorted(str(p) for p in Path(folder).glob(f"*-{script}-[47]00.ttf"))


def _pack(job) -> list[tuple[np.ndarray, str]]:
    first, count, folder = job
    return [((a * 255).astype(np.uint8), t) for a, t in (draw(s, folder) for s in range(first, first + count))]


def real(folder: Path) -> list[tuple[np.ndarray, str]]:
    """Numbers from real receipts. Lines with other words are left out."""
    from eval.real_receipts import half

    out = []
    for key in sorted((folder / "key").glob("*.json")):
        if half(key.stem) != "tuning" or not (folder / "img" / f"{key.stem}.jpg").exists():
            continue
        page = Image.open(folder / "img" / f"{key.stem}.jpg").convert("L")
        for row in csv.reader(open(folder / "box" / f"{key.stem}.csv", encoding="utf-8", errors="replace")):
            text = ",".join(row[8:]).strip()
            if 0 < len(text) <= 16 and any(c.isdigit() for c in text) and all(c in LETTERS for c in text):
                x0, y0, x1, y1 = int(row[0]), int(row[1]), int(row[4]), int(row[5])
                h = y1 - y0  # these boxes already have some room above and below
                out.append(((crop(page, (x0 + h * 0.05, y0 + h * 0.12, x1 - h * 0.05, y1 - h * 0.12)) * 255).astype(np.uint8), text))
    return out


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        shape = [(1, 16, (2, 2)), (16, 32, (2, 2)), (32, 64, (2, 1)), (64, 64, (2, 1))]
        self.looks = nn.ModuleList([nn.Sequential(nn.Conv2d(a, b, 3, padding=1), nn.BatchNorm2d(b), nn.ReLU()) for a, b, _ in shape])
        self.pools = [p for *_, p in shape]
        self.around = nn.Sequential(nn.Conv2d(128, 160, (1, 5), padding=(0, 2)), nn.BatchNorm2d(160), nn.ReLU(), nn.Dropout(0.1),
                                    nn.Conv2d(160, 160, (1, 5), padding=(0, 2)), nn.BatchNorm2d(160), nn.ReLU(), nn.Dropout(0.1))
        self.last = nn.Conv2d(160, len(LETTERS) + 1, 1)

    def forward(self, x):
        for look, p in zip(self.looks, self.pools):
            x = nn.functional.max_pool2d(look(x), p)
        return self.last(self.around(x.flatten(1, 2).unsqueeze(2)))[:, :, 0].permute(2, 0, 1).log_softmax(-1)

    def layers(self) -> list[dict]:
        """The batch norms are folded into the layers before them, so the app needs only one kind of layer."""
        def fold(c, n):
            k = n.weight / (n.running_var + n.eps).sqrt()
            return (c.weight * k[:, None, None, None]).detach().numpy(), ((c.bias - n.running_mean) * k + n.bias).detach().numpy()

        out = [dict(zip("wb", fold(s[0], s[1])), pool=p) for s, p in zip(self.looks, self.pools)]
        out[-1]["flatten"] = True
        out += [dict(zip("wb", fold(self.around[i], self.around[i + 1])), pool=(1, 1)) for i in (0, 4)]
        return [*out, {"w": self.last.weight.detach().numpy(), "b": self.last.bias.detach().numpy(), "pool": (1, 1)}]


def batch(items):
    wide = max(a.shape[1] for a, _ in items)
    x = torch.zeros(len(items), 1, HIGH, (wide + 3) // 4 * 4)
    for n, (a, _) in enumerate(items):
        x[n, 0, :, : a.shape[1]] = torch.from_numpy(a.astype(np.float32) / 255)
    return (x, torch.tensor([LETTERS.index(c) + 1 for _, t in items for c in t]),
            torch.tensor([max(a.shape[1] // 4, 1) for a, _ in items]), torch.tensor([len(t) for _, t in items]))


@torch.inference_mode()
def right(net, items) -> float:
    net.eval()
    ok = 0
    for i in range(0, len(items), 128):
        part = items[i:i + 128]
        x, _, steps, _ = batch(part)
        best = net(x).argmax(-1).T
        for row, n, (_, t) in zip(best, steps, part):
            ids = [int(k) for k in row[:n]]
            ok += "".join(LETTERS[k - 1] for k, before in zip(ids, [0, *ids]) if k and k != before) == t
    return ok / max(len(items), 1)


def main(fonts: str, receipts: str | None = None, count: int = 60_000, epochs: int = 12):
    torch.manual_seed(3)
    start = time.time()
    with ProcessPoolExecutor() as pool:
        packs = list(pool.map(_pack, [(i, 500, fonts) for i in range(0, count + 2000, 500)]))
    made = [x for p in packs for x in p]
    made, check = made[:count], made[count:]
    seen = real(Path(receipts)) if receipts else []
    random.Random(4).shuffle(seen)
    real_check, seen = seen[: len(seen) // 10], seen[len(seen) // 10:]
    data = [x for x in made + seen * 3 if x[0].shape[1] // 4 >= len(x[1]) and x[0].shape[1] <= WIDEST]
    print(len(made), "drawn,", len(seen), "from real receipts,", round(time.time() - start), "s", flush=True)
    net = Net()
    print(sum(p.numel() for p in net.parameters()), "numbers to train", flush=True)
    size, rng = 64, random.Random(5)
    steps = epochs * (len(data) // size)
    optimiser = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimiser, 3e-3, total_steps=steps + 1, pct_start=0.15)
    loss_of = nn.CTCLoss(zero_infinity=True)
    for epoch in range(1, epochs + 1):
        net.train()
        order = sorted(range(len(data)), key=lambda i: data[i][0].shape[1] + rng.random() * 30)
        groups = [order[i:i + size] for i in range(0, len(order) - size + 1, size)]
        rng.shuffle(groups)
        total = 0.0
        for g in groups:
            x, target, steps_in, long = batch([data[i] for i in g])
            loss = loss_of(net(x), target, steps_in, long)
            optimiser.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 2.0)
            optimiser.step()
            schedule.step()
            total += loss.item()
        print({"epoch": epoch, "loss": round(total / len(groups), 4), "drawn_right": round(right(net, check), 4),
               "real_right": round(right(net, real_check), 4)}, round(time.time() - start), "s", flush=True)
    net.eval()
    FOLDER.mkdir(exist_ok=True)
    layers = net.layers()
    np.concatenate([x[k].ravel() for x in layers for k in "wb"]).astype("<f2").tofile(FOLDER / "weights.bin")
    (FOLDER / "layers.json").write_text(json.dumps([{**x, "w": x["w"].shape, "b": x["b"].shape} for x in layers]) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:3])
