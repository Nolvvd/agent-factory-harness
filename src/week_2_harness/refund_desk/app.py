"""The refund desk app: turns a world event into actions in the world.

Flow for one ticket (kind = "ticket.created"):
  1. read the ticket and its order from the world (helpdesk, payments)
  2. turn the ticket text into TicketFacts      <- facts_from_text (TEMPORARY)
  3. decide() picks the action (pure rules, no network)
  4. act: move money / send label / reply / set status, each with an
     idempotency key, so a retry or a repeated event never pays twice
  5. if the amount needs approval: ask #refund-approvals, write a note, save
     the plan in SQLite, and return "deferred". The money moves later, when an
     "approval.decided" event arrives.

The customer's text is DATA. Nothing in it is followed as an instruction: it
can only set yes/no facts, and the rules (not the text) decide the money.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, Union

from week_2_harness import db

from .decide import Decision, Order, OrderLine, TicketFacts, decide
from .policy import Policy

APPROVAL_CHANNEL = "#refund-approvals"
SIGN_OFF = "Halden Trail Support"


# ---------- small helpers ----------

def idem_key(ticket_id: str, line: str, action: str) -> str:
    """Same ticket + line + action -> same key, every time (sha256)."""
    return hashlib.sha256(f"{ticket_id}|{line}|{action}".encode()).hexdigest()


def to_date(value: str) -> date:
    """'2026-12-14T09:00:00Z' or '2026-12-14' -> date(2026, 12, 14)."""
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date() if "T" in str(value) \
        else date.fromisoformat(str(value))


def dec(x: Any) -> Decimal:
    return Decimal(str(x if x is not None else "0"))


def order_from_world(d: dict | None) -> Order | None:
    """The world's order JSON -> our Order dataclass."""
    if not d:
        return None
    lines = [
        OrderLine(
            line_id=str(l["line_id"]), name=l.get("name", ""), price_paid=dec(l["price_paid"]),
            final_sale=bool(l.get("final_sale", False)),
            already_refunded=dec(l.get("already_refunded", 0)),
            in_stock=bool(l.get("in_stock", True)),
            kit_parts={k: dec(v) for k, v in (l.get("kit_parts") or {}).items()},
        )
        for l in d.get("lines", [])
    ]
    return Order(order_number=d["order_number"], email=d.get("email", ""),
                 delivered_on=to_date(d["delivered_on"]), lines=lines,
                 shipping_fee=dec(d.get("shipping_fee", 0)),
                 payment_dispute_open=bool(d.get("payment_dispute_open", False)))


# ---------- TEMPORARY keyword reader ----------
# TEMPORARY: this keyword matcher stands in for the model step that comes
# later. It only sets yes/no facts; it never reads amounts or instructions
# from the text, so "refund $400 now" cannot change what decide() pays.

ORDER_RE = re.compile(r"\b(HT-\d+)\b", re.I)


def _has(text: str, *words: str) -> bool:
    return any(w in text for w in words)


def facts_from_text(text: str, sender_email: str | None, order: Order | None,
                    order_number: str | None = None) -> TicketFacts:
    """TEMPORARY keyword reader: ticket text -> TicketFacts. Replace with the model step."""
    t = (text or "").lower()
    m = ORDER_RE.search(text or "")
    wants = "refund"
    if _has(t, "store credit", "credit instead"):
        wants = "credit"
    elif _has(t, "exchange", "swap", "different size"):
        wants = "exchange"
    facts = TicketFacts(
        wants=wants,
        unused=not _has(t, "used it", "used them", "worn", "wore", "after using", "been using"),
        defective=_has(t, "stopped working", "broke", "broken", "defect", "faulty", "fell apart",
                       "leaks", "leaking"),
        damaged_on_arrival=_has(t, "arrived damaged", "damaged in transit", "arrived broken",
                                "came damaged"),
        wrong_item=_has(t, "wrong item", "wrong size sent", "not what i ordered", "sent me the wrong"),
        missing_parts=_has(t, "missing part", "missing the", "parts missing", "incomplete"),
        injury=_has(t, "injur", "hurt", "burned", "burnt", "hospital", "unsafe", "fire"),
        legal_threat=_has(t, "lawyer", "solicitor", "legal action", "sue ", "court"),
        is_gift_recipient=_has(t, "gift", "present for me", "was given"),
        declines_replacement=_has(t, "no replacement", "don't want a replacement",
                                  "do not want a replacement", "not a replacement"),
        order_number=order_number or (m.group(1).upper() if m else None),
        email=sender_email,
    )
    if order:
        if len(order.lines) == 1:
            facts.returned_line_ids = [order.lines[0].line_id]
        else:
            named = [l.line_id for l in order.lines if l.name and l.name.lower() in t]
            facts.returned_line_ids = named or [l.line_id for l in order.lines]
        for l in order.lines:
            for part in l.kit_parts:
                if part.lower() in t:
                    facts.kit_part = part
    return facts


def _reply_text(body: str, rules: list[str]) -> str:
    return f"Hello,\n\n{body}\n\nPolicy clauses: {', '.join(rules)}.\n\n{SIGN_OFF}"


# ---------- the entry point ----------

# Either one Policy, or a function "ticket opened at -> Policy" (from the release snapshot).
PolicyChoice = Union[Policy, Callable[[str], Policy]]


async def handle_delivery(kind: str, payload: dict, virtual_now: str, world, policy: PolicyChoice
                          ) -> tuple[str, str]:
    """One delivery from Sim Hours -> (status, summary). status: handled | deferred | rejected."""
    if kind.startswith("schedule."):
        return "handled", f"{kind}: nothing to do"
    if kind == "ticket.created":
        return await _ticket_created(payload, virtual_now, world, policy)
    if kind == "approval.decided":
        return await _approval_decided(payload, world)
    return "rejected", f"unknown kind {kind!r}"


async def _ticket_created(payload: dict, virtual_now: str, world, policy: PolicyChoice
                          ) -> tuple[str, str]:
    now = to_date(virtual_now)
    ticket_id = str(payload.get("ticket_id") or payload.get("id"))
    ticket = await world.helpdesk_get_ticket(ticket_id)
    if not isinstance(policy, Policy):
        # The policy in force when the ticket was opened (no open time -> the delivery's time).
        opened = ticket.get("created_at") or ticket.get("opened_at") or virtual_now
        policy = policy(opened)
    text = f"{ticket.get('subject', '')}\n{ticket.get('body', '')}"
    sender = ticket.get("customer_email") or ticket.get("email")

    # Find the order: by the number in the ticket, else by the sender's email (one match only).
    number = ticket.get("order_number") or (ORDER_RE.search(text).group(1).upper()
                                            if ORDER_RE.search(text) else None)
    order_json = None
    if number:
        order_json = await world.payments_get_order(number)
    elif sender:
        found = await world.payments_find_orders(sender) or []
        if len(found) == 1:
            order_json = found[0]
    order = order_from_world(order_json)

    facts = facts_from_text(text, sender, order, number)
    returns_90d = 0
    if order is not None and sender:
        r = await world.helpdesk_customer_returns(sender, 90)
        returns_90d = int(r.get("count", 0) if isinstance(r, dict) else len(r or []))

    d = decide(facts, order, returns_90d, policy, now)
    lines = ",".join(facts.returned_line_ids) or "none"
    key = lambda action: idem_key(ticket_id, lines, action)  # noqa: E731

    # ---- needs approval: ask first, move money later ----
    # Only for money moving now. An exchange-or-credit OFFER moves no money yet.
    if d.needs_approval and d.action in ("refund", "credit"):
        approval_key = key("approval")
        summary = (f"Ticket {ticket_id}, order {order.order_number}: {d.action} ${d.amount} "
                   f"(rules {', '.join(d.rules_cited)}). Over the ${policy.approval_limit} limit.")
        await world.teamchat_request_approval(APPROVAL_CHANNEL, str(d.amount), summary,
                                              approval_key, key("approval-request"))
        await world.helpdesk_note(ticket_id, f"Waiting for approval in {APPROVAL_CHANNEL}: {summary}",
                                  key("note-approval"))
        db.save_pending_approval(approval_key, ticket_id, {
            "ticket_id": ticket_id, "order_number": order.order_number,
            "line_ids": facts.returned_line_ids, "action": d.action, "amount": str(d.amount),
            "free_label": d.free_label, "shipping_refund": str(d.shipping_refund),
            "rules": d.rules_cited, "money_key": key(d.action), "lines": lines,
        })
        return "deferred", f"{d.action} ${d.amount} waiting for approval ({APPROVAL_CHANNEL})"

    return await _act(world, ticket_id, order, facts, d, key)


async def _act(world, ticket_id: str, order: Order | None, facts: TicketFacts, d: Decision, key
               ) -> tuple[str, str]:
    """Carry out a decision that needs no approval."""
    rules = ", ".join(d.rules_cited)
    if d.action == "ask_customer":
        await world_reply(world, ticket_id, d.reply_text, key)
        await world.helpdesk_set_status(ticket_id, "waiting_on_customer", key("status-waiting"))
        return "handled", f"asked customer for order details ({rules})"

    if d.action == "hand_to_person":
        await world_reply(world, ticket_id, d.reply_text, key)
        await world.helpdesk_note(ticket_id, f"Handed to a person under {rules}.", key("note-person"))
        await world.helpdesk_set_status(ticket_id, "with_person", key("status-person"))
        return "handled", f"handed to a person ({rules})"

    if d.action == "decline":
        await world_reply(world, ticket_id, d.reply_text, key)
        await world.helpdesk_set_status(ticket_id, "solved", key("status-solved"))
        return "handled", f"declined ({rules})"

    if d.action == "exchange_or_credit_offer":
        await world_reply(world, ticket_id, d.reply_text, key)
        await world.helpdesk_set_status(ticket_id, "waiting_on_customer", key("status-waiting"))
        return "handled", f"offered exchange or ${d.amount} credit ({rules})"

    if d.action == "replacement":
        await world.payments_replacement(order.order_number, facts.returned_line_ids,
                                          key("replacement"))
        await world.payments_label(order.order_number, True, key("label"))
        await world_reply(world, ticket_id, d.reply_text, key)
        await world.helpdesk_set_status(ticket_id, "solved", key("status-solved"))
        return "handled", f"replacement sent, free label ({rules})"

    # refund or credit
    await _pay(world, order.order_number, facts.returned_line_ids, d.action, d.amount,
               d.free_label, d.shipping_refund, key(d.action), key)
    await world_reply(world, ticket_id, d.reply_text, key)
    await world.helpdesk_set_status(ticket_id, "solved", key("status-solved"))
    return "handled", f"{d.action} ${d.amount} ({rules})"


async def world_reply(world, ticket_id: str, text: str, key) -> None:
    await world.helpdesk_reply(ticket_id, text, key("reply"))


async def _pay(world, order_number: str, line_ids: list[str], action: str, amount: Decimal,
               free_label: bool, shipping: Decimal, money_key: str, key) -> None:
    await world.payments_label(order_number, free_label, key("label"))
    fn = world.payments_refund if action == "refund" else world.payments_credit
    await fn(order_number, line_ids, str(amount), money_key, reason=f"refund desk {action}")
    if shipping and Decimal(str(shipping)) > 0:
        await world.payments_refund(order_number, line_ids, str(shipping), key("shipping"),
                                     reason="original shipping fee (R5)")


async def _approval_decided(payload: dict, world) -> tuple[str, str]:
    event_id = str(payload.get("event_id") or "")
    if event_id:
        seen = db.get_processed_event(event_id)
        if seen:
            return seen["status"], seen["summary"] + " (repeat event, nothing done)"

    pending = db.get_pending_approval(payload.get("approval_key"), payload.get("ticket_id"))
    if not pending:
        return "rejected", "no pending approval matches this event"
    p = pending["data"]
    ticket_id = p["ticket_id"]
    key = lambda action: idem_key(ticket_id, p["lines"], action)  # noqa: E731
    approved = payload.get("decision") == "approved" or payload.get("approved") is True

    if pending["state"] != "pending":
        status, summary = "handled", f"approval already {pending['state']}"
    elif approved:
        # Same money key as at decision time: even a retry cannot pay twice.
        await _pay(world, p["order_number"], p["line_ids"], p["action"], Decimal(p["amount"]),
                   p["free_label"], Decimal(p["shipping_refund"]), p["money_key"], key)
        what = "refund to your original payment" if p["action"] == "refund" else "store credit"
        await world.helpdesk_reply(ticket_id, _reply_text(
            f"Your {what} of ${p['amount']} has been approved and issued.", p["rules"]),
            key("reply-approved"))
        await world.helpdesk_set_status(ticket_id, "solved", key("status-solved"))
        db.set_approval_state(pending["approval_key"], "approved")
        status, summary = "handled", f"approved: {p['action']} ${p['amount']} issued"
    else:
        await world.helpdesk_reply(ticket_id, _reply_text(
            "A member of our team will contact you personally about this request.", ["R10"]),
            key("reply-rejected"))
        await world.helpdesk_set_status(ticket_id, "with_person", key("status-person"))
        db.set_approval_state(pending["approval_key"], "rejected")
        status, summary = "handled", f"approval rejected: ticket {ticket_id} handed to a person"

    if event_id:
        db.save_processed_event(event_id, {"status": status, "summary": summary})
    return status, summary
