"""The relay front door, against a fake relay inbox (no network)."""

import asyncio

import pytest

from fake_world import FakeWorld
from week_2_harness import pipeline, relay, server
from week_2_harness.models import World

WORLD = World(mcp_url="https://world.test/mcp", factory_token="ft", app_token="at",
              webhook_secret="whsec_c2VjcmV0", expires_at="2027-01-01T00:00:00Z").model_dump()


class FakeRelay:
    def __init__(self, items):
        self.items = list(items)
        self.acks, self.replies = [], []

    async def call(self, tool, args=None):
        if tool == "endpoint_inbox_next":
            return {"item": self.items.pop(0) if self.items else None}
        if tool == "endpoint_inbox_ack":
            self.acks.append(args["message_id"])
            return {"acked": True}
        if tool == "endpoint_reply":
            self.replies.append(args)
            return {"status": "accepted"}
        raise AssertionError(tool)


def run_items(items, polls=None):
    fake = FakeRelay(items)

    async def main():
        relay._seen.clear()
        for _ in range(polls or len(items)):
            got = await fake.call("endpoint_inbox_next", {"wait_s": 0})
            if got["item"]:
                relay._start(fake, got["item"])
        while relay._tasks:
            await asyncio.gather(*list(relay._tasks))
        await server.wait_for_background()
    asyncio.run(main())
    return fake


@pytest.fixture
def world(monkeypatch):
    w = FakeWorld()
    monkeypatch.setattr(server, "open_world", lambda _: w)
    monkeypatch.setattr(pipeline, "open_factory_world", lambda _: w)
    return w


def call(mid, tool, **args):
    return {"message_id": mid, "kind": "call", "tool": tool, "arguments": args, "sent_wall_ms": 0}


def test_health_and_probe_answer_describe():
    fake = run_items([{"message_id": "m1", "kind": "health"}, {"message_id": "m2", "kind": "probe"}])
    assert fake.acks == ["m1", "m2"]
    assert all(r["output"]["contract_version"] == "1" for r in fake.replies)


def test_full_order_then_delivery_over_relay(world, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://example.test")
    monkeypatch.setenv("HARNESS_TRANSPORT", "relay")
    fake = run_items([call("m1", "submit_order", order_id="o1", run_id="run-r", kind="new_product",
                           client_name="Halden Trail", request_text="desk", world=WORLD,
                           virtual_now="2026-12-13T23:00:00Z")])
    assert fake.replies[0]["output"]["accepted"] is True
    pid = fake.replies[0]["output"]["product_id"]
    release = world.named("mark_build_complete")[0]["release"]
    assert "webhook_url" not in release and "endpoints" not in release      # relay: omitted

    fake = run_items([call("m2", "order_status", order_id="o1"),
                      call("m3", "deliver", product_id=pid, request_id="r1", kind="ticket.created",
                           virtual_now="2026-12-14T13:00:00Z",
                           payload={"ticket_id": "T-E1", "order_id": "HT-1001"})])
    out = {r["message_id"]: r["output"] for r in fake.replies}
    assert out["m2"]["state"] == "live" and out["m2"]["release"] == "1.0.0"
    assert out["m3"]["status"] == "handled"
    assert [x["amount"] for x in world.named("payments_refund")] == [17200]


def test_approval_webhook_over_relay_pays_once(world):
    run_items([call("m1", "submit_order", order_id="o1", run_id="run-r", kind="new_product",
                    client_name="Halden Trail", request_text="desk", world=WORLD,
                    virtual_now="2026-12-13T23:00:00Z")])
    from week_2_harness import db
    pid = db.get_order("o1")["product_id"]
    run_items([call("m2", "deliver", product_id=pid, request_id="r2", kind="ticket.created",
                    virtual_now="2026-12-14T13:00:00Z", payload={"ticket_id": "T-E2", "order_id": "HT-1002"})])
    hook = {"kind": "webhook", "run_id": "run-r", "webhook_id": "wh-1", "type": "approval.decided",
            "data": {"approval_id": "ap-1", "decision": "approved", "amount": 41200}}
    fake = run_items([{"message_id": "m3", **hook}, {"message_id": "m4", **hook},          # retry, same webhook_id
                      {"message_id": "m5", **hook, "webhook_id": "wh-2"}])               # duplicate event
    assert len(fake.replies) == 3 and all("output" in r for r in fake.replies)
    assert [x["amount"] for x in world.named("payments_refund")] == [41200]


def test_same_message_id_handled_once_and_errors_are_codes():
    fake = run_items([{"message_id": "m1", "kind": "health"}, {"message_id": "m1", "kind": "health"},
                      call("m2", "no_such_tool"), {"message_id": "m3", "kind": "weird"}])
    by_id = {r["message_id"]: r for r in fake.replies}
    assert fake.acks.count("m1") == 1
    assert by_id["m2"]["error"] == {"code": "unknown_tool"}
    assert by_id["m3"]["error"] == {"code": "unknown_kind"}


def test_real_world_shape_is_accepted(world):
    # Slack (lead tutor): in real runs mcp_url is https://simhours.10academy.org/api/mcp (no run id).
    # Another trainee lost a graded attempt because their harness rejected submit_order's world.
    w = {"mcp_url": "https://simhours.10academy.org/api/mcp", "factory_token": "ft", "app_token": "at",
         "something_new": 1}
    fake = run_items([call("m1", "submit_order", order_id="o9", run_id="run-9", kind="new_product",
                           client_name="Halden Trail", request_text="desk", world=w,
                           virtual_now="2026-12-13T23:00:00Z")])
    assert fake.replies[0]["output"]["accepted"] is True
