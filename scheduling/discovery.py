"""Discover today's lessons and register their link-sending jobs."""

import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from dashboard.client import HubSpotDashboardClient
from scheduling.jobs import send_lesson_link
from whatsapp import ROOT, load_groups

JOB_PREFIX = "lesson-link:"
logger = logging.getLogger(__name__)


def plan_jobs(lessons, groups, *, source_zone: ZoneInfo, now: datetime):
    """Build future jobs for the source-zone day, without changing the scheduler."""
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    today = now.astimezone(source_zone).date()
    planned = {}
    for lesson in lessons:
        group_id = groups.get(lesson.name)
        if lesson.day != today or group_id is None:
            continue
        value = lesson.time.strip()
        parsed_time = datetime.strptime(value, "%I:%M%p" if ":" in value else "%I%p").time()
        starts_at = datetime.combine(lesson.day, parsed_time, tzinfo=source_zone)
        run_at = starts_at.astimezone(timezone.utc) - timedelta(minutes=3)
        if run_at <= now:
            continue
        identity = json.dumps([lesson.day.isoformat(), lesson.name, lesson.time, group_id])
        job_id = JOB_PREFIX + hashlib.sha256(identity.encode()).hexdigest()
        planned[job_id] = {
            "id": job_id,
            "name": f"{lesson.name} → {group_id}",
            "run_date": run_at,
            "kwargs": {"group_id": group_id},
        }
    return planned


def discover_and_register_jobs(scheduler=None):
    """Scrape today and reconcile jobs; omit scheduler for a read-only preview."""
    load_dotenv(ROOT / ".env")
    source_zone = ZoneInfo(os.environ.get("LESSON_TIMEZONE", "Asia/Damascus"))
    email = os.environ.get("HUBSPOT_EMAIL")
    password = os.environ.get("HUBSPOT_PASSWORD")
    if not email or not password:
        raise RuntimeError("Set HUBSPOT_EMAIL and HUBSPOT_PASSWORD before running")
    groups = load_groups(ROOT / "groups.json")
    today = datetime.now(source_zone).date()
    with HubSpotDashboardClient(email, password, headless=True) as client:
        client.authenticate()
        lessons = client.get_todays_lessons(today=today)
    now = datetime.now(timezone.utc)
    if now.astimezone(source_zone).date() != today:
        raise RuntimeError("Date changed during discovery; run discovery again")
    # Finish scraping and parsing before modifying any existing jobs.
    planned = plan_jobs(lessons, groups, source_zone=source_zone, now=now)
    if scheduler is not None:
        for job in scheduler.get_jobs(jobstore="default"):
            if job.id.startswith(JOB_PREFIX) and job.id not in planned:
                scheduler.remove_job(job.id, jobstore="default")
        for job in planned.values():
            scheduler.add_job(
                send_lesson_link, trigger="date", jobstore="default",
                replace_existing=True, misfire_grace_time=1, **job,
            )
    for job in planned.values():
        logger.info("%s at %s (UTC)", job["name"], job["run_date"].isoformat())
    logger.info("%s %d lesson jobs", "Registered" if scheduler else "Previewed", len(planned))
    return planned


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    discover_and_register_jobs()
