"""Planted bug 3: no deduplication: a repeated request_id is answered afresh and a re-sent
ticket is handled again (the stored first answer / ticket outcome is never read)."""
from week_2_harness import db


def apply(monkeypatch):
    monkeypatch.setattr(db, "save_delivery_once", lambda request_id, result: result)
    monkeypatch.setattr(db, "get_ticket_outcome", lambda ticket_id: None)
