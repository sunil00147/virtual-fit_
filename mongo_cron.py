import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from local_batch import (  # noqa: E402
    DownloadError,
    ModelError,
    ModelResponseError,
    is_retryable_provider_error,
    derive_status,
    download_image,
    generate_analysis,
    ModelResponseError,
    technical_rejection,
    technical_rejection_analysis,
)
from mongo_store import get_database, sync_record  # noqa: E402
from pilot import analyze_image, resolve_catalog_category  # noqa: E402
from sqlite_store import (  # noqa: E402
    create_batch,
    initialize,
    update_batch,
    upsert_failed_item,
    upsert_item,
)


def mongo_item_record(item: dict) -> dict:
    item_id = item.get("_id")
    return {
        "_id": item_id,
        "item_id": str(item_id),
        "app_user_id": str(item.get("app_user_id", "")),
        "store_id": str(item.get("store_id", "")),
        "title": item.get("title", ""),
        "item_name": item.get("item_name", ""),
        "brand": item.get("brand", ""),
        "gender": item.get("gender", ""),
        "color": item.get("color", ""),
        "pattern": item.get("pattern", ""),
        "fabric": item.get("fabric", ""),
        "fit": item.get("fit", ""),
        "item_image": item.get("item_image", ""),
        "lifecycle_status": item.get("status", ""),
        "category": item.get("category", ""),
        "product_type": item.get("product_type") or item.get("item_name", ""),
    }


def run_once(limit: int | None = None) -> dict:
    initialize()
    client, db = get_database()
    if client is None or db is None:
        raise RuntimeError("MongoDB is not configured")

    items_collection = db[os.getenv("MONGODB_ITEMS_COLLECTION", "items")]
    limit = limit or int(os.getenv("MONGO_SCHEDULER_LIMIT", "50"))
    query = {
        "status": {"$ne": "deleted"},
        "$or": [
            {"vton_status": {"$exists": False}},
            {"vton_status": None},
            {"vton_status": "pending"},
        ],
    }

    vton_collection = db[os.getenv("MONGODB_VTON_COLLECTION", "vton_item")]
    failed_collection = db[os.getenv("MONGODB_FAILED_COLLECTION", "vton_item_failed")]
    candidate_items = list(items_collection.find(query).limit(limit * 3))
    pending_items = []
    seen = set()
    for item in candidate_items:
        item_id = str(item.get("_id"))
        if item_id in seen:
            continue
        seen.add(item_id)
        if vton_collection.find_one({"item_id": item_id}):
            continue
        failed_record = failed_collection.find_one({"item_id": item_id})
        if failed_record:
            if failed_record.get("failure_type") not in ("retryable", "retryable_json"):
                continue
        pending_items.append(item)
        if len(pending_items) >= limit:
            break
    batch_id = str(uuid.uuid4())
    create_batch(batch_id, "mongodb:items", len(pending_items))
    update_batch(batch_id, "running", 0, 0, 0)

    processed = 0
    failed = 0
    for index, item in enumerate(pending_items, start=1):
        row = mongo_item_record(item)
        record = {**row, "batch_id": batch_id, "vton_status": "pending"}
        row["catalog_category"] = resolve_catalog_category(row)
        record["catalog_category"] = row["catalog_category"]

        try:
            content, mime_type = download_image(record["item_image"].strip())
            technical = analyze_image(content)
            record["technical"] = technical
            rejection_reason = technical_rejection(technical)
            if rejection_reason:
                record["technical_status"] = "rejected"
                record["rejection_reason"] = rejection_reason
                record["error"] = rejection_reason
                record["vton_status"] = "rejected"
                record["analysis_status"] = "skipped"
                record["analysis"] = technical_rejection_analysis(rejection_reason)
                record["failure_stage"] = "technical"
                record["failure_type"] = "terminal"
                upsert_item(record)
                upsert_failed_item(record)
                sync_record(record, failed=True)
                failed += 1
            else:
                record["technical_status"] = "approved"
                try:
                    analysis, raw = generate_analysis(content, mime_type, row)
                    record["analysis"] = analysis
                    record["raw_model_response"] = raw
                    record["analysis_status"] = "run"
                    record["vton_status"] = derive_status(analysis)
                    upsert_item(record)
                    sync_record(record, failed=False)
                    processed += 1
                except Exception as exc:
                    record["error"] = str(exc)
                    record["raw_model_response"] = exc.raw if isinstance(exc, ModelResponseError) else record.get("raw_model_response")
                    record["analysis_status"] = "error"
                    record["vton_status"] = "pending" if (is_retryable_provider_error(exc) or isinstance(exc, ModelResponseError)) else "rejected"
                    record["failure_stage"] = "model"
                    record["failure_type"] = "retryable_json" if isinstance(exc, ModelResponseError) else ("retryable" if is_retryable_provider_error(exc) else "terminal")
                    upsert_failed_item(record)
                    sync_record(record, failed=True)
                    failed += 1
        except DownloadError as exc:
            record["technical_status"] = None
            record["error"] = str(exc)
            record["rejection_reason"] = str(exc)
            record["analysis_status"] = "error"
            record["vton_status"] = "rejected"
            record["failure_stage"] = "download"
            record["failure_type"] = "terminal"
            upsert_failed_item(record)
            sync_record(record, failed=True)
            failed += 1
        except Exception as exc:
            record["technical_status"] = record.get("technical_status")
            record["error"] = str(exc)
            record["rejection_reason"] = str(exc)
            record["analysis_status"] = "error"
            record["vton_status"] = "pending" if (is_retryable_provider_error(exc) or isinstance(exc, ModelResponseError)) else "rejected"
            record["failure_stage"] = "model"
            record["failure_type"] = "retryable_json" if isinstance(exc, ModelResponseError) else ("retryable" if is_retryable_provider_error(exc) else "terminal")
            upsert_failed_item(record)
            sync_record(record, failed=True)
            failed += 1

        update_batch(batch_id, "running", processed, failed, index)

    update_batch(batch_id, "success", processed, failed, len(pending_items))
    client.close()
    return {
        "batch_id": batch_id,
        "found": len(pending_items),
        "processed": processed,
        "failed": failed,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    argument = sys.argv[1].lower() if len(sys.argv) > 1 else None
    if argument == "all":
        batch_size = int(os.getenv("MONGO_SCHEDULER_LIMIT", "50"))
        totals = {"processed": 0, "failed": 0, "batches": []}
        while True:
            result = run_once(batch_size)
            totals["processed"] += result["processed"]
            totals["failed"] += result["failed"]
            totals["batches"].append(result)
            if result["found"] == 0:
                break
        print(totals)
    elif argument and argument.isdigit():
        print(run_once(int(argument)))
    else:
        print(run_once(None))
