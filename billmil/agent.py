"""The agent that looks into a bill, built with LangGraph.

  look -> use_tool -> look ... -> write -> check_words -> ask_person -> record

* look: chooses the next tool. The local model chooses if there is one, fixed steps if not.
* check_words: every number in the message must come from the bill or from a tool.
  If one does not, the message is thrown away and written from a template.
  The model writes only English. In the first test its Bangla kept the numbers but
  changed their meaning (docs/agent-first-run.json), so Bangla always uses templates.
* ask_person: the graph stops here and is saved. It goes on only when a person decides.
"""
from __future__ import annotations

import json
import operator
import re
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy.orm import Session

from . import db
from .tools import RULE_WORDS, SCHEMA, TOOLS

MOST_STEPS = 5
DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# which tools explain which problem, when no model is there to choose
STEPS = {
    "duplicate": ["find_similar_bills", "supplier_history"], "possible_duplicate": ["find_similar_bills", "supplier_history"],
    "over_quantity": ["find_order", "get_receipts", "search_policy"], "over_price": ["find_order", "search_policy"],
    "not_received": ["find_order", "get_receipts", "search_policy"], "no_order": ["find_order", "search_policy"],
    "not_on_order": ["find_order", "search_policy"], "total_mismatch": ["find_order", "search_policy"],
}


class State(TypedDict, total=False):
    key: int
    bill: dict  # the shape made by view.py, with names filled in
    lang: str
    seen: Annotated[list[dict], operator.add]  # {tool, result, chosen_by}
    next: str | None
    words: str
    chosen_by: str
    message: str
    written_by: str
    why_template: str
    decision: dict


def taka(n: int) -> str:
    return "৳" + (f"{n // 100:,}" if n % 100 == 0 else f"{n / 100:,.2f}")


def template(bill: dict, lang: str) -> str:
    """The message to the supplier. One sentence per problem, in fixed words."""
    bn, out = lang == "bn", []
    for f in bill["result"]["findings"]:
        item = bill["names"].get(f["item"], f["item"])
        if f["code"] == "over_quantity":
            out.append(f"“{item}”: বিলে {f['actual']}, আমরা পেয়েছি {f['expected']}।" if bn else
                       f"{item}: the bill says {f['actual']}, we received {f['expected']}.")
        elif f["code"] == "over_price":
            out.append(f"“{item}”: বিলে দাম {taka(f['actual'])}, অর্ডারে {taka(f['expected'])}।" if bn else
                       f"{item}: the bill says {taka(f['actual'])} each, the order says {taka(f['expected'])}.")
        elif f["code"] == "duplicate":
            out.append(f"এই বিলের টাকা আমরা দিয়েছি {bill['paid_on']} তারিখে।" if bn else f"We already paid this bill on {bill['paid_on']}.")
        elif f["code"] == "possible_duplicate":
            out.append(f"এটা {f['expected']} বিলের মতো দেখাচ্ছে।" if bn else f"It looks the same as bill {f['expected']}.")
        elif f["code"] == "not_on_order":
            out.append(f"“{item}” আমাদের অর্ডারে নেই।" if bn else f"{item} is not on our order.")
        elif f["code"] == "no_order":
            out.append("এর কোনো অর্ডার আমরা খুঁজে পাইনি।" if bn else "We cannot find an order for it.")
        elif f["code"] == "not_received":
            out.append("মাল এখনো আসেনি।" if bn else "The goods have not arrived yet.")
        elif f["code"] == "total_mismatch":
            out.append("পণ্যের দাম যোগ করলে মোটের সাথে মেলে না।" if bn else "The items do not add up to the total.")
    codes = {f["code"] for f in bill["result"]["findings"]}
    if "duplicate" in codes:
        end = "তাই এই কপিটা বাতিল করছি।" if bn else "We are closing this copy."
    elif codes == {"not_received"}:
        end = "কবে পাঠাবেন জানালে ভালো হয়।" if bn else "Please tell us when they will come."
    else:
        end = "দয়া করে সংশোধিত বিল পাঠান।" if bn else "Please send a corrected bill."
    start = f"আপনাদের {bill['id']} বিলটা দেখেছি।" if bn else f"We checked your bill {bill['id']}."
    return " ".join([start, *out, end])


def numbers(text: str) -> set[str]:
    """All numbers in a text. The 4 in "A4 paper" is part of a name, so it does not count."""
    found = re.findall(r"(?<![^\W\d_])(?<!\d)\d[\d,]*(?:\.\d+)?", text.translate(DIGITS))
    return {re.sub(r"\.0+$", "", n.replace(",", "").rstrip(".")).lstrip("0") or "0" for n in found}


def known_numbers(state: State) -> tuple[set[str], set[str]]:
    """Every number on the bill or found by a tool: (all of them, only the money)."""
    out: set[str] = set()
    cash: set[str] = set()

    def walk(x: Any, name: str = ""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, name)
        elif isinstance(x, int) and name in ("price", "total", "at_risk", "extra", "lines_total", "expected", "actual"):
            cash.update(numbers(taka(x)))
        elif x is not None and not isinstance(x, bool):
            out.update(numbers(str(x)))

    bill = {k: v for k, v in state["bill"].items() if k not in ("answers", "names")}
    walk([bill, [s["result"] for s in state.get("seen", [])]])
    return out | cash, cash


def wrong_words(state: State, message: str) -> str:
    """Why this message cannot be used, or an empty string."""
    known, cash = known_numbers(state)
    extra = numbers(message) - known
    if extra:
        return f"numbers that are not in the records: {', '.join(sorted(extra))}"
    if state["bill"]["id"].lower() not in message.lower():
        return "the bill number is missing"
    if (state["lang"] == "bn") != bool(re.search("[\u0980-\u09f1]", message)):
        return "wrong language"
    said_as_money = numbers(" ".join(re.findall(r"(?:৳|tk\.?|taka|bdt)\s*[\d,.]+|[\d,.]+\s*(?:৳|tk\b|taka|bdt)", message, re.I)))
    if said_as_money - cash:
        return f"a count was written as money: {', '.join(sorted(said_as_money - cash))}"
    if re.search(r"\byou(?:'ve|’ve| have)?(?: already)? paid\b", message, re.I):
        return "it says the supplier paid"
    if not 20 <= len(message) <= 700:
        return "too short or too long"
    if re.search(r"\[[^\]]+\]|\b(?:will|have) (?:pay|paid|approve)", message, re.I) and state["bill"]["paid_on"] is None:
        return "it makes a promise or has a blank to fill in"
    return ""


def build(engine, model=None, saver=None):
    def look(state: State) -> dict:
        used = [s["tool"] for s in state.get("seen", [])]
        codes = [f["code"] for f in state["bill"]["result"]["findings"]]
        words = " ".join(RULE_WORDS.get(c, "") for c in codes).strip()
        if len(used) >= MOST_STEPS or not codes:
            return {"next": None}
        if model:
            try:
                reply = model.chat([
                    {"role": "system", "content": "You look into a problem with a supplier's bill. Call one tool that you have "
                     "not used yet and that helps to explain the problem. When you know enough, reply with the word done."},
                    {"role": "user", "content": json.dumps({"problems": state["bill"]["result"]["findings"], "already_used": used,
                                                            "found": [s["result"] for s in state.get("seen", [])]})},
                ], [t for t in SCHEMA if t["function"]["name"] not in used])
                for call in reply.get("tool_calls") or []:
                    name = call["function"]["name"]
                    if name in TOOLS and name not in used:
                        said = (call["function"].get("arguments") or {}).get("words")
                        return {"next": name, "words": str(said or words), "chosen_by": "model"}
                if used:
                    return {"next": None}
            except Exception:  # noqa: BLE001  the model is optional, so any failure means fixed steps
                pass
        todo = [t for c in codes for t in STEPS.get(c, []) if t not in used]
        return {"next": todo[0] if todo else None, "words": words, "chosen_by": "rule"}

    def use_tool(state: State) -> dict:
        name = state["next"]
        with Session(engine) as s:
            extra = {"words": state["words"]} if name == "search_policy" else {}
            return {"seen": [{"tool": name, "result": TOOLS[name](s, state["key"], **extra), "chosen_by": state["chosen_by"]}]}

    def write(state: State) -> dict:
        if not state["bill"]["result"]["findings"]:
            return {"message": "", "written_by": "none"}
        if model and state["lang"] == "en":
            try:
                reply = model.chat([
                    {"role": "system", "content": "Rewrite this message to a supplier in friendly, simple English. "
                     "Keep every number and the bill number exactly. Add no new facts, promises, names or greetings with blanks. "
                     "'We' is the buyer and 'you' is the supplier. At most 4 sentences. Reply with the message only."},
                    {"role": "user", "content": template(state["bill"], state["lang"])}])
                return {"message": reply.get("content", "").strip(), "written_by": "model"}
            except Exception:  # noqa: BLE001
                pass
        return {"message": template(state["bill"], state["lang"]), "written_by": "template"}

    def check_words(state: State) -> dict:
        problem = wrong_words(state, state["message"]) if state["written_by"] == "model" else ""
        if problem:
            return {"message": template(state["bill"], state["lang"]), "written_by": "template", "why_template": problem}
        return {}

    def ask_person(state: State) -> dict:
        return {"decision": interrupt({"message": state["message"]})}

    def record(state: State) -> dict:
        d = state["decision"]
        with Session(engine) as s, s.begin():
            s.add(db.DecisionRow(bill_key=state["key"], action=d["action"], by=d["by"], note=d.get("note", "")))
        return {}

    g = StateGraph(State)
    for f in (look, use_tool, write, check_words, ask_person, record):
        g.add_node(f.__name__, f)
    g.add_edge(START, "look")
    g.add_conditional_edges("look", lambda s: "use_tool" if s.get("next") else "write", ["use_tool", "write"])
    g.add_edge("use_tool", "look")
    g.add_edge("write", "check_words")
    g.add_edge("check_words", "ask_person")
    g.add_edge("ask_person", "record")
    g.add_edge("record", END)
    return g.compile(checkpointer=saver)


def resume(graph, thread: dict, decision: dict) -> None:
    graph.invoke(Command(resume=decision), thread)
