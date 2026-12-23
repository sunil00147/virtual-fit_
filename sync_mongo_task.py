import json
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from mongo_store import get_database, ensure_indexes, sync_record


DB_PATH = Path(__file__).resolve().parent / "batch_work" / "vton.db"


def parse_json(value):
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return value


def sqlite_rows(task_id: str) -> tuple[list[dict], list[dict]]:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row

    normal = []
    for row in db.execute("SELECT * FROM vton_item WHERE batch_id=?", (task_id,)):
        record = dict(row)
        record["technical"] = parse_json(record.pop("technical_json", None))
        record["analysis"] = parse_json(record.pop("analysis_json", None))
        normal.append(record)

    failed = []
    for row in db.execute("SELECT * FROM vton_item_failed WHERE batch_id=?", (task_id,)):
        record = dict(row)
        record["technical"] = parse_json(record.pop("technical_json", None))
        record["analysis"] = parse_json(record.pop("analysis_json", None))
        failed.append(record)

    db.close()
    return normal, failed


def sync_task(task_id: str) -> dict:
    normal, failed = sqlite_rows(task_id)
    failed_ids = {record["item_id"] for record in failed}
    normal = [record for record in normal if record["item_id"] not in failed_ids]

    client, db = get_database()
    if client is None or db is None:
        raise RuntimeError("MongoDB URI is not configured")
    ensure_indexes(db)
    db.command("ping")
    client.close()

    results = []
    for record in normal:
        results.append({"item_id": record["item_id"], "collection": "vton_item", **sync_record(record, failed=False)})
    for record in failed:
        results.append({"item_id": record["item_id"], "collection": "vton_item_failed", **sync_record(record, failed=True)})

    return {
        "task_id": task_id,
        "normal": len(normal),
        "failed": len(failed),
        "results": results,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("task_id")
    args = parser.parse_args()
    print(json.dumps(sync_task(args.task_id), indent=2, default=str))
