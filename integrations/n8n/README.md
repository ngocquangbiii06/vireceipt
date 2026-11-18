# ViReceipt intake in n8n

1. Import [`receipt-intake.workflow.json`](receipt-intake.workflow.json) into n8n.
2. Set `VIRECEIPT_API_URL` in the n8n process environment to the base URL of a running
   [ViReceipt API](../../README.md#local-extraction-api), without a trailing slash. The API
   must be reachable from n8n. The n8n instance must allow `$env` access in expressions.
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
