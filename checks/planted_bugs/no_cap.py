"""Planted bug 1: money is never capped (not at what is left on the order, not at price x items)."""
from week_2_harness import generic_app


def apply(monkeypatch):
    monkeypatch.setattr(generic_app, "refundable_cents", lambda payment: None)
    monkeypatch.setattr(generic_app, "meal_cap_cents", lambda text, order: None)
