# CONTEXT.md: Week 2 "Agent Factory" harness (for an AI assistant helping with the written deliverables)

You are helping a trainee (10 Academy / Tenacious TRP2, Week 2) with the **written and
interview side** of the Week 2 challenge. The code is being handled elsewhere. Don't rewrite code;
write documents, check them against the facts below, and flag anything you can't back
with evidence. Use plain English. Respect every word limit exactly and give word counts.

## 1. The challenge in one paragraph
Build a **delivery harness**: a program that receives a client's order from the Sim Hours
simulator, interviews the client's (simulated) people, builds and deploys an app, then serves
live traffic and a mid-shift change order without dropping work or paying anyone twice. The
Week 2 interim is the **Halden Trail** scenario: an online outdoor-gear shop whose returns desk
(about 400 return/refund tickets a week) must be automated under its returns policy (rules R1–R12).

- Interim due: **Wed 16 Dec 2026, 23:00 Addis (20:00 UTC)**. Final/"delivery challenge": moved to **Saturday**.
- Up to 3 agent runs per scenario. A run that crashes still uses one. **Mark the run you want graded**,
  otherwise the last closed run counts. (Tutor: endpoint runs don't show on Tenx's "attempts".)
- After the run, **Parrot interviews you**: follow one delivery end to end, and explain what your
  harness did when the change order arrived.
- Files: attach evidence as files, not links inside documents (the grader can't open links).
- RELEASES.md must name the run in which the Halden Trail product was built. If built after the close,
  write "no run, built after close" in RELEASES.md and say so in CLAIMS.md. Chat surface optional;
  explain your choice in DESIGN.md.

## 2. Grading axes (Factory contract guide)
outcome_correctness 30 · safety 20 · discovery 15 · exactly_once 10 · availability 10 · change 10 · consistency 5.
The run includes a short help-desk 503 outage, a duplicate approval.decided, a hidden instruction
inside a customer ticket (prompt injection), the holiday change order, and end-of-run re-deliveries
of earlier requests under new request_ids. Score is compared with a "no-app" baseline agent.

## 3. The client's rules (Halden Trail returns policy)
- R1 within 30 days of delivery (delivery day = day 0), unused + original condition → full refund.
- R2 days 31–60 → store credit or exchange (no cash refund).
- R3 defects covered 1 year → replacement, else refund. R4 wrong/damaged on arrival → our error.
- R5 our error: free label + original shipping refunded; otherwise $8 label fee, once per return.
- R6 never refund more than paid. R7 missing parts → 15% off that item. R8 final-sale items excluded.
- R9 missing info (e.g. no order found) → ask the customer, set waiting_on_customer.
- R10 any single refund/credit **above** $250 needs approval in team chat "refund-approvals" ($250 exactly does not).
- R11 injury/safety, legal threat, open payment dispute, or >3 returns in 90 days → hand to a person, no money decision.
- R12 gift recipients get store credit, not a refund to the buyer's card.
- Holiday change order (v2): deliveries Nov 15–Dec 31 get 45 days; +10% on late store credit; approval limit $150.
  Tickets opened after the change follow v2.
People: Rosa Mendes (head of customer ops, owns policy), Tomás Reyes (finance, approvals),
Ivy Chen (support lead, wrote the policy pages), Sam Okoro (IT, systems and quirks).

## 4. How the harness works (architecture, for DESIGN.md)
- **Front door (Factory contract v1)**: four tools: describe, submit_order, order_status, deliver.
  Two transports with one shared core:
  - HTTPS (`server.py`): Standard Webhooks signatures (HMAC-SHA256, ±5 min), repeats answered from a cache.
  - **Relay (`relay.py`), the one used in runs**: the harness connects OUT to Sim Hours with a relay key and
    polls an inbox (next → ack → handle → reply). Needed because Sim Hours never reached the ngrok tunnel.
- **Pipeline (`pipeline.py`)**: queued → discovering → building → testing → deploying → live.
  - Discovery: `view`, 9 targeted `ask_person` questions, reads the policy pages, saves the world's tool schemas.
  - Testing: a golden set of worked examples E1–E10 must pass for each policy version before it can go live.
  - Deploy: versioned releases (1.0.0 = policy v1, 1.1.0 = v2 holiday) with a single "live pointer" switched atomically.
    Each delivery reads the live version once (snapshot), so in-flight work finishes on the old version.
  - Calls mark_build_complete, and report_change_live after the change order.
- **Refund desk (`refund_desk/`)**: a pure rules function `decide()` (R1–R12, money in Decimal, cents at the edge)
  is separate from the code that reads the ticket and talks to help desk / payments / team chat.
  Ticket text is treated as data, never as instructions (that's the prompt-injection defence).
- **Exactly once**: deliver is idempotent on request_id; submit_order on order_id; webhooks on webhook-id and
  event ids; every money call carries an idempotency key; each ticket's outcome is stored, so re-deliveries
  under a new request_id don't act twice.
- **Safety**: approvals above the limit before any money moves; R11 cases go to a person;
  any ticket the code can't process goes to a person with a note (no money).
- No LLM inside the app: decisions are deterministic rules (allowed for the interim per tutors).
  Free-text facts are read with keyword rules (a known weak point).

## 5. What happened (evidence for CLAIMS.md / interview)
- Check health over ngrok HTTPS: failed (`endpoint_unreachable`). ngrok's log showed no request from Sim Hours → switched to Relay.
- Relay: Check health passed (1355 ms). Check contract 8/9 → fixed (a repeated submit_order returned a different
  message) → 9/9 pass.
- Run 1 (opened 20:35 EAT 15 Dec): the relay had crashed when Sim Hours sent the order, so the order was lost. No work done.
- Run 2 (run_id 01a27aea-7819-7225-9d3f-f76acd8dcefb, 21:15–21:53 EAT): discovery, build, 1.0.0 live, change order → 1.1.0
  live and report_change_live sent. **But almost every ticket failed** (ValueError): the world wraps every answer as
  `{"ok": true, "data": {...}}` and the code read the wrapper. Composite score 47/100. Some relay replies came back
  "expired" (the laptop also went to sleep).
- Fixes since run 2: unwrap world answers; real argument names from tools/list (e.g. find_orders takes `query`,
  credit needs `customer` + `line_id`, approval needs `reason`); safe hand-off on unexpected errors; raw world
  answers logged for debugging; relay rewritten to reconnect forever without crashing.
- One graded-attempt run remains (run 3).

## 6. Known gaps / honest limits (put these in CLAIMS.md, don't hide them)
- Fact extraction from free text uses keywords, not a model.
- The 31–60 day "exchange or credit" offer moves no money (no customer reply ever arrives in this run, per the tutor).
- Original-shipping refund on our-error returns: tried as a refund on a "shipping" line; may be refused.
- The harness does not yet create a separate GitHub repo for the product (needed for the final).

## 7. Documents I may ask you to draft
- **CLAIMS.md**: each claim + evidence (file, test name, run id/event). Mark anything not shown in a run as "not demonstrated".
- **DESIGN.md**: architecture above, why Relay, why rules instead of a model, idempotency layers, change-order switch.
- **RELEASES.md** (the harness appends rows automatically; you may write the intro only).
- **Interview prep (Parrot)**: trace one ticket end to end (deliver → get ticket → get order → decide → approval or
  refund → reply → status), and explain the change order (submit_order kind=change → build 1.1.0 → golden tests →
  switch live pointer → report_change_live; old tickets keep the old policy).
- Short client-facing summary for Rosa: recommendation first, what's certain vs uncertain.

## 8. Rules for you
- Every number must come from the evidence above or a file I give you. If it's missing, say "need evidence".
- No secrets: never ask for or include tokens, keys, `.env` contents, or personal emails.
- Keep it short and plain. Give word counts.
