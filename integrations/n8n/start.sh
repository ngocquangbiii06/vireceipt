#!/bin/sh
set -eu

marker="$HOME/.n8n/vireceipt-intake.initialized"
if [ ! -f "$marker" ]; then
    workflow="$(dirname "$0")/receipt-intake.workflow.json"
    workflow_id=$(node -p 'JSON.parse(require("node:fs").readFileSync(process.argv[1], "utf8")).id' "$workflow")
    n8n import:workflow --input="$workflow"
    n8n publish:workflow --id="$workflow_id"
    mkdir -p "$(dirname "$marker")"
    touch "$marker"
fi

exec n8n start
