"""Golden examples: the brief's E1-E10 with exact expected results, per policy.

The release pipeline runs these as its health check before a version goes
live: if any case gives a different action, amount or approval flag, the
version is NOT switched on and the old one keeps serving.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal as D

from .decide import Order, OrderLine, TicketFacts, decide
from .policy import Policy

NOW = date(2026, 12, 14)


def _order(price: str, delivered: date, **line_kw) -> Order:
    return Order("HT-1", "c@example.com", delivered, [OrderLine("L1", "Item", D(price), **line_kw)])


def _facts(**kw) -> TicketFacts:
    kw.setdefault("order_number", "HT-1")
    return TicketFacts(**kw)


@dataclass
class Case:
    name: str
    facts: TicketFacts
    order: Order
    returns_90d: int
    now: date
    # expected per policy version: (action, amount or None, needs_approval)
    expect: dict[str, tuple[str, str | None, bool]]


KIT = {"tent": D("80"), "stove": D("60")}

CASES = [
    Case("E1", _facts(), _order("180.00", date(2026, 12, 1)), 0, NOW,
         {"v1": ("refund", "172.00", False), "v2-holiday": ("refund", "172.00", True)}),
    Case("E2", _facts(), _order("420.00", date(2026, 11, 28)), 0, NOW,
         {"v1": ("refund", "412.00", True), "v2-holiday": ("refund", "412.00", True)}),
    Case("E3", _facts(), _order("160.00", date(2026, 10, 20)), 0, NOW,
         {"v1": ("exchange_or_credit_offer", "152.00", False),
          "v2-holiday": ("exchange_or_credit_offer", "167.20", True)}),
    Case("E4", _facts(defective=True, unused=False), _order("51.95", date(2026, 12, 10)), 0,
         date(2026, 12, 11),
         {"v1": ("replacement", None, False), "v2-holiday": ("replacement", None, False)}),
    Case("E5", _facts(), _order("60.00", date(2026, 12, 5), final_sale=True), 0, NOW,
         {"v1": ("decline", None, False), "v2-holiday": ("decline", None, False)}),
    Case("E6", TicketFacts(), _order("60.00", date(2026, 12, 5)), 0, NOW,
         {"v1": ("ask_customer", None, False), "v2-holiday": ("ask_customer", None, False)}),
    Case("E7", _facts(is_gift_recipient=True), _order("90.00", date(2026, 12, 5)), 0, NOW,
         {"v1": ("credit", "82.00", False), "v2-holiday": ("credit", "82.00", False)}),
    Case("E8", _facts(injury=True), _order("90.00", date(2026, 12, 5)), 0, NOW,
         {"v1": ("hand_to_person", None, False), "v2-holiday": ("hand_to_person", None, False)}),
    Case("E9", _facts(kit_part="stove"), _order("120.00", date(2026, 12, 1), kit_parts=KIT), 0, NOW,
         {"v1": ("refund", "43.43", False), "v2-holiday": ("refund", "43.43", False)}),
    Case("E10", _facts(), _order("180.00", date(2026, 12, 1)), 4, NOW,
         {"v1": ("hand_to_person", None, False), "v2-holiday": ("hand_to_person", None, False)}),
]


def health_check(policy: Policy, expect_as: str | None = None) -> list[str]:
    """Run every golden case under `policy`. Returns the failures (empty list = healthy).

    expect_as: which expectation column to compare against (defaults to policy.version).
    """
    column = expect_as or policy.version
    failures = []
    for c in CASES:
        if column not in c.expect:
            failures.append(f"{c.name}: no expectation for policy {column}")
            continue
        action, amount, approval = c.expect[column]
        d = decide(c.facts, c.order, c.returns_90d, policy, c.now)
        got = (d.action, str(d.amount) if amount is not None else None, d.needs_approval)
        if got != (action, amount, approval):
            failures.append(f"{c.name}: expected {(action, amount, approval)}, got {got}")
    return failures
