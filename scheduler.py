import fcntl
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import schedule
from dotenv import load_dotenv

from local_batch import process_csv
from sqlite_store import initialize


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV = BASE_DIR / "ecomm.items.csv"
LOCK_FILE = BASE_DIR / "batch_work" / "scheduler.lock"
LOG_FILE = BASE_DIR / "batch_work" / "scheduler.log"


def log(message: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as output:
        output.write(f"{datetime.now().isoformat()} {message}\n")
    print(message, flush=True)


def run_scheduled_batch() -> None:
    configured_csv = os.getenv("SCHEDULED_CSV_PATH", "").strip()
    csv_path = Path(configured_csv) if configured_csv else DEFAULT_CSV
    if not csv_path.exists():
        log(f"Scheduled CSV not found: {csv_path}")
        return

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_FILE.open("w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("Another scheduled batch is running; skipping.")
            return

        log(f"Starting scheduled batch: {csv_path}")
        try:
            result = process_csv(str(csv_path))
            log(f"Completed scheduled batch: {result}")
        except Exception as exc:
            log(f"Scheduled batch failed: {type(exc).__name__}: {exc}")


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    initialize()
    interval = int(os.getenv("SCHEDULE_INTERVAL_MINUTES", "60"))
    schedule.every(interval).minutes.do(run_scheduled_batch)
    log(f"Scheduler started; interval={interval} minutes")

    while True:
        schedule.run_pending()
        time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Scheduler stopped")
        sys.exit(0)
