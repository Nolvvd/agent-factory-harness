# Assumptions (refund desk ↔ Sim Hours world)

These were guessed before the world was published. Each needs checking; they will feed CLAIMS.md.

1. Tool argument names and result shapes (ticket fields, order fields `delivered_on`, `lines`, `price_paid`, returns `count`) are guessed; dotted names like `helpdesk.get_ticket` are also accepted. Check against live world (`tools/list`).
2. `approval.decided` payload has `event_id`, `approval_key`, `decision` ("approved"/"rejected"); `approved: true` and lookup by `ticket_id` are also accepted. Check against live world.
5. The day 31–60 exchange-or-credit offer moves no money: we reply, set `waiting_on_customer`, and nothing yet handles the customer's choice. Check against live world (which event carries the reply).
6. If a world call fails mid-delivery, the delivery is not stored, so Sim Hours may resend it; idempotency keys stop a second payment. Check against live world (retry behaviour of deliveries).
7. Product calls to the world use `app_token`; `factory_token` is assumed to be for build-time only. Check against live world.
8. A ticket follows the policy in force when it was OPENED (brief: "Tickets opened after the change follow it"). Open time = ticket `created_at`/`opened_at`; if neither exists, the delivery's virtual_now. Check against live world (ticket field name).
9. A change order is NOT read for its content: change #1 → version 1.1.0 with the holiday policy (POLICY_V2), the only change the brief describes. Another change has no known policy, so that order fails. Check against live world.
10. An exchange-or-credit OFFER above the approval limit is sent without waiting for approval, because no money moves until the customer accepts. Check with brief/tutors.
11. The world URL in the order also serves `mark_build_complete` / `report_change_live` (factory_token). Release `endpoints.mcp` comes from PUBLIC_URL in .env (your ngrok https URL) and is left out if PUBLIC_URL isn't set. Check against live world.
12. A version goes live (in our harness) before we tell Sim Hours. If that call fails after 3 retries, the order stays `live` with a note, and the call is not retried later.
