"""Order lifecycle and change-over: new product -> 1.0.0 live, change -> 1.1.0 live."""

import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from fake_world import FakeWorld
from week_2_harness import db, releases, server
from week_2_harness.models import World
from week_2_harness.refund_desk.policy import POLICY_V2

NOW = "2026-12-14T09:00:00Z"
WORLD = World(mcp_url="http://world.test/mcp", factory_token="ft-secret", app_token="at-secret",
              expires_at="2027-01-01T00:00:00Z")


@pytest.fixture
def fake(monkeypatch):
    world = FakeWorld()
    # E3-like: delivered Oct 20, paid 160.00
    world.orders["HT-1003"] = {"order_number": "HT-1003", "email": "cy@example.com",
                               "delivered_on": "2026-10-20",
                               "lines": [{"line_id": "L1", "name": "Boots", "price_paid": "160.00"}]}
    world.tickets["T-E3"] = {"ticket_id": "T-E3", "customer_email": "cy@example.com",
                             "subject": "Return", "body": "Order HT-1003, unused boots, refund please."}
    world.tickets["T-E1b"] = {"ticket_id": "T-E1b", "customer_email": "ana@example.com",
                              "subject": "Return", "body": "Order HT-1001, unused, refund please."}
    world.tickets["T-OLD"] = {"ticket_id": "T-OLD", "customer_email": "ana@example.com",
                              "created_at": "2026-12-10T08:00:00Z",   # opened BEFORE the change
                              "subject": "Return", "body": "Order HT-1001, unused, refund please."}
    monkeypatch.setattr(server, "open_world", lambda w: world)
    monkeypatch.setattr("week_2_harness.pipeline.open_factory_world", lambda w: world)
    return world


async def new_product(order_id="ord-new"):
    r = await server.submit_order(order_id=order_id, run_id="run-1", kind="new_product",
                                  client_name="Halden Trail", request_text="refund desk",
                                  world=WORLD, virtual_now="2026-12-01T09:00:00Z")
    await server.wait_for_background()
    return r.product_id


async def change(product_id, order_id="ord-change"):
    r = await server.submit_order(order_id=order_id, run_id="run-1", kind="change",
                                  client_name="Halden Trail", request_text="holiday policy",
                                  world=WORLD, virtual_now=NOW, product_id=product_id)
    await server.wait_for_background()
    return r


async def deliver(product_id, request_id, kind, payload):
    return await server.deliver(product_id=product_id, request_id=request_id, kind=kind,
                                virtual_now=NOW, payload=payload)


def test_new_order_goes_live_and_marks_build_complete_once(fake):
    async def main():
        pid = await new_product()
        st = server.order_status("ord-new")
        assert st.state == "live" and st.release["version"] == "1.0.0", st.note
        assert releases.get_live_version(pid) == "1.0.0"
        calls = fake.named("mark_build_complete")
        assert len(calls) == 1 and calls[0]["release"]["product_id"] == pid
        # a repeat of the same order starts nothing
        await server.submit_order(order_id="ord-new", run_id="run-1", kind="new_product",
                                  client_name="Halden Trail", request_text="refund desk",
                                  world=WORLD, virtual_now="2026-12-01T09:00:00Z")
        await server.wait_for_background()
        assert len(fake.named("mark_build_complete")) == 1
    asyncio.run(main())
    notes = (releases.log_dir() / "RELEASES.md").read_text(encoding="utf-8")
    assert "| 1.0.0 | v1 |" in notes


def test_change_order_switches_to_1_1_0_once(fake):
    async def main():
        pid = await new_product()
        await change(pid)
        assert releases.get_live_version(pid) == "1.1.0"
        states = {v["version"]: v["state"] for v in releases.get_versions(pid)}
        assert states == {"1.0.0": "retired", "1.1.0": "live"}
        assert len(fake.named("report_change_live")) == 1
        assert server.order_status("ord-change").state == "live"
        await change(pid)                              # same order_id again
        assert len(fake.named("report_change_live")) == 1
        assert len(releases.get_versions(pid)) == 2
    asyncio.run(main())


def test_after_change_e1_needs_approval_and_e3_offers_167_20(fake):
    async def main():
        pid = await new_product()
        await change(pid)
        r1 = await deliver(pid, "req-1", "ticket.created", {"ticket_id": "T-E1"})
        assert r1.status == "deferred" and r1.served_by_version == "1.1.0"
        assert fake.named("teamchat_request_approval")[0]["amount"] == "172.00"
        assert fake.named("payments_refund") == []
        r3 = await deliver(pid, "req-3", "ticket.created", {"ticket_id": "T-E3"})
        assert r3.status == "handled" and "167.20" in r3.summary
    asyncio.run(main())


def test_ticket_opened_before_change_keeps_old_policy(fake):
    async def main():
        pid = await new_product()
        await change(pid)
        r = await deliver(pid, "req-old", "ticket.created", {"ticket_id": "T-OLD"})
        assert r.served_by_version == "1.1.0" and r.status == "handled"
        assert [x["amount"] for x in fake.named("payments_refund")] == ["172.00"]
    asyncio.run(main())


def test_in_flight_delivery_finishes_on_old_version(fake):
    async def main():
        pid = await new_product()
        gate = asyncio.Event()
        fake.pause["T-E1"] = gate
        first = asyncio.create_task(deliver(pid, "req-a", "ticket.created", {"ticket_id": "T-E1"}))
        while not fake.named("helpdesk_get_ticket"):   # wait until it is mid-way
            await asyncio.sleep(0)
        await change(pid)                              # switch happens while it is paused
        second = await deliver(pid, "req-b", "ticket.created", {"ticket_id": "T-E1b"})
        gate.set()
        a = await first
        assert a.served_by_version == "1.0.0" and a.status == "handled"      # V1: 172 paid, no approval
        assert second.served_by_version == "1.1.0" and second.status == "deferred"
        assert [x["amount"] for x in fake.named("payments_refund")] == ["172.00"]
    asyncio.run(main())


def test_failing_health_check_keeps_old_version(fake, monkeypatch):
    broken = replace(POLICY_V2, label_fee=Decimal("9.00"))
    monkeypatch.setitem(releases.POLICIES, "v2-holiday", broken)

    async def main():
        pid = await new_product()
        await change(pid)
        assert releases.get_live_version(pid) == "1.0.0"
        st = server.order_status("ord-change")
        assert st.state == "failed" and "health check failed" in st.note
        assert fake.named("report_change_live") == []
    asyncio.run(main())


def test_approval_from_before_switch_pays_stored_amount(fake):
    async def main():
        pid = await new_product()
        r = await deliver(pid, "req-e2", "ticket.created", {"ticket_id": "T-E2"})
        assert r.status == "deferred" and r.served_by_version == "1.0.0"
        ask = fake.named("teamchat_request_approval")[0]
        await change(pid)
        event = {"event_id": "ev-9", "approval_key": ask["approval_key"], "decision": "approved"}
        r2 = await deliver(pid, "req-e2-ok", "approval.decided", event)
        assert r2.served_by_version == "1.1.0"
        refunds = fake.named("payments_refund")
        assert [x["amount"] for x in refunds] == ["412.00"]
    asyncio.run(main())


def test_delivery_log_has_one_line_per_delivery(fake):
    async def main():
        pid = await new_product()
        await deliver(pid, "req-1", "ticket.created", {"ticket_id": "T-E1"})
        await deliver(pid, "req-1", "ticket.created", {"ticket_id": "T-E1"})   # repeat: no new line
    asyncio.run(main())
    lines = (releases.log_dir() / "deliveries" / "run-1.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["served_by_version"] == "1.0.0" and rec["request_id"] == "req-1" and "wall_time" in rec
