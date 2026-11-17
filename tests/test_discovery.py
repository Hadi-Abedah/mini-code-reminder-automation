"""Scheduling checks using fixed clocks, local SQLite, and mocked discovery."""

import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore

from dashboard.helpers import Lesson
from scheduling.discovery import JOB_PREFIX, discover_and_register_jobs, plan_jobs
from scheduling.jobs import send_lesson_link
from scheduling.scheduler import create_scheduler


class PlanningTests(unittest.TestCase):
    def test_source_zone_not_os_or_message_display_zone(self):
        now = datetime(2026, 11, 17, 10, tzinfo=timezone.utc)
        lesson = Lesson(date(2026, 11, 17), '7pm', 'lesson')
        jobs = plan_jobs([lesson, lesson], {'lesson': '123@g.us'},
                         source_zone=ZoneInfo('Asia/Damascus'), now=now)
        self.assertEqual(len(jobs), 1)
        job = next(iter(jobs.values()))
        self.assertEqual(job['run_date'], datetime(2026, 11, 17, 15, 58, tzinfo=timezone.utc))
        self.assertEqual(job['kwargs'], {'group_id': '123@g.us'})

    def test_daylight_saving_and_minute_precision(self):
        for day, hour in ((date(2026, 7, 1), 15), (date(2026, 12, 1), 16)):
            now = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
            jobs = plan_jobs([Lesson(day, '5:30pm', 'lesson')], {'lesson': '123@g.us'},
                             source_zone=ZoneInfo('Europe/Amsterdam'), now=now)
            self.assertEqual(next(iter(jobs.values()))['run_date'],
                             datetime(day.year, day.month, day.day, hour, 28, tzinfo=timezone.utc))

    def test_source_day_can_differ_from_utc_and_skips_past_or_unmapped(self):
        now = datetime(2026, 11, 16, 22, tzinfo=timezone.utc)
        today = date(2026, 11, 17)
        lessons = [Lesson(today, '2am', 'lesson'), Lesson(today, '1:02am', 'lesson'),
                   Lesson(today, '12am', 'lesson'), Lesson(today, '3am', 'unknown'),
                   Lesson(date(2026, 11, 18), '2am', 'lesson')]
        jobs = plan_jobs(lessons, {'lesson': '123@g.us'}, source_zone=ZoneInfo('Asia/Damascus'), now=now)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(next(iter(jobs.values()))['run_date'],
                         datetime(2026, 11, 16, 22, 58, tzinfo=timezone.utc))

    def test_jobs_persist_group_argument_without_serializing_scheduler(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'jobs.sqlite'
            scheduler = create_scheduler(database)
            store = scheduler._jobstores['default']
            store.start(scheduler, 'default')
            try:
                jobs = plan_jobs([Lesson(date(2030, 1, 1), '7pm', 'lesson')],
                                 {'lesson': '123@g.us'}, source_zone=ZoneInfo('UTC'),
                                 now=datetime(2030, 1, 1, tzinfo=timezone.utc))
                specification = next(iter(jobs.values()))
                job = scheduler.add_job(send_lesson_link, trigger='date', **specification)
                # Persist without starting a scheduler that could send real messages.
                job._modify(next_run_time=specification['run_date'], misfire_grace_time=1,
                            coalesce=True, max_instances=1)
                store.add_job(job)
                reader = SQLAlchemyJobStore(url=f'sqlite:///{database}')
                reader.start(scheduler, 'default')
                try:
                    restored = reader.lookup_job(job.id)
                    self.assertEqual(restored.kwargs, {'group_id': '123@g.us'})
                    self.assertEqual(restored.func, send_lesson_link)
                    self.assertEqual(restored.next_run_time, specification['run_date'])
                finally:
                    reader.shutdown()
            finally:
                store.shutdown()


class DiscoveryTests(unittest.TestCase):
    def test_reconciles_only_owned_jobs_after_successful_discovery(self):
        planned = {JOB_PREFIX + 'new': {'id': JOB_PREFIX + 'new', 'name': 'lesson',
                   'run_date': datetime(2030, 1, 1, tzinfo=timezone.utc),
                   'kwargs': {'group_id': '123@g.us'}}}
        scheduler = Mock()
        scheduler.get_jobs.return_value = [Mock(id=JOB_PREFIX + 'old'), Mock(id='unrelated')]
        with patch('scheduling.discovery.load_dotenv'), \
             patch.dict('os.environ', {'HUBSPOT_EMAIL': 'test', 'HUBSPOT_PASSWORD': 'test'}), \
             patch('scheduling.discovery.load_groups', return_value={}), \
             patch('scheduling.discovery.HubSpotDashboardClient') as client, \
             patch('scheduling.discovery.plan_jobs', return_value=planned):
            self.assertEqual(discover_and_register_jobs(scheduler), planned)
            client.return_value.__enter__.return_value.authenticate.assert_called_once()
        scheduler.remove_job.assert_called_once_with(JOB_PREFIX + 'old', jobstore='default')
        scheduler.add_job.assert_called_once_with(
            send_lesson_link, trigger='date', jobstore='default', replace_existing=True,
            misfire_grace_time=1, **next(iter(planned.values())))

    def test_failed_scrape_preserves_existing_jobs(self):
        scheduler = Mock()
        with patch('scheduling.discovery.load_dotenv'), \
             patch.dict('os.environ', {'HUBSPOT_EMAIL': 'test', 'HUBSPOT_PASSWORD': 'test'}), \
             patch('scheduling.discovery.load_groups', return_value={}), \
             patch('scheduling.discovery.HubSpotDashboardClient') as client:
            client.return_value.__enter__.return_value.authenticate.side_effect = RuntimeError('offline')
            with self.assertRaisesRegex(RuntimeError, 'offline'):
                discover_and_register_jobs(scheduler)
        scheduler.add_job.assert_not_called()
        scheduler.remove_job.assert_not_called()
