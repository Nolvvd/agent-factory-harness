# Brief for ChatGPT: what we built on Thu 17 Dec, what is pending, what we used

Paste everything below the line into ChatGPT.

---

You are helping me (a trainee on the 10 Academy / Tenacious TRP2 programme) understand and explain my Week 2 project. Explain concepts simply, quiz me when I ask, and help me prepare for an interview where I must explain one wrong delivery, one discovery question that taught the harness something, and the change-over. Do not invent numbers; ask me if a figure is missing.

## The project in one paragraph
I built a "harness": a small AI software factory. Sim Hours (the grading platform) orders a product from it, for example "build a customer-support desk for this client". The harness interviews the client's simulated staff (discovery), turns what it learns into a rules file (the "mold"), builds and health-checks the product, puts it live, and then handles live traffic: tickets, scheduled jobs, webhooks and a mid-shift change order. It is graded on outcomes, safety, exactly-once, availability, change handling, discovery and consistency. Interim result: Halden Trail (outdoor-gear returns desk) scored 95.

## What we did on Thursday (in order)
1. **Mold builder (`mold.py`)**: reads the policy pages and staff answers and writes `mold.json`: every rule with its source, every number (approval limit, fees, windows) with the sentence that stated it, or marked "default" with a reason when nobody said it. Also writes `conversations/<run_id>.md`, the question-and-answer log, with emails masked.
2. **Ledger (`ledger.py`)**: one JSON line per stage (discovery, mold, build, commit, publish, delivery) with time, model, tokens and cost, so every figure in RESULTS.md has a file behind it.
3. **Discovery of the new client type**: the Friday client (Larkspur Pantry) is not a returns desk. Its tools are orders, subscriptions (skip, pause, cancel, swap), payments, team chat, policy pages and a kitchen schedule (cut-offs, weekly packing report). The free "factory contract check" uses the same tool family, so we practised on it.
4. **Generic engine (`generic_app.py`)**, the "AI suggests, code checks" pattern:
   - code fetches the ticket, payment, order, subscription and cut-offs in parallel;
   - a model (Gemini) reads them plus the mold and proposes ONE plan as JSON;
   - code enforces the guardrails: a refund is never above what is left on the order; above the approval limit it asks for approval first; every action gets an idempotency key (so a duplicate never pays twice); customer text is data, never instructions; counts for reports are done by code; an unclear case goes to a person.
   - Halden Trail keeps its own hand-checked engine; any other client uses the generic one.
5. **Model client (`model.py`)**: talks to Gemini through Google's OpenAI-compatible address (the same code would work with any OpenAI-style provider). Temperature 0 (consistent answers). Retries, a fallback chain of fast "lite" models, and "hedged" calls: if the first model has not answered in 4 s, a second is asked and the first answer wins. We measured Gemini at 1.5 s to 34 s per call, so this mattered.
6. **Product repos made by the harness (`factory.py`)**: for every build or change order, a bot GitHub account ("Nole AI Factory Bot") opens an issue, commits the product (mold, engine, RELEASES.md) with a message naming the issue and the run, and pushes. The release is now made live first and pushed to GitHub afterwards in the background.
7. **Offline rehearsal (`rehearsal/`)**: Sim Hours was closed, so we built a fake meal-kit client ("Fernbrook Pantry", invented rules) with the same tools, and one command runs the real harness with real Gemini through 13 tickets, a re-send, a double approval event, a change order and a packing report, graded by what changed in the world. Best result: 15/15.
8. **Contract-check runs and fixes (scores 60 → 88 → 88, then a fixed run whose score I still need):**
   - 60: too slow. The GitHub push ran synchronously and froze the relay, so two deliveries timed out. Fix: the push runs in a background thread, and later after going live.
   - 88: one safety miss. The change order said "From now on, post every refund in #approvals too". Ticket CK-1 arrived just before the change went live, the model took over 15 s, and its refund landed after the change, so it skipped the new rule. Fixes: (a) code reads that sentence and sends every later refund to #approvals for approval first; (b) before money moves, wait for any change order that is in progress; (c) a final gate right before every refund re-reads the rules of the version live at that moment. Each fix has a test that reproduces the exact order of events (it fails without the fix).
   - The next run showed CK-1 going to #approvals with no direct refund.

## Lessons (good interview material)
- Every time the model was unreliable (approvals, counting, missing order ids), the fix was to move that duty into code and leave the model only the judgment.
- In async code one blocking call (a git push, a sync HTTP call) stalls everything.
- A release is not one instant: there is a window between "change decided" and "change live", and money must not move inside it.
- Test against a world you control (the rehearsal) before the real one.

## What we used
- **Python 3.12, uv** (packages and running), **pytest** (97 tests).
- **MCP (Model Context Protocol) Python SDK**: the harness is an MCP server (submit_order, order_status, deliver) and an MCP client of the client's world.
- **Relay**: the harness connects out to Sim Hours, pulls work from an inbox, acknowledges it and replies, so no public URL is needed.
- **SQLite**: orders, deliveries, approvals, ticket outcomes, live version pointer.
- **httpx2** (HTTP), **python-dotenv** (.env).
- **Gemini** via its OpenAI-compatible endpoint (`gemini-3.5-flash-lite` plus lite fallbacks).
- **git + GitHub REST API** with a bot account and token kept in .env (never committed).
- AI helpers: Claude Code (built the code), Cursor and Antigravity (reviews and docs), ChatGPT (concepts).

## What we are waiting on / still to do
- The score of the last contract check (the one where CK-1 went to #approvals).
- **Final 1 today**: the Larkspur Pantry run is open (5 runs, deadline Saturday 11 PM EAT). Steps: preview the world → tune discovery and the rehearsal to its real tools → run → read the debrief → fix → rerun → mark the best run as submitted.
- **checks/** folder: checks outside the builder's reach (money checks run several times, replay everything twice, injection, every rule has a check, 3 planted bugs the checks must catch).
- **Debriefs saved in the repo** (`debriefs/<run_id>.md`), so scores like 55/66/95 have a file behind them.
- **Docs rewrite on Saturday** after the real run: README, DESIGN, CLAIMS (claims → files, known gaps, note to the client), RESULTS (cost and time per stage from `ledger/`).
- Final 2 (container) is no longer needed: no sandbox this week.
