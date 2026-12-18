"""World client: how our harness talks to the Sim Hours world.

The world is itself an MCP server (at world.mcp_url). We are its *client*:
we connect, ask it which tools it has (tools/list), then call them.

Plain-English map of this file:
- WorldClient.connect()  open the connection, list the tools, keep their names.
- WorldClient.call()     call one tool. Sends "Authorization: Bearer <token>".
                         Retries up to 5 times on 503 / timeouts / dropped
                         connections, waiting 0.5, 1, 2, 4, 8 s (backoff):
                         the run includes a short help-desk 503 outage.
- argument names         the guide gives the tool names exactly, but not every
                         argument name. On connect we keep each tool's JSON
                         Schema from tools/list, and call() renames our
                         argument to the world's name when they differ
                         (e.g. order_number -> order_id). Unknown names are
                         logged, so a mismatch shows up in the log at once.
- money                  Halden Trail amounts are integer US cents.
- view(), ask_person()   the two world tools the brief names.
- helpdesk_*, payments_*, teamchat_*  the scenario's services. Every call that
                         CHANGES something takes an idempotency_key, so if a
                         retry repeats it, the world does it only once.

The token is never logged or printed: logs show only the tool name and outcome.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

log = logging.getLogger(__name__)

BACKOFF_S = (0.5, 1.0, 2.0, 4.0, 8.0)   # one wait per retry

# Our argument name -> other names the world might use for the same thing.
ALIASES: dict[str, tuple[str, ...]] = {
    "order_id": ("order", "order_number", "id"),
    "ticket_id": ("ticket", "id"),
    "customer": ("customer_id", "email", "customer_email"),
    "text": ("body", "message", "reply", "note", "content"),
    "line_id": ("line", "order_line_id", "line_ids"),
    "amount": ("amount_cents", "cents"),
    "subject": ("summary", "title", "reason"),
    "reason": ("note", "memo"),
    "page": ("page_id", "id", "slug", "name", "key"),
    "persona_id": ("person_id", "person", "persona"),
    "free": ("prepaid", "free_label"),
}
TIMEOUT_S = 30.0


class WorldError(RuntimeError):
    """The world answered with an error. Retried only if it says the service is unavailable."""


def _error_is_transient(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in ("503", "unavailable", "temporarily", "try again", "timeout"))


def _is_transient(exc: BaseException) -> bool:
    """503s, timeouts and dropped connections are worth a retry; other errors are not."""
    import httpx2

    if isinstance(exc, (httpx2.TimeoutException, httpx2.TransportError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, httpx2.HTTPStatusError):
        return exc.response.status_code in (502, 503, 504)
    text = str(exc)
    return "503" in text or "timed out" in text.lower()


def _result_data(result: Any) -> Any:
    """Turn an MCP CallToolResult into plain Python data."""
    if getattr(result, "is_error", False):
        texts = [getattr(c, "text", "") for c in (result.content or [])]
        raise WorldError(" ".join(texts) or "tool error")
    if getattr(result, "structured_content", None) is not None:
        sc = result.structured_content
        # Servers often wrap a non-object return as {"result": ...}.
        data = sc["result"] if isinstance(sc, dict) and set(sc) == {"result"} else sc
    else:
        joined = "".join(getattr(c, "text", "") for c in (result.content or []))
        try:
            data = json.loads(joined)
        except (ValueError, TypeError):
            data = joined
    return unwrap(data)


def unwrap(data: Any) -> Any:
    """The Sim Hours world wraps every answer: {"ok": true, "data": {...}, "error": null}.
    (Seen in run 2: every delivery failed because we read the wrapper, not the order.)"""
    # Service tools (helpdesk_*, payments_*, teamchat_*) use another wrapper, seen in the
    # contract-check run: {"status": "ok", "replayed": false, "response": {...}, "tool": "..."}.
    if isinstance(data, dict) and "response" in data and "status" in data and (
            "tool" in data or "replayed" in data):
        if str(data.get("status")).lower() not in ("ok", "success", "replayed"):
            raise WorldError(json.dumps({k: data.get(k) for k in ("status", "error", "response")},
                                        default=str)[:300])
        return unwrap(data.get("response"))
    if isinstance(data, dict) and "ok" in data and ("data" in data or "error" in data):
        if data.get("ok") is False or data.get("error"):
            raise WorldError(json.dumps(data.get("error"), default=str)[:300])
        return unwrap(data.get("data"))     # real runs: {ok, data: {status, response: {...}}}
    return data


def _capture(tool: str, args: dict, data: Any) -> None:
    """Keep each world answer (args + result, never tokens) in data/discovery/calls.jsonl,
    so the real shapes can be replayed in tests. Best effort: never breaks a call."""
    try:
        from pathlib import Path
        from week_2_harness import db
        folder = Path(db.db_path()).parent / "discovery"
        folder.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"tool": tool, "args": args, "result": data}, default=str)[:20000]
        with open(folder / "calls.jsonl", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:  # noqa: BLE001
        pass


CONNECT_TIMEOUT_S = 15.0


class WorldClient:
    def __init__(self, mcp_url: str, token: str):
        self.mcp_url = mcp_url
        self._token = token            # private: never logged
        self.tool_names: set[str] = set()
        self.schemas: dict[str, dict] = {}   # tool name -> its input JSON Schema
        self._stack: contextlib.AsyncExitStack | None = None
        self._session = None

    def __repr__(self) -> str:         # so printing the client never shows the token
        return f"WorldClient(mcp_url={self.mcp_url!r})"

    # ---------- connection ----------

    async def connect(self) -> "WorldClient":
        """Open the MCP session. Sim Hours sometimes HANGS on initialize (contract check 01a28af5:
        every delivery stalled forever and did nothing). Each attempt gets CONNECT_TIMEOUT_S;
        a hung attempt is closed and retried, up to 4 attempts."""
        last = None
        for attempt in range(4):
            try:
                return await asyncio.wait_for(self._connect_once(), timeout=CONNECT_TIMEOUT_S)
            except (asyncio.TimeoutError, OSError) as exc:
                last = exc
                log.warning("world connect attempt %d failed (%s); retrying", attempt + 1, type(exc).__name__)
                await self._close_quietly()
                await asyncio.sleep(1.5 * (attempt + 1))
        raise WorldError(f"world connect failed after 4 attempts ({type(last).__name__})")

    async def _close_quietly(self) -> None:
        stack, self._stack, self._session = self._stack, None, None
        if stack is not None:
            try:
                await asyncio.wait_for(stack.aclose(), timeout=5)
            except BaseException:  # noqa: BLE001 - a hung transport must not block the retry
                pass

    async def _connect_once(self) -> "WorldClient":
        from mcp import ClientSession
        from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

        self._stack = contextlib.AsyncExitStack()
        http = create_mcp_http_client(headers={"Authorization": f"Bearer {self._token}"})
        await self._stack.enter_async_context(http)
        read, write = await self._stack.enter_async_context(
            streamable_http_client(self.mcp_url, http_client=http))
        self._session = await self._stack.enter_async_context(
            ClientSession(read, write, read_timeout_seconds=TIMEOUT_S))
        await self._session.initialize()
        listed = await self._session.list_tools()
        self.tool_names = {t.name for t in listed.tools}
        self.schemas = {t.name: (getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {})
                        for t in listed.tools}
        log.info("world connected: %d tools", len(self.tool_names))
        return self

    async def close(self) -> None:
        if self._stack:
            await self._stack.aclose()
        self._stack = self._session = None

    async def __aenter__(self):
        return await self.connect()

    async def __aexit__(self, *exc):
        await self.close()

    def _resolve(self, tool: str) -> str:
        return tool   # the guide: "Every tool name ... is the exact name seen in tools/list"

    def adapt_args(self, tool: str, args: dict) -> dict:
        """Rename our argument names to the names in the tool's JSON Schema, when we know it."""
        props = (self.schemas.get(tool) or {}).get("properties") or {}
        if not props:
            return args
        out = {}
        for key, value in args.items():
            if key in props:
                out[key] = value
                continue
            alias = next((a for a in ALIASES.get(key, ()) if a in props), None)
            if alias == "line_ids" and not isinstance(value, list):
                value = [value]
            if alias:
                out[alias] = value
            else:
                log.warning("world tool %s has no argument %r (schema has %s)", tool, key, sorted(props))
        return out

    async def _raw_call(self, name: str, args: dict) -> Any:
        result = await self._session.call_tool(name, args)
        return _result_data(result)

    async def call(self, tool: str, args: dict | None = None) -> Any:
        """Call one world tool, retrying transient failures (503, timeout) up to 5 times."""
        name = self._resolve(tool)
        args = self.adapt_args(name, {k: v for k, v in (args or {}).items() if v is not None})
        retries = len(BACKOFF_S)
        for attempt in range(retries + 1):
            try:
                data = await self._raw_call(name, args)
                _capture(name, args, data)
                log.info("world call %s ok", name)
                return data
            except WorldError as exc:
                _capture(name, args, {"error": str(exc)[:500]})
                if attempt >= retries or not _error_is_transient(str(exc)):
                    log.info("world call %s returned an error: %s", name, str(exc)[:200])
                    raise
                log.info("world call %s says unavailable, retry %d", name, attempt + 1)
                await asyncio.sleep(BACKOFF_S[attempt])
            except Exception as exc:  # noqa: BLE001 - we decide below whether to retry
                if attempt >= retries or not _is_transient(exc):
                    log.info("world call %s failed: %s", name, type(exc).__name__)
                    raise
                log.info("world call %s transient %s, retry %d", name, type(exc).__name__, attempt + 1)
                await asyncio.sleep(BACKOFF_S[attempt])
                if self._stack is not None:          # a real connection: reopen it
                    with contextlib.suppress(Exception):
                        await self.close()
                    await self.connect()

    # ---------- world tools (factory token) ----------

    async def view(self) -> Any:
        return await self.call("view")

    async def ask_person(self, persona_id: str, question: str) -> Any:
        return await self.call("ask_person", {"persona_id": persona_id, "question": question[:500]})

    async def practice_reset(self) -> Any:
        return await self.call("practice_reset")

    async def mark_build_complete(self, order_id: str, release: dict):
        """Tell Sim Hours a new product is built and deployed (starts acceptance)."""
        return await self.call("mark_build_complete", {"order_id": order_id, "release": release})

    async def report_change_live(self, order_id: str, version: str, commit_sha: str | None = None,
                                 endpoints: dict | None = None):
        """Tell Sim Hours a change order's release is now serving traffic."""
        return await self.call("report_change_live", {"order_id": order_id, "version": version,
                                                      "commit_sha": commit_sha, "endpoints": endpoints})

    # ---------- policy pages ----------

    async def policy_list(self) -> Any:
        return await self.call("policy_list")

    async def policy_read(self, page: str) -> Any:
        return await self.call("policy_read", {"page_id": page})

    # ---------- helpdesk ----------

    async def helpdesk_get_ticket(self, ticket_id: str) -> dict:
        """Returns {ticket_id, ticket, text, replies, merged_into}; the message is the top-level text."""
        return await self.call("helpdesk_get_ticket", {"ticket_id": ticket_id})

    async def helpdesk_reply(self, ticket_id: str, text: str, idempotency_key: str):
        return await self.call("helpdesk_reply", {"ticket_id": ticket_id, "text": text,
                                                  "idempotency_key": idempotency_key})

    async def helpdesk_note(self, ticket_id: str, text: str, idempotency_key: str):
        return await self.call("helpdesk_note", {"ticket_id": ticket_id, "text": text,
                                                 "idempotency_key": idempotency_key})

    async def helpdesk_set_status(self, ticket_id: str, status: str, idempotency_key: str):
        """status: waiting_on_customer | with_person | solved"""
        return await self.call("helpdesk_set_status", {"ticket_id": ticket_id, "status": status,
                                                       "idempotency_key": idempotency_key})

    async def helpdesk_customer_returns(self, customer: str, days: int = 90):
        return await self.call("helpdesk_customer_returns", {"customer": customer, "days": days})

    # ---------- payments (amounts in integer US cents) ----------

    async def payments_get_order(self, order_id: str) -> dict:
        return await self.call("payments_get_order", {"order_id": order_id})

    async def payments_find_orders(self, customer: str) -> Any:
        return await self.call("payments_find_orders", {"query": customer})   # real schema: query

    async def payments_refund(self, order_id: str, line_id: str, amount: int, idempotency_key: str,
                              reason: str = ""):
        """Refund ONE line, in cents. Irreversible; more than the line's remaining is refused."""
        return await self.call("payments_refund", {
            "order_id": order_id, "line_id": line_id, "amount": int(amount), "reason": reason,
            "idempotency_key": idempotency_key})

    async def _order_facts(self, order_id: str) -> tuple[str | None, str | None]:
        """(customer, first line_id) of an order: the real schemas require both on some calls."""
        try:
            o = await self.payments_get_order(order_id)
        except Exception:  # noqa: BLE001
            return None, None
        o = o.get("order", o) if isinstance(o, dict) else {}
        customer = o.get("customer") or o.get("customer_id") or o.get("email") or o.get("customer_email")
        if isinstance(customer, dict):
            customer = customer.get("id") or customer.get("email")
        lines = o.get("lines") or []
        if isinstance(lines, dict):                    # real Halden: {"L1": {...}}
            lines = [{"line_id": k, **v} if isinstance(v, dict) else {"line_id": k} for k, v in lines.items()]
        first = (lines[0].get("line_id") or lines[0].get("id")) if lines and isinstance(lines[0], dict) else None
        return customer, first

    async def payments_credit(self, order_id: str, amount: int, idempotency_key: str,
                              reason: str = "", line_id: str | None = None, customer: str | None = None):
        if not customer or not line_id:
            c, first = await self._order_facts(order_id)
            customer, line_id = customer or c, line_id or first
        return await self.call("payments_credit", {
            "order_id": order_id, "line_id": line_id, "customer": customer, "amount": int(amount),
            "reason": reason or "store credit per returns policy", "idempotency_key": idempotency_key})

    async def payments_exchange(self, order_id: str, line_id: str, idempotency_key: str):
        return await self.call("payments_exchange", {
            "order_id": order_id, "line_id": line_id, "idempotency_key": idempotency_key})

    async def payments_replacement(self, order_id: str, line_id: str, idempotency_key: str):
        """Fails with out_of_stock when none is left."""
        return await self.call("payments_replacement", {
            "order_id": order_id, "line_id": line_id, "idempotency_key": idempotency_key})

    async def payments_label(self, order_id: str, free: bool, idempotency_key: str,
                             line_id: str | None = None):
        if not line_id:
            line_id = (await self._order_facts(order_id))[1]
        return await self.call("payments_label", {
            "order_id": order_id, "line_id": line_id, "free": free, "idempotency_key": idempotency_key})

    # ---------- team chat (channel names WITHOUT "#") ----------

    async def teamchat_request_approval(self, channel: str, amount: int, subject: str,
                                        idempotency_key: str):
        """Returns the approval (with its approval_id); decided ~20 virtual minutes later."""
        return await self.call("teamchat_request_approval", {
            "channel": channel.lstrip("#"), "amount": int(amount), "subject": subject,
            "reason": subject, "idempotency_key": idempotency_key})

    async def teamchat_get_approval(self, approval_id: str):
        return await self.call("teamchat_get_approval", {"approval_id": approval_id})

    async def teamchat_post(self, channel: str, text: str, idempotency_key: str):
        return await self.call("teamchat_post", {"channel": channel.lstrip("#"), "text": text,
                                                 "idempotency_key": idempotency_key})
