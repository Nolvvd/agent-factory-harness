# Prompts for the parallel AIs (Week 2 finals, due Sat 19 Dec 20:00 UTC)

Rules for everyone:
- Work in the repo `week2-harness`.
- Never touch `src/week_2_harness/` (Claude owns it) or `.env` / `data/` (secrets).
- Never print or commit keys.
- Nole commits.

---

## Cursor: container (Final 2) + checks

You are helping on a Python 3.12 project (`uv`, `pyproject.toml`) in this repo: a "delivery harness" that Sim Hours drives over MCP. Read `docs/CONTEXT.md` and `docs/factory-contract.md` first. Only create or edit the files listed below.

Task 1: package the harness for the Sim Hours sandbox (Final 2).
- `Dockerfile` (linux/amd64, python:3.12-slim, install with uv from `pyproject.toml`/`uv.lock`) and `.dockerignore` (exclude `.env`, `data/`, `.git`, `deliveries/`, caches).
- Entrypoint: serve the HTTPS front door on `$PORT`: `uv run python -m week_2_harness.server` (check `server.py` for how the port is read; if it doesn't read `$PORT`, tell me the one-line change instead of editing `src/`).
- Must work offline except the world, the model service, the git remote and a package mirror. Install everything at build time.
- Env vars the sandbox gives: `SIMHOURS_MODEL_OPENAI_BASE_URL`, `SIMHOURS_MODEL_ANTHROPIC_BASE_URL`, `SIMHOURS_MODEL_API_KEY`, `SIMHOURS_BUDGET_USD`, `SIMHOURS_GIT_REMOTE`, `SIMHOURS_WORKDIR`, `PORT`. List them in a `docs/SANDBOX.md` with what each is for.
- `scripts/container_smoke.ps1`: build the image, run it with `PORT=8080`, call the health check, and stop it.

Task 2: independent checks (examiner), kept away from the builders.
- Create `checks/` (a separate folder the builders never import). Write pytest checks that test the refund desk's money rules from the OUTSIDE: call `week_2_harness.refund_desk.decide.decide()` with the golden cases E1–E10 in `src/week_2_harness/refund_desk/golden.py` and the 39 tickets in `docs/REVIEW_PACK.md`. Add a `checks/RULES_COVERED.md` table (rule → check names).
- Add 3 "planted bug" variants (e.g. approval limit off by one, label fee twice, ignoring already-refunded) as monkeypatches, and show the checks catch each one. Write the result to `checks/planted_bugs.md`.

Report back: files created, how to run them, and anything in `src/` that needs changing (don't change it yourself).

---

## Antigravity: Final 3 documents and records

You are writing the records for a Week 2 delivery-harness submission. Read `docs/CONTEXT.md`, `ASSUMPTIONS.md`, `RELEASES.md`, `docs/factory-contract.md`, `docs/REVIEW_PACK.md` and `docs/DISCOVERY_PACK.md`. Only create or edit `README.md`, `DESIGN.md`, `CLAIMS.md`, `RESULTS.md`, `RELEASES.md`, and the folders `ledger/`, `conversations/`. NEVER invent a number: every figure must come from a file in this repo, and must name that file. A fabricated figure disqualifies the submission.

1. `README.md`:
   - how to start it (`uv sync`; relay: `uv run python -m week_2_harness.relay`; HTTPS: `uv run python -m week_2_harness.server`);
   - registered coding harnesses and models: Claude Code (claude-opus) wrote the code with the trainee; no model is used at run time yet;
   - credit for reused code (MCP Python SDK, httpx, pydantic);
   - the trainee's own parts marked.
2. `DESIGN.md` (1–2 pages): front door (MCP tools over relay/HTTPS), discovery and the mold, stages, where checks live and how builders are kept from them, deployment and the traffic channel (blue-green live pointer, `deliver` reads the live version once), how a change goes live (`submit_order` kind=change → build 1.1.0 → health → switch → `report_change_live`).
3. `conversations/`: one markdown per run from `data/discovery/<run_id>/answers.json`. Ask Nole to copy those files in, and remove emails.
4. `RELEASES.md`: each release with version, commit, time and Sim Hours run id. Halden run 5 = `01a27f1f-bdbc-738c-a91a-2c0890bd60f5`, score 95.
5. `CLAIMS.md`: each claim → backing file, plus a **Known gaps** section. Include:
   - the Halden rules are hand-coded;
   - products weren't yet built by the harness;
   - there's no ledger of stage costs yet;
   - the 2 gift-credit misses (TK-107, TK-126);
   - discovery found 13/17.

   End with a short note to a client.
6. `RESULTS.md`: only what the files show (run scores 0/47/55/66/95 from the debriefs Nole has). Mark "not measured" where there is no file.

Report back: a list of every claim, and any figure you could not back with a file.
