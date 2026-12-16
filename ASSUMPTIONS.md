# Assumptions (refund desk ↔ Sim Hours world)

Status after reading `docs/factory-contract.md` and `docs/halden-preview.md` (15 Dec 2026):
**CONFIRMED** = the guide says so; **FIXED** = it said otherwise, and the code now follows it;
**STILL OPEN** = check against the live world (the Phase 1 discovery files in
`data/discovery/<run_id>/` will show the real tool schemas, people's answers and policy page).
These feed CLAIMS.md later.

1. FIXED: tool names are exact (no dotted aliases). Money is integer US cents. The ticket message is the top-level `text` of `helpdesk_get_ticket`. Order lines carry `paid`, `list_price`, kit parts, `final_sale`, `refunded`, `remaining`; the order carries `gift` and `dispute_open`. `helpdesk_customer_returns` takes `customer, days`. `payments_find_orders` takes a customer id or email. STILL OPEN: the exact argument names of each tool (e.g. `line_id`, `amount`, `subject`). The client now reads each tool's JSON Schema from tools/list, renames our argument to the world's name, and logs any name it can't match. Check the log after the first run.
2. FIXED: `approval.decided` and `refund.settled` arrive as signed webhooks at our `release.webhook_url` (`/webhooks/<product_id>`), signed with `world.webhook_secret`, body `{type, timestamp, data}`; approval data is `{approval_id, subject, amount, decision, by}`. We match on `approval_id` (returned by `teamchat_request_approval`), or the ticket id in the subject. Deduped on webhook-id and on approval/refund ids.
3. CONFIRMED: status names are exactly `waiting_on_customer`, `with_person`, `solved`.
4. CONFIRMED (brief): while approval is pending, there's only an internal note and no customer reply.
5. STILL OPEN: the day 31–60 exchange-or-credit offer moves no money. We reply, set `waiting_on_customer`, and nothing yet handles the customer's choice.
6. CONFIRMED: a failed delivery is not stored, so Sim Hours' one retry (same request_id) can finish it. Idempotency keys stop a second payment. Also FIXED: a re-delivery of the same ticket under a NEW request_id (the end-of-run sample) acts once (`ticket_outcomes` table).
7. CONFIRMED: `factory_token` for discovery, practice services and release calls; `app_token` for live services in Phase 2.
8. STILL OPEN: a ticket follows the policy in force when it was OPENED (brief: "Tickets opened after the change follow it"). Open time = the ticket's `created_at`/`opened_at`, else the delivery's virtual_now.
9. CONFIRMED (guide): the change order is the holiday change (45 days for Nov 15–Dec 31 deliveries, +10% on late credit, $150 limit) → 1.1.0 with POLICY_V2. We still don't parse the change order's text.
10. STILL OPEN: an exchange-or-credit OFFER above the approval limit is sent without approval, since no money moves until the customer accepts. Ask Tomás.
11. FIXED: `mark_build_complete` / `report_change_live` are factory tools on `world.mcp_url`. Release: `product_id` (always set), `version`, `repo_url`, `commit_sha`, `webhook_url = PUBLIC_URL/webhooks/<product_id>`, `endpoints = {"health": PUBLIC_URL/health}` (only when PUBLIC_URL is https). `order_status.release` is the version STRING.
12. CONFIRMED: a version goes live in our harness before Sim Hours is told; if telling fails after the retries, the order stays live with a note.
13. FIXED: dates. The shop runs on US Eastern time, so "day N" counts calendar dates in America/New_York, from virtual_now (never the wall clock).
14. FIXED: during Check contract, `world.mcp_url` is synthetic. With a non-https world we make no world calls: deliveries answer "handled, no action" and the pipeline skips discovery and mark_build_complete.
15. STILL OPEN: R5's original shipping fee isn't an order line, and `payments_refund` refunds ONE line. We try a refund on line "shipping" and, if the world refuses it, carry on (logged). Ask Tomás (a discovery question does).
16. STILL OPEN: `payments_label` meaning. We create one label per return: `free=True` for Halden's error, else `free=False` (the $8 fee is already deducted from the amount).
17. FIXED: the help desk has a short 503 outage. World calls retry up to 5 times (0.5, 1, 2, 4, 8 s), including world errors that say "unavailable".
18. STILL OPEN: the policy page is read in Phase 1 and its numbers checked against POLICY_V1 (30/60 days, $8, $250, 15%, 1 year). A mismatch is flagged loudly in the order note and the log, but not applied automatically.

## Judgment calls after the run-4 review (16 Dec)
- Late-return credit above the approval limit (e.g. TK-121, $167.20 under V2) is only OFFERED (credit or exchange, waiting on the customer); approval is requested when a credit is actually issued. Matches the brief's E3-after-change example.
- Damaged on arrival is treated like a defect (brief E4): replacement first with a free label; if declined or out of stock, item + original shipping refunded, no $8 fee.
- Return days are counted from delivery (day 0) to the day the ticket was OPENED, in US Eastern time.
- R6 with the label fee (TK-119: paid $150, $50 already refunded): we compute $150 - $8 = $142, then cap at the $100 still on the line, giving $100. One reviewer argued for $92 (fee taken after the cap). Changed to $92: R6 caps the item amount first, then the label fee is deducted, so the fee never disappears (judgment call; one line in decide.py to revert).
