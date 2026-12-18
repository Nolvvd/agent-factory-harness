"""Show OpenRouter usage for the key in .env as a small table. The key itself is never printed.

    uv run python scripts/openrouter_usage.py
"""
import os
from pathlib import Path

import httpx2 as httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
key = os.environ.get("OPENROUTER_API_KEY")
if not key:
    raise SystemExit("OPENROUTER_API_KEY is not set in .env")

r = httpx.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}, timeout=20)
r.raise_for_status()
d = r.json().get("data") or {}


def money(v):
    return "-" if v is None else f"${float(v):.4f}"


rows = [
    ("Used today", money(d.get("usage_daily"))),
    ("Used this week", money(d.get("usage_weekly"))),
    ("Used this month", money(d.get("usage_monthly"))),
    ("Used in total", money(d.get("usage"))),
    ("Limit", money(d.get("limit")) + (f" ({d['limit_reset']})" if d.get("limit_reset") else "")),
    ("Left", money(d.get("limit_remaining"))),
]
if d.get("limit"):
    pct = 100 * (float(d["limit"]) - float(d.get("limit_remaining") or 0)) / float(d["limit"])
    bar = "#" * round(pct / 5) + "." * (20 - round(pct / 5))
    rows.append(("Spent", f"[{bar}] {pct:.2f}%"))

w = max(len(k) for k, _ in rows)
print("OpenRouter key usage")
print("-" * (w + 30))
for k, v in rows:
    print(f"{k:<{w}}  {v}")
