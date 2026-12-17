# Week 2 Delivery Harness (`nole-harness`)

A Factory Contract v1 MCP delivery harness for the 10 Academy / Tenacious TRP2 Week 2 challenge (Halden Trail returns desk). It accepts build and change orders from Sim Hours over Relay or HTTPS, interviews simulated client staff, validates policy rules against golden cases, deploys versioned releases atomically, and serves live shift traffic and webhooks.

## Quickstart

Install dependencies with `uv` (requires Python `>=3.12`, per [pyproject.toml](pyproject.toml)):

```bash
uv sync
```

Configure `.env` (git-ignored) with the transport credentials for your Sim Hours endpoint:

- **Relay transport (recommended behind NAT):** set `SIMHOURS_RELAY_KEY=swrelay.v1....` (optional: `SIMHOURS_RELAY_URL`, defaults to `https://simhours.10academy.org/api/mcp/relay` in [src/week_2_harness/relay.py](src/week_2_harness/relay.py)).
  ```bash
  uv run python -m week_2_harness.relay
  ```
- **HTTPS transport (public URL or tunnel):** set `SIMHOURS_SIGNING_SECRET=whsec_...` (or `SIMHOURS_SECRET`), `PUBLIC_URL`, and `ALLOWED_HOSTS` ([src/week_2_harness/server.py](src/week_2_harness/server.py)).
  ```bash
  uv run python -m week_2_harness.server
  ```

Run the test suite:

```bash
uv run pytest -q
```

## Coding Harnesses and Models

- **Coding harness & model:** **Claude Code (`claude-opus`)** wrote the Python codebase (`src/week_2_harness/` and `tests/`) together with the trainee (Nole). Supporting review, records, and check planning used Antigravity and Cursor ([docs/PARALLEL_PROMPTS.md](docs/PARALLEL_PROMPTS.md)).
- **Runtime model:** **None yet.** No LLM is called during discovery, building, or live ticket handling (`describe()` in [src/week_2_harness/server.py](src/week_2_harness/server.py) reports `harnesses=[], models=[]`). Refund rules are deterministic `Decimal` logic (`decide()` in [src/week_2_harness/refund_desk/decide.py](src/week_2_harness/refund_desk/decide.py)), and ticket facts are currently extracted by keyword rules (`facts_from_text()` in [src/week_2_harness/refund_desk/app.py](src/week_2_harness/refund_desk/app.py)).

## Reused Code & Dependencies

Declared in [pyproject.toml](pyproject.toml) and pinned in [uv.lock](uv.lock):

- **MCP Python SDK (`mcp[cli]>=2.3.0`, installed `2.3.0`):** `MCPServer` Streamable HTTP front door and MCP world client (`src/week_2_harness/server.py`, `src/week_2_harness/world.py`).
- **`httpx` (`httpx2` `2.18.1`):** Async HTTP JSON-RPC client for the Sim Hours relay loop and world calls (`src/week_2_harness/relay.py`, `src/week_2_harness/world.py`).
- **`pydantic` (`2.14.4`):** Typed request/response schemas for `describe`, `submit_order`, `order_status`, `deliver`, and `World` (`src/week_2_harness/models.py`).
- **Supporting runtime/test packages:** `uvicorn` (`0.57.0`), `python-dotenv` (`1.2.4`), `tzdata` (`>=2026.6`, installed `2026.6`) for US Eastern (`America/New_York`) calendar rules, and `pytest` (`>=9.2.0`, dev).

## Attribution: Trainee's Own Parts vs. AI-Assisted Parts

| Area | Owner / Attribution | Notes & Backing Files |
| --- | --- | --- |
| Problem framing, policy verification & judgment calls | **Trainee (Nole)** | Verified Halden rules `R1`–`R12`, holiday policy `V2`, and edge-case judgment calls (day-30 boundary, damaged-on-arrival handling, R6 cap order, TK-119) recorded in [ASSUMPTIONS.md](ASSUMPTIONS.md) and [docs/CONTEXT.md](docs/CONTEXT.md). |
| Sim Hours operations, endpoint registration & run debugging | **Trainee (Nole)** | Ran health/contract checks and Halden Runs 1–5 ([RELEASES.md](RELEASES.md)), supplied recorded Run 4 world captures ([tests/data/halden_run4_recorded.json](tests/data/halden_run4_recorded.json)), and drove rule/contract fixes across commits (`459c43d`, `a0541fa`, `28ec822`). |
| Core harness & refund desk Python implementation | **Trainee (Nole) + Claude Code (`claude-opus`)** | Front door (`server.py`, `relay.py`, `auth.py`, `webhooks.py`), persistence & lifecycle (`db.py`, `pipeline.py`, `releases.py`, `world.py`, `mold.py`, `ledger.py`), refund desk (`refund_desk/`), and `tests/`. |
| Submission records & audit packs | **Trainee (Nole) + Antigravity** | [README.md](README.md), [DESIGN.md](DESIGN.md), [RELEASES.md](RELEASES.md), [RESULTS.md](RESULTS.md), [CLAIMS.md](CLAIMS.md), [conversations/](conversations/), and [ledger/](ledger/). |

## Repository Index

- [DESIGN.md](DESIGN.md) — Architecture of the front door, discovery/mold, pipeline stages, checks separation, blue-green deployment, and change-order rollout.
- [RELEASES.md](RELEASES.md) — Auto-appended release ledger across synthetic contract checks and Halden Trail runs (`1.0.0` / `1.1.0`).
- [RESULTS.md](RESULTS.md) — Verified measurements from repo files (`tests/`, `deliveries/`, `data/discovery/`, `docs/`) and explicit gaps where debriefs/ledgers are absent.
- [CLAIMS.md](CLAIMS.md) — Evidence map from every claim to backing files, known gaps, and client summary note.
- [conversations/](conversations/) — Email-masked discovery Q&A transcripts generated from `data/discovery/<run_id>/answers.json`.
- [ledger/](ledger/) — Stage cost/duration ledger format and status note (`ledger.py` added after Run 5).
