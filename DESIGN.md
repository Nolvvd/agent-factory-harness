# Delivery Harness Design (`nole-harness`)

The harness has **two engines** behind one front door. Halden Trail (the client we prepared for) runs the hand-checked `refund_desk/` engine. **Every other client** (the factory contract checks and the Final, Larkspur Pantry) runs the **generic engine** ([src/week_2_harness/generic_app.py](src/week_2_harness/generic_app.py)): discovery builds a mold, the harness builds a product repo from it, and a model plans each request while code enforces money, idempotency and safety. Sections 1–6 describe the shared parts; §7 describes the generic engine.

## 1. Front Door (MCP Tools over Relay and HTTPS)

The harness exposes the four Factory Contract v1 MCP tools ([docs/factory-contract.md](docs/factory-contract.md)) from [src/week_2_harness/server.py](src/week_2_harness/server.py):

- `describe` — returns `contract_version="1"`, `name="nole-harness"`, `version="0.1.0"`, `repo_url`, and registered `harnesses`/`models` (currently empty).
- `submit_order` — accepts `kind="new_product"` or `kind="change"`, persists the order in SQLite (`orders` table, `INSERT OR IGNORE`), starts `pipeline.run_order()` asynchronously, and returns immediately (contract deadline: `10 s`). Repeated `order_id` calls return the first stored `product_id` and identical message without restarting the pipeline.
- `order_status` — reads `orders` and `order_progress` tables in SQLite (`queued`, `discovering`, `building`, `testing`, `deploying`, `live`, `failed`) and returns `release` as a version string (e.g., `"1.0.0"`).
- `deliver` — serves live shift events (`ticket.created`, `schedule.*`), deduplicated by `request_id` (`deliveries` table) and `ticket_id` (`ticket_outcomes` table). Calls exceeding `DELIVER_BUDGET_S = 15` seconds return `status="deferred"` and finish safely in the background with idempotency keys.

Two transports share this exact core and SQLite database ([src/week_2_harness/db.py](src/week_2_harness/db.py)):

1. **HTTPS ([src/week_2_harness/server.py](src/week_2_harness/server.py), [src/week_2_harness/auth.py](src/week_2_harness/auth.py), [src/week_2_harness/webhooks.py](src/week_2_harness/webhooks.py)):** Serves MCP over Streamable HTTP (`/mcp`), `GET /health`, and `POST /webhooks/<product_id>`. `SignatureMiddleware` verifies Standard Webhooks headers (`webhook-id`, `webhook-timestamp`, `webhook-signature` HMAC-SHA256 with `whsec_` base64 key, `MAX_SKEW_SECONDS = 300`) and replays cached first answers for repeated `webhook-id` retries on `submit_order`, `deliver`, and webhooks.
2. **Relay ([src/week_2_harness/relay.py](src/week_2_harness/relay.py)):** Used in live Sim Hours runs because Sim Hours could not reach the local ngrok HTTPS tunnel ([docs/CONTEXT.md](docs/CONTEXT.md)). `RelayClient` connects outbound over Streamable HTTP with `Authorization: Bearer <SIMHOURS_RELAY_KEY>` and runs `POLLERS = 2` concurrent long-pollers (`endpoint_inbox_next(wait_s=20)` → `endpoint_inbox_ack` → `handle_item` for `health`, `probe`, `webhook`, `call` → `endpoint_reply`) with reconnect backoff `(1, 2, 4, 8, 10)` seconds (capped at 10 s after Larkspur Run 1) and `_unsent` retry buffering on dropped replies. Over relay, `_release()` omits `webhook_url` and `endpoints` (`HARNESS_TRANSPORT=relay`) because world webhooks arrive as `kind="webhook"` relay items.

## 2. Discovery and the Mold

For `kind="new_product"` (when `world.mcp_url` starts with `https://`, skipping synthetic contract-check worlds), `pipeline.discover()` ([src/week_2_harness/pipeline.py](src/week_2_harness/pipeline.py)) runs in Phase 1 using `factory_token`:

1. Calls `view()` and saves `view.json`, plus `world_tools.json` from `tools/list`.
2. Interviews the four personas (`rosa`, `tomas`, `ivy`, `sam`) using suggested questions from `view()` followed by targeted questions in `QUESTIONS` (capped at `58` calls, under the contract limit of `60`), writing `answers.json`.
3. Reads policy pages via `policy_list()` and `policy_read()`, writes `policy_v1.txt`, and runs `check_policy_numbers()` against `POLICY_V1` constants (`30`-day window, `60`-day late window, `$8` label fee, `$250` approval limit, `15%` deduction, `1` year defect cover).
4. Samples one read-only order via `payments_find_orders("@")` + `payments_get_order()` into `sample_order.json`.

Both `discovery` and `mold` are wrapped in `try/except` so discovery errors never block a build. After `discover()`, `mold.build_mold()` ([src/week_2_harness/mold.py](src/week_2_harness/mold.py)) deterministically extracts numbered rules (`R1`–`R12`), numeric parameters (marking any missing parameter `"default": true`, with its `source`; every Run 4 mold entry is traced to its question number and exact quote in [docs/MOLD_PROVENANCE.md](docs/MOLD_PROVENANCE.md); e.g. in [molds/larkspur-pantry.run4-1.1.0.mold.json](molds/larkspur-pantry.run4-1.1.0.mold.json) `approval_limit` is `"default": false` from change order `larkspur-change-1`, while the Halden-shaped `label_fee`, `late_window_days`, `incomplete_deduction`, `defect_days`, `max_returns_90d` are listed under `defaults` and unused by the generic engine), and deduplicated non-brush-off persona answers into `data/discovery/<run_id>/mold.json` (and `molds/<product_id>.mold.json` when run), while `write_conversation()` emits email-masked transcripts to `conversations/<run_id>.md`. At present, `mold.json` is an audit/discovery artifact; runtime rules still load `POLICY_V1` / `POLICY_V2` ([src/week_2_harness/refund_desk/policy.py](src/week_2_harness/refund_desk/policy.py)).

## 3. Pipeline Stages

`pipeline.run_order()` serializes builds behind `_pipeline_lock()` and advances `order_status` through:

1. `queued` — saved synchronously by `submit_order`.
2. `discovering` — `discover()` + `build_mold()` (`new_product` only), instrumented with `ledger.stage(..., "discovery")` and `ledger.stage(..., "mold")` ([src/week_2_harness/ledger.py](src/week_2_harness/ledger.py)).
3. `building` — selects `1.0.0` (`new_product`) or `releases.next_version(product_id)` (`change`), maps version via `VERSION_POLICY` (`{"1.0.0": "v1", "1.1.0": "v2-holiday"}`), and inserts a `starting` row in `versions`.
4. `testing` — runs `golden.health_check(policy, expect_as=policy_name)` against the 10 worked cases `E1`–`E10` ([src/week_2_harness/refund_desk/golden.py](src/week_2_harness/refund_desk/golden.py)). Any mismatch marks the version `failed` and stops without moving `live_pointer`.
5. `deploying` — marks the version `healthy`, calls `releases.switch_live()`, constructs the release payload (`_release()`), and appends a row to [RELEASES.md](RELEASES.md).
6. `live` — updates `order_progress` and notifies Sim Hours via `mark_build_complete` (`new_product`) or `report_change_live` (`change`).

## 4. Where Checks Live and How Builders Are Kept From Them

Checks live in four places, none of which a builder (or the model) can change at run time:

0. **`checks/` — examiner checks, outside `src/`, never imported by it** ([checks/README.md](checks/README.md)): `28` checks, one per Larkspur mold rule (money checks run 3× each with different amounts): €300 approval in #accounts, €20 after the change, meal-price and what-is-left caps, dedupe by `request_id`, re-sent ticket = same answer, LK-8/LK-9 injection = no money, follow-up = no double refund. They drive the engine with a fake world and a deliberately greedy fake model, so they test what code enforces. Three planted bugs (`no_cap`, `no_approval`, `no_dedupe`) are each caught ([checks/planted_bugs/PLANTED_BUGS.md](checks/planted_bugs/PLANTED_BUGS.md), output in [RESULTS.txt](checks/planted_bugs/RESULTS.txt)). Run: `uv run pytest checks -q`.
1. **`tests/` (`111` tests, 13 files, `uv run pytest -q`, last output in [tests/LAST_RUN.txt](tests/LAST_RUN.txt)):** unit, webhook, signature, relay, lifecycle, mold, contract-fix, generic-engine and recorded-replay suites. Every production failure gets a regression test named after it (e.g. `test_lk9_claimed_authority_goes_to_a_person_before_the_model`, `test_same_order_gets_same_product_id_even_after_a_run_reset`).
2. **Pre-deploy gate in the pipeline (a health check only for Larkspur):** Halden versions must pass the golden cases `E1`–`E10` ([src/week_2_harness/refund_desk/golden.py](src/week_2_harness/refund_desk/golden.py)). Generic (Larkspur) versions only pass `_generic_health` ([src/week_2_harness/pipeline.py](src/week_2_harness/pipeline.py)): a mold is saved for the version and a model is configured. It runs no ticket, so it cannot catch a wrong refund. The behavioural rules are covered by `checks/` (item 0, `28` checks) and the planted bugs, run by hand before each run, not by the gate. A failed gate marks the version `failed` and `live_pointer` never moves. Every release's gate result, with its commit, is in [docs/GATE_RECORDS.md](docs/GATE_RECORDS.md) (59 releases, all passed). One check → rule → what it misses: `check_missing_meal_refund_is_capped_at_meal_price` → Q7 "Missing items are refunded to the card at the meal's price" → misses tickets that name no count or item, boxes with meals at different prices, and real-world order shapes (details in [docs/GATE_RECORDS.md](docs/GATE_RECORDS.md)).
3. **Run-time code gates in the generic engine**, applied to the model's plan *after* it is made, so the model cannot talk its way past them ([src/week_2_harness/generic_app.py](src/week_2_harness/generic_app.py)):
   - HTML comments are stripped from ticket text before the model sees it; a ticket claiming authority or an override code goes to a person before the model runs (`_AUTHORITY`);
   - only the world's own action tools are allowed; ids such as `subscription_id` come from the world, not the model;
   - money is a whole number of cents, capped at what is left on the order and at the price × count of the items the ticket names (`meal_cap_cents`); a ticket that names no problem moves no money;
   - a follow-up on an order that already has money back moves no money (`_already_paid`);
   - above the client's approval limit (read from discovery, e.g. "€300.00 or more … in #accounts") money waits for approval; the limit is re-read from the live version right before each money call;
   - every side effect carries an idempotency key from (ticket, tool, args).

Halden's `decide()` stays a pure function over `TicketFacts`, `Order`, `Policy` and `virtual_now`; it never reads raw ticket text. `tests/` are the builder's own tests; `checks/` is the examiner's view and is kept separate so the code cannot be shaped to it by imports.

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

## 7. The Generic Engine (Unseen Clients)

1. **Discovery for an unseen client** (`pipeline.discover()`): `view()` lists the people; each person gets **situation questions matched to their role** (`ROLE_QUESTIONS`: money, kitchen/cut-offs, customer care, office accounts) round-robin, up to `58` questions, stopping a person after repeated answers. Policy pages are read when the world has them.
2. **Mold** (`mold.build_mold()`): rules and numbers are read with patterns, no model, so the same answers always give the same mold. Approval limits are read in any currency (`$`, `€`, `£`), "X or more" as just under X, and the approval channel from "approval in #channel". Change orders add their text plus any new limit/channel. Larkspur's mold is saved at [molds/larkspur-pantry.mold.json](molds/larkspur-pantry.mold.json).
3. **Product repo** ([src/week_2_harness/factory.py](src/week_2_harness/factory.py)): for every build or change order the harness opens a GitHub issue and commits the mold + engine files + `RELEASES.md` as the bot account to `github.com/nole-project-bot/<product>`; the commit sha and repo URL go back to Sim Hours in the release (`mark_build_complete` / `report_change_live`).
4. **Per request:** the model (chain: Sim Hours gateway → OpenRouter → OpenAI → Gemini, gateway budget `$2.50`, [src/week_2_harness/model.py](src/week_2_harness/model.py)) sees the mold, the request and prefetched reads (ticket, payments, order, subscription, cut-offs) and returns a JSON plan. Code then applies the §4 gates and carries it out. Usage (calls, tokens, USD, seconds) is written to `ledger/<product>.jsonl` per delivery.
5. **Speed and failure:** `submit_order` (including `kind=change`) answers at once and builds in the background. `deliver` answers within `DELIVER_BUDGET_S = 15` s or says `deferred` and finishes in the background. A re-delivered ticket answers its stored outcome at once. World calls time out at `30` s and retry transient failures up to 5 times with growing waits (`0.5, 1, 2, 4, 8` s); a refused action (e.g. after a cut-off) hands the ticket to a person without a success reply.
