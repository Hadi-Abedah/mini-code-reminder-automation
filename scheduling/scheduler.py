"""Run the reminder scheduler with ``python -m scheduling.scheduler``."""

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy.engine import URL
from dotenv import load_dotenv

from scheduling.discovery import discover_and_register_jobs

DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "scheduler.sqlite"


def create_scheduler(database_path: Path = DATABASE_PATH) -> BlockingScheduler:
    """Configure one scheduler process with a persistent SQLite job store."""
    database_path = Path(database_path).resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    return BlockingScheduler(
        jobstores={
            "discovery": MemoryJobStore(),
            "default": SQLAlchemyJobStore(
                url=URL.create("sqlite", database=str(database_path)),
            ),
        },
        timezone="UTC",
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    scheduler = create_scheduler()
    load_dotenv(DATABASE_PATH.parents[1] / ".env")
    source_zone = ZoneInfo(os.environ.get("LESSON_TIMEZONE", "Asia/Damascus"))
    # Discovery needs the running scheduler object, which cannot be saved to SQLite.
    # Keep discovery in RAM; save individual lesson jobs to SQLite.
    scheduler.add_job(
        discover_and_register_jobs, trigger="cron", hour=0, minute=0,
        timezone=source_zone, next_run_time=datetime.now(timezone.utc),
        args=[scheduler], id="discover-today", jobstore="discovery",
        coalesce=True, max_instances=1, misfire_grace_time=300,
    )
    logging.info("Starting scheduler; database: %s", DATABASE_PATH)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        if scheduler.running:
            scheduler.shutdown()


if __name__ == "__main__":
    main()
