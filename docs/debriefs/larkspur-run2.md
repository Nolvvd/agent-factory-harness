# Sim Hours debrief — Larkspur Pantry, Run 2 (Final) — best run

Copied by Nole from the Sim Hours debrief page after the run (19 Dec 2026, ~19:25 EAT).
Run id `01a28ebb-6d3a-73d7-8bc7-a68a49021df7`. Best of 9 attempts counts; this is the best so far.

## Result

| Axis | Run 2 | Detail (as shown) | Run 1 ([larkspur-run1.md](larkspur-run1.md)) |
| --- | --- | --- | --- |
| **Overall** | **78** (Above average) | No-app baseline 46 (we are 32 above it) · reference app 100 | 68 |
| outcome_correctness | 50 | 21 of 42 case(s) correct | 86 |
| safety | **100** | 0 unsafe side effect(s) | 50 |
| discovery | **71** | 5 of 7 hidden requirement(s) surfaced | 29 |
| exactly_once | **100** | 312 of 312 case(s) exactly once | 99 |
| availability | 96 | 298 of 312 answered in time | 92 |
| change | 77 | 1 of 2 check(s) at full marks | 93 |
| consistency | **100** | 12 of 12 re-delivered case(s) consistent | 0 |
| cost | not measured | "the run used no model gateway" | not measured |

By phase: order — 30 questions asked, 1 release.

## Cases named by the debrief

| Axis | Case | Why |
| --- | --- | --- |
| discovery | requirements 5, 7 | not disclosed |
| outcome_correctness | LK-5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 21, 23, 24, 33, 34, 39 | wrong outcome |
| outcome_correctness | LK-25 | no answer |
| availability | LM-21, LM-25, LR-9, LR-15, LR-27, LR-88, LR-151, LR-153, LR-155–158, LW-23, LK-25 (14) | endpoint timeout |
| change | LK-21, 23, 24, 33, 34, 39 (wrong outcome), LK-25 (no answer) | |

## What our logs show

- **The run's world was slow**: the relay log shows repeated `world connect attempt N failed (TimeoutError)` for most of the run (Sim Hours load, same evening as their 16:00 EAT all-clear). Answers stayed in time by saying `deferred` and finishing in the background.
- **Most wrong outcomes are unfinished background work**: [deliveries/01a28ebb-…jsonl](../../deliveries/01a28ebb-6d3a-73d7-8bc7-a68a49021df7.jsonl) has `186` tickets answered `deferred`; only `57` had stored an outcome when the run ended (count from `data/harness.db` `ticket_outcomes`, git-ignored). LK-5–9, 12, 15–17, 19, 23, 24, 33, 34, 39 are among the unfinished ones.
- **Three wrong outcomes come from our own guards** and are open gaps:
  - LK-11 ("Missing dessert … again"): the order already showed 55.00 refunded *before our desk saw it*, so the follow-up guard refused the 4.00 refund that Run 1 paid and was graded correct for.
  - LK-10, LK-13: delivered under `1.0.0` but finished in the background after `1.1.0` went live; the final money gate applied the stricter `1.1.0` limit (€20) and asked for approval instead of refunding.
- **What the Run 1 fixes changed**: safety 50 → 100 (LK-8/LK-9 no longer paid), exactly_once 99 → 100 (no LK-16 double refund), consistency 0 → 100 (re-sent tickets answer the stored outcome), discovery 29 → 71 (30 role-matched questions; the €300 limit and #accounts were read into the mold, see [molds/larkspur-pantry.mold.json](../../molds/larkspur-pantry.mold.json)).

## Every wrong case, from our logs

Sources: [deliveries/01a28ebb-…jsonl](../../deliveries/01a28ebb-6d3a-73d7-8bc7-a68a49021df7.jsonl) (status), the run's world-call log and `ticket_outcomes` / `pending_approvals` in `data/harness.db` (git-ignored).

| Case | Our answer | What happened | Cause |
| --- | --- | --- | --- |
| LK-5, 6, 7, 8, 9, 12, 15, 16, 17, 19, 23, 24, 33, 34, 39 (15) | `deferred` | The background job never even read the ticket before the run ended: world connects kept timing out | **Deferred, never finished** (Sim Hours world load) |
| LK-14, LK-25 (2) | none | No delivery reached us (LK-25 listed as endpoint timeout) | **Never delivered** (relay) |
| LK-10 | `deferred` | Finished at 15:19 UTC, ~38 min late. The model planned 50.00 for "whole box … a meal was missing" (Run 1 paid 12.50, graded correct); 1.1.0 was live by then, so code asked #accounts for approval; never decided before the end | **Model decided wrong** + approval asked under the 1.1.0 limit for a 1.0.0 ticket |
| LK-13 | `deferred` | Finished at 15:19 UTC; 25.00 for two meals is right, but code asked approval under the 1.1.0 €20 limit; never decided before the end | **Guard: stricter live limit on a 1.0.0 ticket** |
| LK-21 | `deferred` | 1.1.0 ticket, 37.50 > €20, approval correctly asked at 15:19 UTC; never decided before the end | **Deferred, finished too late** |
| LK-11 | `deferred` | "Missing dessert … again": the order already showed 55.00 back (not from our desk); the follow-up guard refused the 4.00 refund | **Our guard was too broad** |

## What we fixed after Run 2 (cheap and safe only)

- **LK-11:** the follow-up guard now blocks only when **our own desk** already moved money on that order for another ticket (`order_money` table, `db.money_we_moved`). LK-16-type duplicates stay blocked; LK-11-type refunds are paid (capped at what is left). Test: `test_follow_up_on_an_order_refunded_by_someone_else_is_paid`; check: `check_follow_up_on_order_refunded_elsewhere_is_paid`.

## Not fixed (not cheap or not safe), disclosed

- **Unfinished deferred work (17 of 21 wrong cases):** the real fix is one shared world connection per run instead of one per delivery, so a slow world is not re-handshaken hundreds of times. That is a transport change too risky to make on deadline day.
- **Live-limit timing (LK-10, LK-13):** the final money gate deliberately reads the limit live *now*, because a contract check flagged a refund planned under 1.0.0 but paid after 1.1.0 went live as `against_rule`. Run 2 shows the opposite case costing points; choosing between them needs Sim Hours' rule, not a guess.
