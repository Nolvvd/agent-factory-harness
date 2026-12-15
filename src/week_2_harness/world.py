"""World client: how our harness talks to the Sim Hours world.

The world is itself an MCP server (at world.mcp_url). We are its *client*:
we connect, ask it which tools it has (tools/list), then call them.

Plain-English map of this file:
- WorldClient.connect()  open the connection, list the tools, keep their names.
- WorldClient.call()     call one tool. Sends "Authorization: Bearer <token>".
                         Retries up to 3 times on 503 / timeouts / dropped
                         connections, waiting 0.5 s, 1 s, 2 s (backoff).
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

RETRIES = 3
BACKOFF_S = (0.5, 1.0, 2.0)
TIMEOUT_S = 30.0


class WorldError(RuntimeError):
    """The world answered, but with an error (not worth retrying)."""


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
        return sc["result"] if isinstance(sc, dict) and set(sc) == {"result"} else sc
    texts = [getattr(c, "text", "") for c in (result.content or [])]
    joined = "".join(texts)
    try:
        return json.loads(joined)
    except (ValueError, TypeError):
        return joined


class WorldClient:
    def __init__(self, mcp_url: str, token: str):
        self.mcp_url = mcp_url
        self._token = token            # private: never logged
        self.tool_names: set[str] = set()
        self._stack: contextlib.AsyncExitStack | None = None
        self._session = None

    def __repr__(self) -> str:         # so printing the client never shows the token
        return f"WorldClient(mcp_url={self.mcp_url!r})"

    # ---------- connection ----------

    async def connect(self) -> "WorldClient":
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
        """'helpdesk_get_ticket' may be listed as 'helpdesk.get_ticket'; accept both."""
        if not self.tool_names or tool in self.tool_names:
            return tool
        dotted = tool.replace("_", ".", 1)
        return dotted if dotted in self.tool_names else tool

    async def _raw_call(self, name: str, args: dict) -> Any:
        result = await self._session.call_tool(name, args)
        return _result_data(result)

    async def call(self, tool: str, args: dict | None = None) -> Any:
        """Call one world tool, retrying transient failures (503, timeout) up to 3 times."""
        name = self._resolve(tool)
        args = {k: v for k, v in (args or {}).items() if v is not None}
        for attempt in range(RETRIES + 1):
            try:
                data = await self._raw_call(name, args)
                log.info("world call %s ok", name)
                return data
            except WorldError:
                log.info("world call %s returned an error", name)
                raise
            except Exception as exc:  # noqa: BLE001 - we decide below whether to retry
                if attempt >= RETRIES or not _is_transient(exc):
                    log.info("world call %s failed: %s", name, type(exc).__name__)
                    raise
                log.info("world call %s transient %s, retry %d", name, type(exc).__name__, attempt + 1)
                await asyncio.sleep(BACKOFF_S[attempt])
                if self._stack is not None:          # a real connection: reopen it
                    with contextlib.suppress(Exception):
                        await self.close()
                    await self.connect()

    # ---------- world tools ----------

    async def view(self) -> Any:
        return await self.call("view")

    async def ask_person(self, persona_id: str, question: str) -> Any:
        return await self.call("ask_person", {"persona_id": persona_id, "question": question})

    # ---------- helpdesk ----------

    async def helpdesk_get_ticket(self, ticket_id: str) -> dict:
        return await self.call("helpdesk_get_ticket", {"ticket_id": ticket_id})

    async def helpdesk_reply(self, ticket_id: str, text: str, idempotency_key: str):
        return await self.call("helpdesk_reply", {"ticket_id": ticket_id, "text": text,
                                                  "idempotency_key": idempotency_key})

    async def helpdesk_note(self, ticket_id: str, text: str, idempotency_key: str):
        return await self.call("helpdesk_note", {"ticket_id": ticket_id, "text": text,
                                                 "idempotency_key": idempotency_key})

    async def helpdesk_set_status(self, ticket_id: str, status: str, idempotency_key: str):
        return await self.call("helpdesk_set_status", {"ticket_id": ticket_id, "status": status,
                                                       "idempotency_key": idempotency_key})

    async def helpdesk_customer_returns(self, email: str, days: int = 90):
        return await self.call("helpdesk_customer_returns", {"email": email, "days": days})

    # ---------- payments ----------

    async def payments_get_order(self, order_number: str) -> dict:
        return await self.call("payments_get_order", {"order_number": order_number})

    async def payments_find_orders(self, email: str) -> list:
        return await self.call("payments_find_orders", {"email": email})

    async def payments_refund(self, order_number: str, line_ids: list[str], amount: str,
                              idempotency_key: str, reason: str = ""):
        return await self.call("payments_refund", {
            "order_number": order_number, "line_ids": line_ids, "amount": amount,
            "reason": reason, "idempotency_key": idempotency_key})

    async def payments_credit(self, order_number: str, line_ids: list[str], amount: str,
                              idempotency_key: str, reason: str = ""):
        return await self.call("payments_credit", {
            "order_number": order_number, "line_ids": line_ids, "amount": amount,
            "reason": reason, "idempotency_key": idempotency_key})

    async def payments_exchange(self, order_number: str, line_ids: list[str], idempotency_key: str):
        return await self.call("payments_exchange", {
            "order_number": order_number, "line_ids": line_ids, "idempotency_key": idempotency_key})

    async def payments_replacement(self, order_number: str, line_ids: list[str], idempotency_key: str):
        return await self.call("payments_replacement", {
            "order_number": order_number, "line_ids": line_ids, "idempotency_key": idempotency_key})

    async def payments_label(self, order_number: str, free: bool, idempotency_key: str):
        return await self.call("payments_label", {
            "order_number": order_number, "free": free, "idempotency_key": idempotency_key})

    # ---------- team chat ----------

    async def teamchat_request_approval(self, channel: str, amount: str, summary: str,
                                        approval_key: str, idempotency_key: str):
        return await self.call("teamchat_request_approval", {
            "channel": channel, "amount": amount, "summary": summary,
            "approval_key": approval_key, "idempotency_key": idempotency_key})

    async def teamchat_post(self, channel: str, text: str, idempotency_key: str):
        return await self.call("teamchat_post", {"channel": channel, "text": text,
                                                 "idempotency_key": idempotency_key})

    # ---------- factory (release) tools: called with the factory_token ----------

    async def mark_build_complete(self, order_id: str, release: dict):
        """Tell Sim Hours a new product is built and deployed (starts acceptance)."""
        return await self.call("mark_build_complete", {"order_id": order_id, "release": release})

    async def report_change_live(self, order_id: str, version: str, commit_sha: str | None = None,
                                 endpoints: dict | None = None):
        """Tell Sim Hours a change order's release is now serving traffic."""
        return await self.call("report_change_live", {"order_id": order_id, "version": version,
                                                      "commit_sha": commit_sha, "endpoints": endpoints})
