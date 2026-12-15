"""Auth: the bouncer at the front door.

Sim Hours signs every request with **Standard Webhooks** (standardwebhooks.com):

  webhook-id:        msg_...        the same id on every retry of one request
  webhook-timestamp: 1734270000     unix seconds when this attempt was sent
  webhook-signature: v1,<base64>    may hold several, separated by spaces

  signed content = "<webhook-id>.<webhook-timestamp>.<raw body>"
  signature      = base64( HMAC-SHA256(key, signed content) )
  key            = base64-decode of the secret after its "whsec_" prefix

The signature proves "this exact body came from someone holding the secret";
the timestamp (within 5 minutes) stops an old captured request being replayed.

Retries: Sim Hours re-sends a request with the SAME webhook-id but a new
timestamp and signature. That is not an attack, so we never reject it: for
submit_order and deliver we store the first answer under the webhook-id and
send that same answer back (and a retry that arrives while the first is still
running waits for it). Nothing happens twice.

The older "Authorization: Bearer + X-SimHours-Signature" check is kept only as
a fallback for requests that carry those headers instead.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time

from week_2_harness import db

log = logging.getLogger("harness.auth")

MAX_SKEW_SECONDS = 300
DEDUPE_TOOLS = {"submit_order", "deliver"}


# ---------- Standard Webhooks ----------

def _key(secret: str) -> bytes:
    """'whsec_<base64>' -> raw key bytes. A secret without the prefix is used as plain text."""
    if secret.startswith("whsec_"):
        return base64.b64decode(secret[len("whsec_"):])
    return secret.encode()


def sign_webhook(secret: str, webhook_id: str, timestamp: int, body: bytes) -> str:
    """Build a webhook-signature header value ("v1,<base64>"). Used by tests and client scripts."""
    content = f"{webhook_id}.{timestamp}.".encode() + body
    digest = hmac.new(_key(secret), content, hashlib.sha256).digest()
    return "v1," + base64.b64encode(digest).decode()


def verify_webhook(secret: str, webhook_id: str | None, timestamp: str | None,
                   signature: str | None, body: bytes, now: float | None = None) -> str | None:
    """Return None if the Standard Webhooks headers are valid, otherwise a short reason."""
    now = time.time() if now is None else now
    if not webhook_id or not timestamp or not signature:
        return "missing webhook headers"
    try:
        t = int(timestamp)
    except ValueError:
        return "malformed timestamp"
    if abs(now - t) > MAX_SKEW_SECONDS:
        return "stale timestamp"
    expected = sign_webhook(secret, webhook_id, t, body).split(",", 1)[1]
    # The header may list several signatures (e.g. during a secret rotation): any match is enough.
    for entry in signature.split():
        version, _, value = entry.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return None
    return "bad signature"


# ---------- legacy fallback (Bearer + X-SimHours-Signature) ----------

def sign(secret: str, timestamp: int, body: bytes) -> str:
    msg = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify(secret: str, auth_header: str | None, sig_header: str | None, body: bytes,
           now: float | None = None) -> str | None:
    """Legacy check. Return None if valid, otherwise a short reason string."""
    now = time.time() if now is None else now
    if not auth_header or not auth_header.startswith("Bearer "):
        return "missing bearer token"
    if not hmac.compare_digest(auth_header[len("Bearer "):].encode(), secret.encode()):
        return "bad bearer token"
    if not sig_header:
        return "missing signature"
    parts = dict(p.split("=", 1) for p in sig_header.split(",") if "=" in p)
    try:
        t = int(parts["t"])
        v1 = parts["v1"]
    except (KeyError, ValueError):
        return "malformed signature"
    if abs(now - t) > MAX_SKEW_SECONDS:
        return "stale timestamp"
    expected = sign(secret, t, body).split("v1=", 1)[1]
    if not hmac.compare_digest(expected, v1):
        return "bad signature"
    return None


def check_request(secret: str, headers: dict, body: bytes, now: float | None = None) -> str | None:
    """Standard Webhooks if its headers are there; else the legacy pair; else reject."""
    if "webhook-signature" in headers:
        return verify_webhook(secret, headers.get("webhook-id"), headers.get("webhook-timestamp"),
                              headers.get("webhook-signature"), body, now)
    if "x-simhours-signature" in headers:
        return verify(secret, headers.get("authorization"), headers.get("x-simhours-signature"), body, now)
    return "missing signature"


def _dedupe_tool(body: bytes) -> tuple[str, dict] | None:
    """If this is an MCP tools/call of submit_order or deliver, return (tool name, arguments)."""
    try:
        msg = json.loads(body)
    except ValueError:
        return None
    if isinstance(msg, dict) and msg.get("method") == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        return (name, params.get("arguments") or {}) if name in DEDUPE_TOOLS else None
    return None


def _worth_caching(call: tuple[str, dict]) -> bool:
    """A deliver that failed stored nothing (so a retry can finish it): don't cache that answer."""
    name, args = call
    if name == "deliver":
        return db.get_delivery(str(args.get("request_id", ""))) is not None
    return True


# ---------- the middleware ----------

class SignatureMiddleware:
    """Plain ASGI middleware: reads the whole body, checks it, dedupes retries, then passes it on."""

    def __init__(self, app, secret: str | None):
        self.app = app
        self.secret = secret
        self._in_flight: dict[str, asyncio.Event] = {}
        if not secret:
            log.warning("!!! SIMHOURS_SECRET is not set: auth is OFF. Dev only, never expose this. !!!")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        body = b""
        more = True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}

        if self.secret and scope.get("method") == "POST":
            reason = check_request(self.secret, headers, body)
            if reason:
                log.info("rejected request: %s", reason)
                await _send_json(send, 401, b'{"error":"unauthorized"}')
                return

        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        webhook_id = headers.get("webhook-id")
        call = _dedupe_tool(body) if webhook_id else None
        if not call:
            return await self.app(scope, replay, send)

        # A retry of submit_order / deliver: answer with the first stored response.
        while True:
            stored = db.get_webhook_response(webhook_id)
            if stored:
                log.info("repeat webhook-id: returning the first answer")
                await _send_stored(send, stored)
                return
            event = self._in_flight.get(webhook_id)
            if event is None:
                break
            await event.wait()          # the first attempt is still running: wait for it

        event = self._in_flight[webhook_id] = asyncio.Event()
        start: dict = {}
        chunks: list[bytes] = []

        async def capture(message):
            if message["type"] == "http.response.start":
                start.update(message)
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, replay, capture)
            if start.get("status") == 200 and _worth_caching(call):
                hdrs = [[k.decode(), v.decode()] for k, v in start.get("headers", [])]
                db.save_webhook_response(webhook_id, 200, hdrs, b"".join(chunks).decode("utf-8"))
        finally:
            self._in_flight.pop(webhook_id, None)
            event.set()


async def _send_json(send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


async def _send_stored(send, stored: dict) -> None:
    body = stored["body"].encode("utf-8")
    headers = [(k.encode(), v.encode()) for k, v in stored["headers"] if k.lower() != "content-length"]
    headers.append((b"content-length", str(len(body)).encode()))
    await send({"type": "http.response.start", "status": stored["status"], "headers": headers})
    await send({"type": "http.response.body", "body": body})
