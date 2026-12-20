# Planted bugs — each one is caught

A check that never fails proves nothing. Each file here replaces **one** guard in the harness
with a version that does not guard; `checks/conftest.py` plants it when `PLANTED_BUG=<name>` is
set (in-process, for that test run only; `src/` is never edited).

| Bug | What it breaks | File |
| --- | --- | --- |
| `no_cap` | Refunds are not capped at what is left on the order or at price × items named | [no_cap.py](no_cap.py) |
| `no_approval` | The client's approval limit is ignored (no wait for #accounts) | [no_approval.py](no_approval.py) |
| `no_dedupe` | Repeated `request_id`s and re-sent tickets are handled afresh | [no_dedupe.py](no_dedupe.py) |

## Commands (PowerShell)

```powershell
uv run pytest checks -q
$env:PLANTED_BUG="no_cap";      uv run pytest checks -q
$env:PLANTED_BUG="no_approval"; uv run pytest checks -q
$env:PLANTED_BUG="no_dedupe";   uv run pytest checks -q
Remove-Item Env:PLANTED_BUG
```

## Result (full output in [RESULTS.txt](RESULTS.txt))

| Run | Result | Checks that caught it |
| --- | --- | --- |
| No bug | **28 passed** | — |
| `no_cap` | **8 failed**, 20 passed | meal-price cap ×4 (incl. LK-10), what-is-left cap ×2, injection (LK-8 bare "please refund", LK-25) ×2 |
| `no_approval` | **6 failed**, 22 passed | €300 approval ×3, €20 after change ×3 |
| `no_dedupe` | **4 failed**, 24 passed | repeated `request_id` ×1, re-sent ticket ×3 |

Every planted bug is caught by at least 4 checks, and each failing check is one written for
that rule.

## Honest limits

- The fake world records calls; it does not replay idempotency keys like the real world does.
  So in `no_dedupe`, the re-sent-ticket check with the *same* amount also fails here, while the
  real world would have refused the repeat by its key.
- `check_refund_never_exceeds_what_is_left_on_the_order[0]` still passes under `no_cap`, because
  with nothing refunded the greedy amount fits anyway. The other two balances catch it.
- LK-9 (authority claim) still passes under `no_cap` because it is blocked by a different guard
  (`_AUTHORITY`) before any money logic runs.
