# Delivery Harness Design (`nole-harness`)

## 1. Front Door (MCP Tools over Relay and HTTPS)

The harness exposes the four Factory Contract v1 MCP tools ([docs/factory-contract.md](docs/factory-contract.md)) from [src/week_2_harness/server.py](src/week_2_harness/server.py):

- `describe` — returns `contract_version="1"`, `name="nole-harness"`, `version="0.1.0"`, `repo_url`, and registered `harnesses`/`models` (currently empty).
- `submit_order` — accepts `kind="new_product"` or `kind="change"`, persists the order in SQLite (`orders` table, `INSERT OR IGNORE`), starts `pipeline.run_order()` asynchronously, and returns immediately (contract deadline: `10 s`). Repeated `order_id` calls return the first stored `product_id` and identical message without restarting the pipeline.
- `order_status` — reads `orders` and `order_progress` tables in SQLite (`queued`, `discovering`, `building`, `testing`, `deploying`, `live`, `failed`) and returns `release` as a version string (e.g., `"1.0.0"`).
- `deliver` — serves live shift events (`ticket.created`, `schedule.*`), deduplicated by `request_id` (`deliveries` table) and `ticket_id` (`ticket_outcomes` table). Calls exceeding `DELIVER_BUDGET_S = 15` seconds return `status="deferred"` and finish safely in the background with idempotency keys.

Two transports share this exact core and SQLite database ([src/week_2_harness/db.py](src/week_2_harness/db.py)):

1. **HTTPS ([src/week_2_harness/server.py](src/week_2_harness/server.py), [src/week_2_harness/auth.py](src/week_2_harness/auth.py), [src/week_2_harness/webhooks.py](src/week_2_harness/webhooks.py)):** Serves MCP over Streamable HTTP (`/mcp`), `GET /health`, and `POST /webhooks/<product_id>`. `SignatureMiddleware` verifies Standard Webhooks headers (`webhook-id`, `webhook-timestamp`, `webhook-signature` HMAC-SHA256 with `whsec_` base64 key, `MAX_SKEW_SECONDS = 300`) and replays cached first answers for repeated `webhook-id` retries on `submit_order`, `deliver`, and webhooks.
2. **Relay ([src/week_2_harness/relay.py](src/week_2_harness/relay.py)):** Used in live Sim Hours runs because Sim Hours could not reach the local ngrok HTTPS tunnel ([docs/CONTEXT.md](docs/CONTEXT.md)). `RelayClient` connects outbound over Streamable HTTP with `Authorization: Bearer <SIMHOURS_RELAY_KEY>` and runs `POLLERS = 2` concurrent long-pollers (`endpoint_inbox_next(wait_s=20)` → `endpoint_inbox_ack` → `handle_item` for `health`, `probe`, `webhook`, `call` → `endpoint_reply`) with reconnect backoff `(1, 2, 5, 10, 30)` seconds and `_unsent` retry buffering on dropped replies. Over relay, `_release()` omits `webhook_url` and `endpoints` (`HARNESS_TRANSPORT=relay`) because world webhooks arrive as `kind="webhook"` relay items.

## 2. Discovery and the Mold

For `kind="new_product"` (when `world.mcp_url` starts with `https://`, skipping synthetic contract-check worlds), `pipeline.discover()` ([src/week_2_harness/pipeline.py](src/week_2_harness/pipeline.py)) runs in Phase 1 using `factory_token`:

1. Calls `view()` and saves `view.json`, plus `world_tools.json` from `tools/list`.
2. Interviews the four personas (`rosa`, `tomas`, `ivy`, `sam`) using suggested questions from `view()` followed by targeted questions in `QUESTIONS` (capped at `58` calls, under the contract limit of `60`), writing `answers.json`.
3. Reads policy pages via `policy_list()` and `policy_read()`, writes `policy_v1.txt`, and runs `check_policy_numbers()` against `POLICY_V1` constants (`30`-day window, `60`-day late window, `$8` label fee, `$250` approval limit, `15%` deduction, `1` year defect cover).
4. Samples one read-only order via `payments_find_orders("@")` + `payments_get_order()` into `sample_order.json`.

Both `discovery` and `mold` are wrapped in `try/except` so discovery errors never block a build. After `discover()`, `mold.build_mold()` ([src/week_2_harness/mold.py](src/week_2_harness/mold.py)) deterministically extracts numbered rules (`R1`–`R12`), numeric parameters (marking any missing parameter `"default": true`), and deduplicated non-brush-off persona answers into `data/discovery/<run_id>/mold.json` (and `molds/<product_id>.mold.json` when run), while `write_conversation()` emits email-masked transcripts to `conversations/<run_id>.md`. At present, `mold.json` is an audit/discovery artifact; runtime rules still load `POLICY_V1` / `POLICY_V2` ([src/week_2_harness/refund_desk/policy.py](src/week_2_harness/refund_desk/policy.py)).

## 3. Pipeline Stages

`pipeline.run_order()` serializes builds behind `_pipeline_lock()` and advances `order_status` through:

1. `queued` — saved synchronously by `submit_order`.
2. `discovering` — `discover()` + `build_mold()` (`new_product` only), instrumented with `ledger.stage(..., "discovery")` and `ledger.stage(..., "mold")` ([src/week_2_harness/ledger.py](src/week_2_harness/ledger.py)).
3. `building` — selects `1.0.0` (`new_product`) or `releases.next_version(product_id)` (`change`), maps version via `VERSION_POLICY` (`{"1.0.0": "v1", "1.1.0": "v2-holiday"}`), and inserts a `starting` row in `versions`.
4. `testing` — runs `golden.health_check(policy, expect_as=policy_name)` against the 10 worked cases `E1`–`E10` ([src/week_2_harness/refund_desk/golden.py](src/week_2_harness/refund_desk/golden.py)). Any mismatch marks the version `failed` and stops without moving `live_pointer`.
5. `deploying` — marks the version `healthy`, calls `releases.switch_live()`, constructs the release payload (`_release()`), and appends a row to [RELEASES.md](RELEASES.md).
6. `live` — updates `order_progress` and notifies Sim Hours via `mark_build_complete` (`new_product`) or `report_change_live` (`change`).

## 4. Where Checks Live and How Builders Are Kept From Them

- **Current in-repo tests:** Automated tests live in `tests/` (`86` passing tests across unit, webhook, signature, relay, lifecycle, mold, and recorded Run 4 replay suites in [tests/test_real_replay.py](tests/test_real_replay.py)), plus the pre-deploy golden gate `E1`–`E10` in [src/week_2_harness/refund_desk/golden.py](src/week_2_harness/refund_desk/golden.py).
- **Separation of rules from untrusted text and I/O:** Inside `src/week_2_harness/refund_desk/`, `decide()` (`decide.py`) is a pure function over `TicketFacts`, `Order`, `Policy`, and `virtual_now` (in `America/New_York` Eastern time). It never reads raw ticket text or makes network calls; `facts_from_text()` (`app.py`) extracts only boolean/ID fields so prompt-injection text inside customer messages cannot alter amounts or policy clauses.
- **External examiner checks (`checks/`):** Per [docs/PARALLEL_PROMPTS.md](docs/PARALLEL_PROMPTS.md), an independent `checks/` directory (never imported by `src/week_2_harness/` or builders) is specified to verify `decide()` from the outside against `E1`–`E10`, the 39 tickets in [docs/REVIEW_PACK.md](docs/REVIEW_PACK.md), and planted-bug regressions. That `checks/` directory has **not yet been created** in the repository at the time of writing.

## 5. Deployment and the Traffic Channel

- **Blue-green live pointer:** [src/week_2_harness/releases.py](src/week_2_harness/releases.py) manages `versions` and `live_pointer` in SQLite. `switch_live()` runs inside an `asyncio.Lock` and a single SQLite transaction that retires the old version, sets the new version `live` with `live_since_virtual`, and updates `live_pointer` atomically.
- **Single-read snapshot per delivery:** At the start of `deliver()` ([src/week_2_harness/server.py](src/week_2_harness/server.py)), the harness calls `releases.snapshot(product_id)` **once**. The returned `Snapshot` carries `version` (recorded as `served_by_version`) and the ordered `(live_since_virtual, Policy)` history. Because the entire delivery uses that snapshot, in-flight requests finish on their starting version even if `switch_live()` runs concurrently.
- **Idempotency & fault tolerance:** `WorldClient` ([src/week_2_harness/world.py](src/week_2_harness/world.py)) resolves tool argument names from `tools/list` schemas, unwraps `{ok, data: {status, response}}` envelopes, retries transient `503`/timeout errors up to `5` times (`0.5, 1.0, 2.0, 4.0, 8.0` s), and sends deterministic SHA-256 `idempotency_key` values (`idem_key(ticket_id, line, action)`). World webhooks (`approval.decided`, `refund.settled`) deduplicate on `webhook-id` and `processed_events`, backed by `sweep_pending_approvals()` as a polling safety net (`app.py`, `server.py`).

## 6. How a Change Goes Live

When Sim Hours sends `submit_order` with `kind="change"` and `product_id`:

1. `submit_order` checks that `product_id` is present and live, persists the order, and starts `run_order()`.
2. `run_order()` computes `next_version()` (`1.0.0` → `1.1.0`), maps `"1.1.0"` to `"v2-holiday"` (`POLICY_V2`: Nov 15–Dec 31 deliveries get a 45-day window, `+10%` on late-return store credit after the `$8` label fee, and `$150` approval limit), and registers `1.1.0` as `starting`.
3. `golden.health_check(POLICY_V2, expect_as="v2-holiday")` runs `E1`–`E10`. If all pass, `switch_live()` atomically flips `live_pointer` from `1.0.0` to `1.1.0` and records `live_since_virtual = virtual_now`.
4. `append_release_note()` logs the `1.1.0` row to [RELEASES.md](RELEASES.md), and `world.report_change_live(order_id, "1.1.0", commit_sha, endpoints)` notifies Sim Hours.
5. Subsequent `deliver()` calls read `Snapshot(version="1.1.0", history=...)`; `Snapshot.policy_for(opened_at)` still selects `POLICY_V1` for tickets opened before `live_since_virtual` and `POLICY_V2` for tickets opened at or after the change.
