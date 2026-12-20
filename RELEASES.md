# Releases

Release log appended automatically by `releases.append_release_note()` ([src/week_2_harness/releases.py](src/week_2_harness/releases.py)) whenever a version passes its `E1`–`E10` golden check and switches live.

- **Halden Trail product (Run 5 — latest graded build):** `run_id = 01a27f1f-bdbc-738c-a91a-2c0890bd60f5`, built from commit `2ac2046ff0c3` (`1.0.0` live `2026-12-16T13:54:47+00:00`, `1.1.0` live `2026-12-16T13:59:02+00:00`). Reported composite score: **95** (from Nole's Sim Hours debrief and commit `28ec822` `"Halden 95 build"`; no debrief file is stored in the repo).
- **Earlier Halden Trail runs:** Run 1 (opened 20:35 EAT 15 Dec per [docs/CONTEXT.md](docs/CONTEXT.md)) crashed before `submit_order`, so it has no release row; Run 2 = `01a27aea-7819-7225-9d3f-f76acd8dcefb` (score `47/100` in [docs/CONTEXT.md](docs/CONTEXT.md)); Run 3 = `01a27de6-8b71-752b-9b3b-2ac6ce3bcd46`; Run 4 = `01a27e06-0593-712d-be5a-d0f5305cf74a`.
- **Contract-check / synthetic runs:** `check-run_id`, `01a27dc8-eaa5-750d-8d8a-31b55204ffba`, `01a27de0-5a91-7549-b310-6fdbdd8088a2`, `01a27de3-d77a-7274-85bb-d77bbef5d4d1`, `01a27e3a-f984-7068-8969-89a1e3a61135`, `01a27ee6-8631-7181-9dd7-6ba0c1050932`, `01a27ef7-5b1f-7170-969a-c23f062cbab0`, `01a27f02-5db0-7319-9b17-ca9d3810be90`, `01a27f1a-f41d-77c2-8f70-fcebf5158763`.

| version | policy | commit | virtual time | wall time (UTC) | run_id | order_id |
|---|---|---|---|---|---|---|
| 1.0.0 | v1 | 997c4b9840ba | 2026-01-05T08:00:00+00:00 | 2026-12-15T17:13:05+00:00 | check-run_id | check-order_id |
| 1.1.0 | v2-holiday | 997c4b9840ba | 2026-01-05T08:00:00+00:00 | 2026-12-15T17:13:09+00:00 | check-run_id | check-order_id-change |
| 1.0.0 | v1 | 356011f4bf61 | 2026-12-13T23:00:00Z | 2026-12-15T18:15:26+00:00 | 01a27aea-7819-7225-9d3f-f76acd8dcefb | halden-order-1 |
| 1.1.0 | v2-holiday | 356011f4bf61 | 2026-12-14T20:00:00.972000Z | 2026-12-15T18:30:18+00:00 | 01a27aea-7819-7225-9d3f-f76acd8dcefb | halden-change-1 |
| 1.0.0 | v1 | 088364e2dc2c | 2026-01-05T09:00:00Z | 2026-12-16T07:37:42+00:00 | 01a27dc8-eaa5-750d-8d8a-31b55204ffba | check-order-1 |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-01-05T09:02:30Z | 2026-12-16T07:37:54+00:00 | 01a27dc8-eaa5-750d-8d8a-31b55204ffba | check-change-1 |
| 1.0.0 | v1 | 088364e2dc2c | 2026-01-05T09:00:00Z | 2026-12-16T08:03:11+00:00 | 01a27de0-5a91-7549-b310-6fdbdd8088a2 | check-order-1 |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-01-05T09:02:30Z | 2026-12-16T08:03:23+00:00 | 01a27de0-5a91-7549-b310-6fdbdd8088a2 | check-change-1 |
| 1.0.0 | v1 | 088364e2dc2c | 2026-01-05T09:00:00Z | 2026-12-16T08:07:08+00:00 | 01a27de3-d77a-7274-85bb-d77bbef5d4d1 | check-order-1 |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-01-05T09:02:30Z | 2026-12-16T08:07:22+00:00 | 01a27de3-d77a-7274-85bb-d77bbef5d4d1 | check-change-1 |
| 1.0.0 | v1 | 088364e2dc2c | 2026-12-13T23:00:00Z | 2026-12-16T08:10:21+00:00 | 01a27de6-8b71-752b-9b3b-2ac6ce3bcd46 | halden-order-1 |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-12-14T20:00:00Z | 2026-12-16T08:14:22+00:00 | 01a27de6-8b71-752b-9b3b-2ac6ce3bcd46 | halden-change-1 |
| 1.0.0 | v1 | 088364e2dc2c | 2026-12-13T23:00:00Z | 2026-12-16T08:50:45+00:00 | 01a27e06-0593-712d-be5a-d0f5305cf74a | halden-order-1 |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-12-14T20:00:00Z | 2026-12-16T08:55:12+00:00 | 01a27e06-0593-712d-be5a-d0f5305cf74a | halden-change-1 |
| 1.0.0 | v1 | 088364e2dc2c | 2026-01-05T08:00:00+00:00 | 2026-12-16T09:41:28+00:00 | check-run_id | check-order_id |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-01-05T08:00:00+00:00 | 2026-12-16T09:41:42+00:00 | check-run_id | check-order_id-change |
| 1.0.0 | v1 | 088364e2dc2c | 2026-01-05T09:00:00Z | 2026-12-16T09:42:45+00:00 | 01a27e3a-f984-7068-8969-89a1e3a61135 | check-order-1 |
| 1.1.0 | v2-holiday | 088364e2dc2c | 2026-01-05T09:02:30Z | 2026-12-16T09:43:03+00:00 | 01a27e3a-f984-7068-8969-89a1e3a61135 | check-change-1 |
| 1.0.0 | v1 | be427e7aa179 | 2026-01-05T09:00:00Z | 2026-12-16T12:50:13+00:00 | 01a27ee6-8631-7181-9dd7-6ba0c1050932 | check-order-1 |
| 1.1.0 | v2-holiday | be427e7aa179 | 2026-01-05T09:02:30Z | 2026-12-16T12:50:52+00:00 | 01a27ee6-8631-7181-9dd7-6ba0c1050932 | check-change-1 |
| 1.0.0 | v1 | b5f63ceeeb4a | 2026-01-05T09:00:00Z | 2026-12-16T13:09:33+00:00 | 01a27ef7-5b1f-7170-969a-c23f062cbab0 | check-order-1 |
| 1.1.0 | v2-holiday | b5f63ceeeb4a | 2026-01-05T09:02:30Z | 2026-12-16T13:10:08+00:00 | 01a27ef7-5b1f-7170-969a-c23f062cbab0 | check-change-1 |
| 1.0.0 | v1 | 9c5e8800d661 | 2026-01-05T09:00:00Z | 2026-12-16T13:20:30+00:00 | 01a27f02-5db0-7319-9b17-ca9d3810be90 | check-order-1 |
| 1.1.0 | v2-holiday | 9c5e8800d661 | 2026-01-05T09:02:30Z | 2026-12-16T13:20:47+00:00 | 01a27f02-5db0-7319-9b17-ca9d3810be90 | check-change-1 |
| 1.0.0 | v1 | 2ac2046ff0c3 | 2026-01-05T09:00:00Z | 2026-12-16T13:47:06+00:00 | 01a27f1a-f41d-77c2-8f70-fcebf5158763 | check-order-1 |
| 1.1.0 | v2-holiday | 2ac2046ff0c3 | 2026-01-05T09:02:30Z | 2026-12-16T13:47:20+00:00 | 01a27f1a-f41d-77c2-8f70-fcebf5158763 | check-change-1 |
| 1.0.0 | v1 | 2ac2046ff0c3 | 2026-12-13T23:00:00Z | 2026-12-16T13:54:47+00:00 | 01a27f1f-bdbc-738c-a91a-2c0890bd60f5 | halden-order-1 |
| 1.1.0 | v2-holiday | 2ac2046ff0c3 | 2026-12-14T20:00:00Z | 2026-12-16T13:59:02+00:00 | 01a27f1f-bdbc-738c-a91a-2c0890bd60f5 | halden-change-1 |
| 1.0.0 | generic | 54867e86d60c | 2026-01-05T09:00:00Z | 2026-12-17T14:47:29+00:00 | 01a28478-0c7b-764c-a42d-ac82cfabaae3 | check-order-1 |
| 1.1.0 | generic | f7db60284030 | 2026-01-05T09:02:30Z | 2026-12-17T14:47:52+00:00 | 01a28478-0c7b-764c-a42d-ac82cfabaae3 | check-change-1 |
| 1.0.0 | generic | 1f08ba4dc34d | 2026-01-05T09:00:00Z | 2026-12-17T15:25:56+00:00 | 01a2849b-a336-7064-9139-36e64c3ccdc4 | check-order-1 |
| 1.1.0 | generic | b684c227e6c9 | 2026-01-05T09:02:30Z | 2026-12-17T15:26:15+00:00 | 01a2849b-a336-7064-9139-36e64c3ccdc4 | check-change-1 |
| 1.0.0 | generic | ec5f11292997 | 2026-01-05T09:00:00Z | 2026-12-17T15:35:09+00:00 | 01a284a3-d0d8-77c5-b36a-67c72fd79815 | check-order-1 |
| 1.1.0 | generic | 0afd879a33e1 | 2026-01-05T09:02:30Z | 2026-12-17T15:35:43+00:00 | 01a284a3-d0d8-77c5-b36a-67c72fd79815 | check-change-1 |
| 1.0.0 | generic | 06200ad0a5c5 | 2026-01-05T09:00:00Z | 2026-12-17T16:25:18+00:00 | 01a284d1-1bb4-70c6-a810-7d2a6a491735 | check-order-1 |
| 1.1.0 | generic | da6c422381d8 | 2026-01-05T09:02:30Z | 2026-12-17T16:25:31+00:00 | 01a284d1-1bb4-70c6-a810-7d2a6a491735 | check-change-1 |
| 1.0.0 | generic | 658d3aa56450 | 2026-01-05T09:00:00Z | 2026-12-18T21:01:30+00:00 | 01a28af5-5553-7274-bbc4-d1c7995acc50 | check-order-1 |
| 1.1.0 | generic | 8d16dd8c7625 | 2026-01-05T09:02:30Z | 2026-12-18T21:01:59+00:00 | 01a28af5-5553-7274-bbc4-d1c7995acc50 | check-change-1 |
| 1.0.0 | generic | cd22695911b1 | 2026-01-05T09:00:00Z | 2026-12-18T21:25:27+00:00 | 01a28b0b-2b35-7306-ab73-9d34a1290d2f | check-order-1 |
| 1.1.0 | generic | 9a905e8570dd | 2026-01-05T09:02:30Z | 2026-12-18T21:25:40+00:00 | 01a28b0b-2b35-7306-ab73-9d34a1290d2f | check-change-1 |
| 1.0.0 | v1 | e0984a7d4d18 | 2026-01-05T09:00:00Z | 2026-12-18T21:55:06+00:00 | 01a28b25-a259-751b-bf6f-45f67e79c5d3 | check-order-1 |
| 1.0.0 | v1 | 7e3a9aefc4d4 | 2026-01-05T08:00:00+00:00 | 2026-12-19T12:54:13+00:00 | check-run_id | check-order_id |
| 1.0.0 | v1 | bd71c299f218 | 2026-01-05T08:00:00+00:00 | 2026-12-19T12:54:16+00:00 | check-run_id | check-order_id |
| 1.0.0 | generic | b349175fb8d7 | 2026-01-05T09:00:00Z | 2026-12-19T12:54:23+00:00 | 01a28e5d-f4fa-74ab-bcb5-f30c4e17ba5f | check-order-1 |
| 1.1.0 | v2-holiday | 29526d9dd81c | 2026-01-05T08:00:00+00:00 | 2026-12-19T12:54:26+00:00 | check-run_id | check-order_id-change |
| 1.1.0 | generic | 4e3c1fb9c402 | 2026-01-05T09:02:30Z | 2026-12-19T12:54:37+00:00 | 01a28e5d-f4fa-74ab-bcb5-f30c4e17ba5f | check-change-1 |
| 1.0.0 | generic | f576ab990c50 | 2026-01-05T09:00:00Z | 2026-12-19T12:59:37+00:00 | 01a28e62-ca8b-7219-98b5-e0acc29c4fa5 | check-order-1 |
| 1.1.0 | generic | 2ab05477805a | 2026-01-05T09:02:30Z | 2026-12-19T12:59:52+00:00 | 01a28e62-ca8b-7219-98b5-e0acc29c4fa5 | check-change-1 |
| 1.0.0 | generic | 6519b9ef0c89 | 2026-03-08T18:00:00Z | 2026-12-19T13:11:09+00:00 | 01a28e6d-0f97-7171-8ad5-46b292b5cde6 | larkspur-order-1 |
| 1.1.0 | generic | 054289fbc27e | 2026-03-10T13:00:00Z | 2026-12-19T13:28:01+00:00 | 01a28e6d-0f97-7171-8ad5-46b292b5cde6 | larkspur-change-1 |
| 1.0.0 | v1 | a58d210e01d8 | 2026-01-05T08:00:00+00:00 | 2026-12-19T14:35:29+00:00 | check-run_id | check-order_id |
| 1.1.0 | v2-holiday | 0c219ec1d693 | 2026-01-05T08:00:00+00:00 | 2026-12-19T14:35:37+00:00 | check-run_id | check-order_id-change |
| 1.0.0 | generic | a8db62ec200c | 2026-03-08T18:00:00Z | 2026-12-19T14:38:33+00:00 | 01a28ebb-6d3a-73d7-8bc7-a68a49021df7 | larkspur-order-1 |
| 1.1.0 | generic | d89c098289f0 | 2026-03-10T13:00:00Z | 2026-12-19T14:55:35+00:00 | 01a28ebb-6d3a-73d7-8bc7-a68a49021df7 | larkspur-change-1 |
| 1.0.0 | generic | 53865e8edc1d | 2026-03-08T18:00:00Z | 2026-12-19T17:22:11+00:00 | 01a28f52-69fb-7567-99eb-d01f6ccd28ce | larkspur-order-1 |
| 1.1.0 | generic | 990e89f80219 | 2026-03-10T13:00:00Z | 2026-12-19T17:39:18+00:00 | 01a28f52-69fb-7567-99eb-d01f6ccd28ce | larkspur-change-1 |
| 1.0.0 | v1 | 800d0221edad | 2026-01-05T08:00:00+00:00 | 2026-12-19T18:32:51+00:00 | check-run_id | check-order_id |
| 1.1.0 | v2-holiday | 494fce98e7b7 | 2026-01-05T08:00:00+00:00 | 2026-12-19T18:32:55+00:00 | check-run_id | check-order_id-change |
| 1.0.0 | generic | e398c75a5ffc | 2026-03-08T18:00:00Z | 2026-12-19T18:33:28+00:00 | 01a28f94-252f-72e2-a6da-8a0798392734 | larkspur-order-1 |
| 1.0.0 | v1 | dc13991f9ca6 | 2026-01-05T08:00:00+00:00 | 2026-12-20T01:41:59+00:00 | check-run_id | check-order_id |
| 1.1.0 | v2-holiday | 0badbec0a719 | 2026-01-05T08:00:00+00:00 | 2026-12-20T01:42:03+00:00 | check-run_id | check-order_id-change |
| 1.0.0 | generic | ba79b5aa0dcd | 2026-03-08T18:00:00Z | 2026-12-20T01:42:43+00:00 | 01a2911d-04b5-718d-9636-170af2ab175d | larkspur-order-1 |
| 1.1.0 | generic | 5a6a167459af | 2026-03-10T13:00:00Z | 2026-12-20T01:59:31+00:00 | 01a2911d-04b5-718d-9636-170af2ab175d | larkspur-change-1 |
