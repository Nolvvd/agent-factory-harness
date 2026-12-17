# Stage Cost & Duration Ledger

Stage records are written by `ledger.stage()` ([src/week_2_harness/ledger.py](../src/week_2_harness/ledger.py)) to `ledger/<product_id>.jsonl` (one JSON line per pipeline stage):

- Fields: `product_id`, `order_id`, `run_id`, `stage`, `model` (`"none"` when deterministic), `cost_usd`, `result`, `artifact`, `started`, `ended` (UTC), and `seconds`.

## Current Status

**No stage ledger `.jsonl` files exist for Halden Trail Runs 1–5.** `src/week_2_harness/ledger.py` and the `ledger.stage()` hooks in [src/week_2_harness/pipeline.py](../src/week_2_harness/pipeline.py) were added on `2026-12-17` after Run 5 completed (`2026-12-16T13:59:02+00:00` in [RELEASES.md](../RELEASES.md)), so stage timings and USD costs for Runs 1–5 are **not measured**.
