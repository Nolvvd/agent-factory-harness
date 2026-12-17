"""ledger/<product_id>.jsonl: one line per stage run, for every product.

Each line: product, order, run, stage, started/ended (UTC), seconds, model (or "none"),
cost_usd (0 when no model was called), result, and the artifact it produced.
RESULTS.md figures are sums over these lines, so every figure has a file behind it.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path


def ledger_dir() -> Path:
    return Path(os.environ.get("HARNESS_LEDGER_DIR", "ledger"))


def record(entry: dict) -> None:
    folder = ledger_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = "".join(c for c in str(entry.get("product_id") or "unknown") if c.isalnum() or c in "-_.")
    with (folder / f"{name}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


@contextlib.contextmanager
def stage(product_id: str, order_id: str, run_id: str, name: str, model: str = "none"):
    """with ledger.stage(...) as s: ...; s["result"] = "ok"; s["artifact"] = "path" """
    s = {"product_id": product_id, "order_id": order_id, "run_id": run_id, "stage": name,
         "model": model, "cost_usd": 0.0, "result": "ok", "artifact": None,
         "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    t0 = time.monotonic()
    try:
        yield s
    except BaseException as exc:
        s["result"] = f"error: {type(exc).__name__}"
        raise
    finally:
        s["ended"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        s["seconds"] = round(time.monotonic() - t0, 3)
        record(s)
