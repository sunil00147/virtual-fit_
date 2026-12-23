# Image Preprocessing Project Progress

Last checked: 2026-12-23

## Latest verified status

- Local FastAPI/SQLite batch flow is implemented.
- Linux Qwen endpoint integration is implemented and has been vision-tested.
- A 10-item mixed-store test completed: 9 processed successfully and 1 failed at image download (403).
- Raw Qwen responses are stored for debugging.
- `vton_item_failed` SQLite/MongoDB handling has been implemented.
- MongoDB connection and live test sync are working.
- MongoDB collections tested: `items`, `vton_item`, `vton_item_failed`.
- A Python `schedule`-based local scheduler has been added.
- Celery/Redis is deferred until queue/concurrent-worker/restart requirements justify it.

## Technical progress: Step 1 to current state

This section traces the technical implementation from [STEP1_PLAN.md](STEP1_PLAN.md) to the current codebase.

### Step 1: Requirements and dataset assessment

Status: substantially completed.

- The Step 1 plan documents objectives, scope, success criteria, and unresolved VTON requirements.
- The source CSV was assessed: approximately 3,162 rows and 1,173 flattened/export columns.
- Relevant fields identified: `_id`, `app_user_id`, `store_id`, `title`, `item_name`, `item_image`, and selected metadata.
- Existing lifecycle `status` was identified as catalog lifecycle data, not VTON quality status.
- `item_name` was identified as the starting garment label, with category/item-category noise documented.
- Minimum resolution, formats, corruption, category normalization, VTON suitability, and Accept/Fix/Reject labels remain to be finalized.

### Step 2: Core preprocessing API

Status: implemented in initial form.

- FastAPI application and health endpoint.
- File upload and image URL analysis.
- PIL image validation/conversion.
- OpenCV grayscale/Laplacian technical checks.
- Technical fields: format, dimensions, aspect ratio, sharpness, and mean brightness.
- Local CSV batch filtering for stores `29` and `35`.
- 500x500 minimum width and height.
- No configured maximum dimensions or 20 MB byte limit in the local batch path.

Remaining:

- Older rows may not comply with the 500x500 rule.
- Consider decompression/memory safeguards independently from VTON resolution rules.
- Finalize texture/aspect/sharpness thresholds.
- Make technical rejection consistent and dashboard-readable.

### Step 3: Model analysis

Status: implemented and vision-tested.

- Provider SDK integration.
- Linux Qwen OpenAI-compatible `/v1/chat/completions` integration.
- Qwen model ID: `qwen3.5-4b`.
- Base64 image input.
- Reasoning/raw response capture and final JSON extraction.
- Raw model response is retained for debugging.
- Garment/category, color, details, visibility, cropping, occlusion, background, suitability, issues, and recommendation output.
- Optional supplied metadata.
- JSON parsing.
- Provider-neutral `analysis` response naming.

Known issues:

- Qwen reasoning text may surround final JSON.
- Some malformed or schema-invalid responses require normalization/retry.
- Download 403/timeout/empty URL failures need CDN/access handling.
- Status derivation should not depend on a single recommendation phrase.
- Need explicit output schemas/enums.
- Provider 429/503 failures need retry/pending handling rather than terminal rejection.
- Invalid/missing URLs need separate input-error handling.

### Step 4: Local batch and SQLite

Status: partially implemented and preferred over Redis/Celery for local use.

- Local CSV upload/background processing.
- SQLite `batch_work/vton.db`.
- `vton_item` and `batch_runs`.
- Selected item metadata plus technical/analysis/error JSON storage.
- Batch/task scoping.
- `rejection_reason` and `technical_status`.
- `raw_model_response`.
- `vton_item_failed`.
- Source CSV should not be overwritten or deleted.

Latest 10-item test:

| Result | Count |
|---|---:|
| Processed | 9 |
| Failed | 1 |
| 403 download failure | 1 |

The 10-item test was not the full historical database snapshot.

Current SQLite point-in-time snapshot: 910 rows.

| Status | Count |
|---|---:|
| Approved | 412 |
| Pending | 14 |
| Rejected | 484 |

| Analysis status | Count |
|---|---:|
| Run | 478 |
| Error | 431 |
| Skipped | 1 |

Older rows require recalculation/reprocessing.

### Step 5: Docker/Celery/Redis

Status: deferred/prototyped.

- Dockerfile and Compose for API, worker, and Redis.
- Celery task/Redis broker setup.
- Docker/bind-mount experimentation.
- A Python `schedule`-based local scheduler is the current preferred local automation.
- Celery/Redis should be added only for queued/concurrent/multi-worker/reliable restart requirements.
- Environment activation, port 8000, worker concurrency, and provider rate limits caused operational issues.

### Step 6: MongoDB

Status: connected and live test sync performed.

- MongoDB database: `ecomm`.
- Collections tested: `items`, `vton_item`, `vton_item_failed`.
- Numeric `_id` item matching is working in the test.
- Lifecycle `status` behavior must remain separate from VTON status.
- Automatic synchronization after every batch should be the next implementation milestone.

## Current progress

### Completed

- FastAPI image analysis API created.
- File upload and image URL analysis supported.
- Image technical metadata extraction added:
  - Format
  - Dimensions
  - Aspect ratio
  - Sharpness
  - Mean brightness
- Optional title, item name, and model fields supported.
- Provider-specific response naming was removed from the API surface.
- CSV batch processing research and implementation started.
- Store filtering for stores `29` and `35` implemented in local batch processing.
- Minimum VTON dimensions set to `500x500`:
  - Both width and height must be at least 500.
- High-resolution image upper limits removed.
- Local SQLite storage implemented.
- SQLite database: `batch_work/vton.db`
- SQLite table: `vton_item`
- SQLite batch table: `batch_runs`
- Local SQLite fields include:
  - `item_id`
  - `app_user_id`
  - `store_id`
  - Title/item metadata
  - `lifecycle_status`
  - `vton_status`
  - `analysis_status`
  - `technical_json`
  - `analysis_json`
  - `error`
  - `rejection_reason`
  - `technical_status`
- Local CSV batch endpoints added.
- Dashboard-facing technical rejection reason fields added.
- Docker Compose setup created for API, worker, and Redis.
- Celery/Redis Docker setup created, but Redis/Celery are no longer the preferred local-only approach.

### SQLite snapshot

Database: `batch_work/vton.db`

| Metric | Count |
|---|---:|
| Total rows | 910 |
| Approved | 412 |
| Pending | 14 |
| Rejected | 484 |

Analysis status:

| Status | Count |
|---|---:|
| Run | 478 |
| Error | 431 |
| Skipped | 1 |

These are a point-in-time snapshot and may change after new batches, retries, or status recalculation.

## Known issues

### 1. Status derivation

Status should not depend on a single recommendation phrase such as “suitable.” High/medium suitability and explicit negative recommendations need structured handling.

Current concerns:

- Metadata-only corrections can coexist with high suitability.
- Provider 429/503 failures should remain pending/retryable rather than terminal rejected.
- Invalid or missing URLs are terminal input failures.
- Technical undersized/corrupt images should be skipped by analysis and recorded as technical rejects.

### 2. 500x500 rule

The 500x500 lower bound has been implemented in batch code, but older database rows may have been stored before this rule was applied.

Old rows can therefore be inconsistent, for example:

- `technical_json` below 500x500
- `analysis_status=run`
- `vton_status=approved`

Affected older rows should be recalculated or reprocessed.

### 3. Provider failures

The database snapshot contains many `analysis_status=error` rows. Provider 503/429 responses and invalid image URLs need to be classified separately.

### 4. Redis/Celery

Redis/Celery can support scaling and durable queueing, but are not needed for the preferred local SQLite-only workflow.

## Remaining work

- [ ] Reprocess or recalculate older SQLite rows with the 500x500 rule.
- [ ] Separate provider 429/503 failures from terminal rejected items.
- [ ] Add 429/503 retry/backoff handling.
- [ ] Finalize status rules:
  - `approved`
  - `rejected`
  - `pending`
- [ ] Add explicit technical status and rejection reason consistently.
- [ ] Add dashboard/API serialization for rejection reasons.
- [ ] Decide whether lifecycle `status` should remain separate from VTON `vton_status`.
- [ ] Add original MongoDB update flow later; no MongoDB changes are currently included.
- [ ] Verify store 29/35 batch coverage.
- [ ] Validate local API startup and SQLite batch endpoints.
- [ ] Decide whether 1,173 CSV source columns should be preserved or only selected fields stored.

## MongoDB status

MongoDB work is intentionally pending.

No MongoDB changes are included in the current progress.

Before MongoDB integration:

- Rotate the MongoDB password previously exposed in chat.
- Store MongoDB configuration in `.env`.
- Confirm actual database name and items collection.
- Confirm whether `status` or a dedicated VTON field should be updated.
- Confirm deleted-item behavior.

## Local run/endpoints

Preferred local SQLite API routes:

- `POST /batch/csv/local`
- `GET /batch/csv/local/{task_id}`
- `GET /batch/csv/local/{task_id}/results`

## Safety

- Source CSV should not be deleted or overwritten.
- Processing should not delete catalog items.
- Lifecycle status and VTON status should remain separate.

## Planned MongoDB, GPU, Celery/Redis, and resume integration

Status: planning only; no MongoDB or resumable GPU worker implementation is complete.

### Confirmed integration direction

- MongoDB database: `ecomm`
- Existing catalog collection: `items`
- Separate processing collection: `vton_item`
- Lifecycle `items.status` remains unchanged.
- Deleted catalog items may be processed, while lifecycle `status="deleted"` is preserved.
- Add `category` and `product_type` to both `items` and `vton_item`.
- Keep original catalog values and model-derived values separate where necessary.

### Proposed MongoDB fields

Fields for both `items` and `vton_item`:

- `category`
- `product_type`
- `vton_status`
- `technical_status`
- `analysis_status`
- `vton_rejection_reason`
- `vton_processed_at`
- `vton_updated_at`

Detailed `vton_item` fields:

- Item identity: `item_id`, `_id`, `app_user_id`, `store_id`
- Catalog metadata: `title`, `item_name`, `brand`, `gender`, `item_image`
- Category fields: `category`, `product_type`
- Lifecycle: `lifecycle_status`
- Processing state: `vton_status`, `technical_status`, `analysis_status`
- JSON output: `technical_json`, `analysis_json`
- Failure fields: `rejection_reason`, `error`
- Recovery fields: `batch_id`, `attempt_count`, `checkpoint`
- Timestamps: `processed_at`, `updated_at`

Planned indexes:

- Unique `item_id`
- `store_id`
- `app_user_id`
- `vton_status`
- `technical_status`
- `batch_id`

### Technical-first processing

- Download and technical-check the image.
- Reject corrupt/unsupported/undersized images before model/GPU execution.
- Technical pass: call the local or remote analysis model.
- Technical rejection:
  - `technical_status=rejected`
  - `vton_status=rejected`
  - `analysis_status=skipped`
- Model terminal result:
  - `approved`
  - `rejected`
- Retryable provider/model/GPU failures:
  - `pending` or a retryable failure state

### MongoDB synchronization

- Upsert processing details in `vton_item`.
- Update VTON fields on the corresponding `items` document.
- Lifecycle `status` is not overwritten.
- MongoDB/collection writes require reconciliation because MongoDB writes are not automatically atomic across two collections.
- Sync failures should remain identifiable and retryable.

### Resume/recovery requirements

The implementation must survive worker/API restart and power loss without replaying completed items:

- MongoDB/SQLite or another durable store is the source of truth.
- Redis is only the broker/queue, not the authoritative result store.
- Use idempotent item/task keys.
- Persist checkpoints for:
  - `pending`
  - `technical_passed`
  - `analysis_running`
  - `analysis_complete`
  - `sync_pending`
  - `complete`
  - `failed`
- Before starting an item, check for an existing terminal/durable result.
- Claim an item atomically enough to avoid duplicate GPU work.
- On startup, reconcile interrupted `analysis_running` and `sync_pending` records.
- Requeue incomplete records, but validate/deduplicate Redis/Celery task IDs.
- Provider/model calls that completed before a database write must be reconciliated safely.
- Use at-least-once processing and idempotent upserts; exactly-once is not guaranteed.

### Celery/Redis configuration targets

- Use `acks_late=True`.
- Use `task_reject_on_worker_lost=True`.
- Limit GPU concurrency appropriately.
- Retry retryable provider/model failures with bounded backoff.
- Do not run multiple GPU workers against the same model/GPU without a VRAM/contention plan.
- Configure Redis persistence (AOF and/or snapshots) and monitor disk capacity.
- GPU/model startup should load once per worker where practical.
- Separate provider 429/503 failures from GPU OOM, model load, invalid input, and terminal VTON rejection.

### RTX local GPU

- One GPU worker per GPU initially.
- Bound concurrency to avoid VRAM/OOM contention.
- Pre-load/keep model warm according to runtime capabilities.
- Health-check GPU/model availability before accepting jobs.
- Log GPU OOM separately from application/model failures.
- Monitor VRAM, temperature, and restart behavior.

### Remaining integration work

- [ ] Rotate the MongoDB password previously exposed in chat.
- [ ] Store MongoDB configuration in environment variables/secrets.
- [ ] Confirm MongoDB URI, database name, collection names, and least-privilege account.
- [ ] Add MongoDB/PyMongo dependency.
- [ ] Add MongoDB connection and collection validation.
- [ ] Create unique/supporting MongoDB indexes.
- [ ] Add `category` and `product_type` to `items` and `vton_item`.
- [ ] Implement `vton_item` upsert.
- [ ] Implement `items` VTON-field synchronization.
- [ ] Implement resumable/checkpointed Celery tasks.
- [ ] Implement startup reconciliation.
- [ ] Configure Redis persistence.
- [ ] Add dry-run and batch-limited processing.
- [ ] Add dashboard batch progress/recovery controls.
- [ ] Test power-loss/restart recovery on a small batch first.
