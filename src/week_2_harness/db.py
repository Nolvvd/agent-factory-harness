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
