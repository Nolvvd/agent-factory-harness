"""Fixes from docs/factory-contract.md and the Halden Trail Preview."""

import asyncio
import json
import time
from datetime import date

import pytest

from fake_world import FakeWorld, make_line, make_order, make_ticket
from week_2_harness import db, pipeline, releases, server
from week_2_harness.auth import sign_webhook
from week_2_harness.models import World
from week_2_harness.refund_desk.app import to_date
from week_2_harness.webhooks import webhook_endpoint

NOW = "2026-12-14T13:00:00Z"            # Monday 08:00 US Eastern
HOOK_SECRET = "whsec_" + "c2VjcmV0LWZvci13ZWJob29rcw=="
WORLD = World(mcp_url="https://world.test/mcp", factory_token="ft", app_token="at",
              webhook_secret=HOOK_SECRET, expires_at="2027-01-01T00:00:00Z")


@pytest.fixture
def fake(monkeypatch):
    world = FakeWorld()
    monkeypatch.setattr(server, "open_world", lambda w: world)
    monkeypatch.setattr(pipeline, "open_factory_world", lambda w: world)
    db.save_order("ord-1", "halden-1", {"world": WORLD.model_dump(), "run_id": "run-1"})
    releases.register_version("halden-1", "1.0.0", "v1", None, "ord-1", NOW)
    asyncio.run(releases.switch_live("halden-1", "1.0.0", "2026-12-01T00:00:00Z"))
    return world


def deliver(request_id, kind, payload, product_id="halden-1"):
    return asyncio.run(server.deliver(product_id=product_id, request_id=request_id, kind=kind,
                                      virtual_now=NOW, payload=payload))


# ---------- 1. days are counted in US Eastern dates ----------

def test_dates_are_us_eastern():
    # 03:00 UTC on 15 Dec is still the evening of 14 Dec in New York.
    assert to_date("2026-12-15T03:00:00Z") == date(2026, 12, 14)
    delivered = to_date("2026-11-28T23:30:00-05:00")
    ticket_day = to_date("2026-12-14T08:00:00-05:00")
    assert (ticket_day - delivered).days == 16


# ---------- 2. payload order_id ----------

def test_payload_order_id_is_used(fake):
    fake.tickets["T-NONUM"] = make_ticket("T-NONUM", "ana@example.com", "The jacket is unused, refund please.")
    deliver("r1", "ticket.created", {"ticket_id": "T-NONUM", "order_id": "HT-1001"})
    assert fake.named("payments_get_order")[0]["order_id"] == "HT-1001"
    assert [x["amount"] for x in fake.named("payments_refund")] == [17200]


def test_empty_order_id_falls_back_to_the_customers_only_order(fake):
    fake.tickets["T-NONUM"] = make_ticket("T-NONUM", "ana@example.com", "The jacket is unused, refund please.")
    deliver("r1", "ticket.created", {"ticket_id": "T-NONUM", "order_id": ""})
    assert fake.named("payments_find_orders")[0]["customer"] == "ana@example.com"
    assert [x["amount"] for x in fake.named("payments_refund")] == [17200]


# ---------- 3. kinds ----------

def test_refund_settled_recorded_once_and_unknown_kind_ignored(fake):
    data = {"refund_id": "rf-1", "order_id": "HT-1001", "amount": 17200, "status": "settled"}
    r1 = deliver("r1", "refund.settled", data)
    r2 = deliver("r2", "refund.settled", data)
    assert r1.status == r2.status == "handled" and "already" in r2.summary
    r3 = deliver("r3", "something.new", {})
    assert r3.status == "handled" and "ignored" in r3.summary
    assert not fake.calls


# ---------- re-delivery under a new request_id acts once ----------

def test_redelivered_ticket_acts_once(fake):
    deliver("r1", "ticket.created", {"ticket_id": "T-E1", "order_id": "HT-1001"})
    deliver("r1-again-new-id", "ticket.created", {"ticket_id": "T-E1", "order_id": "HT-1001"})
    assert len(fake.named("payments_refund")) == 1
    assert len(fake.named("helpdesk_reply")) == 1


# ---------- replacement out of stock -> refund in full (R3) ----------

def test_out_of_stock_replacement_refunds_in_full(fake):
    fake.orders["HT-2000"] = make_order("HT-2000", "dee@example.com", "2026-12-10T10:00:00-05:00",
                                        [make_line("L1", "Headlamp", 5195)])
    fake.tickets["T-E4"] = make_ticket("T-E4", "dee@example.com",
                                       "Order HT-2000. I used the headlamp twice and it stopped working.")
    fake.out_of_stock.add("HT-2000")
    r = deliver("r1", "ticket.created", {"ticket_id": "T-E4", "order_id": "HT-2000"})
    assert r.status == "handled"
    assert [x["amount"] for x in fake.named("payments_refund")] == [5195]


# ---------- approvals arrive as signed webhooks ----------

def _post_webhook(webhook_id: str, event: dict, secret: str = HOOK_SECRET, product="halden-1"):
    body = json.dumps(event).encode()
    t = int(time.time())
    headers = [(b"webhook-id", webhook_id.encode()), (b"webhook-timestamp", str(t).encode()),
               (b"webhook-signature", sign_webhook(secret, webhook_id, t, body).encode())]
    scope = {"type": "http", "method": "POST", "path": f"/webhooks/{product}", "headers": headers}
    out = {"status": None, "body": b""}
    got = False

    async def receive():
        nonlocal got
        if not got:
            got = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
        else:
            out["body"] += msg.get("body", b"")

    asyncio.run(webhook_endpoint(scope, receive, send))
    return out["status"], json.loads(out["body"] or b"{}")


def test_approval_webhook_pays_once_even_when_duplicated(fake):
    r = deliver("r-e2", "ticket.created", {"ticket_id": "T-E2", "order_id": "HT-1002"})
    assert r.status == "deferred"
    event = {"type": "approval.decided", "timestamp": NOW,
             "data": {"approval_id": "ap-1", "subject": "x", "amount": 41200,
                      "decision": "approved", "by": "Tomás Reyes"}}
    s1, b1 = _post_webhook("wh-1", event)
    s2, b2 = _post_webhook("wh-1", event)          # world retry: same webhook-id
    s3, _ = _post_webhook("wh-2", event)           # the scenario's duplicate: new id, same event
    assert s1 == s2 == s3 == 200 and b1 == b2
    assert [x["amount"] for x in fake.named("payments_refund")] == [41200]


def test_webhook_with_wrong_secret_is_refused(fake):
    status, _ = _post_webhook("wh-x", {"type": "refund.settled", "data": {}},
                              secret="whsec_" + "d3Jvbmctc2VjcmV0LXZhbHVl")
    assert status == 401


# ---------- release, discovery and the synthetic contract-check world ----------

def _new_order(world: World, order_id="ord-new"):
    async def main():
        await server.submit_order(order_id=order_id, run_id="run-9", kind="new_product",
                                  client_name="Halden Trail", request_text="refund desk",
                                  world=world, virtual_now="2026-12-13T23:00:00Z")
        await server.wait_for_background()
    asyncio.run(main())


def test_discovery_and_release_fields(fake, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://example.ngrok-free.dev")
    _new_order(WORLD)
    st = server.order_status("ord-new")
    assert st.state == "live" and st.release == "1.0.0"
    assert "policy page numbers match" in st.note
    assert len(fake.named("view")) == 1
    assert len(fake.named("ask_person")) == len(pipeline.QUESTIONS)
    assert fake.named("ask_person")[0]["persona_id"].startswith("p-")       # id taken from view
    release = fake.named("mark_build_complete")[0]["release"]
    pid = release["product_id"]
    assert release["webhook_url"] == f"https://example.ngrok-free.dev/webhooks/{pid}"
    assert release["endpoints"] == {"health": "https://example.ngrok-free.dev/health"}


def test_policy_page_mismatch_is_flagged(fake):
    fake.policy_text = "Returns within 30 days. Late returns up to 60 days."   # no $8, $250, 15%, 1 year
    _new_order(WORLD)
    assert "POLICY CHECK" in server.order_status("ord-new").note


def test_synthetic_world_makes_no_world_calls(monkeypatch):
    # The real open_factory_world/open_world: an http (synthetic) world must never be called.
    synthetic = World(mcp_url="http://synthetic.local/mcp", factory_token="ft", app_token="at",
                      expires_at="2027-01-01T00:00:00Z")
    _new_order(synthetic, "ord-syn")
    assert server.order_status("ord-syn").state == "live"
    pid = db.get_order("ord-syn")["product_id"]
    r = asyncio.run(server.deliver(product_id=pid, request_id="r-syn", kind="ticket.created",
                                   virtual_now=NOW, payload={"ticket_id": "T-1", "order_id": ""}))
    assert r.status == "handled" and "synthetic" in r.summary


def test_unexpected_error_hands_ticket_to_a_person(fake, monkeypatch):
    async def boom(*a, **k):
        raise ValueError("unexpected shape")
    monkeypatch.setattr(fake, "payments_get_order", boom)
    r = deliver("r-bad", "ticket.created", {"ticket_id": "T-E1", "order_id": "HT-1001"})
    assert r.status == "handled" and "handed to a person" in r.summary
    assert fake.named("helpdesk_set_status")[-1]["status"] == "with_person"
    assert not fake.named("payments_refund")


@pytest.mark.parametrize("shape", ["cents_int", "dollar_string", "wrapped_items"])
def test_order_shape_variants_all_refund_172(fake, shape):
    base = {"order_id": "HT-1001", "email": "ana@example.com", "gift": False, "dispute_open": False}
    if shape == "cents_int":
        order = {**base, "delivered_at": "2026-12-01T15:00:00-05:00",
                 "lines": [{"line_id": "L1", "name": "Jacket", "paid": 18000, "remaining": 18000}]}
    elif shape == "dollar_string":
        order = {**base, "delivered_at": "2026-12-01",
                 "lines": [{"id": "L1", "name": "Jacket", "price_paid": "180.00", "refunded": "0.00"}]}
    else:
        order = {"order": {**base, "delivered_at": 1796155200000,          # epoch ms, 1 Dec 2026
                           "items": [{"line_id": "L1", "name": "Jacket", "paid": 18000}]}}
    fake.orders["HT-1001"] = order
    deliver(f"r-{shape}", "ticket.created", {"ticket_id": "T-E1", "order_id": "HT-1001"})
    assert [x["amount"] for x in fake.named("payments_refund")] == [17200]


def test_missing_delivery_date_goes_to_a_person(fake):
    fake.orders["HT-1001"] = {"order_id": "HT-1001", "email": "ana@example.com",
                              "lines": [{"line_id": "L1", "paid": 18000}]}
    r = deliver("r-nodate", "ticket.created", {"ticket_id": "T-E1", "order_id": "HT-1001"})
    assert r.status == "handled" and not fake.named("payments_refund")
    assert fake.named("helpdesk_set_status")[-1]["status"] == "with_person"


def test_burst_of_slow_deliveries_all_answer_in_time(fake, monkeypatch):
    """10 tickets at once against a slow world: every one is answered within the budget,
    slow ones as 'deferred', and each still refunds exactly once when the work finishes."""
    monkeypatch.setattr(server, "DELIVER_BUDGET_S", 0.2)
    slow = fake.helpdesk_get_ticket

    async def slow_get(ticket_id):
        await asyncio.sleep(0.5)
        return await slow(ticket_id)
    monkeypatch.setattr(fake, "helpdesk_get_ticket", slow_get)
    for i in range(10):
        fake.orders[f"HT-9{i}"] = make_order(f"HT-9{i}", f"c{i}@example.com", "2026-12-10T10:00:00-05:00",
                                             [make_line("L1", "Mug", 2000)])
        fake.tickets[f"T-B{i}"] = make_ticket(f"T-B{i}", f"c{i}@example.com", f"Order HT-9{i}, unused, refund please.")

    async def main():
        import time
        t0 = time.monotonic()
        rs = await asyncio.gather(*(server.deliver(product_id="halden-1", request_id=f"b{i}",
                                                   kind="ticket.created", virtual_now=NOW,
                                                   payload={"ticket_id": f"T-B{i}", "order_id": f"HT-9{i}"})
                                    for i in range(10)))
        await server.wait_for_background()
        return rs
    rs = asyncio.run(main())
    assert {r.status for r in rs} == {"deferred"}
    assert len(fake.named("payments_refund")) == 10


# ---------- 19 Dec endpoint contract check: overlapping checks ----------

def test_same_order_gets_same_product_id_even_after_a_run_reset(monkeypatch):
    """Two checks overlapped: run B reset the store between run A's submit_order and its repeat,
    so the repeat was a 'new' order and answered with a new random id (different_answer)."""
    from week_2_harness import relay
    monkeypatch.setattr(server, "start_pipeline", lambda order_id: None)
    args = dict(order_id="check-order_id", run_id="check-run_id", kind="new_product",
                client_name="check client", request_text="r", world=WORLD.model_dump(),
                virtual_now=NOW)
    first = asyncio.run(relay.call_tool("submit_order", args))
    db.begin_run("another-run")                       # the overlapping check clears the store
    db.save_order("x", "y", {"run_id": "another-run"})
    again = asyncio.run(relay.call_tool("submit_order", args))
    assert again == first


def test_order_status_over_relay_has_no_null_release(monkeypatch):
    """The contract types release as a string: a JSON null failed output_schema."""
    from week_2_harness import relay
    monkeypatch.setattr(server, "start_pipeline", lambda order_id: None)
    asyncio.run(relay.call_tool("submit_order", dict(
        order_id="o-null", run_id="r-null", kind="new_product", client_name="c", request_text="r",
        world=WORLD.model_dump(), virtual_now=NOW)))
    out = asyncio.run(relay.call_tool("order_status", {"order_id": "o-null"}))
    assert out["state"] == "queued" and "release" not in out
    assert all(v is not None for v in out.values())
