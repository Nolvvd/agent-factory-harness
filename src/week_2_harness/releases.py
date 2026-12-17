"""Releases: which versions of a product exist, and which one is live.

Plain English:
- A *version* (1.0.0, 1.1.0) is one release of the refund desk, tied to one
  Policy (v1, v2-holiday). Its state moves starting -> healthy -> live, and a
  replaced version becomes retired.
- The *live pointer* says which version answers deliveries right now.
- switch_live() moves the pointer in ONE SQLite transaction, inside an
  asyncio.Lock, so a delivery can never see "half switched".
- snapshot() is read ONCE at the start of each delivery; the whole delivery
  then uses that snapshot, even if a switch happens while it runs. That is how
  an in-flight delivery finishes on the old version without being dropped.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from week_2_harness import db
from week_2_harness.refund_desk.policy import POLICY_V1, POLICY_V2, Policy

POLICIES: dict[str, Policy] = {p.version: p for p in (POLICY_V1, POLICY_V2)}

_locks: dict[asyncio.AbstractEventLoop, asyncio.Lock] = {}


def _lock() -> asyncio.Lock:
    """One lock per event loop (tests run several loops; a Lock belongs to one)."""
    loop = asyncio.get_running_loop()
    return _locks.setdefault(loop, asyncio.Lock())


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    v = str(value).replace("Z", "+00:00")
    dt = datetime.fromisoformat(v) if "T" in v else datetime.fromisoformat(v + "T00:00:00+00:00")
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------- versions ----------

def register_version(product_id: str, version: str, policy_name: str, commit_sha: str | None,
                     order_id: str, virtual_now: str) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO versions (product_id, version, policy_name, state, commit_sha, "
            "order_id, created_virtual) VALUES (?, ?, ?, 'starting', ?, ?, ?)",
            (product_id, version, policy_name, commit_sha, order_id, virtual_now),
        )


def set_version_state(product_id: str, version: str, state: str) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE versions SET state = ? WHERE product_id = ? AND version = ?",
                     (state, product_id, version))


def get_live_version(product_id: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute("SELECT version FROM live_pointer WHERE product_id = ?",
                           (product_id,)).fetchone()
    return row["version"] if row else None


def get_versions(product_id: str) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM versions WHERE product_id = ? ORDER BY rowid",
                            (product_id,)).fetchall()
    return [dict(r) for r in rows]


async def switch_live(product_id: str, version: str, virtual_now: str) -> str | None:
    """Make `version` live and retire the old one, atomically. Returns the old version."""
    async with _lock():
        conn = db.connect()
        try:
            with conn:  # one transaction: all three writes happen, or none
                row = conn.execute("SELECT version FROM live_pointer WHERE product_id = ?",
                                   (product_id,)).fetchone()
                old = row["version"] if row else None
                if old and old != version:
                    conn.execute("UPDATE versions SET state = 'retired' WHERE product_id = ? "
                                 "AND version = ?", (product_id, old))
                conn.execute("UPDATE versions SET state = 'live', live_since_virtual = ? "
                             "WHERE product_id = ? AND version = ?", (virtual_now, product_id, version))
                conn.execute("INSERT INTO live_pointer (product_id, version) VALUES (?, ?) "
                             "ON CONFLICT(product_id) DO UPDATE SET version = excluded.version",
                             (product_id, version))
        finally:
            conn.close()
        return old


def next_version(product_id: str) -> str:
    """1.0.0 for a new product; otherwise bump the minor number of the live version."""
    live = get_live_version(product_id)
    if not live:
        return "1.0.0"
    major, minor, _ = (int(x) for x in live.split("."))
    return f"{major}.{minor + 1}.0"


# ---------- the per-delivery snapshot ----------

@dataclass(frozen=True)
class Snapshot:
    version: str                                  # the live version serving this delivery
    history: tuple[tuple[datetime, Policy], ...]  # (live since, policy) up to that version

    def policy_for(self, opened_at: str | None) -> Policy:
        """The policy in force when the ticket was opened.

        Brief: "Tickets opened after the change follow it". So inside 1.1.0 a
        ticket opened before the change still gets the old policy.
        """
        when = parse_time(opened_at)
        chosen = self.history[0][1]
        for since, policy in self.history:
            if when is None or since <= when:
                chosen = policy
        return chosen


def snapshot(product_id: str) -> Snapshot | None:
    """Read the live version and its history once (call at the start of a delivery)."""
    live = get_live_version(product_id)
    if not live:
        return None
    history = []
    for v in get_versions(product_id):
        if v["live_since_virtual"]:
            history.append((parse_time(v["live_since_virtual"]), POLICIES.get(v["policy_name"], POLICY_V1)))
        if v["version"] == live:
            break
    history.sort(key=lambda h: h[0])
    return Snapshot(version=live, history=tuple(history))


# ---------- facts about our own code ----------

ROOT = Path(__file__).resolve().parents[2]


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=5)
        if out.returncode != 0:
            return None
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def commit_sha() -> str | None:
    return _git("rev-parse", "HEAD")


def repo_url() -> str | None:
    """REPO_URL from .env, else the git remote (https form, without .git)."""
    url = os.environ.get("REPO_URL") or _git("remote", "get-url", "origin")
    if not url:
        return None
    url = url.removesuffix(".git")
    if url.startswith("git@github.com:"):
        url = "https://github.com/" + url.split(":", 1)[1]
    return url


# ---------- evidence files ----------

def log_dir() -> Path:
    """Where deliveries/ and RELEASES.md go. Tests point HARNESS_LOG_DIR at a temp folder."""
    return Path(os.environ.get("HARNESS_LOG_DIR", ROOT))


def append_release_note(version: str, commit: str | None, run_id: str, order_id: str,
                        policy_name: str, virtual_now: str) -> None:
    path = log_dir() / "RELEASES.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    wall = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8") as f:
        if new:
            f.write("# Releases\n\n| version | policy | commit | virtual time | wall time (UTC) | run_id | order_id |\n"
                    "|---|---|---|---|---|---|---|\n")
        f.write(f"| {version} | {policy_name} | {(commit or 'unknown')[:12]} | {virtual_now} | "
                f"{wall} | {run_id} | {order_id} |\n")


def append_delivery_log(run_id: str, record: dict) -> None:
    folder = log_dir() / "deliveries"
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in (run_id or "unknown") if ch.isalnum() or ch in "-_.") or "unknown"
    record = {**record, "wall_time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with (folder / f"{safe}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
