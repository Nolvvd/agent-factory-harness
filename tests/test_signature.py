import time

from week_2_harness.auth import sign, verify

SECRET = "test-secret"
BODY = b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}'


def test_valid_signature_passes():
    t = int(time.time())
    assert verify(SECRET, f"Bearer {SECRET}", sign(SECRET, t, BODY), BODY) is None


def test_wrong_secret_is_rejected():
    t = int(time.time())
    # Right bearer, but the body was signed with a different key.
    assert verify(SECRET, f"Bearer {SECRET}", sign("wrong-secret", t, BODY), BODY) == "bad signature"
    # Wrong bearer token.
    assert verify(SECRET, "Bearer nope", sign(SECRET, t, BODY), BODY) == "bad bearer token"


def test_stale_timestamp_is_rejected():
    old = int(time.time()) - 301  # just past the 300 s window
    assert verify(SECRET, f"Bearer {SECRET}", sign(SECRET, old, BODY), BODY) == "stale timestamp"


def test_tampered_body_is_rejected():
    t = int(time.time())
    header = sign(SECRET, t, BODY)
    assert verify(SECRET, f"Bearer {SECRET}", header, BODY + b" ") == "bad signature"
