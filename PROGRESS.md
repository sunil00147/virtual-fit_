# Image Preprocessing Project Progress

Last checked: 2026-12-22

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

Status: implemented but not fully validated.

- Provider SDK integration.
- Garment/category, color, details, visibility, cropping, occlusion, background, suitability, issues, and recommendation output.
- Optional supplied metadata.
- JSON parsing.
- Provider-neutral `analysis` response naming.

Known issues:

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
- Source CSV should not be overwritten or deleted.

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

Status: prototyped.

- Dockerfile and Compose for API, worker, and Redis.
- Celery task/Redis broker setup.
- Docker/bind-mount experimentation.
- Not preferred for the current local SQLite-only workflow.
- Environment activation, port 8000, worker concurrency, and provider rate limits caused operational issues.

### Step 6: MongoDB

Status: not implemented.

- No original-database update code is complete.
- No MongoDB credentials should remain in source/docs.
- Database/collection/item-key/status-update behavior still requires confirmation.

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
