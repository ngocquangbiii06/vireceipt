# How the README screenshots were captured

Date: 2026-12-05. Data: synthetic only (`scripts/demo_offline.py` PNG `SYNTHETIC_DEMO-r0002.png`, the same image sent with different receipt IDs; the synthetic extractor and the checked-in `examples/threshold.synthetic.json`). No real receipts.

Stack: `VIRECEIPT_REVIEW_PORT=8502 docker compose --profile automation up -d --build --wait`.
Queue populated through the n8n webhook (see `integrations/n8n/README.md`):
`curl -H 'Content-Type: image/png' --data-binary @SYNTHETIC_DEMO-r0002.png 'http://127.0.0.1:5678/webhook/vireceipt-intake?receipt_id=<id>'`
for `r0001`, `r0003`, `r0005`, `r0025` (routed to review) plus `r0002`, `r0010`, `r0020` (auto accepted) and `bad` (needs attention).
Screenshots were taken with Playwright driving Microsoft Edge at a 1280 px wide viewport.

| File | Shows | URL | SHA-256 |
|---|---|---|---|
| `review-queue.png` | Review UI, status `review`, job dropdown open | `http://127.0.0.1:8502` | `181dd3d8bacc125369e41fcad5e104582048b12844331b14ae286ab48e246404` |
| `receipt-detail.png` | Cropped original prediction: `decision_reason`, `schema_valid`, `verification_issues`, `grounding`, `threshold` | `http://127.0.0.1:8502` | `d67aa6a73f287dc86ff26fd508fa8fbd4b32cafa30913a1a34903da9c5844f59` |
| `api-docs.png` | FastAPI Swagger page | `http://127.0.0.1:8000/docs` | `d67b4d4d3c7cf93eca10c68adc80cd0e54a647191479ae756a9281d62b44e5dc` |

Every demo receipt had no verifier issues, so `verification_issues` is empty in the detail shot.
The n8n canvas was not captured because n8n asks for an owner account on first open.
