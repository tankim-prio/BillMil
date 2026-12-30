"""A small trained model that labels every word on a bill.

Base: multilingual-e5-small, which already knows Bangla and English. It stays
frozen. We train three small parts on top of it:
  * LoRA: low-rank changes to the attention layers (written out below)
  * a layer that tells the model where each word sits on the page
  * the final layer that picks a label
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import torch
from torch import nn

from .parse import DIGITS, ReadBill, _solve, _total, find_date, money, readings, rows_of, split_times
from .words import Word

BASE = "intfloat/multilingual-e5-small"
LABELS = ["O", "SUPPLIER", "BILL_NO", "ORDER_NO", "DATE", "ITEM", "QTY", "PRICE", "AMOUNT", "TOTAL"]
SURE = 0.80  # below this, a person must look at the value


class LoRA(nn.Module):
    """W·x becomes W·x + B·A·x · scale. W is frozen; only the thin A and B learn.

    B starts at zero, so before training the model behaves exactly like the base.
    """

    def __init__(self, base: nn.Linear, rank: int = 8, alpha: int = 16, dropout: float = 0.05):
        super().__init__()
        self.base, self.scale, self.dropout = base, alpha / rank, nn.Dropout(dropout)
        self.a = nn.Parameter(torch.empty(rank, base.in_features))
        self.b = nn.Parameter(torch.zeros(base.out_features, rank))
        nn.init.kaiming_uniform_(self.a, a=math.sqrt(5))

    def forward(self, x):
        return self.base(x) + self.dropout(x) @ self.a.T @ self.b.T * self.scale


class Extractor(nn.Module):
    def __init__(self, encoder, rank: int = 8):
        super().__init__()
        self.encoder, self.rank = encoder, rank
        for p in encoder.parameters():
            p.requires_grad = False
        if rank:
            for layer in encoder.encoder.layer:
                attention = layer.attention.self
                attention.query, attention.value = LoRA(attention.query, rank), LoRA(attention.value, rank)
        size = encoder.config.hidden_size
        self.place = nn.Sequential(nn.Linear(6, size), nn.GELU(), nn.Linear(size, size))
        nn.init.zeros_(self.place[2].weight)
        nn.init.zeros_(self.place[2].bias)
        self.head = nn.Sequential(nn.Dropout(0.1), nn.Linear(size, len(LABELS)))

    def forward(self, ids, mask, boxes):
        x = self.encoder.embeddings.word_embeddings(ids) + self.place(boxes)
        return self.head(self.encoder(inputs_embeds=x, attention_mask=mask).last_hidden_state)

    def trained(self) -> dict[str, torch.Tensor]:
        """Only the parts we trained. The base model is downloaded, not stored."""
        return {n: p.detach().half() for n, p in self.named_parameters() if p.requires_grad}


def places(words: list[Word]) -> list[list[float]]:
    """Left, top, right, bottom, width and height of each word, as a share of the printed area."""
    x0, y0 = min(w.x0 for w in words), min(w.y0 for w in words)
    wide = max(max(w.x1 for w in words) - x0, 1)
    high = max(max(w.y1 for w in words) - y0, 1)
    return [[(w.x0 - x0) / wide, (w.y0 - y0) / high, (w.x1 - x0) / wide, (w.y1 - y0) / high,
             (w.x1 - w.x0) / wide, (w.y1 - w.y0) / high] for w in words]


def encode(tokenizer, words: list[Word], limit: int = 512):
    """Token ids, a box for each token, and the position of the first token of each word."""
    text = [w.text.translate(DIGITS) for w in words]
    out = tokenizer(text, is_split_into_words=True, truncation=True, max_length=limit)
    spots, boxes, first = places(words), [], {}
    for n, w in enumerate(out.word_ids()):
        boxes.append([0.0] * 6 if w is None else spots[w])
        if w is not None:
            first.setdefault(w, n)
    return out["input_ids"], boxes, first


def to_bill(words: list[Word], labels: list[str], sure: list[float]) -> ReadBill:
    """Puts labelled words back together. The sums are still checked by ordinary code."""
    tag = {id(w): (label, p) for w, label, p in zip(words, labels, sure)}
    pick = lambda name: [w for w in words if tag[id(w)][0] == name]  # noqa: E731
    bill = ReadBill()
    bill.supplier = " ".join(w.text for w in pick("SUPPLIER"))
    for field, name in (("bill_no", "BILL_NO"), ("order_no", "ORDER_NO")):
        found = [w for w in pick(name) if any(c.isdigit() for c in w.text.translate(DIGITS))]
        if found:
            best = max(found, key=lambda w: tag[id(w)][1])
            setattr(bill, field, best.text.translate(DIGITS).strip(" .:;,#|").upper())
            if tag[id(best)][1] < SURE or best.confidence < 75:
                bill.doubt.append(field)
    bill.date = find_date(" ".join(w.text for w in pick("DATE")))

    table, name = [], ""
    for row in rows_of(words):
        by = {k: [w.text if k == "ITEM" else readings(w) for w in row if tag[id(w)][0] == k] for k in ("ITEM", "QTY", "PRICE", "AMOUNT")}
        numbers = by["QTY"][:1] + by["PRICE"][:1] + by["AMOUNT"][-1:]
        numbers = [t for t in numbers if money(t) is not None]
        item = " ".join(by["ITEM"])
        if len(numbers) >= 2:
            table.append((item or name, numbers))
            name = ""
        elif item:
            name = item
    totals = [readings(w) for w in pick("TOTAL") if money(w.text) is not None]
    bill.lines, signs = _solve(table)
    for field in ("supplier", "bill_no", "date"):
        if not getattr(bill, field):
            bill.doubt.append(field)
    if not _total(bill, totals[-1:], {"vat": None, "discount": None}, signs):
        bill.doubt.append("total")
    return bill


def together(rules: ReadBill, model: ReadBill) -> ReadBill:
    """The rules decide. The model fills what they left empty, and its lines are used when only they add up to the printed total."""
    out = copy.deepcopy(rules)
    if "total" in rules.doubt and "total" not in model.doubt and model.lines:
        out.lines, out.total, out.tax, out.discount = model.lines, model.total, model.tax, model.discount
        out.doubt.remove("total")
    for field in ("supplier", "bill_no", "order_no", "date"):
        if not getattr(out, field) and getattr(model, field):
            setattr(out, field, getattr(model, field))
            if field not in out.doubt:
                out.doubt.append(field)  # nothing proves this value, so a person looks
    return out


class Reader:
    """Loads the trained parts and reads bills: Reader(folder).read(words)."""

    def __init__(self, folder: Path):
        from safetensors.torch import load_file
        from transformers import AutoModel, AutoTokenizer

        info = json.loads((folder / "config.json").read_text())
        self.tokenizer = AutoTokenizer.from_pretrained(info["base"])
        self.model = Extractor(AutoModel.from_pretrained(info["base"]), info["rank"])
        weights = {k: v.float() for k, v in load_file(folder / "weights.safetensors").items()}
        missing = set(self.model.trained()) ^ set(weights)
        if missing:
            raise ValueError(f"weights do not fit the model: {sorted(missing)[:3]}")
        self.model.load_state_dict(weights, strict=False)
        self.model.eval()

    def read(self, words: list[Word]) -> ReadBill:
        words = split_times(words)
        return to_bill(words, *predict(self.model, self.tokenizer, words)) if words else ReadBill()


@torch.inference_mode()
def predict(model, tokenizer, words: list[Word]) -> tuple[list[str], list[float]]:
    ids, boxes, first = encode(tokenizer, words)
    scores = model(torch.tensor([ids]), torch.ones(1, len(ids), dtype=torch.long), torch.tensor([boxes]))[0].softmax(-1)
    best, which = scores.max(-1)
    labels = [LABELS[which[first[n]]] if n in first else "O" for n in range(len(words))]
    return labels, [float(best[first[n]]) if n in first else 0.0 for n in range(len(words))]
