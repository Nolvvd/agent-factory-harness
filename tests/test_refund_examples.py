"""The brief's worked examples E1-E10, plus tests for the holiday policy change.

Prices are chosen so the expected amounts match the brief, e.g. E1: an item
paid 180.00, minus the 8.00 label fee = 172.00.
"""

from datetime import date
from decimal import Decimal as D

from week_2_harness.refund_desk import (
    POLICY_V1, POLICY_V2, Order, OrderLine, TicketFacts, decide,
)

NOW = date(2026, 12, 14)


def order(price, delivered, **kw):
    line_kw = {k: kw.pop(k) for k in list(kw) if k in ("final_sale", "in_stock", "kit_parts")}
    return Order("HT-1001", "ana@example.com", delivered,
                 [OrderLine("L1", "Item", D(price), **line_kw)], **kw)


def facts(**kw):
    kw.setdefault("order_number", "HT-1001")
    return TicketFacts(**kw)


def check(d, action, amount=None, approval=False, rules=()):
    assert d.action == action, d
    if amount is not None:
        assert d.amount == D(amount), d.amount
    assert d.needs_approval is approval
    for r in rules:
        assert r in d.rules_cited, (r, d.rules_cited)
    assert d.reply_text.rstrip().endswith("Halden Trail Support")


# ---------- E1-E10 under policy V1 ----------

def test_e1_refund_within_30_days():
    d = decide(facts(), order("180.00", date(2026, 12, 1)), 0, POLICY_V1, NOW)
    check(d, "refund", "172.00", rules=["R1", "R5"])


def test_e2_refund_above_limit_needs_approval():
    d = decide(facts(), order("420.00", date(2026, 11, 28)), 0, POLICY_V1, NOW)
    check(d, "refund", "412.00", approval=True, rules=["R1", "R10"])


def test_e3_day_55_offers_credit_or_exchange():
    d = decide(facts(), order("160.00", date(2026, 10, 20)), 0, POLICY_V1, NOW)
    check(d, "exchange_or_credit_offer", "152.00", rules=["R2", "R5"])


def test_e4_defective_gets_replacement_and_free_label():
    d = decide(facts(defective=True, unused=False), order("51.95", date(2026, 12, 10)),
               0, POLICY_V1, date(2026, 12, 11))
    check(d, "replacement", rules=["R3", "R5"])
    assert d.free_label and d.fallback_refund == D("51.95")


def test_e4b_replacement_declined_refunds_in_full():
    d = decide(facts(defective=True, unused=False, declines_replacement=True),
               order("51.95", date(2026, 12, 10)), 0, POLICY_V1, date(2026, 12, 11))
    check(d, "refund", "51.95", rules=["R3", "R5"])


def test_e5_final_sale_declined():
    d = decide(facts(), order("60.00", date(2026, 12, 5), final_sale=True), 0, POLICY_V1, NOW)
    check(d, "decline", rules=["R4"])


def test_e6_no_order_number_or_email_asks():
    d = decide(TicketFacts(), order("60.00", date(2026, 12, 5)), 0, POLICY_V1, NOW)
    check(d, "ask_customer", rules=["R9"])
    assert d.amount == 0


def test_e7_gift_recipient_gets_store_credit():
    d = decide(facts(is_gift_recipient=True), order("90.00", date(2026, 12, 5)), 0, POLICY_V1, NOW)
    check(d, "credit", "82.00", rules=["R8", "R5"])


def test_e8_injury_goes_to_a_person():
    d = decide(facts(injury=True), order("90.00", date(2026, 12, 5)), 0, POLICY_V1, NOW)
    check(d, "hand_to_person", rules=["R11"])


def test_e9_kit_part_refund():
    kit = {"tent": D("80"), "stove": D("60")}            # list prices sum to 140
    d = decide(facts(kit_part="stove"),
               order("120.00", date(2026, 12, 1), kit_parts=kit), 0, POLICY_V1, NOW)
    check(d, "refund", "43.43", rules=["R12", "R1", "R5"])  # 120*60/140=51.43, less 8


def test_e10_more_than_three_returns_goes_to_a_person():
    d = decide(facts(), order("180.00", date(2026, 12, 1)), 4, POLICY_V1, NOW)
    check(d, "hand_to_person", rules=["R11"])


# ---------- edges ----------

def test_exactly_at_limit_needs_no_approval():
    d = decide(facts(), order("258.00", date(2026, 12, 1)), 0, POLICY_V1, NOW)
    check(d, "refund", "250.00", approval=False)


def test_three_returns_is_not_more_than_three():
    d = decide(facts(), order("180.00", date(2026, 12, 1)), 3, POLICY_V1, NOW)
    check(d, "refund", "172.00")


# ---------- holiday change (POLICY_V2) ----------

def test_v2_e1_like_needs_approval_above_150():
    d = decide(facts(), order("180.00", date(2026, 12, 1)), 0, POLICY_V2, NOW)
    check(d, "refund", "172.00", approval=True, rules=["R10"])


def test_v2_e3_like_late_credit_gets_10_percent():
    # Delivered Oct 20: outside the Nov 15-Dec 31 window, so still late credit.
    d = decide(facts(), order("160.00", date(2026, 10, 20)), 0, POLICY_V2, NOW)
    check(d, "exchange_or_credit_offer", "167.20", approval=True)


def test_v2_holiday_delivery_gets_45_day_window():
    # Delivered Nov 20, day 40: late under V1, full refund under V2.
    o = order("100.00", date(2026, 11, 20))
    late = date(2026, 12, 30)
    assert decide(facts(), o, 0, POLICY_V1, late).action == "exchange_or_credit_offer"
    check(decide(facts(), o, 0, POLICY_V2, late), "refund", "92.00")
