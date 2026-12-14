"""Auth: the bouncer at the front door.

Every HTTP request must carry two headers:
  Authorization: Bearer <secret>
  X-SimHours-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">

The bearer proves "I know the password". The signature proves "this exact body
was sent recently by someone with the password", so a captured request cannot be
changed or replayed later (we reject timestamps more than 300 s off).
"""

import hashlib
import hmac
import logging
import time

log = logging.getLogger("harness.auth")

MAX_SKEW_SECONDS = 300


def sign(secret: str, timestamp: int, body: bytes) -> str:
    """Build the signature header value. Used by tests and by any client script."""
    msg = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify(secret: str, auth_header: str | None, sig_header: str | None, body: bytes, now: float | None = None) -> str | None:
    """Return None if the request is valid, otherwise a short reason string."""
    now = time.time() if now is None else now

    # 1. Bearer token. compare_digest = constant-time compare (no timing leaks).
    if not auth_header or not auth_header.startswith("Bearer "):
        return "missing bearer token"
    if not hmac.compare_digest(auth_header[len("Bearer "):].encode(), secret.encode()):
        return "bad bearer token"

    # 2. Parse "t=...,v1=..."
    if not sig_header:
        return "missing signature"
    parts = dict(p.split("=", 1) for p in sig_header.split(",") if "=" in p)
    try:
        t = int(parts["t"])
        v1 = parts["v1"]
    except (KeyError, ValueError):
        return "malformed signature"

    # 3. Freshness: stops someone replaying an old captured request.
    if abs(now - t) > MAX_SKEW_SECONDS:
        return "stale timestamp"

    # 4. Recompute the HMAC ourselves and compare in constant time.
    expected = sign(secret, t, body).split("v1=", 1)[1]
    if not hmac.compare_digest(expected, v1):
        return "bad signature"
    return None


class SignatureMiddleware:
    """Plain ASGI middleware: reads the whole body, checks it, then passes it on unchanged."""

    def __init__(self, app, secret: str | None):
        self.app = app
        self.secret = secret
        if not secret:
            log.warning("!!! SIMHOURS_SECRET is not set: auth is OFF. Dev only, never expose this. !!!")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.secret:
            return await self.app(scope, receive, send)

        # Read the full raw body (it can arrive in several chunks).
        body = b""
        more = True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)

        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        reason = verify(self.secret, headers.get("authorization"), headers.get("x-simhours-signature"), body)
        if reason:
            log.info("rejected request: %s", reason)
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
            return

        # We already consumed the body, so hand the app a "receive" that replays it once.
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()  # afterwards: wait for disconnect as normal

        await self.app(scope, replay, send)
