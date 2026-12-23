import json
import sqlite3
from pathlib import Path
from typing import Optional


def get_db_path() -> Path:
    return Path(__file__).resolve().parent / "batch_work" / "vton.db"


def connect() -> sqlite3.Connection:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=30000")
    return connection


def initialize() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS vton_item (
                batch_id TEXT,
                item_id TEXT PRIMARY KEY,
                app_user_id TEXT,
                store_id TEXT,
                title TEXT,
                item_name TEXT,
                brand TEXT,
                gender TEXT,
                color TEXT,
                pattern TEXT,
                fabric TEXT,
                fit TEXT,
                item_image TEXT,
                lifecycle_status TEXT,
                catalog_category TEXT,
                vton_status TEXT NOT NULL DEFAULT 'pending',
                analysis_status TEXT,
                technical_json TEXT,
                analysis_json TEXT,
                error TEXT,
                rejection_reason TEXT,
                technical_status TEXT,
                raw_model_response TEXT,
                processed_at TEXT,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS batch_runs (
                task_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                csv_path TEXT,
                results_path TEXT,
                processed INTEGER NOT NULL DEFAULT 0,
                failed INTEGER NOT NULL DEFAULT 0,
                current_row INTEGER NOT NULL DEFAULT 0,
                total_rows INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                mongo_sync_status TEXT,
                mongo_synced_normal INTEGER NOT NULL DEFAULT 0,
                mongo_synced_failed INTEGER NOT NULL DEFAULT 0,
                mongo_sync_error TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS vton_item_failed (
                batch_id TEXT,
                item_id TEXT,
                app_user_id TEXT,
                store_id TEXT,
                title TEXT,
                item_name TEXT,
                brand TEXT,
                gender TEXT,
                color TEXT,
                pattern TEXT,
                fabric TEXT,
                fit TEXT,
                item_image TEXT,
                lifecycle_status TEXT,
                failure_stage TEXT,
                failure_type TEXT,
                error TEXT,
                rejection_reason TEXT,
                technical_status TEXT,
                analysis_status TEXT,
                technical_json TEXT,
                analysis_json TEXT,
                raw_model_response TEXT,
                processed_at TEXT,
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (batch_id, item_id)
            );

            CREATE INDEX IF NOT EXISTS idx_vton_item_app_user ON vton_item(app_user_id);
            CREATE INDEX IF NOT EXISTS idx_vton_item_store ON vton_item(store_id);
            CREATE INDEX IF NOT EXISTS idx_vton_item_status ON vton_item(vton_status);
            CREATE INDEX IF NOT EXISTS idx_vton_failed_item ON vton_item_failed(item_id);
            CREATE INDEX IF NOT EXISTS idx_vton_failed_batch ON vton_item_failed(batch_id);
            CREATE INDEX IF NOT EXISTS idx_vton_failed_store ON vton_item_failed(store_id);
            CREATE INDEX IF NOT EXISTS idx_vton_failed_stage ON vton_item_failed(failure_stage);
            """
        )
        for column, definition in (
            ("rejection_reason", "TEXT"),
            ("technical_status", "TEXT"),
            ("raw_model_response", "TEXT"),
            ("catalog_category", "TEXT"),
        ):
            try:
                db.execute(f"ALTER TABLE vton_item ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError:
                pass
        for column, definition in (
            ("mongo_sync_status", "TEXT"),
            ("mongo_synced_normal", "INTEGER NOT NULL DEFAULT 0"),
            ("mongo_synced_failed", "INTEGER NOT NULL DEFAULT 0"),
            ("mongo_sync_error", "TEXT"),
        ):
            try:
                db.execute(f"ALTER TABLE batch_runs ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError:
                pass
        try:
            db.execute("ALTER TABLE vton_item ADD COLUMN batch_id TEXT")
        except sqlite3.OperationalError:
            pass
        db.execute("CREATE INDEX IF NOT EXISTS idx_vton_item_batch ON vton_item(batch_id)")


def create_batch(task_id: str, csv_path: str, total_rows: int) -> None:
    with connect() as db:
        db.execute(
            """
            INSERT INTO batch_runs(task_id, status, csv_path, total_rows)
            VALUES (?, 'pending', ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET
                status='pending',
                csv_path=excluded.csv_path,
                total_rows=excluded.total_rows,
                updated_at=datetime('now')
            """,
            (task_id, csv_path, total_rows),
        )


def update_batch(task_id: str, status: str, processed: int = 0, failed: int = 0,
                 current_row: int = 0, results_path: Optional[str] = None,
                 error: Optional[str] = None) -> None:
    with connect() as db:
        db.execute(
            """
            UPDATE batch_runs SET
                status=?,
                processed=?,
                failed=?,
                current_row=?,
                results_path=COALESCE(?, results_path),
                error=?,
                updated_at=datetime('now')
            WHERE task_id=?
            """,
            (status, processed, failed, current_row, results_path, error, task_id),
        )


def update_mongo_batch(task_id: str, status: str, synced_normal: int = 0,
                       synced_failed: int = 0, error: Optional[str] = None) -> None:
    with connect() as db:
        db.execute(
            """
            UPDATE batch_runs SET
                mongo_sync_status=?,
                mongo_synced_normal=?,
                mongo_synced_failed=?,
                mongo_sync_error=?,
                updated_at=datetime('now')
            WHERE task_id=?
            """,
            (status, synced_normal, synced_failed, error, task_id),
        )


def get_batch(task_id: str) -> Optional[dict]:
    with connect() as db:
        row = db.execute("SELECT * FROM batch_runs WHERE task_id=?", (task_id,)).fetchone()
        return dict(row) if row else None


def upsert_item(record: dict) -> None:
    with connect() as db:
        db.execute(
            """
            INSERT INTO vton_item (
                batch_id, item_id, app_user_id, store_id, title, item_name, brand, gender,
                color, pattern, fabric, fit, item_image, lifecycle_status,
                vton_status, analysis_status, technical_json, analysis_json, error,
                rejection_reason, technical_status, raw_model_response, processed_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            ON CONFLICT(item_id) DO UPDATE SET
                batch_id=excluded.batch_id,
                app_user_id=excluded.app_user_id,
                store_id=excluded.store_id,
                title=excluded.title,
                item_name=excluded.item_name,
                brand=excluded.brand,
                gender=excluded.gender,
                color=excluded.color,
                pattern=excluded.pattern,
                fabric=excluded.fabric,
                fit=excluded.fit,
                item_image=excluded.item_image,
                lifecycle_status=excluded.lifecycle_status,
                vton_status=excluded.vton_status,
                analysis_status=excluded.analysis_status,
                technical_json=excluded.technical_json,
                analysis_json=excluded.analysis_json,
                error=excluded.error,
                rejection_reason=excluded.rejection_reason,
                technical_status=excluded.technical_status,
                raw_model_response=excluded.raw_model_response,
                processed_at=datetime('now'),
                updated_at=datetime('now')
            """,
            (
                record.get("batch_id"),
                record["item_id"], record.get("app_user_id"), record.get("store_id"),
                record.get("title"), record.get("item_name"), record.get("brand"),
                record.get("gender"), record.get("color"), record.get("pattern"),
                record.get("fabric"), record.get("fit"), record.get("item_image"),
                record.get("lifecycle_status"), record.get("vton_status", "pending"),
                record.get("analysis_status"), json.dumps(record.get("technical"), ensure_ascii=False),
                json.dumps(record.get("analysis"), ensure_ascii=False),
                record.get("error"),
                record.get("rejection_reason"),
                record.get("technical_status"),
                record.get("raw_model_response"),
            ),
        )


def upsert_failed_item(record: dict) -> None:
    with connect() as db:
        db.execute(
            """
            INSERT INTO vton_item_failed (
                batch_id, item_id, app_user_id, store_id, title, item_name, brand, gender,
                color, pattern, fabric, fit, item_image, lifecycle_status,
                failure_stage, failure_type, error, rejection_reason, technical_status,
                analysis_status, technical_json, analysis_json, raw_model_response,
                processed_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            ON CONFLICT(batch_id, item_id) DO UPDATE SET
                app_user_id=excluded.app_user_id,
                store_id=excluded.store_id,
                title=excluded.title,
                item_name=excluded.item_name,
                brand=excluded.brand,
                gender=excluded.gender,
                color=excluded.color,
                pattern=excluded.pattern,
                fabric=excluded.fabric,
                fit=excluded.fit,
                item_image=excluded.item_image,
                lifecycle_status=excluded.lifecycle_status,
                failure_stage=excluded.failure_stage,
                failure_type=excluded.failure_type,
                error=excluded.error,
                rejection_reason=excluded.rejection_reason,
                technical_status=excluded.technical_status,
                analysis_status=excluded.analysis_status,
                technical_json=excluded.technical_json,
                analysis_json=excluded.analysis_json,
                raw_model_response=excluded.raw_model_response,
                processed_at=datetime('now'),
                updated_at=datetime('now')
            """,
            (
                record.get("batch_id"),
                record["item_id"], record.get("app_user_id"), record.get("store_id"),
                record.get("title"), record.get("item_name"), record.get("brand"),
                record.get("gender"), record.get("color"), record.get("pattern"),
                record.get("fabric"), record.get("fit"), record.get("item_image"),
                record.get("lifecycle_status"), record.get("failure_stage"),
                record.get("failure_type"), record.get("error"),
                record.get("rejection_reason"), record.get("technical_status"),
                record.get("analysis_status"), json.dumps(record.get("technical"), ensure_ascii=False),
                json.dumps(record.get("analysis"), ensure_ascii=False),
                record.get("raw_model_response"),
            ),
        )


def get_items(offset: int = 0, limit: int = 100, batch_id: Optional[str] = None) -> list[dict]:
    with connect() as db:
        if batch_id:
            rows = db.execute(
                "SELECT * FROM vton_item WHERE batch_id=? ORDER BY CAST(item_id AS INTEGER), item_id LIMIT ? OFFSET ?",
                (batch_id, limit, offset),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM vton_item ORDER BY CAST(item_id AS INTEGER), item_id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            for key in ("technical_json", "analysis_json"):
                value = item.get(key)
                if value:
                    try:
                        item[key[:-5]] = json.loads(value)
                    except json.JSONDecodeError:
                        pass
                item.pop(key, None)
            items.append(item)
        return items


def get_dashboard_stats() -> dict:
    with connect() as db:
        total = db.execute("SELECT COUNT(*) FROM vton_item").fetchone()[0]
        def count(column: str, value: str) -> int:
            return db.execute(f"SELECT COUNT(*) FROM vton_item WHERE {column}=?", (value,)).fetchone()[0]
        return {
            "total": total,
            "approved": count("vton_status", "approved"),
            "rejected": count("vton_status", "rejected"),
            "pending": count("vton_status", "pending"),
            "analysis_run": count("analysis_status", "run"),
            "analysis_error": count("analysis_status", "error"),
        }
