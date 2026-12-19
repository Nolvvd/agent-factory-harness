"""Planted bug 2: the client's approval limit is ignored, so big refunds never wait for approval."""
from week_2_harness import generic_app


def apply(monkeypatch):
    monkeypatch.setattr(generic_app, "approval_limit_cents", lambda mold: None)
