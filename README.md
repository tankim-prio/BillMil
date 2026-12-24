# BillMil

**Catches wrong and repeat bills before you pay.**

### [▶ Try the live demo](https://tankim-prio.github.io/BillMil/)

No login and nothing to install. Try the samples, or use a photo of your own bill. The photo stays on your computer.

![BillMil flags a bill that charges for 120 cones of thread when 100 arrived](docs/images/check.png)

## The problem

Companies pay supplier bills every day. Someone has to compare each bill with the order and with the goods that arrived. When that check is rushed, a company can pay for goods it never got, or pay the same bill twice.

BillMil does the comparison and answers in one line. For example: 100 cones of thread arrived, the bill charges for 120, so BillMil says **"Do not pay yet: ৳1,700 extra"** and prepares a message for the supplier.

## What it does

| Step | Built with | Where it runs |
| --- | --- | --- |
| Reads a photo or PDF of a bill, in Bangla or English | Tesseract OCR | Demo and server |
| Finds the supplier, items, quantities and prices | Rules checked by arithmetic | Demo and server |
| Does the same with a trained model, to compare | PyTorch, own LoRA layers, multilingual E5 | `training/`, `billmil/reading/model.py` |
| Compares the bill with the order, the goods received and past bills | Python, JavaScript copy | Demo and server |
| Looks into a problem and drafts a message to the supplier | LangGraph, Qwen 2.5 through Ollama | Server. The demo shows a recorded run |
| Stops and waits until a person decides, then keeps a record | LangGraph checkpoints, PostgreSQL | Server |
| Answers questions about bills and payment rules | Fixed SQL queries, BM25 search | Demo and server |
| Estimates spending for the next 4 weeks | Average, tested against a PyTorch model | Demo and server |

```mermaid
flowchart LR
  A[Photo or PDF] --> B[OCR] --> C[Find the values] --> D{Sure?}
  D -- no --> P[Person corrects] --> E
  D -- yes --> E[Compare with order,\ngoods and past bills]
  E -- matches --> H[Person approves]
  E -- problem --> F[Agent looks into it\nand drafts a message] --> H
  H --> R[(Record)]
```

## How a bill is checked

| Check | Result |
| --- | --- |
| A number is unclear | A person confirms it first |
| Same supplier and bill number as a paid bill | Hold |
| More billed than received, or already paid for | Hold |
| Price above the ordered price | Hold |
| Item was never ordered | Hold |
| Same supplier and amount within 7 days | A person takes a look |
| Lines do not add up to the total | A person takes a look |
| No matching order | A person takes a look |
| Goods have not arrived | Wait |
| None of these | Ready to pay |

**Why ordinary code and not AI?** The same bill must always get the same answer. AI reads and explains. It does not do the maths, and it cannot approve a payment.

## How good is it?

Test programs write every number below into [`eval/results`](eval/results). The demo shows the same files.

**Reading a photo.** 150 made-up photos, with layouts, suppliers and items that were not used in training:

| Method | English: fields right (F1) | English: whole bill right | Bangla: fields right (F1) | Bangla: whole bill right |
| --- | --- | --- | --- | --- |
| Rules | 0.95 | 70% | 0.64 | 12% |
| Model, last layer only | 0.62 | 0% | 0.44 | 0% |
| Model with LoRA | 0.83 | 43% | 0.53 | 5% |

The rules win on new layouts, so BillMil uses the rules. Every wrong bill was marked for a person to look at (93 of 93 for the rules).

LoRA clearly helps the model. On 100 real shop receipts from CORD, the word score (F1) went from 0.83 to 0.94 while training 301,834 of 118 million numbers. The saved part is 0.6 MB. It scored 0.97 on layouts it had seen, so it probably learned those three too closely. More training layouts are the next thing to try.

**The agent.** I ran Qwen 2.5 (3B) on five problem bills in two languages. In the [first run](docs/agent-first-run.json) all numbers were right, but some meanings were not. It turned "120 pieces" into "120 taka" in Bangla, and told a supplier "you've already paid". So I added two checks and stopped using the model for Bangla. In the [latest run](eval/results/agent.json) it opened the records it needed on 10 of 10 runs, but often opened more than it needed. 4 of its 5 English messages passed. The fifth again said the supplier had paid, and the new check replaced it with fixed sentences.

**The forecast.** Tested on 16 past dates, each time with older data only. The average of the last 8 weeks was off by 10.9%. A small PyTorch model was off by 20.8%, so BillMil uses the average. 49 weeks of data are too few for the model.

**Questions.** 40 of 40 test questions were understood. I wrote these questions and tuned the search with them, so expect less on new ones.

## Run it yourself

**With Docker**, for the server, database and agent:

```bash
git clone https://github.com/tankim-prio/BillMil.git
cd BillMil
docker compose up                   # open http://localhost:8000
docker compose --profile model up   # the same, with Qwen 2.5 choosing steps and writing English drafts (about 2 GB)
```

Everything runs on your computer. There is no paid service and no key. API pages are at `http://localhost:8000/docs`.

**Without Docker** (Python 3.10 or newer, plus Tesseract with Bangla to read photos):

```bash
pip install -r requirements-dev.txt
pytest
python -m api.main                  # uses SQLite when DATABASE_URL is not set
```

**Training** runs on a free GitHub runner: open Actions, choose `train-reader`, press Run. On your own computer: `pip install -r requirements-model.txt` and `python training/train_reader.py`.

## Files

```text
billmil/          checking rules, agent, questions, database
billmil/reading/  OCR, value finder, PyTorch model
api/              FastAPI server
demo/             the web page, which also runs without a server
training/         made-up bill generator and training loops
eval/             test programs and their results
data/             made-up orders, bills and payment rules
tests/            54 tests, also run against PostgreSQL and Docker on every push
```

## Limits

- The training and test photos are made up. I have not measured it on real supplier bills yet.
- Handwriting is not supported. Bangla letters are read less well than English ones, so a person checks the values before a bill is compared.
- The server has no sign-in, so Docker opens it only on your own computer.
- The demo on GitHub Pages forgets your decisions when you refresh. The server keeps them.
- The spending data comes from another company in US dollars, taken from [an earlier project](https://github.com/tankim-prio/AI-Driven-Vendor-Invoice-Intelligence-System).

## Data and licences

Code: MIT. Model training uses [CORD-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) receipts (CC BY 4.0) and [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT). Fonts: SIL Open Font License.
