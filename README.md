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
| Reads a photo or PDF of a bill, also when it is tilted or on its side | Tesseract OCR, own straightening step | Demo and server |
| Finds the supplier, items, quantities, prices, VAT and discount | Rules checked by arithmetic | Demo and server |
| Does the same with a trained model, to compare | PyTorch, own LoRA layers, multilingual E5 | `training/` only. The app uses the rules, because they score higher |
| Compares the bill with the order, the goods received and all other bills | Python, JavaScript copy | Demo and server |
| Looks into a problem and prepares a message to the supplier | LangGraph, Qwen 2.5 through Ollama | Server. The demo shows a recorded run |
| Stops until a person decides, then keeps a record that cannot be changed | LangGraph checkpoints, PostgreSQL | Server |
| Sign-in, three roles, two approvals for large bills | FastAPI, hashed passwords | Server. In the demo you play every role |
| Answers questions about bills and payment rules | Word search in the demo. SQL, search by meaning and written answers (RAG) on the server | Demo and server |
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
| Same supplier and number as a paid bill | Hold |
| Same supplier and number as a bill that is waiting or approved | Hold |
| More billed than received, after taking off what other bills already used | Hold |
| Price above the ordered price | Hold |
| Item was never ordered | Hold |
| Same supplier and amount within 7 days | A person takes a look |
| Items, VAT and discount do not give the total | A person takes a look |
| VAT above 15% | A person takes a look |
| Date in the future | A person takes a look |
| No matching order | A person takes a look |
| Goods have not arrived | Wait |
| None of these | Ready to pay |

**Who may approve.** A clerk adds bills but cannot approve. Nobody can approve a bill that they added. Above 50,000 taka, two people must approve, and one must be the finance director. Approving a bill that has a problem needs a written reason. If another decision changed the answer meanwhile, the server asks the person to look again.

**Why ordinary code and not AI?** The same bill must always get the same answer. AI reads and explains. It does not do the maths, and it cannot approve a payment.

## How good is it?

Test programs write every number below into [`eval/results`](eval/results). The demo shows the same files.

**Reading a photo.** 150 made-up photos. Their layouts, suppliers and items were never used in training. Another 100 are bad photos: tilted, dark, seen from an angle, on their side or upside down.

| Method | English, fields right (F1) | English, whole bill right | Bangla, fields right (F1) | Bangla, whole bill right | Bad photos, fields right (F1) |
| --- | --- | --- | --- | --- | --- |
| Rules | 0.96 | 73% | 0.69 | 12% | 0.55 |
| Model, last layer only | 0.67 | 0% | 0.48 | 0% | 0.37 |
| Model with LoRA | 0.78 | 28% | 0.57 | 1% | 0.50 |

The rules win, so BillMil uses the rules. Still, 170 of the 250 bills had at least one wrong number, so unsure values are marked and a person checks them. All 170 were marked.

LoRA clearly helps the model. On 100 real shop receipts from CORD, the word score (F1) went from 0.82 to 0.88 while training 301,834 of 118 million numbers. The saved part is 0.6 MB.

**The agent.** Qwen 2.5 (3B) opened the records it needed on 10 of 10 runs, but 4 on average, often more than needed. It does not write the message. In the [first test](docs/agent-first-run.json) it turned "120 pieces" into "120 taka" and told a supplier "you've already paid". In the [second](docs/agent-second-run.json) it could only add a first and last line, and those were not worth sending. Now code writes every message.

**Questions.** I wrote 40 new questions before tuning the search. Word search alone understands 27 of them. Search by meaning (bge-m3) on the server raises that to 31. The model may write an answer in English, but it must match the rule it came from. Only 2 of 8 did, so most answers show the rule itself. On the 73 questions used for tuning the score is 73, which says little.

**The forecast.** Tested on 16 past dates, each time with older data only. The average of the last 8 weeks was off by 10.9%. A small PyTorch model was off by 20.8%, so BillMil uses the average. 49 weeks of data are too few for the model.

## Run it yourself

**With Docker**, for the server, database and agent:

```bash
git clone https://github.com/tankim-prio/BillMil.git
cd BillMil
docker compose up                   # open http://localhost:8000
docker compose --profile model up   # the same, with Qwen 2.5 and search by meaning (about 3 GB)
```

The first page asks you to create the finance director's account. Everything runs on your computer. There is no paid service and no key. API pages are at `http://localhost:8000/docs`.

**Without Docker** (Python 3.10 or newer, plus Tesseract with Bangla to read photos):

```bash
pip install -r requirements-dev.txt
pytest
python -m api.main                  # uses SQLite when DATABASE_URL is not set
```

**Training** runs on a free GitHub runner: open Actions, choose `train-reader`, press Run. On your own computer: `pip install -r requirements-model.txt` and `python training/train_reader.py`.

## Files

```text
billmil/          checking rules, approvals, sign-in, agent, questions, database
billmil/reading/  OCR, value finder, PyTorch model
api/              FastAPI server
demo/             the web page, which also runs without a server
training/         made-up bill generator and training loops
eval/             test programs and their results
data/             made-up orders, bills and payment rules
tests/            tests for the rules, server and page, also run on PostgreSQL, Docker and Chrome on every push
```

## Limits

- The training and test photos are made up. I have not measured it on real supplier bills yet.
- Bangla is read much less well than English, and handwriting is not supported. A person checks the values before a bill is compared.
- A number can still be misread without a warning. None of the 250 test photos had this, but an earlier version missed 2 in 180.
- The server speaks plain HTTP, so Docker opens it only on your own computer. Put it behind HTTPS before you share it.
- The demo on GitHub Pages forgets your decisions when you refresh. The server keeps them.
- BillMil records that a bill was paid. It does not move money.
- The spending data comes from another company in US dollars, taken from [an earlier project](https://github.com/tankim-prio/AI-Driven-Vendor-Invoice-Intelligence-System).

## Data and licences

Code: MIT. Model training uses [CORD-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) receipts (CC BY 4.0) and [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT). Fonts: SIL Open Font License.
