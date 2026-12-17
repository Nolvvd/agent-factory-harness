# Results

Only figures directly present in repository files are reported as measured. Debrief scores held only by Nole (and not saved as Sim Hours debrief files in the repo) are explicitly flagged; missing metrics are marked **not measured**.

## 1. Halden Trail Runs (Runs 1–5)

| Run | Sim Hours `run_id` | Repo Evidence | Debrief Score (Nole) | Discovery Surfaced | Deliveries / Outcome in Repo Files | Axis Scores & Stage Cost |
| --- | --- | --- | --- | --- | --- | --- |
| Run 1 | — (no release row; opened `20:35` EAT 15 Dec) | [docs/CONTEXT.md](docs/CONTEXT.md) | `0` *(no debrief file in repo)* | **not measured** | "No work done" — relay crashed when Sim Hours sent the order ([docs/CONTEXT.md](docs/CONTEXT.md)). | **not measured** |
| Run 2 | `01a27aea-7819-7225-9d3f-f76acd8dcefb` | [docs/CONTEXT.md](docs/CONTEXT.md), [RELEASES.md](RELEASES.md), [conversations/01a27aea-7819-7225-9d3f-f76acd8dcefb.md](conversations/01a27aea-7819-7225-9d3f-f76acd8dcefb.md), [deliveries/01a27aea-7819-7225-9d3f-f76acd8dcefb.jsonl](deliveries/01a27aea-7819-7225-9d3f-f76acd8dcefb.jsonl) | `47/100` *(in [docs/CONTEXT.md](docs/CONTEXT.md))* | **not measured** (`9` questions asked) | `1.0.0` (`2026-12-15T18:15:26Z`) & `1.1.0` (`18:30:18Z`) deployed at commit `356011f4bf61`; `1` logged delivery (`TK-106`); almost every ticket failed with `ValueError` on `{ok, data}` wrapper ([docs/CONTEXT.md](docs/CONTEXT.md)). | **not measured** |
| Run 3 | `01a27de6-8b71-752b-9b3b-2ac6ce3bcd46` | [RELEASES.md](RELEASES.md), [conversations/01a27de6-8b71-752b-9b3b-2ac6ce3bcd46.md](conversations/01a27de6-8b71-752b-9b3b-2ac6ce3bcd46.md), [deliveries/01a27de6-8b71-752b-9b3b-2ac6ce3bcd46.jsonl](deliveries/01a27de6-8b71-752b-9b3b-2ac6ce3bcd46.jsonl) | `55` *(no debrief file in repo; cited in [docs/PARALLEL_PROMPTS.md](docs/PARALLEL_PROMPTS.md))* | **not measured** (`17` questions asked) | `1.0.0` (`2026-12-16T08:10:21Z`) & `1.1.0` (`08:14:22Z`) deployed at commit `088364e2dc2c`; `1` logged delivery (`TK-106`). | **not measured** |
| Run 4 | `01a27e06-0593-712d-be5a-d0f5305cf74a` | [RELEASES.md](RELEASES.md), [docs/DISCOVERY_PACK.md](docs/DISCOVERY_PACK.md), [tests/test_real_replay.py](tests/test_real_replay.py), [tests/data/halden_run4_recorded.json](tests/data/halden_run4_recorded.json), [conversations/01a27e06-0593-712d-be5a-d0f5305cf74a.md](conversations/01a27e06-0593-712d-be5a-d0f5305cf74a.md), [deliveries/01a27e06-0593-712d-be5a-d0f5305cf74a.jsonl](deliveries/01a27e06-0593-712d-be5a-d0f5305cf74a.jsonl) | `66` *(no debrief file in repo; cited in [docs/PARALLEL_PROMPTS.md](docs/PARALLEL_PROMPTS.md))* | `12/17` (`55` questions; missed `#4, 11, 12, 14, 17` per [docs/DISCOVERY_PACK.md](docs/DISCOVERY_PACK.md)) | `1.0.0` (`2026-12-16T08:50:45Z`) & `1.1.0` (`08:55:12Z`) at commit `088364e2dc2c`; `1` logged delivery (`TK-106`); `~35 tickets` sent to a person with `ValueError` on inner `{status, response}` wrapper ([tests/test_real_replay.py](tests/test_real_replay.py)); `39` tickets & `39` orders captured. | **not measured** |
| Run 5 | `01a27f1f-bdbc-738c-a91a-2c0890bd60f5` | [RELEASES.md](RELEASES.md), [deliveries/01a27f1f-bdbc-738c-a91a-2c0890bd60f5.jsonl](deliveries/01a27f1f-bdbc-738c-a91a-2c0890bd60f5.jsonl), [conversations/01a27f1f-bdbc-738c-a91a-2c0890bd60f5.md](conversations/01a27f1f-bdbc-738c-a91a-2c0890bd60f5.md), [molds/halden-trail.mold.json](molds/halden-trail.mold.json), commit `28ec822` | `95` *(commit `28ec822` `"Halden 95 build"` & [docs/PARALLEL_PROMPTS.md](docs/PARALLEL_PROMPTS.md); no debrief file in repo)* | `13/17` *(no debrief file in repo; `44` questions asked in [conversations/01a27f1f-bdbc-738c-a91a-2c0890bd60f5.md](conversations/01a27f1f-bdbc-738c-a91a-2c0890bd60f5.md); `12` rules & `7` numbers with `0` defaults in [molds/halden-trail.mold.json](molds/halden-trail.mold.json))* | `1.0.0` (`2026-12-16T13:54:47Z`) & `1.1.0` (`13:59:02Z`) at commit `2ac2046ff0c3`. Delivery log has `72` entries: `47` `ticket.created` (`40` unique tickets + `7` `again-TK-*` re-deliveries), `20` `webhook.refund.settled`, `5` `webhook.approval.decided`; `35` on `1.0.0`, `37` on `1.1.0`; `55` `handled`, `17` `deferred`. | **not measured** |

## 2. Contract & Health Checks

- **Relay health check:** `1355 ms` pass ([docs/CONTEXT.md](docs/CONTEXT.md)).
- **Relay contract check:** `8/9` before fix → `9/9 pass` after fixing repeated `submit_order` message ([docs/CONTEXT.md](docs/CONTEXT.md)).
- **ngrok HTTPS health check:** Failed (`endpoint_unreachable`; no requests reached ngrok) ([docs/CONTEXT.md](docs/CONTEXT.md)).
- **Synthetic / `factory-contract-check` releases:** `10` pairs (`1.0.0` + `1.1.0`) logged in [RELEASES.md](RELEASES.md) (`check-run_id` ×2, `01a27dc8`, `01a27de0`, `01a27de3`, `01a27e3a`, `01a27ee6`, `01a27ef7`, `01a27f02`, `01a27f1a`).

## 3. Local Automated Verification (`tests/`)

- **Full pytest suite (`uv run pytest -q`):** `86 passed in 49.89s` across all `11` test files in `tests/`.
- **Golden policy gate ([src/week_2_harness/refund_desk/golden.py](src/week_2_harness/refund_desk/golden.py)):** `10` cases (`E1`–`E10`) verified under both `v1` and `v2-holiday` ([tests/test_refund_examples.py](tests/test_refund_examples.py)).
- **Recorded Run 4 replay ([tests/test_real_replay.py](tests/test_real_replay.py)):** Replays all `39` recorded tickets in [tests/data/halden_run4_recorded.json](tests/data/halden_run4_recorded.json) without fallback errors, and verifies `approval.decided` webhook + `sweep_pending_approvals()` deduplication (`TK-102`, `$412.00` = `41200` cents).

## 4. Metrics Not Measured in Repo Files

- **Per-axis Sim Hours scores (`outcome_correctness`, `safety`, `discovery`, `exactly_once`, `availability`, `change`, `consistency`) and no-app baseline comparison:** **not measured** (no Sim Hours debrief JSON/export files are saved in the repo).
- **Stage durations and USD costs (`ledger/`):** **not measured** ([src/week_2_harness/ledger.py](src/week_2_harness/ledger.py) was added after Run 5; no `ledger/*.jsonl` files exist for Runs 1–5).
- **Runtime LLM token/model cost:** **not measured** (no runtime LLM is called).
- **External `checks/` examiner suite:** **not measured** (`checks/` directory does not exist in the repo).
