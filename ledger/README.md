# Stage Cost & Duration Ledger

Stage records are written by `ledger.stage()` ([src/week_2_harness/ledger.py](../src/week_2_harness/ledger.py)) to `ledger/<product_id>.jsonl` (one JSON line per pipeline stage):

- Fields: `product_id`, `order_id`, `run_id`, `stage`, `model` (`"none"` when deterministic), `cost_usd`, `result`, `artifact`, `started`, `ended` (UTC), and `seconds`.

## Current Status (19 Dec 2026)

Model usage is also recorded per delivery (`stage="delivery"`: `request`, `model`, `calls`, `input_tokens`, `output_tokens`, `cost_usd`, `seconds`).

| File | Rows | Delivery rows | USD | Run |
| --- | --- | --- | --- | --- |
| [larkspur-pantry-26184b.jsonl](larkspur-pantry-26184b.jsonl) | 281 | 273 | 0.2011 | Larkspur Run 1 `01a28e6d` |
| [larkspur-pantry-608dee.jsonl](larkspur-pantry-608dee.jsonl) | 169 | 161 | 0.1518 | Larkspur Run 2 `01a28ebb` |
| [larkspur-pantry-ba234b.jsonl](larkspur-pantry-ba234b.jsonl) | 209 | 201 | 0.185 | Larkspur Run 3 `01a28f52` |
| [larkspur-pantry-9ab72c.jsonl](larkspur-pantry-9ab72c.jsonl) | 5 | 0 | 0.0 | Larkspur run `01a28f94` opened during the Sim Hours outage, no deliveries |
| [larkspur-pantry-7a1a07.jsonl](larkspur-pantry-7a1a07.jsonl) | 306 | 298 | 0.279 | Larkspur Run 4 `01a2911d` (best, `94`) |
| `contract-check-shop-*.jsonl` (9 files) | 81 | 19 | 0.0025 | factory contract checks `01a28478` … `01a28e62` |
| `check-client-name-*.jsonl` (3 files) | 10 | 0 | 0.0 | endpoint contract check (`check-run_id`) |

Figures computed from the files with `python` (sum of `cost_usd`, count of rows). Halden Trail Runs 1–5 have **no** ledger files: `ledger.py` and the `ledger.stage()` hooks were added on `2026-12-17`, after Run 5 (`2026-12-16T13:59:02+00:00` in [RELEASES.md](../RELEASES.md)), so their stage timings and costs are **not measured**.
