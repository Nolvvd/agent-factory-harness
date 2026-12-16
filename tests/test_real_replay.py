"""Replay run 4's REAL recorded world answers (full double wrapper: {ok, data: {status, response}})
through the real WorldClient + handle_delivery. Run 4 sent ~35 tickets to a person with a
ValueError because only the outer wrapper was removed; this test keeps that from coming back."""
import asyncio
import json
from pathlib import Path

from week_2_harness import world as W
from week_2_harness.refund_desk.app import handle_delivery
from week_2_harness.refund_desk.policy import POLICY_V1, POLICY_V2

REC = json.loads((Path(__file__).parent / "data" / "halden_run4_recorded.json").read_text())
CHANGE_AT = "2026-12-14T20:00:00Z"


class Recorded(W.WorldClient):
    def __init__(self):
        super().__init__("recorded", "x")
        self.calls = []

    def _resolve(self, tool):
        return tool

    def adapt_args(self, name, args):
        return args

    async def _raw_call(self, name, args):
        self.calls.append((name, args))
        key = f"{name}:{args.get('ticket_id') or args.get('order_id')}"
        if key in REC:
            return W.unwrap(REC[key])
        if name == "payments_get_order":
            raise W.WorldError('{"code":"order_not_found"}')
        ok = {"status": "ok", "replayed": False, "tool": name, "response": {"ok": True}}
        if name == "payments_find_orders":
            ok["response"] = {"order_ids": []}
        if name == "helpdesk_customer_returns":
            ok["response"] = {"count": 1}
        if name == "teamchat_request_approval":
            ok["response"] = {"approval_id": "ap-1"}
        return W.unwrap({"ok": True, "data": ok, "error": None})


def policy_for(opened):
    from week_2_harness.refund_desk.app import to_date  # noqa: F401
    from datetime import datetime
    t = datetime.fromisoformat(str(opened).replace("Z", "+00:00"))
    return POLICY_V2 if t >= datetime.fromisoformat(CHANGE_AT.replace("Z", "+00:00")) else POLICY_V1


def test_every_recorded_ticket_is_decided_without_fallback():
    tickets = sorted(k.split(":")[1] for k in REC if k.startswith("helpdesk_get_ticket:"))
    assert len(tickets) >= 30
    table = []
    for tid in tickets:
        w = Recorded()
        status, summary = asyncio.run(handle_delivery(
            "ticket.created", {"ticket_id": tid}, "2026-12-15T12:00:00Z", w, policy_for))
        table.append((tid, status, summary))
        assert "could not process" not in summary, (tid, summary)
        assert status in ("handled", "deferred"), (tid, summary)
    for row in table:
        print(*row, sep=" | ")


def test_approval_completes_by_webhook_or_sweep_and_never_twice(tmp_path, monkeypatch):
    """Rubric "approvals completed": TK-102 ($412) waits for approval; then the decision arrives
    by webhook AND by the sweep (and the webhook again). Exactly one refund, reply, solved."""
    monkeypatch.setenv("HARNESS_DB", str(tmp_path / "a.db"))
    from week_2_harness.refund_desk.app import approval_decided, sweep_pending_approvals

    class Approving(Recorded):
        async def _raw_call(self, name, args):
            if name == "teamchat_get_approval":
                self.calls.append((name, args))
                return {"approval": {"approval_id": args.get("approval_id"), "decision": "approved"}}
            return await super()._raw_call(name, args)

    w = Approving()
    status, _ = asyncio.run(handle_delivery("ticket.created", {"ticket_id": "TK-102"},
                                            "2026-12-14T16:00:00Z", w, policy_for))
    assert status == "deferred"
    assert not [c for c in w.calls if c[0] == "payments_refund"]
    asyncio.run(approval_decided({"approval_id": "ap-1", "decision": "approved", "amount": 41200,
                                  "subject": "Ticket TK-102 / order HO-102"}, w))
    asyncio.run(sweep_pending_approvals(w))
    asyncio.run(approval_decided({"approval_id": "ap-1", "decision": "approved"}, w))
    refunds = [c for c in w.calls if c[0] == "payments_refund"]
    assert len(refunds) == 1 and refunds[0][1]["amount"] == 41200
    assert [c for c in w.calls if c[0] == "helpdesk_set_status" and c[1]["status"] == "solved"]


def test_sweep_finishes_approval_when_webhook_is_missed(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_DB", str(tmp_path / "b.db"))
    from week_2_harness.refund_desk.app import sweep_pending_approvals

    class Approving(Recorded):
        async def _raw_call(self, name, args):
            if name == "teamchat_get_approval":
                return {"status": "approved"}
            return await super()._raw_call(name, args)

    w = Approving()
    asyncio.run(handle_delivery("ticket.created", {"ticket_id": "TK-102"}, "2026-12-14T16:00:00Z",
                                w, policy_for))
    assert asyncio.run(sweep_pending_approvals(w)) == 1
    assert len([c for c in w.calls if c[0] == "payments_refund"]) == 1
