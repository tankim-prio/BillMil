import random

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

from billmil.reading.model import LABELS, Extractor, LoRA, to_bill  # noqa: E402
from billmil.reading.words import Word  # noqa: E402
from training.train_reader import train, word_f1  # noqa: E402


def tiny(rank=4):
    torch.manual_seed(0)
    config = transformers.BertConfig(vocab_size=50, hidden_size=32, num_hidden_layers=2, num_attention_heads=2,
                                     intermediate_size=64, max_position_embeddings=64)
    return Extractor(transformers.BertModel(config), rank)


def test_lora_changes_nothing_before_training():
    base = torch.nn.Linear(6, 5)
    x = torch.randn(3, 6)
    assert torch.equal(LoRA(base)(x), base(x))


def test_only_the_small_parts_learn():
    names = {n for n, p in tiny().named_parameters() if p.requires_grad}
    assert names and all(n.endswith((".a", ".b")) or n.startswith(("place", "head")) for n in names)
    assert not any(n.endswith((".a", ".b")) for n in tiny(0).trained())


def test_the_loop_learns_a_simple_rule():
    rng, data = random.Random(1), []
    for _ in range(48):
        ids = [rng.randrange(5, 50) for _ in range(12)]
        x = [rng.random() for _ in ids]
        # the label depends on where the word sits, so the place layer must work
        data.append((ids, [[v, 0, v, 0, 0, 0] for v in x], [LABELS.index("TOTAL") if v > 0.6 else 0 for v in x]))
    model = tiny()
    frozen = model.encoder.embeddings.word_embeddings.weight.clone()
    history = train(model, data[:40], data[40:], epochs=25, lr=1e-2, batch=8, log=lambda *a, **k: None)
    assert history[-1]["loss"] < history[0]["loss"] / 2
    assert word_f1(model, data[40:]) > 0.85
    assert torch.equal(frozen, model.encoder.embeddings.word_embeddings.weight)


def test_labels_become_a_bill():
    row = lambda y, *ws: [Word(t, x, y, x + 60, y + 20) for t, x in ws]  # noqa: E731
    words = row(0, ("Padma", 0), ("Traders", 70)) + row(40, ("PT-1", 0), ("20/12/2026", 300)) + \
        row(80, ("Thread", 0), ("120", 200), ("৮৮৫", 300), ("৮১০,২০০", 400)) + row(120, ("Total", 0), ("810,200", 400))
    labels = ["SUPPLIER"] * 2 + ["BILL_NO", "DATE", "ITEM", "QTY", "PRICE", "AMOUNT", "O", "TOTAL"]
    bill = to_bill(words, labels, [0.99] * len(words))
    assert (bill.supplier, bill.bill_no, bill.date, bill.total) == ("Padma Traders", "PT-1", "2026-12-20", 1020000)
    assert [(x.item, x.quantity, x.price) for x in bill.lines] == [("Thread", 120, 8500)]
