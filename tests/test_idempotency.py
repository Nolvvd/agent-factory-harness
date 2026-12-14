import pytest

from week_2_harness import db
from week_2_harness.models import World

WORLD = World(mcp_url="http://world.test/mcp", factory_token="ft-secret", app_token="at-secret",
              expires_at="2027-01-01T00:00:00Z")


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    # Each test gets its own throwaway database file.
    monkeypatch.setenv("HARNESS_DB", str(tmp_path / "test.db"))


def order(**overrides):
    args = dict(order_id="ord-1", run_id="run-1", kind="new_product", client_name="Acme Bakery",
                request_text="build me a booking app", world=WORLD, virtual_now="2027-01-01T09:00:00Z")
    args.update(overrides)
    return args


def test_same_request_id_twice_gives_same_answer_and_one_row():
    from week_2_harness.server import deliver

    args = dict(product_id="p1", request_id="req-1", kind="ask", virtual_now="t", payload={})
    first = deliver(**args)
    second = deliver(**args)
    assert first == second
    assert first.status == "deferred"
    assert db.count_deliveries("req-1") == 1


def test_repeat_returns_first_stored_result_unchanged():
    db.save_delivery_once("req-2", {"summary": "first"})
    again = db.save_delivery_once("req-2", {"summary": "second"})
    assert again == {"summary": "first"}


def test_same_order_id_twice_is_one_order_with_same_product_id():
    from week_2_harness.server import order_status, submit_order

    a = submit_order(**order())
    b = submit_order(**order())
    assert a.accepted and b.accepted
    assert a.product_id == b.product_id  # random suffix must NOT be regenerated
    assert a.product_id.startswith("acme-bakery-")
    assert "duplicate" in b.message
    assert order_status("ord-1").state == "queued"


def test_change_without_product_id_is_rejected():
    from week_2_harness.server import submit_order

    r = submit_order(**order(kind="change"))
    assert r.accepted is False


def test_tokens_not_in_repr():
    assert "ft-secret" not in repr(WORLD) and "at-secret" not in repr(WORLD)
