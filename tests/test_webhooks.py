"""Standard Webhooks signature checks and retry dedupe by webhook-id."""

import asyncio
import json
import time

from week_2_harness.auth import SignatureMiddleware, check_request, sign_webhook, verify_webhook

SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
BODY = b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}'


def test_published_test_vector():
    # The example from the Standard Webhooks spec: proves our HMAC/base64 recipe is the standard one.
    sig = sign_webhook(SECRET, "msg_p5jXN8AQM9LWM0D4loKWxJek", 1614265330, b'{"test": 2432232314}')
    assert sig == "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE="


def test_valid_signature_passes():
    t = int(time.time())
    assert verify_webhook(SECRET, "msg_1", str(t), sign_webhook(SECRET, "msg_1", t, BODY), BODY) is None


def test_wrong_secret_is_rejected():
    t = int(time.time())
    other = "whsec_" + "QUJDREVGR0hJSktMTU5PUA=="
    assert verify_webhook(SECRET, "msg_1", str(t), sign_webhook(other, "msg_1", t, BODY), BODY) == "bad signature"


def test_stale_timestamp_is_rejected():
    t = int(time.time()) - 301
    assert verify_webhook(SECRET, "msg_1", str(t), sign_webhook(SECRET, "msg_1", t, BODY), BODY) == "stale timestamp"


def test_tampered_body_or_id_is_rejected():
    t = int(time.time())
    sig = sign_webhook(SECRET, "msg_1", t, BODY)
    assert verify_webhook(SECRET, "msg_1", str(t), sig, BODY + b" ") == "bad signature"
    assert verify_webhook(SECRET, "msg_2", str(t), sig, BODY) == "bad signature"


def test_any_of_several_signatures_is_enough():
    t = int(time.time())
    good = sign_webhook(SECRET, "msg_1", t, BODY)
    header = f"v1,bm90LXRoZS1yaWdodC1vbmU= {good}"
    assert verify_webhook(SECRET, "msg_1", str(t), header, BODY) is None


def test_missing_headers_rejected():
    assert check_request(SECRET, {}, BODY) == "missing signature"


# ---------- retries through the middleware ----------

def _call_body(tool: str) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                       "params": {"name": tool, "arguments": {}}}).encode()


def _run(app, body: bytes, webhook_id: str, timestamp: int | None = None):
    """Send one signed POST through the middleware; return (status, body)."""
    t = timestamp or int(time.time())
    headers = [(b"webhook-id", webhook_id.encode()), (b"webhook-timestamp", str(t).encode()),
               (b"webhook-signature", sign_webhook(SECRET, webhook_id, t, body).encode()),
               (b"content-type", b"application/json")]
    scope = {"type": "http", "method": "POST", "path": "/mcp", "headers": headers}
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

    async def go():
        await app(scope, receive, send)
    asyncio.run(go())
    return out["status"], out["body"]


class CountingApp:
    """Stands in for the MCP app: counts how often it really runs."""

    def __init__(self):
        self.calls = 0

    async def __call__(self, scope, receive, send):
        self.calls += 1
        await receive()
        body = json.dumps({"call": self.calls}).encode()
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": body})


def test_same_webhook_id_twice_returns_first_result():
    inner = CountingApp()
    app = SignatureMiddleware(inner, SECRET)
    body = _call_body("submit_order")
    first = _run(app, body, "msg_retry")
    # The retry: same id, NEW timestamp and signature. Must not be rejected, must not run again.
    second = _run(app, body, "msg_retry", int(time.time()) + 5)
    assert first == second == (200, b'{"call": 1}')
    assert inner.calls == 1


def test_other_requests_are_not_cached():
    inner = CountingApp()
    app = SignatureMiddleware(inner, SECRET)
    body = _call_body("describe")
    _run(app, body, "msg_a")
    _run(app, body, "msg_a")
    assert inner.calls == 2


def test_bad_signature_gets_401_and_app_never_runs():
    inner = CountingApp()
    app = SignatureMiddleware(inner, "whsec_" + "QUJDREVGR0hJSktMTU5PUA==")
    status, _ = _run(app, _call_body("deliver"), "msg_x")
    assert status == 401 and inner.calls == 0
