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

log = logging.getLogger("relay")

DEFAULT_RELAY_URL = "https://simhours.10academy.org/api/mcp/relay"
WAIT_S = 20            # long poll (guide: 0-25, default 20)
POLLERS = 2            # guide allows at most 4 concurrent polls
RECONNECT_S = (1, 2, 4, 8, 10)   # Larkspur run 1: 30 s gaps during relay hiccups cost answers in time

TOOLS = {"describe": server.describe, "submit_order": server.submit_order,
         "order_status": server.order_status, "deliver": server.deliver}

# message_ids we are handling or have answered (re-offers after 30 s keep the same id)
_seen: set[str] = set()
_tasks: set[asyncio.Task] = set()
# replies that failed because the connection dropped: sent again on the next connection
_unsent: dict[str, dict] = {}
_stop = asyncio.Event()      # set to stop run() (tests); Ctrl+C also stops it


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
    # exclude_none: the contract's output schemas type fields like order_status.release as a
    # string; a JSON null failed the endpoint contract check (output_schema, 19 Dec). Omit it.
    return x.model_dump(exclude_none=True) if hasattr(x, "model_dump") else x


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
    if not product_id:                     # no run/product on the item: the one product we run now
        with db.connect() as conn:
            row = conn.execute("SELECT product_id FROM orders WHERE product_id IS NOT NULL "
                               "ORDER BY created_at DESC LIMIT 1").fetchone()
        product_id = row["product_id"] if row else None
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
    try:
        reply = await relay.call("endpoint_reply", args)
    except Exception:
        _unsent[message_id] = args          # keep the answer; resend after reconnecting
        raise
    status = reply.get("status") if isinstance(reply, dict) else reply
    if status not in ("accepted", "duplicate"):
        log.info("relay reply for %s: %s", message_id, status)


async def _process_safely(relay, item: dict) -> None:
    try:
        await process(relay, item)
    except Exception as exc:  # noqa: BLE001 - connection dropped mid-item
        log.info("relay reply not sent yet (%s); will resend after reconnecting", type(exc).__name__)


def _start(relay, item: dict) -> None:
    task = asyncio.create_task(_process_safely(relay, item))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def poll(relay, stop: asyncio.Event | None = None) -> None:
    """One poller: long-poll the inbox and start a task per item."""
    while stop is None or not stop.is_set():
        got = await relay.call("endpoint_inbox_next", {"wait_s": WAIT_S})
        item = got.get("item") if isinstance(got, dict) else None
        if item:
            _start(relay, item)


class RelayError(RuntimeError):
    pass


class RelayClient:
    """Plain JSON-RPC over streamable HTTP for the relay (no MCP SDK task groups: they
    crashed on reconnect). initialize -> keep Mcp-Session-Id -> notifications/initialized
    -> tools/call. 60 s timeout (> wait_s 20). Any error is raised to run(), which reconnects."""

    def __init__(self, url: str, key: str):
        self.url = url
        self._key = key                   # never logged
        self._http = None
        self._session_id: str | None = None
        self._next_id = 0
        self.tool_names: set[str] = set()

    def __repr__(self) -> str:
        return f"RelayClient(url={self.url!r})"

    async def _rpc(self, method: str, params: dict | None = None, notify: bool = False):
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        body = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            body["params"] = params
        if not notify:
            self._next_id += 1
            body["id"] = self._next_id
        r = await self._http.post(self.url, json=body, headers=headers)
        if r.status_code >= 400:
            raise RelayError(f"HTTP {r.status_code} on {method}")
        if r.headers.get("mcp-session-id"):
            self._session_id = r.headers["mcp-session-id"]
        if notify:
            return None
        msg = _parse_rpc_body(r.text, r.headers.get("content-type", ""), body["id"])
        if "error" in msg:
            raise RelayError(f"{method}: {str(msg['error'])[:200]}")
        return msg.get("result")

    async def __aenter__(self):
        import httpx2
        self._http = httpx2.AsyncClient(timeout=60.0)
        try:
            await self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "nole-harness-relay", "version": "0.1.0"}})
            await self._rpc("notifications/initialized", notify=True)
            listed = await self._rpc("tools/list", {})
            self.tool_names = {t.get("name") for t in (listed or {}).get("tools", [])}
        except BaseException:
            await self._http.aclose()
            raise
        return self

    async def __aexit__(self, *exc):
        with contextlib.suppress(Exception):
            await self._http.aclose()

    async def call(self, tool: str, args: dict | None = None):
        result = await self._rpc("tools/call", {"name": tool, "arguments": args or {}})
        result = result or {}
        if result.get("isError"):
            texts = " ".join(c.get("text", "") for c in result.get("content") or [])
            raise RelayError(f"{tool} error: {texts[:200]}")
        sc = result.get("structuredContent")
        if sc is not None:
            return sc["result"] if isinstance(sc, dict) and set(sc) == {"result"} else sc
        text = "".join(c.get("text", "") for c in result.get("content") or [])
        try:
            return json.loads(text)
        except ValueError:
            return text


def _parse_rpc_body(text: str, content_type: str, want_id) -> dict:
    """A JSON body, or an SSE stream ("data: {...}" lines): return the message with our id."""
    if "text/event-stream" in content_type:
        for line in text.splitlines():
            if line.startswith("data:"):
                with contextlib.suppress(ValueError):
                    msg = json.loads(line[5:].strip())
                    if isinstance(msg, dict) and msg.get("id") == want_id:
                        return msg
        raise RelayError("no answer in the event stream")
    return json.loads(text)


async def _session(relay_url: str, key: str) -> None:
    """One connection's life, all in ONE task: connect, re-send kept replies, then poll the
    inbox one call at a time (each item is handled in its own task) until something breaks."""
    async with RelayClient(relay_url, key) as relay:
        log.info("relay connected (%d tools)", len(relay.tool_names))
        for mid, args in list(_unsent.items()):
            await relay.call("endpoint_reply", args)
            _unsent.pop(mid, None)
            log.info("relay re-sent reply for %s", mid)
        await poll(relay, _stop)


async def run(relay_url: str, key: str) -> None:
    """Never exits on a network error, a 502 or a stray cancel from the MCP library:
    it logs one line, waits (1-30 s) and connects again. Ctrl+C twice stops it."""
    os.environ["HARNESS_TRANSPORT"] = "relay"
    attempt = 0
    while not _stop.is_set():
        started = time.monotonic()
        try:
            await _session(relay_url, key)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as exc:  # noqa: BLE001 - includes CancelledError from the SDK's cancel scopes
            task = asyncio.current_task()
            if task is not None:
                while task.cancelling():                # clear the SDK's stray cancel so we can go on
                    task.uncancel()
            if isinstance(exc, BaseExceptionGroup):
                exc = exc.exceptions[0]
            if time.monotonic() - started > 60:
                attempt = 0                             # it had been working: retry fast
            wait = RECONNECT_S[min(attempt, len(RECONNECT_S) - 1)]
            attempt += 1
            log.warning("relay connection lost (%s: %s); reconnecting in %s s",
                        type(exc).__name__, str(exc)[:120], wait)
            await asyncio.sleep(wait)


def main() -> None:
    key = os.environ.get("SIMHOURS_RELAY_KEY")
    if not key:
        raise SystemExit("SIMHOURS_RELAY_KEY is not set in .env (register an endpoint with Transport = Relay)")
    url = os.environ.get("SIMHOURS_RELAY_URL", DEFAULT_RELAY_URL)
    logging.getLogger("httpx2").setLevel(logging.WARNING)   # one line per 20 s poll is noise
    log.info("relay front door starting: %s", url)
    try:
        asyncio.run(run(url, key))
    except KeyboardInterrupt:
        log.info("relay stopped")


if __name__ == "__main__":
    main()
