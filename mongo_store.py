import os
from datetime import datetime, timezone
from typing import Optional

from pymongo import ASCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.database import Database


def mongo_enabled() -> bool:
    return bool(os.getenv("MONGODB_URI"))


def get_client() -> Optional[MongoClient]:
    uri = os.getenv("MONGODB_URI")
    if not uri:
        return None
    return MongoClient(uri, serverSelectionTimeoutMS=5000)


def get_database() -> tuple[Optional[MongoClient], Optional[Database]]:
    client = get_client()
    if client is None:
        return None, None
    database = os.getenv("MONGODB_DATABASE", "ecomm")
    return client, client[database]


def ensure_indexes(db: Database) -> None:
    vton: Collection = db[os.getenv("MONGODB_VTON_COLLECTION", "vton_item")]
    failed: Collection = db[os.getenv("MONGODB_FAILED_COLLECTION", "vton_item_failed")]
    vton.create_index([("item_id", ASCENDING)], unique=True)
    vton.create_index([("store_id", ASCENDING)])
    vton.create_index([("app_user_id", ASCENDING)])
    vton.create_index([("vton_status", ASCENDING)])
    vton.create_index([("technical_status", ASCENDING)])
    vton.create_index([("batch_id", ASCENDING)])
    failed.create_index([("item_id", ASCENDING), ("batch_id", ASCENDING)], unique=True)
    failed.create_index([("store_id", ASCENDING)])
    failed.create_index([("failure_stage", ASCENDING)])


def item_key(item_id: str):
    try:
        return int(item_id)
    except (TypeError, ValueError):
        return item_id


def json_safe(value):
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): json_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(val) for val in value]
    return str(value)


def mongo_document(record: dict) -> dict:
    now = datetime.now(timezone.utc)
    key = item_key(record["item_id"])
    analysis = json_safe(record.get("analysis"))
    technical = json_safe(record.get("technical"))
    analysis_category = analysis.get("predicted_category") if isinstance(analysis, dict) else None
    analysis_product_type = analysis.get("predicted_garment") if isinstance(analysis, dict) else None
    category = analysis_category or record.get("catalog_category") or record.get("category") or record.get("analysis_category")
    product_type = analysis_product_type or record.get("product_type") or record.get("item_name")
    return {
        "_id": key,
        "item_id": record["item_id"],
        "app_user_id": record.get("app_user_id"),
        "store_id": record.get("store_id"),
        "title": record.get("title"),
        "item_name": record.get("item_name"),
        "brand": record.get("brand"),
        "gender": record.get("gender"),
        "color": record.get("color"),
        "pattern": record.get("pattern"),
        "fabric": record.get("fabric"),
        "fit": record.get("fit"),
        "item_image": record.get("item_image"),
        "category": category,
        "catalog_category": record.get("catalog_category"),
        "analysis_category": analysis_category,
        "product_type": product_type,
        "lifecycle_status": record.get("lifecycle_status"),
        "vton_status": record.get("vton_status", "pending"),
        "technical_status": record.get("technical_status"),
        "analysis_status": record.get("analysis_status"),
        "technical_json": technical,
        "analysis_json": analysis,
        "raw_model_response": record.get("raw_model_response"),
        "error": record.get("error"),
        "rejection_reason": record.get("rejection_reason"),
        "batch_id": record.get("batch_id"),
        "processed_at": now,
        "updated_at": now,
    }


def sync_record(record: dict, failed: bool = False) -> dict:
    client, db = get_database()
    if client is None or db is None:
        return {"enabled": False}

    try:
        if os.getenv("MONGODB_DRY_RUN", "true").lower() in ("1", "true", "yes"):
            db.command("ping")
            client.close()
            return {
                "enabled": True,
                "dry_run": True,
                "would_sync": "vton_item_failed" if failed else "vton_item",
                "item_id": record["item_id"],
            }
        ensure_indexes(db)
        items: Collection = db[os.getenv("MONGODB_ITEMS_COLLECTION", "items")]
        vton_name = os.getenv("MONGODB_FAILED_COLLECTION" if failed else "MONGODB_VTON_COLLECTION",
                              "vton_item_failed" if failed else "vton_item")
        vton: Collection = db[vton_name]

        document = mongo_document(record)
        if failed:
            document["failure_stage"] = record.get("failure_stage")
            document["failure_type"] = record.get("failure_type")
            document["vton_status"] = "rejected"
            document["technical_status"] = record.get("technical_status") or "failed"
            document["analysis_status"] = record.get("analysis_status") or "error"

        vton.update_one(
            {"item_id": record["item_id"]},
            {"$set": document},
            upsert=True,
        )

        key = item_key(record["item_id"])
        item_filter = {"_id": key}
        item = items.find_one(item_filter)
        if item is None:
            item_filter = {"_id": str(key)}
            item = items.find_one(item_filter)

        lifecycle_status = item.get("status") if item is not None else None
        item_vton_fields = {
            "category": document.get("category"),
            "product_type": document.get("product_type"),
            "vton_status": document.get("vton_status"),
            "technical_status": document.get("technical_status"),
            "analysis_status": document.get("analysis_status"),
            "vton_rejection_reason": document.get("rejection_reason"),
            "vton_processed_at": document.get("processed_at"),
            "vton_updated_at": document.get("updated_at"),
        }
        if item is not None:
            items.update_one(item_filter, {"$set": item_vton_fields})
            if lifecycle_status != "deleted":
                items.update_one(item_filter, {"$set": {"status": document.get("vton_status", "pending")}})

        client.close()
        return {"enabled": True, "synced": True}
    except Exception as exc:
        client.close()
        return {"enabled": True, "synced": False, "error": str(exc)}


def preview_records(records: list[dict]) -> dict:
    client, db = get_database()
    if client is None or db is None:
        return {"enabled": False}

    try:
        db.command("ping")
        items: Collection = db[os.getenv("MONGODB_ITEMS_COLLECTION", "items")]
        previews = []
        for record in records:
            failed = bool(record.get("_failed"))
            document = mongo_document(record)
            if failed:
                document["failure_stage"] = record.get("failure_stage")
                document["failure_type"] = record.get("failure_type")

            key = item_key(record["item_id"])
            item = items.find_one({"_id": key})
            if item is None:
                item = items.find_one({"_id": str(key)})

            previews.append({
                "item_id": record["item_id"],
                "collection": os.getenv("MONGODB_FAILED_COLLECTION", "vton_item_failed") if failed else os.getenv("MONGODB_VTON_COLLECTION", "vton_item"),
                "document": document,
                "existing_items_status": item.get("status") if item else None,
                "item_found": item is not None,
                "_id_type": type(item.get("_id")).__name__ if item else type(key).__name__,
            })
        client.close()
        return {"enabled": True, "dry_run": True, "previews": previews}
    except Exception as exc:
        client.close()
        return {"enabled": True, "dry_run": True, "error": str(exc)}
