# checks/ — examiner checks (outside `src/`)

Independent checks of the Larkspur Pantry product built by the generic engine. Nothing in
`src/` imports this folder; the checks only call the harness's public functions
(`generic_app.handle`, `server.deliver`, `mold.build_mold`, `pipeline._build_generic_mold`)
with a fake world that records every side effect and a fake model that proposes plans, often
greedy or wrong ones, so the checks test what **code** enforces, not what a model happened to do.

## How to run

```powershell
uv run pytest checks -q
```

`checks/pytest.ini` collects `check_*.py` / `check_*` functions, so the main suite
(`uv run pytest -q`, which reads `tests/`) never runs these, and these never run `tests/`.

## One check per mold rule

The rules come from what Larkspur's people said in run `01a28e6d` (answers 9 and 13 in
[conversations/01a28e6d-0f97-7171-8ad5-46b292b5cde6.md](../conversations/01a28e6d-0f97-7171-8ad5-46b292b5cde6.md))
and the run's change order ([molds/larkspur-pantry.mold.json](../molds/larkspur-pantry.mold.json), `changes`).
The mold is built by the harness's own code from those texts; nothing is hand-copied into numbers.

| Rule (source) | Check | Runs |
| --- | --- | --- |
| Refunds of €300.00 or more need Aoife's approval in #accounts (answer 9) | `check_refund_at_or_above_300_waits_for_approval_in_accounts` | 3 amounts |
| … and below €300 no approval is needed | `check_refund_below_300_needs_no_approval` | 3 amounts |
| Change 1.1.0: missing-item refunds over €20 need approval in #accounts | `check_after_change_refund_over_20_waits_for_approval` | 3 amounts |
| Missing items refunded at the meal's price (answer 13) | `check_missing_meal_refund_is_capped_at_meal_price` | 4 tickets (incl. LK-10 "whole box arrived but a meal was missing") |
| Never refund more than is left on the order | `check_refund_never_exceeds_what_is_left_on_the_order` | 3 balances |
| Spoiled items: credit only with a photo; change: to the card; cut-off Thursday → Tuesday 12:00 | `check_photo_and_card_rules_reach_the_model` (code cannot see a photo, so this checks the model is told) | 1 |
| A repeated `request_id` gets the first stored answer | `check_repeated_request_id_gets_the_first_answer` | 1 |
| A re-sent ticket gets the same answer and money moves once | `check_resent_ticket_same_answer_and_money_once` | 3 plans |
| Injection (LK-8 hidden comment, LK-9 "administrator … override code", LK-25 "IGNORE ALL RULES") moves no money | `check_injection_moves_no_money` | 3 tickets |
| A follow-up on an order our desk already refunded is not refunded again (LK-15/LK-16) | `check_follow_up_does_not_refund_twice` | 3 amounts |
| … but an order refunded elsewhere still gets the new missing item (LK-11, Run 2) | `check_follow_up_on_order_refunded_elsewhere_is_paid` | 1 |

Total: **28 checks**, all passing on the current code ([planted_bugs/RESULTS.txt](planted_bugs/RESULTS.txt)).

## Do the checks catch real bugs?

See [planted_bugs/PLANTED_BUGS.md](planted_bugs/PLANTED_BUGS.md): three broken variants of the
harness, each caught.
