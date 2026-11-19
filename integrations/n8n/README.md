# ViReceipt intake in n8n

## Compose demo

From the repository root, start the synthetic demo with the production webhook already published.

```bash
docker compose --profile automation up
```

n8n imports and publishes the workflow on first start and keeps it in the `n8n-data` volume
across restarts. The workflow calls the internal API with the checked-in
`SYNTHETIC_DEMO` threshold. With the default profile, the published API runs without a
threshold. Set `VIRECEIPT_API_PORT` before starting Compose if port 8000 is in use. If you
change `VIRECEIPT_N8N_PORT` from 5678, use that port in the webhook URLs below.

Generate the PNG with `uv run python scripts/demo_offline.py --out runs/synthetic-demo`
if you have yet to run the offline demo. Send the same PNG with different receipt IDs to
see all three routes and review the queued receipt.

1. Send `r0002` to exercise `auto_accepted`.

   ```bash
   curl -H 'Content-Type: image/png' --data-binary @runs/synthetic-demo/SYNTHETIC_DEMO-r0002.png \
     'http://127.0.0.1:5678/webhook/vireceipt-intake?receipt_id=r0002'
   ```

2. Send `r0001` to exercise `queued_for_review`.

   ```bash
   curl -H 'Content-Type: image/png' --data-binary @runs/synthetic-demo/SYNTHETIC_DEMO-r0002.png \
     'http://127.0.0.1:5678/webhook/vireceipt-intake?receipt_id=r0001'
   ```

3. Send `bad` to exercise `needs_attention`.

   ```bash
   curl -H 'Content-Type: image/png' --data-binary @runs/synthetic-demo/SYNTHETIC_DEMO-r0002.png \
     'http://127.0.0.1:5678/webhook/vireceipt-intake?receipt_id=bad'
   ```

4. Open <http://127.0.0.1:8501>, select the `review` status, and choose the `job_id` from step 2.
   Edit the receipt JSON, enter a `store_id` such as `demo`, select `own` as the source, and save the
   correction. If you set `VIRECEIPT_REVIEW_PORT`, use that port in the URL.

With the `automation` stack running, check all three routes from the repository root:

```bash
python scripts/compose_smoke.py --n8n-url http://127.0.0.1:5678
```

Use your configured n8n port in the URL. The command generates its own PNG and prints one JSON
line with the results by receipt ID. The `automation-smoke` CI job runs this check alongside the
public API smoke test.

## Manual setup

1. Import [`receipt-intake.workflow.json`](receipt-intake.workflow.json) into n8n.
2. Set `VIRECEIPT_API_URL` in the n8n process environment to the base URL of a running
   [ViReceipt API](../../README.md#local-extraction-api), without a trailing slash. The API
   must be reachable from n8n. Set `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` so the HTTP Request
   node can read `$env.VIRECEIPT_API_URL` in its URL expression. The Compose demo sets this
   variable on its loopback-only n8n service.
3. Open **Receipt webhook**, click **Listen for test event**, and use its displayed Test URL.
   To use the Production URL, publish or activate the workflow first.

Send the PNG or JPEG as the raw request body, with its matching content type and a
`receipt_id` query parameter in `r0001` format. For example, using the test webhook on a local
n8n instance:

```bash
curl -H 'Content-Type: image/png' --data-binary @receipt.png \
  'http://localhost:5678/webhook-test/vireceipt-intake?receipt_id=r0001'
```

The response contains `receipt_id`, `route`, `job_id`, `issue_codes`, and `decision_reason`.
The workflow checks these routes in order.

1. `needs_attention` for an upstream HTTP status other than 200, a missing receipt, or a verifier error.
2. `auto_accepted` when the API returns `decision: "accept"`. This requires configuring
   `VIRECEIPT_THRESHOLD_REPORT` on the API with a report containing a selected threshold.
3. `queued_for_review` for the remaining responses.

`decision_reason` is `null` when the API omits it. `job_id` is available when the API persists
the extraction in PostgreSQL.
