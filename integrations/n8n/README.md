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

The response contains `receipt_id`, `route`, `job_id`, and `issue_codes`. A verifier error,
missing receipt, or upstream HTTP failure yields `needs_attention`. Other responses yield
`queued_for_review`. `job_id` is available when the API persists the extraction in PostgreSQL.
Every prediction currently has `decision: "review"` and requires human review.
