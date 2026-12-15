"""World -> app webhooks: POST /webhooks/<product_id>.

The world sends approval decisions and refund settlements here (our release's
webhook_url), signed with Standard Webhooks using the run's world.webhook_secret
(not the endpoint signing secret). Body: {"type", "timestamp", "data"}.

  approval.decided  data = {approval_id, subject, amount, decision, by}
  refund.settled    data = {refund_id, order_id, amount, status: "settled"}

The world retries at +5 s, +30 s, +2 min with the SAME webhook-id, and the run
deliberately sends a duplicate approval.decided. So: the first answer is stored
per webhook-id and returned again, and the handlers also dedupe on event ids.
If handling fails we answer 500 and store nothing, so the world's retry can
finish the job (money calls carry idempotency keys, so nothing pays twice).
"""

from __future__ import annotations

import asyncio
import json
import logging

from week_2_harness import db, releases
from week_2_harness.auth import verify_webhook
from week_2_harness.refund_desk.app import approval_decided, refund_settled

log = logging.getLogger(__name__)

_in_flight: dict[str, asyncio.Lock] = {}


def open_app_world(world: dict):
    """Replaced in tests. Imported lazily so server.open_world stays the one place to patch."""
    from week_2_harness import server
    return server.open_world(world)


async def _reply(send, status: int, payload: dict) -> None:
    body = json.dumps(payload).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


async def handle_event(product_id: str, event: dict) -> dict:
    """Run one verified webhook event. Returns {"status", "summary"}."""
    etype = str(event.get("type", ""))
    data = event.get("data") or {}
    if etype == "refund.settled":
        status, summary = refund_settled(data)
    elif etype == "approval.decided":
        order = db.latest_order_for_product(product_id)
        async with open_app_world(order["payload"]["world"]) as world:
            status, summary = await approval_decided(data, world)
    else:
        status, summary = "handled", f"ignored webhook type {etype!r}"
    snap = releases.snapshot(product_id)
    run_id = (db.latest_order_for_product(product_id) or {}).get("payload", {}).get("run_id", "")
    releases.append_delivery_log(run_id, {
        "request_id": f"webhook:{etype}", "product_id": product_id, "kind": f"webhook.{etype}",
        "served_by_version": snap.version if snap else "0.0.0", "status": status,
        "virtual_now": event.get("timestamp")})
    return {"status": status, "summary": summary}


async def webhook_endpoint(scope, receive, send) -> None:
    if scope.get("method") != "POST":
        return await _reply(send, 405, {"error": "POST only"})
    body = b""
    more = True
    while more:
        message = await receive()
        body += message.get("body", b"")
        more = message.get("more_body", False)
    headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}

    product_id = scope["path"].split("/")[2] if scope["path"].count("/") >= 2 else ""
    order = db.latest_order_for_product(product_id)
    if order is None:
        return await _reply(send, 404, {"error": "unknown product"})
    secret = order["payload"]["world"].get("webhook_secret")
    if not secret:
        return await _reply(send, 401, {"error": "no webhook secret for this product"})
    reason = verify_webhook(secret, headers.get("webhook-id"), headers.get("webhook-timestamp"),
                            headers.get("webhook-signature"), body)
    if reason:
        log.info("rejected webhook: %s", reason)
        return await _reply(send, 401, {"error": "unauthorized"})

    webhook_id = "hook:" + headers["webhook-id"]
    lock = _in_flight.setdefault(webhook_id, asyncio.Lock())
    async with lock:                       # a retry that races the first attempt waits for it
        stored = db.get_webhook_response(webhook_id)
        if stored:
            return await _reply(send, 200, json.loads(stored["body"]))
        try:
            result = await handle_event(product_id, json.loads(body))
        except Exception as exc:  # noqa: BLE001
            log.info("webhook %s failed: %s", headers["webhook-id"], type(exc).__name__)
            return await _reply(send, 500, {"error": "processing failed, please retry"})
        db.save_webhook_response(webhook_id, 200, [], json.dumps(result))
    _in_flight.pop(webhook_id, None)
    return await _reply(send, 200, result)
