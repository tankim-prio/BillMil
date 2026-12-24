"""The agent that looks into a bill, built with LangGraph.

  look -> use_tool -> look ... -> write -> check_words -> ask_person -> record

* look: chooses the next tool. The local model chooses if there is one, fixed steps if not.
* write: ordinary code writes the facts. The model may only add a friendly first and last
  line in English. In the first tests it kept the numbers but changed what they meant
  (docs/agent-first-run.json), so facts never pass through the model.
* check_words: a line that holds a number, a promise, a threat or a "no" is thrown away.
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
# which tools explain which problem, when no model is there to choose
STEPS = {
    "duplicate": ["find_similar_bills", "supplier_history"], "repeat": ["find_similar_bills", "supplier_history"],
    "possible_duplicate": ["find_similar_bills", "supplier_history"],
    "over_quantity": ["find_order", "get_receipts", "search_policy"], "over_price": ["find_order", "search_policy"],
    "not_received": ["find_order", "get_receipts", "search_policy"], "no_order": ["find_order", "search_policy"],
    "not_on_order": ["find_order", "search_policy"], "total_mismatch": ["find_order", "search_policy"],
    "high_tax": ["search_policy"], "future_date": ["search_policy"],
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
    lines: dict  # what the model added: {opening, closing}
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
        elif f["code"] == "repeat":
            out.append(f"এই নম্বরের একটা বিল আমরা আগেই পেয়েছি ({f['expected']})।" if bn else
                       f"We already have a bill with this number, dated {f['expected']}.")
        elif f["code"] == "future_date":
            out.append(f"বিলের তারিখ {f['actual']}, যা এখনো আসেনি।" if bn else f"The bill is dated {f['actual']}, which is in the future.")
        elif f["code"] == "high_tax":
            out.append(f"ভ্যাট ধরা হয়েছে {taka(f['actual'])}, সর্বোচ্চ হতে পারে {taka(f['expected'])}।" if bn else
                       f"The VAT is {taka(f['actual'])}. We expect at most {taka(f['expected'])}.")
        elif f["code"] == "possible_duplicate":
            out.append(f"এটা {f['expected']} বিলের মতো দেখাচ্ছে।" if bn else f"It looks the same as bill {f['expected']}.")
        elif f["code"] == "not_on_order":
            out.append(f"“{item}” আমাদের অর্ডারে নেই।" if bn else f"{item} is not on our order.")
        elif f["code"] == "no_order":
            out.append("এর কোনো অর্ডার আমরা খুঁজে পাইনি।" if bn else "We cannot find an order for it.")
        elif f["code"] == "not_received":
            out.append("মাল এখনো আসেনি।" if bn else "The goods have not arrived yet.")
        elif f["code"] == "total_mismatch":
            out.append(f"হিসাবে মোট হয় {taka(f['expected'])}, বিলে লেখা {taka(f['actual'])}।" if bn else
                       f"The bill adds up to {taka(f['expected'])}, but the total says {taka(f['actual'])}.")
    codes = {f["code"] for f in bill["result"]["findings"]}
    if codes & {"duplicate", "repeat"}:
        end = "তাই এই কপিটা বাতিল করছি।" if bn else "We are closing this copy."
    elif codes == {"possible_duplicate"}:
        end = "এটা কি নতুন বিল? দয়া করে জানান।" if bn else "Is this a new bill? Please let us know."
    elif codes == {"not_received"}:
        end = "কবে পাঠাবেন জানালে ভালো হয়।" if bn else "Please tell us when they will come."
    else:
        end = "দয়া করে সংশোধিত বিল পাঠান।" if bn else "Please send a corrected bill."
    start = f"আপনাদের {bill['id']} বিলটা দেখেছি।" if bn else f"We checked your bill {bill['id']}."
    return " ".join([start, *out, end])


RISKY = re.compile(r"\b(no|not|never|none|ignore|fine|ok|okay|approv\w*|accept\w*|pay\w*|paid|refund\w*|discount\w*|promise\w*|guarantee\w*|"
                   r"legal|court|police|lawyer|penalt\w*|fee|fees|fault|fraud\w*|cheat\w*|mistake\w*|blame|dear|regards|sincerely)\b|n['’]t\b", re.I)


def wrong_line(line: str) -> str:
    """Why a line from the model cannot be used, or an empty string."""
    if re.search(r"\d", line):
        return "it holds a number"
    if hit := RISKY.search(line):
        return f"it says “{hit.group(0)}”"
    if re.search(r"[^\x20-\x7e’–]", line) or re.search(r"[\[\]{}<>*#]", line):
        return "it is not plain English"
    if not 8 <= len(line) <= 160:
        return "it is too short or too long"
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
        facts = {"message": template(state["bill"], state["lang"]), "written_by": "template"}
        if not model or state["lang"] != "en":
            return facts
        try:
            reply = model.chat([
                {"role": "system", "content": "A buyer writes to a supplier about a bill that needs a correction. The facts are already "
                 "written. Write only two short, polite sentences around them: a friendly first line and a friendly last line. "
                 "Do not mention numbers, money, payment or what is wrong. No greeting with a name and no signature. "
                 'Reply with JSON only: {"opening": "...", "closing": "..."}'},
                {"role": "user", "content": "Write the two lines."}])
            found = json.loads(re.search(r"\{.*\}", reply.get("content", ""), re.S).group(0))
            return {**facts, "lines": {k: str(found.get(k, "")).strip() for k in ("opening", "closing")}}
        except Exception:  # noqa: BLE001  no model, or an answer that is not JSON
            return {**facts, "why_template": "the model gave no usable lines"}

    def check_words(state: State) -> dict:
        lines = state.get("lines") or {}
        bad = {k: why for k, v in lines.items() if (why := wrong_line(v))}
        good = {k: v for k, v in lines.items() if k not in bad}
        out = {"why_template": "; ".join(f"{k}: {why}" for k, why in bad.items())} if bad else {}
        if good:
            out |= {"message": " ".join(filter(None, (good.get("opening"), state["message"], good.get("closing")))), "written_by": "model"}
        return out

    def ask_person(state: State) -> dict:
        return {"decision": interrupt({"message": state["message"]})}

    def record(state: State) -> dict:
        d = state["decision"]
        with Session(engine) as s, s.begin():
            s.add(db.DecisionRow(bill_key=state["key"], action=d["action"], by=d["by"], note=d.get("note", ""),
                                 user_id=d["user_id"], role=d["role"]))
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
