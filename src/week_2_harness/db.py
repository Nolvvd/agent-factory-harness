"""Storage: one small SQLite file that remembers orders and deliveries.

Why SQLite: it is built into Python (no install), it is a single file, and it
survives a server restart, so an order sent twice is still recognised later.
"""

import json
import os
import sqlite3
from pathlib import Path

# Project root = three folders up from this file (src/week_2_harness/db.py).
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "harness.db"


def db_path() -> Path:
    # Tests point HARNESS_DB at a temporary file so they never touch real data.
    return Path(os.environ.get("HARNESS_DB", DEFAULT_DB))


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS orders (
            order_id   TEXT PRIMARY KEY,   -- PRIMARY KEY = the same id can only exist once
            product_id TEXT NOT NULL,
            state      TEXT NOT NULL,
            payload    TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS deliveries (
            request_id TEXT PRIMARY KEY,
            result     TEXT NOT NULL,      -- the exact answer we gave, stored as JSON
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        -- Refunds waiting for a person in #refund-approvals.
        CREATE TABLE IF NOT EXISTS pending_approvals (
            approval_key TEXT PRIMARY KEY,
            ticket_id    TEXT NOT NULL,
            data         TEXT NOT NULL,    -- what to do once approved (JSON)
            state        TEXT NOT NULL DEFAULT 'pending',
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP
        );
        -- Every version we ever built for a product (1.0.0, 1.1.0, ...).
        CREATE TABLE IF NOT EXISTS versions (
            product_id         TEXT NOT NULL,
            version            TEXT NOT NULL,
            policy_name        TEXT NOT NULL,   -- which Policy this version runs (v1, v2-holiday)
            state              TEXT NOT NULL,   -- starting | healthy | live | retired | failed
            commit_sha         TEXT,
            order_id           TEXT,
            created_virtual    TEXT,
            live_since_virtual TEXT,            -- virtual time it became live (NULL if never)
            PRIMARY KEY (product_id, version)
        );
        -- Which version answers deliveries right now: one row per product.
        CREATE TABLE IF NOT EXISTS live_pointer (
            product_id TEXT PRIMARY KEY,
            version    TEXT NOT NULL
        );
        -- Progress notes and release info shown by order_status.
        CREATE TABLE IF NOT EXISTS order_progress (
            order_id TEXT PRIMARY KEY,
            note     TEXT,
            release  TEXT
        );
        -- First HTTP answer per webhook-id (Sim Hours retries reuse the id).
        CREATE TABLE IF NOT EXISTS webhook_responses (
            webhook_id TEXT PRIMARY KEY,
            status     INTEGER NOT NULL,
            headers    TEXT NOT NULL,
            body       TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        -- What we did per ticket, so a re-delivery under a new request_id acts once only.
        CREATE TABLE IF NOT EXISTS ticket_outcomes (
            ticket_id  TEXT PRIMARY KEY,
            status     TEXT NOT NULL,
            summary    TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        -- money THIS desk moved, per order (Larkspur run 2: LK-11's order had been refunded
        -- by someone else; only our own earlier refund makes a follow-up a duplicate).
        CREATE TABLE IF NOT EXISTS order_money (
            order_id   TEXT NOT NULL,
            ticket_id  TEXT NOT NULL,
            cents      INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        -- approval.decided events already handled (so a repeat does nothing).
        CREATE TABLE IF NOT EXISTS processed_events (
            event_id   TEXT PRIMARY KEY,
            result     TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    return conn


def save_order(order_id: str, product_id: str, payload: dict) -> tuple[bool, str]:
    """Store an order once. Returns (is_new, product_id as first stored)."""
    with connect() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO orders (order_id, product_id, state, payload) VALUES (?, ?, 'queued', ?)",
            (order_id, product_id, json.dumps(payload)),
        )
        row = conn.execute("SELECT product_id FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        return cur.rowcount == 1, row["product_id"]


def get_order(order_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    return dict(row) if row else None


def save_delivery_once(request_id: str, result: dict) -> dict:
    """Store a delivery result the first time; on a repeat, return the FIRST stored result unchanged."""
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO deliveries (request_id, result) VALUES (?, ?)",
            (request_id, json.dumps(result)),
        )
        row = conn.execute("SELECT result FROM deliveries WHERE request_id = ?", (request_id,)).fetchone()
    return json.loads(row["result"])


def count_deliveries(request_id: str) -> int:
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM deliveries WHERE request_id = ?", (request_id,)).fetchone()[0]


def get_delivery(request_id: str) -> dict | None:
    """The stored answer for a request_id, or None if we have not answered it yet."""
    with connect() as conn:
        row = conn.execute("SELECT result FROM deliveries WHERE request_id = ?", (request_id,)).fetchone()
    return json.loads(row["result"]) if row else None


def latest_order_for_product(product_id: str) -> dict | None:
    """The newest order for a product (its payload holds the world URL and tokens)."""
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE product_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (product_id,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["payload"] = json.loads(d["payload"])
    return d


# ---------- refund approvals ----------

def save_pending_approval(approval_key: str, ticket_id: str, data: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO pending_approvals (approval_key, ticket_id, data) VALUES (?, ?, ?)",
            (approval_key, ticket_id, json.dumps(data)),
        )


def get_pending_approval(approval_key: str | None = None, ticket_id: str | None = None) -> dict | None:
    with connect() as conn:
        if approval_key:
            row = conn.execute("SELECT * FROM pending_approvals WHERE approval_key = ?",
                               (approval_key,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM pending_approvals WHERE ticket_id = ? "
                               "ORDER BY rowid DESC LIMIT 1", (ticket_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["data"] = json.loads(d["data"])
    return d


def set_approval_state(approval_key: str, state: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE pending_approvals SET state = ? WHERE approval_key = ?", (state, approval_key))


def get_processed_event(event_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT result FROM processed_events WHERE event_id = ?", (event_id,)).fetchone()
    return json.loads(row["result"]) if row else None


def save_processed_event(event_id: str, result: dict) -> None:
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO processed_events (event_id, result) VALUES (?, ?)",
                     (event_id, json.dumps(result)))


# ---------- order progress ----------

def set_order_state(order_id: str, state: str, note: str = "", release: dict | None = None) -> None:
    with connect() as conn:
        conn.execute("UPDATE orders SET state = ? WHERE order_id = ?", (state, order_id))
        conn.execute(
            "INSERT INTO order_progress (order_id, note, release) VALUES (?, ?, ?) "
            "ON CONFLICT(order_id) DO UPDATE SET note = excluded.note, "
            "release = COALESCE(excluded.release, order_progress.release)",
            (order_id, note, json.dumps(release) if release else None),
        )


def get_order_progress(order_id: str) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM order_progress WHERE order_id = ?", (order_id,)).fetchone()
    if not row:
        return {"note": "", "release": None}
    return {"note": row["note"] or "", "release": json.loads(row["release"]) if row["release"] else None}


# ---------- webhook retries ----------

def save_webhook_response(webhook_id: str, status: int, headers: list, body: str) -> None:
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO webhook_responses (webhook_id, status, headers, body) "
                     "VALUES (?, ?, ?, ?)", (webhook_id, status, json.dumps(headers), body))


def get_webhook_response(webhook_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM webhook_responses WHERE webhook_id = ?", (webhook_id,)).fetchone()
    if not row:
        return None
    return {"status": row["status"], "headers": json.loads(row["headers"]), "body": row["body"]}


# ---------- ticket outcomes ----------

def save_ticket_outcome(ticket_id: str, status: str, summary: str) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO ticket_outcomes (ticket_id, status, summary) VALUES (?, ?, ?) "
                     "ON CONFLICT(ticket_id) DO UPDATE SET status = excluded.status, "
                     "summary = excluded.summary, updated_at = CURRENT_TIMESTAMP",
                     (ticket_id, status, summary))


def record_money(order_id: str, ticket_id: str, cents: int) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO order_money (order_id, ticket_id, cents) VALUES (?, ?, ?)",
                     (str(order_id), str(ticket_id), int(cents)))


def money_we_moved(order_id: str, other_than_ticket: str = "") -> int:
    with connect() as conn:
        row = conn.execute("SELECT COALESCE(SUM(cents), 0) FROM order_money WHERE order_id = ? AND ticket_id != ?",
                           (str(order_id), str(other_than_ticket))).fetchone()
    return int(row[0] or 0)


def get_ticket_outcome(ticket_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT status, summary FROM ticket_outcomes WHERE ticket_id = ?",
                           (ticket_id,)).fetchone()
    return dict(row) if row else None


def product_for_run(run_id: str) -> str | None:
    """The product an order of this run_id belongs to (relay webhooks carry run_id, not product_id)."""
    with connect() as conn:
        rows = conn.execute("SELECT product_id, payload FROM orders ORDER BY created_at DESC, rowid DESC").fetchall()
    for row in rows:
        if json.loads(row["payload"]).get("run_id") == run_id:
            return row["product_id"]
    return None


RUN_TABLES = ("orders", "deliveries", "pending_approvals", "order_progress", "webhook_responses",
              "ticket_outcomes", "processed_events", "order_money")


def begin_run(run_id: str) -> bool:
    """A new Sim Hours run reuses ids from earlier runs (order_id 'check-order-1', request_id
    'TK-101', the same ticket ids...). Our idempotency stores would then answer the NEW run with
    the OLD run's results and do nothing (seen in practice: the pipeline never started).
    So when a new run_id starts, copy the database to data/archive/ and clear the per-run tables.
    Releases (versions, live pointer) are kept. Returns True if a reset happened."""
    import shutil
    import time
    with connect() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        row = conn.execute("SELECT value FROM meta WHERE key = 'current_run'").fetchone()
        current = row["value"] if row else None
        if current == run_id:
            return False
        has_data = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] > 0
    if has_data:
        archive = db_path().parent / "archive"
        archive.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db_path(), archive / f"harness-{time.strftime('%Y%m%d-%H%M%S')}-{(current or 'none')[:12]}.db")
    with connect() as conn:
        for table in RUN_TABLES:
            conn.execute(f"DELETE FROM {table}")
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('current_run', ?)", (run_id,))
    return True
