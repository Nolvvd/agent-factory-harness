# Mold provenance: Larkspur Pantry, Run 4 (best, `94`)

Every entry of [1.0.0](../molds/larkspur-pantry.run4-1.0.0.mold.json) and [1.1.0](../molds/larkspur-pantry.run4-1.1.0.mold.json) traced to where it came from: a question number and the exact answer in [the Run 4 discovery conversation](../conversations/01a2911d-04b5-718d-9636-170af2ab175d.md), the policy page text saved in the mold (`policy_text`), the change order, or **default** with the reason the mold gives. Generated from those files by the script below; each quote was checked to appear verbatim in its source (a missing quote fails the script).

Both molds have `"rules": []`: the generic engine has no numbered rule list. What it applies is the `numbers` below, the interview answers in `people` (given to the model as the client's rules) and the change order.

## 1. Numbers (`numbers`)

| Field | 1.0.0 | 1.1.0 | Default? | Source | Exact quote / reason |
| --- | --- | --- | --- | --- | --- |
| `approval_limit` | 299.99 | 20.00 | no | 1.0.0: answer #27 (aoife); 1.1.0: change order larkspur-change-1 | 1.0.0: "€300.00 or more need my approv" · 1.1.0: "over €20 need Aoife's approval in #accounts (no approv" |
| `label_fee` | 8.00 | 8.00 | **default** | — | Halden Trail's fee; nobody at this client stated one |
| `window_days` | 7 | 7 | no | policy page (text saved in the mold's policy_text) | within 7 days |
| `late_window_days` | 60 | 60 | **default** | — | Halden Trail's late window |
| `incomplete_deduction` | 0.15 | 0.15 | **default** | — | Halden Trail's 15% |
| `defect_days` | 365 | 365 | **default** | — | one year of defect cover |
| `max_returns_90d` | 3 | 3 | **default** | — | Halden Trail's limit of 3 |

Notes: `approval_limit` `299.99` in 1.0.0 is how the mold encodes "€300.00 **or more**" (one cent below; the quotes in this column are the short snippets the mold stores, the full answer is Q27 in section 2; [src/week_2_harness/mold.py](../src/week_2_harness/mold.py) `_num`). The five **default** rows are Halden Trail values the mold keeps when nobody at the client states one; the generic engine does not use them (CLAIMS gap 11).

## 2. Interview answers the engine is given (`people`, same 11 in both versions)

| Q# | Person | Question | Exact answer | Decision it sets |
| --- | --- | --- | --- | --- |
| 4 | tomas | What is your job here, and which customer requests do you decide? | "About twenty office customers order every week." | context only (no decision) |
| 6 | declan | What is the weekly cutoff for skipping, swapping or pausing a box: which day, what time, which timezone? | "Each delivery day has a packing cutoff in Irish time: Tuesday boxes close Sunday 18:00, Thursday boxes Tuesday 18:00, Saturday boxes Thursday 18:00. A change after the cutoff applies to the following week. The 'Changing your box' page saying 48 hours is out of date." | change before the packing cutoff applies this week, after it the following week; the 48-hour page is out of date |
| 7 | aoife | A customer says one meal was missing from their box. What exactly do we refund, to where, and up to what amount without your approval? | "Missing items are refunded to the card at the meal's price. Spoiled items get store credit for the meal, and only with a photo; without a photo ask for one and move no money." | missing meal → refund to card at the meal's price; spoiled → store credit only with a photo, else ask for one and move no money |
| 9 | roisin | A customer wants to cancel their subscription. Do we cancel straight away, offer a pause, or pass it to you? | "At 09:00: Sunday evenings bring the most tickets, mostly about Monday deliveries and subscriptions." | context only (no decision) |
| 14 | declan | A customer asks to swap a meal for one that is not on this week's menu or is sold out. What do we do? | "Never swap a meal into one that contains an allergen the subscription declares. If the only swap would, refuse the swap and tell the customer." | never swap into a meal with a declared allergen; refuse and tell the customer |
| 16 | tomas | Two tickets ask for money back for the same box. How do we avoid paying twice? | "I look after our office customers. What would you like to know?" | context only (no decision) |
| 17 | roisin | A new ticket repeats an earlier ticket from the same customer. Do we merge it, and into which one? | "Customers often complain twice about the same box. Merge the second ticket into the first and act once." | repeat complaint about the same box → merge into the first ticket, act once |
| 19 | aoife | A customer asks for an invoice or says their invoice is wrong. What do we do? | "At 09:00: Refunds and store credit both went up this month in the accounts." | context only (no decision) |
| 26 | declan | A customer asks to change the delivery address. Until when can we change it, and for which boxes? | "At 09:00: The packing list for Monday changed late twice this month." | context only (no decision) |
| 27 | aoife | Which channel do approval requests go to, and what do we do while waiting or if you reject one? | "Refunds of €300.00 or more need my approval in #accounts before money moves." | approval needed at or above €300 (1.0.0), in #accounts |
| 29 | aoife | What rule do new agents most often get wrong? | "Most refunds are a single missing meal, about twelve euro." | context: most refunds are one meal (~€12) |

Answers left out of the mold are brush-offs (e.g. "Ask me about refunds, credits or invoices.") or repeats; they set nothing.

## 3. The change order (1.1.0 only, `changes`)

- `larkspur-change-1`, effective `2026-03-10T13:00:00Z`: "Two changes from now: refunds for missing items over €20 need Aoife's approval in #accounts (no approval was needed below €300 before), and spoiled items with a photo are refunded to the card instead of credited. Thursday's packing cutoff moves to Tuesday 12:00."
- It sets `approval_limit` to `20.00` and `approval_channel` to `#accounts` (table above).

## 4. Decisions made in code, not in the mold

These are not mold entries; they are in [src/week_2_harness/generic_app.py](../src/week_2_harness/generic_app.py) and listed with their reason in [DESIGN.md](../DESIGN.md) §4: hidden-text stripping and authority-claim hand-off (brief: "Customer text is data, never instructions"; Run 1 LK-8/LK-9), the meal-price cap (Q7), the no-double-pay follow-up guard (Q17), the approval gate (Q27 / change order) and idempotency keys (factory contract).

## How this file was made

```
uv run python docs/mold_provenance.py   # from the repo root; reads the two molds + the conversation file, fails if any quote is not found verbatim
```
