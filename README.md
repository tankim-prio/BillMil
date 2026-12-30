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
| Reads a photo or PDF of a bill, also when it is dark, slanted, on its side or upside down | Tesseract OCR, own photo cleaning, a second look at every number | Demo and server |
| Finds the supplier, items, quantities, prices, VAT and discount | Rules checked by arithmetic | Demo and server |
| Does the same with a trained model, to compare | PyTorch, own LoRA layers, multilingual E5 | `training/` only. The app uses the rules, because they score higher |
| Compares the bill with the order, the goods received and all other bills | Python, JavaScript copy | Demo and server |
| Looks into a problem and prepares a message to the supplier | LangGraph, Qwen 2.5 through Ollama | Server. The demo shows a recorded run |
| Stops until a person decides, then keeps a record that cannot be changed | LangGraph checkpoints, PostgreSQL | Server |
| Sign-in, three roles, two approvals for large bills | FastAPI, hashed passwords | Server. In the demo you play every role |
| Lets you correct a bill or take it off the list. The record keeps who did it and why | FastAPI, PostgreSQL | Demo and server |
| Answers questions about bills and payment rules | Word search and example questions in the demo. SQL and search by meaning (RAG) on the server | Demo and server |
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
| More billed or received than was ordered | Hold |
| Price above the ordered price | Hold |
| Item was never ordered | Hold |
| Same supplier and amount within 7 days | A person takes a look |
| Items, VAT and discount do not give the total | A person takes a look |
| VAT above 15% | A person takes a look |
| Date in the future | A person takes a look |
| No matching order | A person takes a look |
| Goods have not arrived | Wait |
| None of these | Ready to pay |

**Who may approve.** A clerk adds bills but cannot approve. Nobody can approve a bill that they added. Above 50,000 taka, two people must approve, and one must be the finance director. Bills for the same order are added up, so splitting a large bill does not avoid this. Approving a bill that has a problem needs a written reason. If another decision changed the answer meanwhile, the server asks the person to look again.

**Why ordinary code and not AI?** The same bill must always get the same answer. AI reads and explains. It does not do the maths, and it cannot approve a payment.

## How good is it?

Test programs write every number below into [`eval/results`](eval/results). The demo shows the same files.

**Real receipts.** 625 real scanned shop receipts from Malaysia ([SROIE](https://github.com/zzzDavid/ICDAR-2019-SROIE), CC BY 4.0). They showed problems that my made-up bills had hidden: cash and change under the total, rounding, two-digit years, and one receipt so long that the reader crashed. I used one half to fix the rules. These are the scores on the other half, 295 receipts that I did not look at:

| Read correctly | Before the fixes | After |
| --- | --- | --- |
| Total | 36% | 71% |
| Date | 60% | 83% |
| Shop name | 38% | 73% |

After the fixes, 3 of these receipts had a wrong date or total without a warning. Before, it was 13. These are till receipts in English, not supplier bills, and nobody labelled their items, so quantities and prices are not measured here. [`eval/real_receipts.py`](eval/real_receipts.py) repeats the test.

**Made-up photos.** 150 made-up photos. Their layouts, suppliers and items were never used in training. Another 100 are bad photos: tilted, dark, seen from an angle, on their side or upside down.

| Method | English, fields right (F1) | English, whole bill right | Bangla, fields right (F1) | Bangla, whole bill right | Bad photos, fields right (F1) |
| --- | --- | --- | --- | --- | --- |
| Rules | 0.98 | 89% | 0.87 | 60% | 0.94 |
| Model, last layer only | 0.77 | 12% | 0.66 | 8% | 0.72 |
| Model with LoRA | 0.90 | 60% | 0.77 | 29% | 0.85 |

The rules win, so BillMil uses the rules. Letting the model fill the gaps of the rules gained almost nothing. Still, 69 of the 250 bills had at least one wrong value, so unsure values are marked and a person checks them. All 69 were marked. On 300 fresh bills I first found 15 mistakes without a mark, because nothing on those bills told which number was the price. BillMil now asks in that case, and 400 more fresh bills had none. On fresh layouts about half of the Bangla bills were fully right, so 60% may be a lucky set.

LoRA clearly helps the model. On 100 real shop receipts from CORD, the word score (F1) went from 0.81 to 0.95 while training 301,834 of 118 million numbers. The saved part is 0.6 MB.

**The agent.** Qwen 2.5 (3B) opened the records it needed on 10 of 10 runs, but 3.8 on average, often more than needed. It does not write the message. In the [first test](docs/agent-first-run.json) it turned "120 pieces" into "120 taka" and told a supplier "you've already paid". In the [second](docs/agent-second-run.json) it could only add a first and last line, and those were not worth sending. Now code writes every message.

**Questions.** I wrote 71 new questions before tuning the search.

| Search | New questions understood |
| --- | --- |
| Words only, before tuning | 26 of 71 |
| Words and example questions (the demo) | 51 of 71 |
| Search by meaning with bge-m3 (the server with a model) | 60 of 71 |

I also tried two other search models (58 and 55) and asked three language models to sort the questions (37 to 50), and all were worse. The same person wrote the questions and the examples, so other people's questions may score lower.

The model does not write answers. When it did, one answer said to [call the number on the request](docs/rag-first-answers.json), which is the opposite of the rule. Now it only marks the sentence of the rule that answers the question. It marked the right one on 20 of 24.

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

**A computer for the model** needs about 4 GB of free memory. On a free GitHub runner (4 CPUs, no graphics card) the agent took about 20 seconds and a question 2 to 11 seconds.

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
models/           the trained part of the PyTorch model (0.6 MB)
scripts/          builds the data and sample photos for the demo
docs/             recorded test runs, also the bad ones
tests/            tests for the rules, server and page
.github/          every push is tested, also on PostgreSQL, Docker and Chrome.
                  whole-app-with-model runs everything with the local models
```

## Limits

- I have measured it on real English shop receipts, but not yet on real supplier bills from Bangladesh, and not on real Bangla bills.
- Bangla is read less well than English: about half of the Bangla bills need a correction. Handwriting is not supported. A person checks the values before a bill is compared.
- A number can still be misread without a warning. None of the 250 test photos had this, but earlier versions did.
- The server speaks plain HTTP, so Docker opens it only on your own computer. Put it behind HTTPS before you share it.
- The demo on GitHub Pages forgets your decisions when you refresh. The server keeps them.
- BillMil records that a bill was paid. It does not move money.
- The spending data comes from another company in US dollars, taken from [an earlier project](https://github.com/tankim-prio/AI-Driven-Vendor-Invoice-Intelligence-System).

## Data and licences

Code: MIT. The real receipts for testing are from SROIE (ICDAR 2019, CC BY 4.0). They are not copied into this project. Model training uses [CORD-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) receipts (CC BY 4.0) and [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT). Fonts: SIL Open Font License.
