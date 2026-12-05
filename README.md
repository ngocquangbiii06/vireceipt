<div align="center">

# ViReceipt

**Vietnamese receipt extraction that checks its own output and says when it is not sure.**

**Python · FastAPI · PostgreSQL · Docker Compose · n8n · Streamlit · PaddleOCR · JSON Schema**

[See it](#see-it-in-action) · [Design](#system-design) · [Quick start](#quick-start) · [Evaluation](#evaluation-protocol) · [API overhead](#measure-api-overhead) · [Roadmap](#roadmap) · [License](#license)

</div>

## From a crumpled receipt photo to a record a person has checked

A phone photo of a Vietnamese shop receipt is easy for a person to read and awkward for software. A model that reads it can still be wrong, and a wrong total that nobody notices is worse than no answer.

ViReceipt reads a phone photo of a Vietnamese retail receipt and returns structured JSON
(seller, date, line items, subtotal, discount, VAT, total). The verifier checks the schema,
arithmetic and dates, and checks grounding when OCR text is available. By default there is no
threshold, so every prediction goes to `review` with reason `no_threshold`. With a configured
threshold report, predictions that meet the threshold and pass verification can be marked `accept`.
Human corrections are saved separately from the original prediction. Real-receipt accuracy is not
measured yet, and the demo runs on synthetic data only.

> **Status: extraction pipeline implemented; synthetic API overhead measured.** The schema,
> labeling tools, evaluation harness and a configurable VLM API adapter exist. Real-receipt
> accuracy and model performance remain unmeasured. Future benchmark numbers will come
> from reports in `results/`, with the commit, model version and sample count.

## See it in action

<table>
  <tr><th>Human review queue</th><th>Verifier output on a queued receipt</th><th>API docs (Swagger)</th></tr>
  <tr>
    <td><img src="docs/assets/app/review-queue.png" width="260" alt="Streamlit review UI with the status filter set to review and a dropdown listing five queued synthetic receipts by job ID" /></td>
    <td><img src="docs/assets/app/receipt-detail.png" width="260" alt="Original prediction JSON for a queued synthetic receipt showing confidence 0.5, decision review, decision_reason below_threshold, schema_valid true, empty verification_issues and grounding not checked" /></td>
    <td><img src="docs/assets/app/api-docs.png" width="260" alt="FastAPI Swagger page listing POST /v1/extract, GET /v1/requests, the detail and image routes, PUT correction, GET metrics and healthz" /></td>
  </tr>
</table>

<p align="center"><sub>Captured 2026-12-05 from the local `docker compose --profile automation` stack, synthetic demo data only.
The queue shows receipts routed by the synthetic threshold; none of this measures real-receipt accuracy.
<a href="docs/assets/app/README.md">How these were captured</a>.</sub></p>

## System design

```mermaid
flowchart LR
    P[Receipt photo] --> N[n8n webhook<br/>receipt-intake workflow]
    N --> E["POST /v1/extract<br/>(FastAPI)"]
    E --> X["Extractor<br/>OCR + LLM or VLM API"]
    X --> V["Verifier<br/>schema, arithmetic, date, grounding"]
    V --> D{Decision<br/>threshold + checks}
    D -->|accept| A[auto_accepted]
    D -->|review| Q[(PostgreSQL<br/>review queue)]
    E --> Q
    Q --> R[Streamlit review UI]
    R -->|"PUT /v1/requests/{id}/correction"| Q
    Q --> M["GET /v1/metrics"]
```

The extractor only proposes a receipt. The verifier and the decision step, which are
deterministic code, decide whether it is accepted or queued, and by default everything is queued.
Original predictions and human corrections are stored separately, so a correction never
overwrites the model output. The demo compose stack uses a synthetic extractor; the OCR + LLM and
VLM API adapters are implemented but unmeasured.

## Quick start

All demo data is synthetic. Sync the environment, run the offline demo, then optionally start the
Docker stack (API docs at `http://127.0.0.1:8000/docs`). Details are in
[Try it in 1 minute](#try-it-in-1-minute) and the developer [Quickstart](#quickstart).

```bash
uv sync --locked --inexact --group api --group storage --group label
uv run python scripts/demo_offline.py --out runs/synthetic-demo
docker compose up
```

## Why this project

Reading receipts is not new (see the MC-OCR 2021 challenge). What this project adds:

1. **Measured abstention.** The goal is to measure the share of receipts automatically accepted
   and the accuracy of those final decisions. The threshold is chosen on `val`, and the full
   decision pipeline is evaluated on `test`.
2. **A real-world test set.** The plan is to photograph 100+ receipts, split them by store,
   and freeze the test split for a **single** final run.
3. **Cost and latency next to accuracy.** A fine-tuned ~2B vision-language model is compared
   with an OCR + LLM pipeline and a commercial VLM API on accuracy, cost per receipt and latency.
4. **A closed loop.** The review UI saves corrections separately from the original predictions.
   A future training workflow will curate those corrections.

## Try it in 1 minute

With a synced Python environment (see [Quickstart](#quickstart)), choose a new output directory
and run the offline demo:

```bash
uv run python scripts/demo_offline.py --out runs/synthetic-demo
```

The demo generates PNGs and evaluates a synthetic validation batch with fixed confidence scores
and deliberate total errors. It uses `vireceipt-threshold` to select a threshold at the printed
accuracy target, then applies that threshold to a separate batch in `new/`. The table shows
which receipts are accepted or sent to review and why. Look for the
`SYNTHETIC_DEMO-threshold.json` report in the output directory. All confidence scores come
from the synthetic demo.

To try the same synthetic extractor over HTTP with a PostgreSQL-backed review queue:

```bash
docker compose up
```

If port 8000 is already in use, set `VIRECEIPT_API_PORT` to a free port such as `8001` before
running Compose, and use that port in the API URL.

Open the API docs at `http://127.0.0.1:8000/docs`, send a generated PNG to `POST /v1/extract`
with `receipt_id=r0001`, and inspect the queue via `GET /v1/requests`.

To start the stack with n8n, the review UI, and a preconfigured synthetic threshold, use:

```bash
docker compose --profile automation up
```

The [n8n demo](integrations/n8n/#compose-demo) shows how to send an image to the published
webhook and exercise `auto_accepted`, `queued_for_review`, and `needs_attention`. Open
<http://127.0.0.1:8501>, select the `review` status, edit the queued receipt, and save the correction.

## Measure API overhead

```bash
docker compose up -d --build --wait
uv run python scripts/bench_api.py --base-url http://127.0.0.1:8000 --requests 200 --concurrency 1 4 --out runs/bench.json
```

This benchmark uses a synthetic extractor to measure API and PostgreSQL storage overhead only.
It makes no claim about OCR or model speed or accuracy. Client latency covers the full HTTP round
trip, including upload, extraction, verification, decision, and storage. Server percentiles, when
available, cover only the extractor time recorded for jobs saved during that run's metrics window.

Measured once on one machine (Windows 11, i7-12800H, Docker Desktop, the demo stack above, 200 requests
per setting after 5 warm-up requests, three repeated runs; synthetic 1x1 PNG):

| Concurrency | Requests/s | Client p50 | Client p95 |
|---:|---:|---:|---:|
| 1 | 33-35 | 26-29 ms | 48-49 ms |
| 4 | 66-73 | 54-59 ms | 72-81 ms |

The extractor itself took about 0.03 ms (server p50), so nearly all of this time is the HTTP round trip
through Docker Desktop, image storage and the PostgreSQL write. All 1,200 requests across the three runs
succeeded. These numbers say nothing about OCR or model speed, and they will differ on other machines.

## Architecture

The target pipeline is below. The status table shows what is implemented today. The data flow of the
running stack is in [System design](#system-design).

```mermaid
flowchart TD
    A["photo"] --> B["preprocess (planned)<br/>rotate, crop, quality score"]
    B --> C{"extractor, one of"}
    C --> C1["A. PaddleOCR + LLM"]
    C --> C2["B. commercial VLM API"]
    C --> C3["C. ~2B VLM, QLoRA (planned)"]
    C1 --> D[JSON schema]
    C2 --> D
    C3 --> D
    D --> E["verifier: schema, arithmetic, date,<br/>OCR grounding, confidence"]
    E --> F[accept / flag fields / human review]
    F --> G[FastAPI + PostgreSQL + review UI + n8n template]
```

| Component | Status | Scope |
|---|---|---|
| Photo rotation, cropping and quality scoring | `planned` | The API already validates image uploads. |
| PaddleOCR + LLM and Chat Completions VLM | `implemented, unmeasured` | Adapter tests use fixtures or local stubs. Live compatibility and real-receipt accuracy remain unmeasured. |
| QLoRA fine-tuned VLM | `planned` | The training-data exporter is implemented and tested. Training awaits labeled data. |
| Receipt JSON, verifier and evaluation | `implemented + tested` | Schema, arithmetic, date, OCR grounding and evaluation are covered by tests. |
| Confidence-based auto-accept | `implemented, unmeasured` | Optional train/validation threshold and verifier checks. |
| FastAPI, PostgreSQL and review UI | `implemented + tested` | Tests cover the API, storage and corrections, including PostgreSQL-backed tests in CI. |
| n8n workflow template | `implemented + tested` | Static tests check its graph and the FastAPI route contract. |
| Offline synthetic demo | `implemented + tested` | The synthetic demo runs end to end. |
| Docker Compose | `implemented` | Configured to be smoke-tested in CI on each push. The smoke checks readiness, a synthetic extraction persisted to PostgreSQL, the saved job in the queue and the metrics endpoint. |

## Output schema

Defined in [`src/vireceipt/schemas/receipt.schema.json`](src/vireceipt/schemas/receipt.schema.json).
Money is an integer number of đồng. `null` means the field is not printed on the receipt or
cannot be read. Example:

```json
{
  "schema_version": "1.0",
  "seller": {"name": "Cửa hàng Minh Anh", "address": "12 Lý Thường Kiệt, Q.10, TP.HCM",
             "phone": null, "tax_code": null},
  "issued_at": {"date": "2026-11-12", "time": "18:42"},
  "items": [
    {"name": "Sữa tươi 1L", "quantity": 2, "unit_price": 32000, "amount": 64000},
    {"name": "Bánh mì sandwich", "quantity": 1, "unit_price": 25000, "amount": 25000}
  ],
  "subtotal": 89000, "discount": 0, "vat": null, "total": 89000,
  "currency": "VND", "payment_method": "cash"
}
```

## Evaluation protocol

- **Splits by store**, never by image, so the model cannot memorise a store's layout
  ([ADR 0001](docs/adr/0001-frozen-test-set.md)).
- **The test set is frozen** with `vireceipt-freeze` (a hash of its canonical content is
  committed in `locks/`). `vireceipt-eval` refuses to score `test` unless the hash matches,
  `--final` is passed, and no earlier test report exists (or a re-run reason is recorded).
- **Metrics** (`src/vireceipt/eval/metrics.py`):
  - per field: accuracy, wrong, missed, hallucinated (value predicted where the receipt has none);
  - line items: precision, recall, F1 (name similarity ≥ 0.8 and the same amount). A line's
    `quantity` and `unit_price` are **not** compared, so "all-fields-correct" does not certify them;
  - per receipt: valid JSON rate, all-fields-correct rate, results by photo quality;
  - abstention: all-correct rate among the most confident 100/90/80/70/50% of receipts,
    auto-accept rate, accuracy of accepted receipts, share of wrong receipts sent to review;
  - operations: p50/p95 latency, mean cost per receipt.
- Every report records the git commit, the model, the split, the sample count and the time.

Select a confidence threshold on validation predictions with
`uv run vireceipt-threshold --split val --gold VAL_LABELS --pred VAL_PREDICTIONS --target-accuracy TARGET --out runs/threshold.json`.
The report includes the coverage and accuracy at each observed threshold. If none meets the target
and minimum accepted count, the command still writes the report and exits with status 1.

The report's `scope` describes the measured set at each threshold: all predictions with
confidence at or above that threshold. The verifier and grounding gates can only shrink that
set, so the report's `accepted_accuracy` does not guarantee accuracy among final `accept` decisions.

Enable auto-accept with `--threshold-report runs/threshold.json` for `vireceipt-extract` or set
`VIRECEIPT_THRESHOLD_REPORT` to the report path before starting the API. Invalid reports,
including `test` reports, cause CLI exit code 2 or prevent API startup. An absent report or a
null threshold keeps every prediction in `review` with reason `no_threshold`. With a numeric
threshold, predictions include the threshold used and the decision reason. Acceptance requires
confidence at or above the threshold, a valid schema, no extraction or verification errors, and OCR
support for all checked fields. No threshold has been selected on real receipt data yet.

How to label: [docs/labeling-guide.md](docs/labeling-guide.md). Data layout: [data/README.md](data/README.md).

## Quickstart

Install the API, storage and labeling groups to cover the test suite's optional dependencies.

```bash
uv sync --locked --inexact --group api --group storage --group label
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run vireceipt-check-labels tests/fixtures/gold.jsonl
uv run vireceipt-extract --help
uv run vireceipt-sft-data --help

# Score the fixtures and write the example report to runs/.
uv run vireceipt-eval --gold tests/fixtures/gold.jsonl --pred tests/fixtures/pred.jsonl --split val --run-name demo --out runs/eval
```

PostgreSQL integration tests require an isolated database named `vireceipt_test`. Set
`VIRECEIPT_TEST_DATABASE_URL` to its connection URL and run `uv run pytest -rs`.
Without that variable, database tests skip. Use `-rs` to see skip reasons.

To label your own receipt images in `data/images/`, start the app separately:

```bash
uv run --group label streamlit run src/vireceipt/labeling/app.py -- --data data
```

See [Running an extraction adapter](#running-an-extraction-adapter) for the optional CPU OCR
baseline. Setup downloads dependencies and first use downloads model weights.

Prediction files are JSON Lines, one object per receipt:

```json
{"id": "r0001", "receipt": {...} , "confidence": 0.93, "decision": "accept",
 "latency_ms": 840, "cost_usd": 0.0004}
```

Only `id` and `receipt` are required; `receipt` may be `null` when extraction failed.

Prepare VLM fine-tuning conversations with `uv run vireceipt-sft-data data/labels/train.jsonl
--images-root data --out data/sft/train.jsonl` (likewise for `val`). The exporter shares the
inference prompt/version, references relative image files without base64, and writes canonical
assistant JSON atomically. Both input and output named `test.jsonl` are refused. Missing images
fail the export unless `--skip-missing` explicitly skips and counts them. This prepares data;
model choice, real training labels and training remain pending.

## Running an extraction adapter

The runner and CLI include a configurable VLM Chat Completions adapter. It has been tested
against a local HTTP stub; **live provider compatibility and extraction accuracy are unmeasured**.
Additional backends can provide an importable Python callable with this contract:

```python
from pathlib import Path
from vireceipt.extraction import ExtractionResult


def extract(image: Path) -> ExtractionResult:
    # Call your backend with the image, then return its raw JSON output.
    # Supply confidence/cost_usd only when the backend provides them.
    ...
```

Create an image-only UTF-8 JSONL manifest, such as `data/manifest.jsonl`:

```json
{"id":"r0001","image":"images/r0001.jpg"}
{"id":"r0002","image":"images/r0002.png"}
```

```bash
# my_backend.extract must implement the contract above and be importable
uv run vireceipt-extract data/manifest.jsonl --extractor my_backend:extract \
    --out data/predictions/baseline.jsonl
```

Images must be JPG/PNG files inside the manifest directory, or an explicit `--images-root`.
The manifest accepts only unique IDs (`r` plus four digits) and relative image paths; labels
are rejected. `--overwrite` is required to replace an existing prediction file. The manifest,
source images and frozen `data/labels/test.jsonl` cannot be overwritten.

By default there is no threshold, so every prediction goes to `review` with reason `no_threshold`.
Configure a threshold report to enable `accept` for predictions that meet the threshold and pass
verification. Missing confidence and cost stay `null`. Latency measures the adapter call.
Schema-invalid JSON is retained with `schema_valid: false`.
An adapter failure produces a null receipt and an error code; later images still run, the
output is written atomically, and the CLI exits with code 1. A schema-invalid output alone
does not change the exit code. Score the resulting JSONL with `vireceipt-eval` as above.

The runner also writes `verification_issues`, a list of `{code, severity, message}` objects.
It checks schema, arithmetic (including half-up rounding), calendar dates, future/old dates,
and missing seller/date/total/items. Missing numbers skip arithmetic checks; absent discount/VAT
count as zero in the subtotal-to-total check. Numbers are preserved when checks disagree.
Verification issues alone do not change the CLI exit code or trigger automatic acceptance.
The OCR+LLM adapter also checks normalized presence of populated fields in its OCR transcript.
Predictions include `grounding: {checked, unsupported_fields}` and a `not_grounded` warning for
each unsupported path. The transcript itself is not written into predictions. Without OCR (the
VLM adapter's default), or when the schema is invalid, `checked` is false.

Text checks preserve Vietnamese accents and word boundaries; numbers, dates, times and contact
numbers allow common printed formats. Null fields and contract constants need no evidence.
Presence does not prove field alignment or OCR/model correctness: a value can occur elsewhere,
and unsupported printing formats can cause warnings. An empty issue list is not proof of
correctness. A run without a configured threshold sends every prediction to review.

For the built-in VLM adapter, configure a vision model on a compatible endpoint (PowerShell):

```powershell
$env:VIRECEIPT_VLM_BASE_URL = "http://127.0.0.1:8000/v1"
$env:VIRECEIPT_VLM_MODEL = "your-served-vision-model"
# Set VIRECEIPT_VLM_API_KEY through your environment if the endpoint requires authentication.
uv run vireceipt-extract data/manifest.jsonl --extractor vireceipt.extractors.chat_vlm:extract `
    --out data/predictions/vlm.jsonl
```

The endpoint and model are required; the CLI does not start a model server or choose a provider.
HTTPS is required for remote endpoints; HTTP is allowed for loopback servers. Images must be
JPG/PNG with matching file signatures, at most 10 MiB each. The adapter sends them as base64
data URIs with the versioned `receipt-v1` zero-shot prompt and the current output schema.
It does not repair inconsistent totals or invent unreadable values.

`VIRECEIPT_VLM_TIMEOUT` defaults to 60 seconds and `VIRECEIPT_VLM_MAX_TOKENS` to 4096.
Responses must finish with `stop`; refusals, truncation, HTTP/network errors and responses over
4 MiB fail that image. Requests are never retried or redirected. Confidence and cost remain null.
Provider billing, quotas, model/JSON-mode support and accuracy need verification on `val` before
reporting any baseline. The adapter follows the [Chat Completions protocol](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)
also used in [Qwen's serving examples](https://github.com/QwenLM/Qwen3-VL).

CPU OCR is an optional dependency group:

```bash
uv sync --group ocr
uv run --group ocr python -c "from pathlib import Path; from vireceipt.ocr import read_text; print(read_text(Path('data/images/r0001.jpg')))"
```

It uses PaddleOCR 3.3.3, PaddlePaddle 3.3.1, `PP-OCRv5_mobile_det` and
`latin_PP-OCRv5_mobile_rec`. The engine defaults to CPU; `VIRECEIPT_OCR_DEVICE` can select
another supported device explicitly. Orientation/unwarping modules are disabled in this baseline.
oneDNN is also disabled to avoid a Paddle 3.3.1 CPU inference error reproduced on Windows.
Models download to Paddle's cache on first use and are never committed. Package and model-card
licenses are Apache-2.0 ([PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR/blob/main/LICENSE),
[PaddlePaddle](https://github.com/PaddlePaddle/Paddle/blob/develop/LICENSE),
[detection model](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det),
[recognition model](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec)).
OCR text keeps line order and empty lines. OCR scores are not receipt-level confidence.

For baseline A, send the local OCR transcript to a text model (PowerShell):

```powershell
$env:VIRECEIPT_LLM_BASE_URL = "http://127.0.0.1:8000/v1"
$env:VIRECEIPT_LLM_MODEL = "your-served-text-model"
# Set VIRECEIPT_LLM_API_KEY through your environment when required.
uv run --group ocr vireceipt-extract data/manifest.jsonl --extractor vireceipt.extractors.ocr_llm:extract `
    --out data/predictions/ocr-llm.jsonl
```

This adapter sends only OCR text to the LLM; images stay in the local OCR stage. Blank OCR
fails the image without an LLM request. Configure `VIRECEIPT_LLM_TIMEOUT` (default 60 seconds)
and `VIRECEIPT_LLM_MAX_TOKENS` (default 4096) as needed. The same JSON parsing, no-retry,
decision and null confidence/cost rules apply. End-to-end transport tests use
a local HTTP stub; neither adapter has been benchmarked on real receipts.

## Reviewing and correcting predictions

The local review app shows the source image, raw prediction and verification metadata beside
a JSON editor. Schema-invalid or null predictions start with a blank receipt template. Run:

```bash
uv run --group label streamlit run src/vireceipt/review_app.py -- --data data \
    --manifest manifest.jsonl --pred predictions/baseline.jsonl
```

Manifest/prediction paths are relative to `--data` (absolute paths inside it also work); inputs
under `labels/` are refused. Every manifest ID must have exactly one prediction. Choose the image's
source, quality tags and `store_id` explicitly. Existing corrections reload when revisiting an ID.

Saving checks strict JSON, the output schema, arithmetic and dates. Printed inconsistencies are
preserved and reported for inspection. Original OCR warnings remain in the model-output view;
corrections are checked without the original transcript. The app never changes predictions or
accepts a receipt automatically. Corrections are atomically upserted by ID in
`data/review/corrections.jsonl` as candidate labels, separate from all/train/val/test. Dataset
promotion and store-based splitting remain manual. This app supports one local writer at a time.

## Local extraction API

Install the optional API group and select the server's backend (PowerShell):

```powershell
uv sync --group api
$env:VIRECEIPT_API_BACKEND = "vlm" # or "ocr-llm" (also needs --group ocr)
# Configure the corresponding VIRECEIPT_VLM_* or VIRECEIPT_LLM_* variables shown above.
uv run --group api uvicorn vireceipt.api:create_app --factory --host 127.0.0.1 --workers 1
```

The model server and the extraction API need separate ports when both run locally. If port 8000
is already in use, pass `--port` to Uvicorn with a free port and use it in the curl and HTTP
review app URLs. Send a request from a second terminal:

```powershell
curl.exe "http://127.0.0.1:8000/v1/extract?receipt_id=r0001" `
    -H "Content-Type: image/png" --data-binary "@data/images/r0001.png"
```

`GET /healthz` reports process liveness; model configuration and reachability are checked on
extraction, without paid health probes. `POST /v1/extract` takes a required `receipt_id` (`r` plus
four ASCII digits) and a raw JPEG/PNG body with matching Content-Type. The body is streamed with
a 10 MiB bound; Pillow checks one frame, at most 25 million pixels, and decodes it before inference.
The backend runs in a thread pool, one call at a time per app; temporary images are removed after
each request. The server chooses its backend through environment configuration.

The response is the same flat prediction object used by the eval harness, including verification
issues, grounding metadata and the decision reason. Invalid schema alone returns 200
with the raw receipt; backend/metadata failures return 502 with a null receipt and a sanitized
error code. Bad IDs/images use 4xx responses; upload limits use 413. No transcript is included.

Without database configuration this is a stateless interface. To keep uploaded images and
prediction snapshots, install the storage group and set a server-owned PostgreSQL URL:

```powershell
uv sync --group api --group storage
# Set VIRECEIPT_DATABASE_URL through your environment, for example:
# postgresql://USER:PASSWORD@HOST:5432/DATABASE (percent-encode credentials as needed).
# Then start the same Uvicorn factory above, with the database already provisioned.
```

Startup applies the request-table migrations idempotently; connection/configuration errors stop
startup. Local database connections can be plain; remote hosts require certificate-verified TLS.
Each extraction gets a new UUID `job_id` after the original image and prediction are committed,
including invalid model output and backend failures. Reusing a receipt ID creates another job.
The original snapshot keeps its prediction fields; `job_id` is added only to the HTTP response.
Storage failures return 503 `storage_unavailable`; there is no automatic retry or idempotency key,
so a client retry may invoke and bill the model again. No storage failure is returned as a durable
success. Temporary-image failures use 503 `temporary_storage_unavailable`.

Read persisted jobs without invoking the model:

- `GET /v1/requests?limit=50&offset=0&status=review` returns `{items, limit, offset}`;
  items contain only UUID, receipt ID, status, revision and timestamps. Limit is 1–100;
  offset is nonnegative. By default, the queue includes `review` and `corrected` jobs.
  Auto-accepted jobs are listed only when you pass `status=accepted`, and can still be corrected
  for spot checks. Newest jobs come first, with UUID as the tie-breaker. Offset pages can shift when
  concurrent requests are inserted.
- `GET /v1/requests/{job_id}` returns that metadata, image MIME, the original prediction and
  the current correction (initially null), without image bytes. Timestamps use ISO format.
- `GET /v1/requests/{job_id}/image` returns the original bytes with their stored image MIME.
- `GET /v1/metrics` summarizes saved jobs and snapshot latency percentiles. Optional `since` filters by creation time inclusively (ISO 8601, UTC if no offset is given). It returns `window.since` in UTC or `null` for all time, and 503 `storage_unavailable` if storage is unavailable.

Read responses use `Cache-Control: no-store`. A malformed UUID/query gives 422, an unknown UUID
404, missing storage configuration 503 `storage_not_configured`, and a storage failure 503
`storage_unavailable`.

Save a human correction with `PUT /v1/requests/{job_id}/correction` and a JSON body:

```json
{"expected_revision": 0, "receipt": {"...": "complete receipt matching the output schema"},
 "store_id": "shop-1", "source": "own", "quality": ["good"], "notes": "checked against image"}
```

Use the revision returned by GET detail; `receipt` must be the complete schema object, source is
`own` or `mcocr`, and quality uses the labeling guide's tags. The response contains `job_id`,
the new `revision` and `verification`. Printed arithmetic/date inconsistencies are preserved
and reported; absent numbers skip arithmetic. Schema/metadata errors give 422. A stale revision
gives 409 `revision_conflict`: read the job again and reconcile the edits; do not retry blindly.
Successful saves change status to `corrected`, while the original image and prediction stay fixed.
`corrected` means a candidate correction was saved, not automatic acceptance or dataset promotion.
Only the latest correction and its revision are stored. The file-based review app above still
uses manifest/JSONL inputs. For persisted jobs, run the HTTP editor alongside the configured API:

```bash
uv run --group label streamlit run src/vireceipt/api_review_app.py -- --api http://127.0.0.1:8000
```

The HTTP editor pages/filter jobs and selects by UUID, so repeated receipt IDs remain separate.
It shows the original image/prediction, starts a blank schema template for invalid/null output,
and reloads saved corrections. Choose store/source/quality explicitly before saving.
The editor holds the revision seen when the form opened. A 409 keeps the draft: copy it for
comparison, then use **Đọc lại bản mới** to load the current server copy before reconciling.
Reloading discards the current draft. Changes are candidate corrections, never automatic labels
in a dataset split. The client accepts loopback HTTP/HTTPS URLs, uses a ten-second timeout and
does not retry, redirect or use environment proxies. JSON responses are capped at 16 MiB and
images at 10 MiB. Keep both the API and Streamlit local while authentication is absent.

Request-shape validation uses 422 `invalid_request` without echoing input values; correction
schema/metadata checks use 422 `invalid_correction`. Error responses never include database details.

Run this API on loopback: authentication and public deployment are still planned. Tests use
synthetic images, PostgreSQL, local Chat API stubs and a real loopback Uvicorn server;
live provider compatibility and extraction accuracy remain unmeasured. The raw-body route uses
[FastAPI's Request interface](https://fastapi.tiangolo.com/advanced/using-request-directly/).

## Repository layout

```
src/vireceipt/
  schemas/receipt.schema.json   output contract
  schema.py                     schema loading and validation
  normalize.py                  text and money normalisation
  extractors/                   VLM and OCR + LLM adapters
  verify.py                     schema, arithmetic, date and grounding checks
  api.py                        HTTP extraction and review API
  training/                     fine-tuning data export
  eval/                         metrics, report, test-set lock, CLIs
integrations/n8n/               webhook workflow template
scripts/demo_offline.py         synthetic extraction and evaluation demo
tests/                          unit tests and small synthetic fixtures
docs/labeling-guide.md          how to label a receipt
docs/adr/                       design decisions
docs/tasks/  docs/handoffs/     task cards and handoffs (AI-assisted workflow, see AGENTS.md)
data/                           images and labels (git-ignored)
locks/                          committed hash of the frozen test set
results/                        committed evaluation reports
```

## Roadmap

- [ ] W1 — check data and model licences, collect and label 100+ own receipts, freeze `test`
- [ ] W2 — baselines A (OCR + LLM) and B (VLM API) on `val`
- [ ] W3 — choose an abstention threshold and measure the coverage/accuracy curve on `val`
- [ ] W4–5 — QLoRA fine-tune of a ~2B VLM on a Kaggle T4, tracked in MLflow; error analysis
- [x] W6 — local FastAPI serving, PostgreSQL, review UI and Docker Compose configuration
- [ ] W7 — public demo, latency and accept-rate monitoring
- [ ] W8 — single final run on `test`, report, model card, demo video

## Data and licences

Candidate training data: MC-OCR 2021 receipt images and the derived `5CD-AI/Viet-Receipt-VQA`
dataset. **Their licences have not been checked yet** (week 1). No dataset, image or model
weight is committed to this repository. Third-party code, if any is copied, will be listed with
its licence in `THIRD_PARTY.md`.

## License

MIT — see [LICENSE](LICENSE).

## Verified commands

Verified on Windows on 2026-11-19 with an existing `.venv`, `UV_OFFLINE=1` and `UV_NO_SYNC=1`.

```text
uv sync --locked --inexact --group api --group storage --group label
uv run python scripts/demo_offline.py --out runs/synthetic-demo
uv run pytest --basetemp .venv/pytest-z6-02-final -o cache_dir=.venv/pytest-cache-z6-02
uv run pytest -rs --basetemp .venv/pytest-z6-02-reasons -o cache_dir=.venv/pytest-cache-z6-02-reasons
uv run ruff check .
uv run ruff format --check .
uv run vireceipt-check-labels tests/fixtures/gold.jsonl
uv run vireceipt-extract --help
uv run vireceipt-sft-data --help
uv run vireceipt-eval --gold tests/fixtures/gold.jsonl --pred tests/fixtures/pred.jsonl --split val --run-name demo --out runs/eval
```

The local API also started with the `vlm` backend selected and returned HTTP 200 from `/healthz`:

```text
uv run --group api uvicorn vireceipt.api:create_app --factory --host 127.0.0.1 --workers 1 --port 18019
```
