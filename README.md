# BillMil

**Catches wrong and repeat bills before you pay.**

### [▶ Try the live demo](https://tankim-prio.github.io/BillMil/)

No login and nothing to install. Works in Bangla and English, on a phone or a computer.

![BillMil flags a bill that charges for 120 cones of thread when 100 arrived](docs/images/check.png)

## The problem

Companies pay supplier bills every day. Someone has to compare each bill with the order and with the goods that arrived. When that check is rushed, a company can pay for goods it never got, or pay the same bill twice.

BillMil does the comparison and answers in one line. For example: 100 cones of thread arrived, the bill charges for 120, so BillMil says **"Do not pay yet: ৳1,700 extra"** and prepares a message for the supplier.

## What works today

This is step 1 of 5. The table shows what is built and what is planned.

| Part | Built with | Status |
| --- | --- | --- |
| Compare a bill with the order, goods received and past bills | Python | Working |
| Ask a person when a number is unclear | Python, JavaScript | Working |
| Approve or send back, with a message for the supplier | JavaScript | Working in the demo |
| Read a photo or PDF | Tesseract OCR | Step 2 |
| API, database and an agent that looks into problems | FastAPI, PostgreSQL, LangGraph, Docker | Step 3 |
| Own model that finds the supplier, items and prices | PyTorch, LoRA | Step 4 |
| Typed questions and a 4-week spending forecast | RAG, SQL, PyTorch | Step 5 |

There is no AI in the project yet. The six bills, orders and suppliers in the demo are made up.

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

**Why ordinary code and not AI?** The same bill must always get the same answer. AI will read and explain. It will not do the maths, and it will not approve a payment.

The Python code decides and writes `demo/data.json`. The web page only shows those results. A test fails if the two ever differ.

## Run it yourself

You need Python 3.10 or newer.

```bash
git clone https://github.com/tankim-prio/BillMil.git
cd BillMil
pip install -r requirements-dev.txt
pytest                                  # run the tests
python scripts/build_demo.py            # check the sample bills again
python -m http.server -d demo 8000      # open http://localhost:8000
```

To try your own case, edit the files in `data/sample/` and run the last two commands.

## Files

```text
billmil/        checking rules and data types
data/sample/    made-up orders, goods received and bills
demo/           the web page
scripts/        builds demo/data.json from the Python results
tests/          tests for the rules and the demo
```

## Limits

- It cannot read a photo or PDF yet.
- Decisions in the demo are forgotten when you refresh the page.
- It does not handle tax, discounts, returns or foreign currency.
- The 7-day window for suspicious amounts is a starting guess. It can be changed in `Policy`.

## Licence

[MIT](LICENSE)
