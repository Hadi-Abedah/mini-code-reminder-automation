import json
import os
import tempfile
import subprocess
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from dashboard.helpers import Lesson
from whatsapp import build_messages, lesson_today, load_groups, send_links, send_messages, send_lock


class RoutingTests(unittest.TestCase):
    def test_link_bridge_passes_plain_url_and_holds_lock(self):
        url = 'https://example.com/join?a=1&b=2'
        with tempfile.TemporaryDirectory() as directory, patch('whatsapp.ROOT', Path(directory)), \
             patch.dict(os.environ, {'NODE_BINARY': 'node'}):
            def check_call(command, **kwargs):
                self.assertEqual(command[-1], '--send-link')
                self.assertEqual(json.loads(kwargs['input']), [{'groupId': '123@g.us', 'text': url}])
                with self.assertRaisesRegex(RuntimeError, 'Another WhatsApp'):
                    with send_lock():
                        self.fail('Link sending did not hold the lock')
            with patch('whatsapp.subprocess.run', side_effect=check_call) as run:
                send_links('123@g.us', url)
                run.assert_called_once()
            with send_lock():
                pass

    def test_link_bridge_releases_lock_after_sender_failure(self):
        with tempfile.TemporaryDirectory() as directory, patch('whatsapp.ROOT', Path(directory)), \
             patch.dict(os.environ, {'NODE_BINARY': 'node'}), \
             patch('whatsapp.subprocess.run', side_effect=subprocess.CalledProcessError(1, 'node')):
            with self.assertRaises(SystemExit):
                send_links('123@g.us', 'https://example.com/join')
            with send_lock():
                pass

    def setUp(self):
        patcher = patch.dict(os.environ, {"LESSON_TIMEZONE": "Asia/Damascus"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_routes_exact_names_and_deduplicates(self):
        lesson = Lesson(date(2026, 9, 27), "8pm", "scratch-1-177")
        messages = build_messages([lesson, lesson, Lesson(lesson.day, "9pm", "other")],
                                  {lesson.name: "120363123@g.us"})
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["text"], "Reminder: scratch-1-177\nToday, 2026-09-27 at 7pm (Dutch time)")
        self.assertEqual(messages[0]["groupId"], "120363123@g.us")
        self.assertEqual(messages[0]["time"], "8pm")

    def test_mixed_lesson_times_preserve_minutes(self):
        times = ("5:30pm", "7pm", "8pm", "12:30pm")
        lessons = [Lesson(date(2026, 10, 7), time, "lesson") for time in times]
        messages = build_messages(lessons, {"lesson": "123@g.us"})
        for message, original, expected in zip(messages, times, ("4:30pm", "6pm", "7pm", "11:30am")):
            self.assertEqual(message["text"], f"Reminder: lesson\nToday, 2026-10-07 at {expected} (Dutch time)")
            self.assertEqual(message["time"], original)
        self.assertEqual(len(messages), 4)

    def test_empty_lessons_do_not_launch_node(self):
        self.assertEqual(build_messages([], {}), [])
        with patch("whatsapp.subprocess.run") as run:
            send_messages([])
            run.assert_not_called()

    def test_bad_mapping_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory) / "groups.json"
            for value in ([], {"lesson": "someone@s.whatsapp.net"}, {"lesson": 123}):
                filename.write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    load_groups(filename)
            filename.write_text('{"lesson": "123-456@g.us"}')
            self.assertEqual(load_groups(filename), {"lesson": "123-456@g.us"})

    def test_source_date_crosses_utc_midnight_boundary(self):
        self.assertEqual(lesson_today(datetime(2026, 9, 26, 22, tzinfo=timezone.utc)), date(2026, 9, 27))
        self.assertEqual(lesson_today(datetime(2026, 1, 26, 22, 30, tzinfo=timezone.utc)), date(2026, 1, 27))

    def test_dutch_daylight_saving_uses_lesson_date(self):
        for day, expected in ((date(2026, 7, 1), "6:30pm"),
                              (date(2026, 1, 1), "5:30pm"),
                              (date(2026, 10, 24), "6:30pm"),
                              (date(2026, 10, 25), "5:30pm")):
            with self.subTest(day=day):
                message = build_messages([Lesson(day, "7:30pm", "lesson")], {"lesson": "123@g.us"})[0]
                self.assertIn(f"at {expected} (Dutch time)", message["text"])
                self.assertEqual(message["time"], "7:30pm")
                self.assertEqual(message["date"], day.isoformat())

    def test_conversion_changes_display_date_without_changing_identity(self):
        message = build_messages([Lesson(date(2026, 1, 1), "12:30am", "lesson")], {"lesson": "123@g.us"})[0]
        self.assertEqual(message["text"], "Reminder: lesson\n2025-12-31 at 10:30pm (Dutch time)")
        self.assertEqual(message["date"], "2026-01-01")

    def test_source_timezone_is_configurable(self):
        with patch.dict(os.environ, {"LESSON_TIMEZONE": "Europe/London"}):
            message = build_messages([Lesson(date(2026, 1, 1), "7pm", "lesson")], {"lesson": "123@g.us"})[0]
            self.assertIn("at 8pm (Dutch time)", message["text"])
            self.assertEqual(lesson_today(datetime(2026, 1, 1, 23, tzinfo=timezone.utc)), date(2026, 1, 1))

    def test_subprocess_gets_structured_json(self):
        payload = [{"name": "hello ' \" world"}]
        with patch("whatsapp.subprocess.run") as run:
            send_messages(payload)
            self.assertEqual(json.loads(run.call_args.kwargs["input"]), payload)
            self.assertTrue(run.call_args.kwargs["check"])

    def test_sender_error_keeps_exit_code_without_python_traceback(self):
        with patch("whatsapp.subprocess.run", side_effect=subprocess.CalledProcessError(1, "node")):
            with self.assertRaises(SystemExit) as error:
                send_messages([{"name": "test"}])
            self.assertEqual(error.exception.code, 1)

    def test_lock_prevents_overlapping_runs(self):
        with tempfile.TemporaryDirectory() as directory, patch("whatsapp.ROOT", Path(directory)):
            with send_lock():
                with self.assertRaisesRegex(RuntimeError, "Another WhatsApp"):
                    with send_lock():
                        self.fail("Second run acquired the lock")
            with send_lock():
                pass

    def test_default_command_does_not_load_groups_or_send(self):
        import main
        with patch("sys.argv", ["main.py"]), \
             patch.dict("os.environ", {"HUBSPOT_EMAIL": "test", "HUBSPOT_PASSWORD": "test", "HEADLESS": "true"}), \
             patch.object(main, "HubSpotDashboardClient") as client, \
             patch.object(main, "load_groups") as groups, \
             patch.object(main, "send_messages") as send:
            client.return_value.__enter__.return_value.get_todays_lessons.return_value = []
            main.main()
            groups.assert_not_called()
            send.assert_not_called()

    def test_dry_run_never_sends(self):
        import main
        with tempfile.TemporaryDirectory() as directory:
            mapping = Path(directory) / "groups.json"
            mapping.write_text('{"lesson": "123@g.us"}')
            with patch("sys.argv", ["main.py", "--send-whatsapp", "--dry-run", "--groups", str(mapping)]), \
                 patch.dict("os.environ", {"HUBSPOT_EMAIL": "test", "HUBSPOT_PASSWORD": "test", "HEADLESS": "true"}), \
                 patch.object(main, "HubSpotDashboardClient") as client, \
                 patch.object(main, "send_messages") as send:
                client.return_value.__enter__.return_value.get_todays_lessons.return_value = [Lesson(date(2026, 9, 27), "8pm", "lesson")]
                main.main()
                send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
