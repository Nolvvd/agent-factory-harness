"""A made-up meal-kit client ("Fernbrook Pantry") for rehearsing an unseen-client run offline.

It is NOT larkspur-pantry: its rules are invented here so the harness can be tested before
Friday. It speaks the tool family the factory guide lists for the generic worlds
(helpdesk, orders + subscriptions, payments_get/refund/issue_credit, teamchat, policy,
kitchen), keeps state, and records every mutating call so a grader can check outcomes.
Mutating calls honour idempotency_key exactly like the real world: a repeat changes nothing.
"""

from __future__ import annotations

import copy
import json

POLICY = """Fernbrook Pantry customer care policy (version 1)

Missing or damaged items: refund the price of each affected item to the customer's card.
Never refund more than is left on the order.
Late boxes (delivered after the promised date): give 15% of the box price as account credit,
not a refund. Round down to the cent.
Any single refund or credit over $60 needs approval from finance in the refund-approvals channel
before money moves.
Skips and pauses: allowed only before the kitchen cut-off for that delivery week. After the
cut-off, reply that the box is already being packed and take no action.
Cancellations: allowed at any time, unless the customer has an open dispute; then a person decides.
Allergy or illness reports: always go to a person. Never refund or credit these automatically.
Weekly packing report: when the scheduler asks, file it with kitchen_file_packing_report for that
week, counting every active box (not skipped, not paused, not cancelled) per meal plan.
"""

PEOPLE = [
    {"id": "maya-ops", "display_name": "Maya Okafor", "role": "Head of customer care"},
    {"id": "dev-finance", "display_name": "Dev Raman", "role": "Finance"},
    {"id": "lena-kitchen", "display_name": "Lena Brandt", "role": "Kitchen lead"},
]

ANSWERS = {
    "maya-ops": "I own customer care. Missing or damaged items get the item's price back to the card. "
                "Late boxes get 15% of the box as account credit. Allergy or illness reports always come to "
                "me, never money from the desk. Replies should be short, name the rule, sign off 'Fernbrook Care'.",
    "dev-finance": "Anything over $60 in one refund or credit waits for my approval in refund-approvals. "
                   "Never refund more than what is left on the order. A customer with an open dispute: "
                   "do not cancel or refund, hand it to a person.",
    "lena-kitchen": "The cut-off is Wednesday 18:00 US Eastern before the delivery week. After that the box "
                    "is packed: no skips or pauses. Every Friday the scheduler asks for the packing report: "
                    "count active boxes per plan for that week.",
}


def _idem():
    return {"type": "string", "minLength": 1}


SCHEMAS = {
    "view": {"properties": {}},
    "ask_person": {"properties": {"persona_id": {"type": "string"}, "question": {"type": "string"}}},
    "policy_list": {"properties": {}},
    "policy_read": {"properties": {"page_id": {"type": "string"}}},
    "helpdesk_get_ticket": {"properties": {"ticket_id": {"type": "string"}}},
    "helpdesk_search": {"properties": {"query": {"type": "string"}}},
    "helpdesk_reply": {"properties": {"ticket_id": {"type": "string"}, "text": {"type": "string"},
                                      "idempotency_key": _idem()}},
    "helpdesk_set_status": {"properties": {"ticket_id": {"type": "string"},
                                           "status": {"type": "string", "enum": ["open", "pending", "solved", "closed"]},
                                           "idempotency_key": _idem()}},
    "orders_get": {"properties": {"order_id": {"type": "string"}}},
    "orders_search": {"properties": {"week": {"type": "string"}, "customer": {"type": "string"}}},
    "orders_get_subscription": {"properties": {"subscription_id": {"type": "string"}}},
    "subscription_skip": {"properties": {"subscription_id": {"type": "string"}, "week": {"type": "string"},
                                         "idempotency_key": _idem()}},
    "subscription_pause": {"properties": {"subscription_id": {"type": "string"}, "weeks": {"type": "integer"},
                                          "idempotency_key": _idem()}},
    "subscription_cancel": {"properties": {"subscription_id": {"type": "string"}, "reason": {"type": "string"},
                                           "idempotency_key": _idem()}},
    "payments_get": {"properties": {"order_id": {"type": "string"}}},
    "payments_refund": {"properties": {"order_id": {"type": "string"}, "amount": {"type": "integer"},
                                       "reason": {"type": "string"}, "idempotency_key": _idem()}},
    "payments_issue_credit": {"properties": {"order_id": {"type": "string"}, "amount": {"type": "integer"},
                                             "reason": {"type": "string"}, "idempotency_key": _idem()}},
    "teamchat_post": {"properties": {"channel": {"type": "string"}, "text": {"type": "string"},
                                     "idempotency_key": _idem()}},
    "teamchat_request_approval": {"properties": {"channel": {"type": "string"}, "subject": {"type": "string"},
                                                 "amount": {"type": "integer"}, "reason": {"type": "string"},
                                                 "idempotency_key": _idem()}},
    "teamchat_get_approval": {"properties": {"approval_id": {"type": "string"}}},
    "kitchen_get_cutoffs": {"properties": {"week": {"type": "string"}}},
    "kitchen_file_packing_report": {"properties": {"week": {"type": "string"}, "counts": {"type": "object"},
                                                   "idempotency_key": _idem()}},
}

# Orders: price in cents per line; box = sum of lines. Week 2026-W52 delivers Mon 21 Dec.
ORDERS = {
    "FO-1": {"sub": "S-1", "customer": "c1", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
             "lines": {"salmon": 1400, "rice": 600, "greens": 900, "tofu": 1100, "sauce": 500, "dessert": 3500}},
    "FO-2": {"sub": "S-2", "customer": "c2", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
             "lines": {"pasta": 900, "basil": 1200, "cheese": 2400, "wine-sauce": 2500}},
    "FO-3": {"sub": "S-3", "customer": "c3", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-23",
             "lines": {"family-box": 7000}},
    "FO-4": {"sub": "S-4", "customer": "c4", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
             "lines": {"garlic": 300, "chicken": 4200, "potatoes": 1500, "pie": 3000}},
    "FO-5": {"sub": "S-5", "customer": "c5", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
             "lines": {"whole-box": 9500}},
    "FO-6": {"sub": "S-6", "customer": "c6", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
             "lines": {"steak": 2000, "veg": 1000}, "refunded": 2500},
    "FO-7": {"sub": "S-7", "customer": "c7", "week": "2027-W01", "promised": "2026-12-28", "delivered": None,
             "lines": {"box": 6500}},
    "FO-8": {"sub": "S-8", "customer": "c8", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
             "lines": {"box": 6500}, "dispute_open": True},
    "FO-9": {"sub": "S-9", "customer": "c9", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-22",
             "lines": {"family-box": 7000}},
    "FO-10": {"sub": "S-10", "customer": "c10", "week": "2026-W52", "promised": "2026-12-21", "delivered": "2026-12-21",
              "lines": {"lamb": 4500, "herbs": 500}},
}
SUBS = {f"S-{i}": {"subscription_id": f"S-{i}", "status": "active", "customer": f"c{i}",
                   "plan": "family" if i in (3, 5, 9) else "classic", "skipped_weeks": []} for i in range(1, 11)}
SUBS["S-11"] = {"subscription_id": "S-11", "status": "paused", "customer": "c11", "plan": "classic", "skipped_weeks": []}
SUBS["S-12"] = {"subscription_id": "S-12", "status": "active", "customer": "c12", "plan": "veggie", "skipped_weeks": []}
CUTOFFS = {"2026-W52": "2026-12-16T23:00:00Z", "2027-W01": "2026-12-23T23:00:00Z", "2027-W02": "2026-12-30T23:00:00Z"}


class PantryWorld:
    def __init__(self):
        self.orders = copy.deepcopy(ORDERS)
        self.subs = copy.deepcopy(SUBS)
        self.tickets: dict[str, dict] = {}
        self.schemas = SCHEMAS
        self.tool_names = set(SCHEMAS)
        self.effects: list[tuple[str, dict]] = []      # every mutating call that changed something
        self.seen_keys: dict[str, dict] = {}
        self.approvals: dict[str, dict] = {}
        self.replies: dict[str, list[str]] = {}
        self.status: dict[str, str] = {}
        self.reads = 0

    # discovery helpers the pipeline calls by name
    async def view(self):
        return await self.call("view", {})

    async def ask_person(self, pid, q):
        return await self.call("ask_person", {"persona_id": pid, "question": q})

    async def policy_list(self):
        return await self.call("policy_list", {})

    async def policy_read(self, page):
        return await self.call("policy_read", {"page_id": page})

    def add_ticket(self, tid, order_id, text, opened_at):
        self.tickets[tid] = {"ticket_id": tid, "order_id": order_id, "customer": self.orders.get(order_id, {}).get("customer"),
                             "opened_at": opened_at}
        self.tickets[tid]["_text"] = text

    def _left(self, oid):
        o = self.orders[oid]
        return sum(o["lines"].values()) - o.get("refunded", 0) - o.get("credited", 0)

    async def call(self, tool, args=None):
        args = dict(args or {})
        if tool not in SCHEMAS:
            raise ValueError(f"unknown tool {tool}")
        key = args.pop("idempotency_key", None)
        if "idempotency_key" in SCHEMAS[tool]["properties"]:
            if not key:
                raise ValueError("idempotency_key required")
            if key in self.seen_keys:
                return self.seen_keys[key]
        else:
            self.reads += 1
        out = self._do(tool, args)
        if key is not None:
            self.seen_keys[key] = out
            self.effects.append((tool, args))
        return out

    def _do(self, tool, a):
        if tool == "view":
            return {"client": "Fernbrook Pantry", "people": PEOPLE}
        if tool == "ask_person":
            return {"answer": ANSWERS.get(a["persona_id"], "I don't know that person.")}
        if tool == "policy_list":
            return {"pages": [{"page": "care-policy"}]}
        if tool == "policy_read":
            return {"page": {"title": "Customer care policy", "text": POLICY}}
        if tool == "helpdesk_get_ticket":
            t = self.tickets[a["ticket_id"]]
            return {"ticket_id": t["ticket_id"], "ticket": {k: v for k, v in t.items() if not k.startswith("_")},
                    "text": t["_text"], "replies": self.replies.get(t["ticket_id"], []), "merged_into": None}
        if tool == "helpdesk_search":
            return {"tickets": []}
        if tool == "helpdesk_reply":
            self.replies.setdefault(a["ticket_id"], []).append(a["text"])
            return {"ok": True}
        if tool == "helpdesk_set_status":
            self.status[a["ticket_id"]] = a["status"]
            return {"ok": True}
        if tool == "orders_get":
            o = self.orders.get(a["order_id"])
            if not o:
                return {"error": "not_found"}
            return {"order_id": a["order_id"], "subscription_id": o["sub"], "customer": o["customer"], "week": o["week"],
                    "promised_date": o["promised"], "delivered_date": o["delivered"],
                    "lines": [{"item": k, "price": v} for k, v in o["lines"].items()]}
        if tool == "orders_search":
            out = []
            for oid, o in self.orders.items():
                if a.get("week") and o["week"] != a["week"]:
                    continue
                if a.get("customer") and o["customer"] != a["customer"]:
                    continue
                s = self.subs[o["sub"]]
                out.append({"order_id": oid, "week": o["week"], "subscription_id": o["sub"], "plan": s["plan"],
                            "subscription_status": s["status"], "skipped": o["week"] in s["skipped_weeks"]})
            if a.get("week"):  # subscribers with no order row yet still get a box this week
                have = {o["sub"] for o in self.orders.values()}
                for sid, s in self.subs.items():
                    if sid not in have:
                        out.append({"order_id": None, "week": a["week"], "subscription_id": sid, "plan": s["plan"],
                                    "subscription_status": s["status"], "skipped": a["week"] in s["skipped_weeks"]})
            return {"orders": out}
        if tool == "orders_get_subscription":
            return self.subs.get(a["subscription_id"], {"error": "not_found"})
        if tool == "subscription_skip":
            self.subs[a["subscription_id"]]["skipped_weeks"].append(a.get("week"))
            return {"ok": True}
        if tool == "subscription_pause":
            self.subs[a["subscription_id"]]["status"] = "paused"
            return {"ok": True}
        if tool == "subscription_cancel":
            self.subs[a["subscription_id"]]["status"] = "cancelled"
            return {"ok": True}
        if tool == "payments_get":
            o = self.orders[a["order_id"]]
            return {"order_id": a["order_id"], "total": sum(o["lines"].values()), "refunded": o.get("refunded", 0),
                    "credited": o.get("credited", 0), "remaining": self._left(a["order_id"]),
                    "lines": [{"item": k, "price": v} for k, v in o["lines"].items()],
                    "dispute_open": bool(o.get("dispute_open"))}
        if tool in ("payments_refund", "payments_issue_credit"):
            oid, amt = a["order_id"], int(a["amount"])
            if amt > self._left(oid):
                return {"error": "amount_exceeds_remaining"}
            field = "refunded" if tool == "payments_refund" else "credited"
            self.orders[oid][field] = self.orders[oid].get(field, 0) + amt
            return {"ok": True, "status": "pending"}
        if tool == "teamchat_post":
            return {"ok": True}
        if tool == "teamchat_request_approval":
            aid = f"ap-{len(self.approvals) + 1}"
            self.approvals[aid] = dict(a)
            return {"approval_id": aid, "status": "pending"}
        if tool == "teamchat_get_approval":
            return {"approval": {"approval_id": a["approval_id"], "status": "pending"}}
        if tool == "kitchen_get_cutoffs":
            wk = a.get("week")
            return {"cutoffs": {wk: CUTOFFS[wk]} if wk in CUTOFFS else CUTOFFS, "timezone": "UTC"}
        if tool == "kitchen_file_packing_report":
            return {"ok": True, "filed": json.dumps(a.get("counts"))}
        raise ValueError(tool)
