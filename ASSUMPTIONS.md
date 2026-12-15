# Assumptions (refund desk ↔ Sim Hours world)

These were guessed before the world was published. Each needs checking; they will feed CLAIMS.md.

1. Tool argument names and result shapes (ticket fields, order fields `delivered_on`, `lines`, `price_paid`, returns `count`) are guessed; dotted names like `helpdesk.get_ticket` are also accepted. Check against live world (`tools/list`).
2. `approval.decided` payload has `event_id`, `approval_key`, `decision` ("approved"/"rejected"); `approved: true` and lookup by `ticket_id` are also accepted. Check against live world.
5. The day 31–60 exchange-or-credit offer moves no money: we reply, set `waiting_on_customer`, and nothing yet handles the customer's choice. Check against live world (which event carries the reply).
6. If a world call fails mid-delivery, the delivery is not stored, so Sim Hours may resend it; idempotency keys stop a second payment. Check against live world (retry behaviour of deliveries).
7. Product calls to the world use `app_token`; `factory_token` is assumed to be for build-time only. Check against live world.
