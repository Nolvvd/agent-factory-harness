"""Relay front door: the same harness, for a laptop that Sim Hours cannot reach.

Run:  uv run python -m week_2_harness.relay
Needs in .env: SIMHOURS_RELAY_KEY=swrelay.v1....   (shown once when you register the
endpoint with Transport = Relay). Optional: SIMHOURS_RELAY_URL (default below).

How it differs from server.py (docs/factory-contract.md, "Relay transport"):
- Sim Hours never calls us. WE connect out to its relay (an MCP server) with
  Authorization: Bearer <relay key>, and pull work from an inbox:
      endpoint_inbox_next(wait_s=20) -> endpoint_inbox_ack(message_id)
      -> handle the item -> endpoint_reply(message_id, output | error)
- Item kinds: health (answer like describe), call (one of our 4 tools), webhook
  (world -> app events such as approval.decided), probe (a liveness check).
- Nothing is Standard-Webhooks signed over the relay; the relay key IS the auth.
- The release leaves out webhook_url and endpoints (HARNESS_TRANSPORT=relay).

Everything behind the door is shared with server.py: the same describe / submit_order
/ order_status / deliver functions, the same webhook handler, the same database, so
all idempotency (request_id, order_id, webhook-id, ticket outcomes) still holds.

Items are handled as separate asyncio tasks, so one slow deliver never blocks the
next poll. The relay key is never logged or printed.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import os
import time
from typing import Any

from week_2_harness import db, server
from week_2_harness.models import World
from week_2_harness.webhooks import handle_event
from week_2_harness.world import WorldClient

log = logging.getLogger("relay")

DEFAULT_RELAY_URL = "https://simhours.10academy.org/api/mcp/relay"
WAIT_S = 20            # long poll (guide: 0-25, default 20)
POLLERS = 2            # guide allows at most 4 concurrent polls
RECONNECT_S = (1, 2, 5, 10, 30)

TOOLS = {"describe": server.describe, "submit_order": server.submit_order,
         "order_status": server.order_status, "deliver": server.deliver}

# message_ids we are handling or have answered (re-offers after 30 s keep the same id)
_seen: set[str] = set()
_tasks: set[asyncio.Task] = set()


# ---------- reading an item (the guide names the fields only loosely, so look in a few places) ----------

def _find(item: dict, *names: str) -> Any:
    """First value for any of `names`, in the item itself or one level down."""
    for name in names:
        if name in item and item[name] is not None:
            return item[name]
    for nest in ("payload", "body", "request", "call", "params", "message", "data"):
        inner = item.get(nest)
        if isinstance(inner, dict):
            for name in names:
                if name in inner and inner[name] is not None:
                    return inner[name]
    return None


def _dump(x: Any) -> Any:
    return x.model_dump() if hasattr(x, "model_dump") else x


# ---------- handling ----------

async def call_tool(name: str, args: dict) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        raise LookupError(f"unknown tool {name!r}")
    params = inspect.signature(fn).parameters
    kwargs = {k: v for k, v in (args or {}).items() if k in params}
    if name == "submit_order" and isinstance(kwargs.get("world"), dict):
        kwargs["world"] = World(**kwargs["world"])
    out = fn(**kwargs)
    if inspect.isawaitable(out):
        out = await out
    return _dump(out)


async def handle_webhook(item: dict) -> dict:
    """A world -> app event, the same handler as POST /webhooks/<product_id>, deduped on webhook_id."""
    webhook_id = str(_find(item, "webhook_id", "webhook-id") or _find(item, "message_id", "id"))
    event = {"type": _find(item, "type", "event", "event_type"),
             "timestamp": _find(item, "timestamp"),
             "data": item.get("data") if isinstance(item.get("data"), dict)
             else (_find(item, "data") or {})}
    product_id = _find(item, "product_id")
    if not product_id:
        run_id = _find(item, "run_id")
        product_id = db.product_for_run(str(run_id)) if run_id else None
    key = "hook:" + webhook_id
    stored = db.get_webhook_response(key)
    if stored:
        return json.loads(stored["body"])
    if not product_id:
        return {"status": "handled", "summary": "webhook for an unknown run: ignored"}
    result = await handle_event(product_id, event)
    db.save_webhook_response(key, 200, [], json.dumps(result))
    return result


async def handle_item(item: dict) -> tuple[dict | None, dict | None]:
    """Returns (output, error). Exactly one is set."""
    kind = str(_find(item, "kind") or "call")
    try:
        if kind == "health":
            return _dump(server.describe()), None
        if kind == "probe":
            return {"ok": True, **_dump(server.describe())}, None
        if kind == "webhook":
            return await handle_webhook(item), None
        if kind == "call":
            name = _find(item, "tool", "name", "tool_name", "method")
            args = _find(item, "arguments", "args", "input")
            if not isinstance(args, dict):
                args = {}
            return await call_tool(str(name), args), None
        return None, {"code": "unknown_kind"}
    except LookupError:
        return None, {"code": "unknown_tool"}
    except Exception as exc:  # noqa: BLE001 - answer with an error code, never crash the loop
        log.info("relay item %s failed: %s", kind, type(exc).__name__)
        return None, {"code": "internal_error"}


async def process(relay, item: dict) -> None:
    message_id = str(_find(item, "message_id", "id"))
    if message_id in _seen:
        return
    _seen.add(message_id)
    await relay.call("endpoint_inbox_ack", {"message_id": message_id})
    output, error = await handle_item(item)
    args = {"message_id": message_id}
    if error is None:
        args["output"] = output
    else:
        args["error"] = error
    sent = _find(item, "sent_wall_ms")
    if isinstance(sent, (int, float)):
        log.info("relay %s %s answered in %.1f s", _find(item, "kind"), message_id,
                 time.time() - sent / 1000)
    reply = await relay.call("endpoint_reply", args)
    status = reply.get("status") if isinstance(reply, dict) else reply
    if status not in ("accepted", "duplicate"):
        log.info("relay reply for %s: %s", message_id, status)


def _start(relay, item: dict) -> None:
    task = asyncio.create_task(process(relay, item))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def poll(relay, stop: asyncio.Event | None = None) -> None:
    """One poller: long-poll the inbox and start a task per item."""
    while stop is None or not stop.is_set():
        got = await relay.call("endpoint_inbox_next", {"wait_s": WAIT_S})
        item = got.get("item") if isinstance(got, dict) else None
        if item:
            _start(relay, item)


async def run(relay_url: str, key: str) -> None:
    os.environ["HARNESS_TRANSPORT"] = "relay"
    attempt = 0
    while True:
        try:
            async with WorldClient(relay_url, key) as relay:
                log.info("relay connected (%d tools)", len(relay.tool_names))
                attempt = 0
                await asyncio.gather(*(poll(relay) for _ in range(POLLERS)))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            wait = RECONNECT_S[min(attempt, len(RECONNECT_S) - 1)]
            attempt += 1
            log.warning("relay connection lost (%s); reconnecting in %s s", type(exc).__name__, wait)
            # let in-flight items finish; their replies need the old connection, so give them a moment
            with contextlib.suppress(Exception):
                await asyncio.wait_for(asyncio.gather(*list(_tasks), return_exceptions=True), 5)
            await asyncio.sleep(wait)


def main() -> None:
    key = os.environ.get("SIMHOURS_RELAY_KEY")
    if not key:
        raise SystemExit("SIMHOURS_RELAY_KEY is not set in .env (register an endpoint with Transport = Relay)")
    url = os.environ.get("SIMHOURS_RELAY_URL", DEFAULT_RELAY_URL)
    log.info("relay front door starting: %s", url)
    asyncio.run(run(url, key))


if __name__ == "__main__":
    main()
