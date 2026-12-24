from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from billmil.matching import check_bill, confirm, normal_number
from billmil.models import Bill, Line, Order, Policy, Receipt

ORDER = Order("PO-1", "acme", (Line("thread", 100, D("85")), Line("buttons", 500, D("4"))))
RECEIPTS = [Receipt("PO-1", date(2026, 12, 14), (Line("thread", 60), Line("buttons", 500))),
            Receipt("PO-1", date(2026, 12, 18), (Line("thread", 40),))]
GOOD = Bill("A-1", "acme", "PO-1", date(2026, 12, 20), D("10500"), ORDER.lines)


def check(bill, receipts=RECEIPTS, paid=(), policy=Policy()):
    return check_bill(bill, [ORDER], receipts, paid, policy)


def codes(result):
    return [f.code for f in result.findings]


def bill_with(thread=100, price="85", **changes):
    lines = (Line("thread", thread, D(price)), ORDER.lines[1])
    return replace(GOOD, lines=lines, total=sum(x.amount for x in lines), **changes)


def test_matching_bill_is_ready():
    result = check(GOOD)
    assert (result.status, codes(result), result.at_risk) == ("ready", [], 0)


def test_goods_from_two_deliveries_are_added():
    assert check(GOOD, RECEIPTS[:1]).status == "hold"  # only 60 of 100 arrived
    assert check(GOOD, RECEIPTS).status == "ready"


def test_billed_more_than_received():
    result = check(bill_with(thread=120))
    assert (result.status, codes(result), result.at_risk) == ("hold", ["over_quantity"], D("1700"))


def test_price_above_order_and_tolerance():
    dear = bill_with(price="87")
    assert codes(check(dear)) == ["over_price"]
    assert check(dear).at_risk == D("200")
    assert check(dear, policy=Policy(price_tolerance=D("2"))).status == "ready"


def test_price_below_order_is_fine():
    assert check(bill_with(price="80")).status == "ready"


@pytest.mark.parametrize("number", ["A-1", "a 1", "A/1"])
def test_same_bill_number_is_a_duplicate(number):
    result = check(replace(GOOD, id=number), paid=[GOOD])
    assert (result.status, codes(result), result.at_risk) == ("hold", ["duplicate"], D("10500"))


def test_same_number_from_another_supplier_is_not_a_duplicate():
    assert "duplicate" not in codes(check(GOOD, paid=[replace(GOOD, supplier="other")]))


@pytest.mark.parametrize("days,suspicious", [(7, True), (8, False)])
def test_same_amount_close_in_time_needs_a_look(days, suspicious):
    old = replace(GOOD, id="A-0", order_id="PO-0", billed_on=date(2026, 12, 20 - days))
    result = check(GOOD, paid=[old])
    assert ("possible_duplicate" in codes(result)) is suspicious
    assert result.status == ("review" if suspicious else "ready")


def test_goods_already_paid_for_cannot_be_billed_again():
    old = replace(GOOD, id="A-0", billed_on=date(2026, 11, 1), lines=(Line("thread", 30, D("85")),), total=D("2550"))
    result = check(GOOD, paid=[old])
    assert codes(result) == ["over_quantity"]
    assert result.at_risk == D("2550")


def test_splitting_an_item_over_two_lines_does_not_hide_the_extra():
    lines = (Line("thread", 60, D("85")), Line("thread", 60, D("85")))
    result = check(replace(GOOD, lines=lines, total=D("10200")))
    assert codes(result) == ["over_quantity"]
    assert result.at_risk == D("1700")


def test_total_that_does_not_add_up():
    assert codes(check(replace(GOOD, total=D("10600")))) == ["total_mismatch"]


def test_item_that_was_never_ordered():
    lines = (*GOOD.lines, Line("delivery", 1, D("300")))
    result = check(replace(GOOD, lines=lines, total=D("10800")))
    assert (result.status, codes(result), result.at_risk) == ("hold", ["not_on_order"], D("300"))


def test_missing_order_and_wrong_supplier():
    assert codes(check(replace(GOOD, order_id="PO-9"))) == ["no_order"]
    assert codes(check(replace(GOOD, supplier="other"))) == ["no_order"]


def test_goods_not_here_yet():
    result = check(GOOD, receipts=[])
    assert (result.status, codes(result)) == ("wait", ["not_received"])


def test_unclear_number_waits_for_a_person():
    blurry = replace(GOOD, unclear={"thread": (100, 160)})
    assert check(blurry).status == "needs_fix"
    assert check(confirm(blurry, "thread", 100)).status == "ready"
    assert codes(check(confirm(blurry, "thread", 160))) == ["total_mismatch", "over_quantity"]
    with pytest.raises(ValueError):
        confirm(blurry, "thread", 999)


def test_bill_number_cleaning():
    assert normal_number("mp - 218") == normal_number("MP/218") == "MP218"


@pytest.mark.parametrize("where", ["approved", "waiting"])
def test_second_copy_is_caught_before_anything_is_paid(where):
    result = check_bill(replace(GOOD, id="a/1"), [ORDER], RECEIPTS, **{where: [GOOD]})
    assert (result.status, codes(result)) == ("hold", ["repeat"])


def test_same_goods_under_a_new_number_after_approval():
    later = replace(GOOD, id="A-2", billed_on=date(2027, 1, 20))
    assert codes(check_bill(later, [ORDER], RECEIPTS, approved=[GOOD])) == ["over_quantity"] * 2


def test_bangla_bill_numbers():
    assert normal_number("বিল-৪৫") == normal_number("বিল 45") != normal_number("বিল-৪৬")
    a, b = replace(GOOD, id="বিল-৪৫", order_id="PO-0", total=D("1")), replace(GOOD, id="বিল-৪৬")
    assert check(b, paid=[a]).status == "ready"


def test_vat_and_discount():
    assert check(replace(GOOD, tax=D("1575"), total=D("12075"))).status == "ready"
    assert check(replace(GOOD, discount=D("500"), total=D("10000"))).status == "ready"
    assert codes(check(replace(GOOD, tax=D("1575")))) == ["total_mismatch"]
    assert codes(check(replace(GOOD, tax=D("3000"), total=D("13500")))) == ["high_tax"]


def test_part_quantities():
    order = Order("PO-1", "acme", (Line("dye", D("12.5"), D("410.50")),))
    came = [Receipt("PO-1", date(2026, 12, 14), (Line("dye", D("12.5")),))]
    bill = replace(GOOD, lines=order.lines, total=D("5131.25"))
    assert check_bill(bill, [order], came).status == "ready"
    more = replace(bill, lines=(Line("dye", D("13.25"), D("410.50")),), total=D("5439.13"))
    f = check_bill(more, [order], came).findings[0]
    assert (f.expected, f.actual, f.extra) == ("12.5", "13.25", D("307.88"))


def test_date_in_the_future():
    late = replace(GOOD, billed_on=date(2031, 1, 1))
    assert codes(check_bill(late, [ORDER], RECEIPTS, today=date(2026, 12, 24))) == ["future_date"]
    assert check_bill(GOOD, [ORDER], RECEIPTS, today=date(2026, 12, 19)).status == "ready"
