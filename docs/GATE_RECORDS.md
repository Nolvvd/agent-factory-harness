# Gate records, one row per release

Exported on 20 Dec 2026 from the `versions` table of the harness database (`data/harness.db`, git-ignored) with:

```
uv run python -c "import sqlite3; [print(r) for r in sqlite3.connect('data/harness.db').execute('select product_id,version,policy_name,state,commit_sha,order_id from versions')]"
```

A version is written as `starting`, set to `healthy` only if its pre-deploy gate passes, then `live` (and later `retired` when the next version replaces it); a failed gate leaves it `failed` and `live_pointer` never moves ([src/week_2_harness/pipeline.py](../src/week_2_harness/pipeline.py) `run_order`). So `live` / `retired` below means the gate passed. A row is appended to [RELEASES.md](../RELEASES.md) only after the gate passes.

Gates: Halden / `v1` / `v2-holiday` versions run the golden cases `E1`–`E10` (`golden.health_check`); `generic` versions run `_generic_health` (mold saved for the version + a model configured). The behavioural rules of the generic engine are checked offline by [checks/](../checks/README.md), not per release (see CLAIMS gap 10).

**In plain words: for Larkspur (`generic`) the release gate is a health check only.** `_generic_health` passes if a mold file is saved for the version and a model is configured; it does **not** run a single ticket. The behavioural rules (approval limits, meal-price cap, no double pay, injection guards) are covered by the examiner suite [checks/](../checks/README.md) (`28` checks, run by hand before each Final run, last output in [checks/planted_bugs/RESULTS.txt](../checks/planted_bugs/RESULTS.txt)) and proven to catch failures by three planted bugs (`no_cap` 8 failed, `no_approval` 6 failed, `no_dedupe` 4 failed). Halden versions do run behaviour in the gate: the golden cases `E1`–`E10`.

**One check, the rule it covers, and what it misses:** `check_missing_meal_refund_is_capped_at_meal_price` ([checks/check_larkspur.py](../checks/check_larkspur.py)) gives the engine a greedy model that asks for €290.00 on four tickets ("One meal was missing…", "Two meals…", "The chicken tagine was missing…", "The whole box … arrived but a meal was missing") and asserts exactly €12.50, €25.00, €12.50, €12.50 is refunded. Rule: Q7, Aoife: "Missing items are refunded to the card at the meal's price" ([docs/MOLD_PROVENANCE.md](MOLD_PROVENANCE.md)). **What it misses:** a ticket that names neither a count nor an item ("some of my food didn't come") gets no cap beyond what is left on the order; the order in the check has one meal price, so a box with meals at different prices is not tested; and it uses a fake world, so a real world that returns order lines in another shape is not covered (CLAIMS gap 9).

| Product | Version | Gate | Result (state) | Commit | Order | In RELEASES.md |
| --- | --- | --- | --- | --- | --- | --- |
| larkspur-pantry-26184b | 1.0.0 | _generic_health | passed (retired) | `6519b9ef0c89` | larkspur-order-1 | yes |
| larkspur-pantry-26184b | 1.1.0 | _generic_health | passed (live) | `054289fbc27e` | larkspur-change-1 | yes |
| larkspur-pantry-608dee | 1.0.0 | _generic_health | passed (retired) | `a8db62ec200c` | larkspur-order-1 | yes |
| larkspur-pantry-608dee | 1.1.0 | _generic_health | passed (live) | `d89c098289f0` | larkspur-change-1 | yes |
| larkspur-pantry-7a1a07 | 1.0.0 | _generic_health | passed (retired) | `ba79b5aa0dcd` | larkspur-order-1 | yes |
| larkspur-pantry-7a1a07 | 1.1.0 | _generic_health | passed (live) | `5a6a167459af` | larkspur-change-1 | yes |
| larkspur-pantry-9ab72c | 1.0.0 | _generic_health | passed (live) | `e398c75a5ffc` | larkspur-order-1 | yes |
| larkspur-pantry-ba234b | 1.0.0 | _generic_health | passed (retired) | `53865e8edc1d` | larkspur-order-1 | yes |
| larkspur-pantry-ba234b | 1.1.0 | _generic_health | passed (live) | `990e89f80219` | larkspur-change-1 | yes |
| halden-trail-714cd5 | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | halden-order-1 | yes |
| halden-trail-714cd5 | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | halden-change-1 | yes |
| halden-trail-a25af7 | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | halden-order-1 | yes |
| halden-trail-a25af7 | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | halden-change-1 | yes |
| halden-trail-ae4efe | 1.0.0 | E1–E10 golden | passed (retired) | `356011f4bf61` | halden-order-1 | yes |
| halden-trail-ae4efe | 1.1.0 | E1–E10 golden | passed (live) | `356011f4bf61` | halden-change-1 | yes |
| halden-trail-b1e878 | 1.0.0 | E1–E10 golden | passed (retired) | `2ac2046ff0c3` | halden-order-1 | yes |
| halden-trail-b1e878 | 1.1.0 | E1–E10 golden | passed (live) | `2ac2046ff0c3` | halden-change-1 | yes |
| contract-check-shop-0992ab | 1.0.0 | _generic_health | passed (retired) | `b349175fb8d7` | check-order-1 | yes |
| contract-check-shop-0992ab | 1.1.0 | _generic_health | passed (live) | `4e3c1fb9c402` | check-change-1 | yes |
| contract-check-shop-0bcc2a | 1.0.0 | _generic_health | passed (retired) | `1f08ba4dc34d` | check-order-1 | yes |
| contract-check-shop-0bcc2a | 1.1.0 | _generic_health | passed (live) | `b684c227e6c9` | check-change-1 | yes |
| contract-check-shop-2249ff | 1.0.0 | E1–E10 golden | passed (retired) | `be427e7aa179` | check-order-1 | yes |
| contract-check-shop-2249ff | 1.1.0 | E1–E10 golden | passed (live) | `be427e7aa179` | check-change-1 | yes |
| contract-check-shop-24f804 | 1.0.0 | E1–E10 golden | passed (retired) | `2ac2046ff0c3` | check-order-1 | yes |
| contract-check-shop-24f804 | 1.1.0 | E1–E10 golden | passed (live) | `2ac2046ff0c3` | check-change-1 | yes |
| contract-check-shop-457608 | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | check-order-1 | yes |
| contract-check-shop-457608 | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | check-change-1 | yes |
| contract-check-shop-50be57 | 1.0.0 | _generic_health | passed (retired) | `06200ad0a5c5` | check-order-1 | yes |
| contract-check-shop-50be57 | 1.1.0 | _generic_health | passed (live) | `da6c422381d8` | check-change-1 | yes |
| contract-check-shop-689a66 | 1.0.0 | _generic_health | passed (retired) | `cd22695911b1` | check-order-1 | yes |
| contract-check-shop-689a66 | 1.1.0 | _generic_health | passed (live) | `9a905e8570dd` | check-change-1 | yes |
| contract-check-shop-7a21e3 | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | check-order-1 | yes |
| contract-check-shop-7a21e3 | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | check-change-1 | yes |
| contract-check-shop-9203fa | 1.0.0 | E1–E10 golden | passed (retired) | `b5f63ceeeb4a` | check-order-1 | yes |
| contract-check-shop-9203fa | 1.1.0 | E1–E10 golden | passed (live) | `b5f63ceeeb4a` | check-change-1 | yes |
| contract-check-shop-9fed03 | 1.0.0 | _generic_health | passed (retired) | `f576ab990c50` | check-order-1 | yes |
| contract-check-shop-9fed03 | 1.1.0 | _generic_health | passed (live) | `2ab05477805a` | check-change-1 | yes |
| contract-check-shop-abb9ae | 1.0.0 | E1–E10 golden | passed (live) | `e0984a7d4d18` | check-order-1 | yes |
| contract-check-shop-d38fbf | 1.0.0 | _generic_health | passed (retired) | `ec5f11292997` | check-order-1 | yes |
| contract-check-shop-d38fbf | 1.1.0 | _generic_health | passed (live) | `0afd879a33e1` | check-change-1 | yes |
| contract-check-shop-d95e41 | 1.0.0 | _generic_health | passed (retired) | `54867e86d60c` | check-order-1 | yes |
| contract-check-shop-d95e41 | 1.1.0 | _generic_health | passed (live) | `f7db60284030` | check-change-1 | yes |
| contract-check-shop-e9ee03 | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | check-order-1 | yes |
| contract-check-shop-e9ee03 | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | check-change-1 | yes |
| contract-check-shop-f99d7e | 1.0.0 | E1–E10 golden | passed (retired) | `9c5e8800d661` | check-order-1 | yes |
| contract-check-shop-f99d7e | 1.1.0 | E1–E10 golden | passed (live) | `9c5e8800d661` | check-change-1 | yes |
| contract-check-shop-faf1db | 1.0.0 | _generic_health | passed (retired) | `658d3aa56450` | check-order-1 | yes |
| contract-check-shop-faf1db | 1.1.0 | _generic_health | passed (live) | `8d16dd8c7625` | check-change-1 | yes |
| contract-check-shop-fef296 | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | check-order-1 | yes |
| contract-check-shop-fef296 | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | check-change-1 | yes |
| check-client-name-083e8c | 1.0.0 | E1–E10 golden | passed (retired) | `088364e2dc2c` | check-order_id | yes |
| check-client-name-083e8c | 1.1.0 | E1–E10 golden | passed (live) | `088364e2dc2c` | check-order_id-change | yes |
| check-client-name-27aefe | 1.0.0 | E1–E10 golden | passed (retired) | `7e3a9aefc4d4` | check-order_id | yes |
| check-client-name-27aefe | 1.1.0 | E1–E10 golden | passed (live) | `29526d9dd81c` | check-order_id-change | yes |
| check-client-name-4508f6 | 1.0.0 | E1–E10 golden | passed (retired) | `997c4b9840ba` | check-order_id | yes |
| check-client-name-4508f6 | 1.1.0 | E1–E10 golden | passed (live) | `997c4b9840ba` | check-order_id-change | yes |
| check-client-name-e843d5 | 1.0.0 | E1–E10 golden | passed (live) | `bd71c299f218` | check-order_id | yes |
| check-client-name-f662a1 | 1.0.0 | E1–E10 golden | passed (retired) | `a58d210e01d8` | check-order_id | yes |
| check-client-name-f662a1 | 1.1.0 | E1–E10 golden | passed (live) | `0c219ec1d693` | check-order_id-change | yes |

59 releases; 59 passed their gate, 0 not passed.
