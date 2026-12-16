"""WorldClient retry and token-safety, without a network (the raw call is faked)."""

import asyncio

import httpx2
import pytest

from week_2_harness import world as world_mod
from week_2_harness.world import WorldClient, WorldError


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(world_mod, "BACKOFF_S", (0, 0, 0))


def client_with(outcomes):
    """A client whose raw call returns/raises the given outcomes in order."""
    c = WorldClient("http://world.test/mcp", "secret-token")
    seen = []

    async def raw(name, args):
        seen.append(name)
        o = outcomes.pop(0)
        if isinstance(o, BaseException):
            raise o
        return o

    c._raw_call = raw
    return c, seen


def test_retries_timeouts_then_succeeds():
    c, seen = client_with([httpx2.TimeoutException("t"), httpx2.TimeoutException("t"), {"ok": 1}])
    assert asyncio.run(c.view()) == {"ok": 1}
    assert len(seen) == 3


def test_gives_up_after_three_retries():
    c, seen = client_with([httpx2.TimeoutException("t")] * 5)
    with pytest.raises(httpx2.TimeoutException):
        asyncio.run(c.view())
    assert len(seen) == 4          # first try + 3 retries


def test_world_errors_are_not_retried():
    c, seen = client_with([WorldError("bad args"), {"ok": 1}])
    with pytest.raises(WorldError):
        asyncio.run(c.view())
    assert len(seen) == 1


def test_token_not_in_repr():
    assert "secret-token" not in repr(WorldClient("http://w/mcp", "secret-token"))


def test_world_envelope_is_unwrapped():
    # Run 2: the world answers {"ok": true, "data": {...}, "error": null}; we must read data.
    from week_2_harness.world import WorldError, unwrap
    assert unwrap({"ok": True, "data": {"order_id": "HT-1"}, "error": None}) == {"order_id": "HT-1"}
    assert unwrap({"order_id": "HT-1"}) == {"order_id": "HT-1"}
    import pytest
    with pytest.raises(WorldError):
        unwrap({"ok": False, "data": None, "error": {"code": "out_of_stock"}})


def test_service_envelope_from_contract_check_is_unwrapped():
    from week_2_harness.world import WorldError, unwrap
    real = {"status": "ok", "replayed": False, "tool": "helpdesk_get_ticket",
            "response": {"merged_into": "", "replies": 0, "text": "Please refund order CKO-1, 10.00.",
                         "ticket": {"id": "CK-1", "customer": "cust-cko-1", "order_id": "CKO-1"},
                         "ticket_id": "CK-1"}}
    assert unwrap(real)["ticket"]["order_id"] == "CKO-1"
    import pytest
    with pytest.raises(WorldError):
        unwrap({"status": "error", "replayed": False, "tool": "payments_refund", "response": {"code": "x"}})
