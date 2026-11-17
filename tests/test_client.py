"""Exercise real browser locators against representative mobile card markup."""

import unittest
from contextlib import redirect_stdout
from datetime import date
from io import StringIO

from dashboard.client import HubSpotDashboardClient


class CurrentJoinUrlTests(unittest.TestCase):
    def test_requires_started_client(self):
        client = HubSpotDashboardClient("unused", "unused")
        with self.assertRaisesRegex(RuntimeError, "Client is not started"):
            client.get_current_join_url()

    def test_reads_only_visible_banner_link_without_clicking(self):
        with HubSpotDashboardClient("unused", "unused") as client:
            for action, expected in (
                ('<a data-zoom-active href="https://meet.example/room?a=1&amp;b=2" '
                 'target="_blank" onclick="window.clicked=true" style="display:flex">Join on Zoom</a>',
                 'https://meet.example/room?a=1&b=2'),
                ('<a data-zoom-active href="https://meet.example/hidden" style="display:none">Join</a>', None),
                ('<span>Opens 4 min before class</span>', None),
                ('<a data-zoom-active>Join</a>', None),
                ('<a data-zoom-active href=" ">Join</a>', None),
            ):
                with self.subTest(action=action):
                    client.page.set_content(
                        '<a data-zoom-active href="https://meet.example/unrelated">Other link</a>'
                        f'<div id="teacher-next-lecture"><div>{action}</div></div>'
                    )
                    self.assertEqual(client.get_current_join_url(timeout_ms=100), expected)
                    self.assertFalse(client.page.evaluate('Boolean(window.clicked)'))
                    self.assertEqual(len(client.context.pages), 1)
            client.page.set_content('<p>No upcoming lecture</p>')
            self.assertIsNone(client.get_current_join_url(timeout_ms=100))

    def test_waits_for_link_loaded_or_revealed_after_authentication(self):
        with HubSpotDashboardClient("unused", "unused") as client:
            for initially_hidden in (False, True):
                with self.subTest(initially_hidden=initially_hidden):
                    client.page.set_content('<div id="teacher-next-lecture"></div>')
                    client.page.evaluate('''hidden => {
                        const banner = document.querySelector('#teacher-next-lecture');
                        const link = document.createElement('a');
                        link.setAttribute('data-zoom-active', '');
                        link.href = 'https://meet.example/current';
                        link.textContent = 'Join on Zoom';
                        if (hidden) {
                            link.style.display = 'none';
                            banner.append(link);
                        }
                        setTimeout(() => {
                            link.style.display = 'flex';
                            if (!hidden) banner.append(link);
                        }, 150);
                    }''', initially_hidden)
                    self.assertEqual(client.get_current_join_url(timeout_ms=2000),
                                     'https://meet.example/current')


class InactiveLessonTests(unittest.TestCase):
    def test_mobile_status_dots_filter_only_inactive_cards(self):
        statuses = {
            "active-main": "bg-blue-500",
            "active-exercise": "bg-emerald-500",
            "postponed-mobile": "bg-slate-400",
            "postponed-gray": "bg-gray-400",
            "transferred-out": "bg-orange-400",
        }
        cards = "".join(
            f'<div class="rounded-2xl border px-3 py-3">'
            f'<span class="mt-1 h-2.5 w-2.5 rounded-full flex-shrink-0 {color}"></span>'
            f'<div><p>{name}</p><p>7pm</p></div>'
            '<span class="rounded-lg bg-slate-200 text-slate-400">Join</span>'
            '</div>'
            for name, color in statuses.items()
        )
        html = (
            '<div class="overflow-hidden">'
            '<button phx-click="calendar_view_day" phx-value-date="2026-10-23"></button>'
            f'<div class="space-y-2 p-3">{cards}</div></div>'
        )
        with HubSpotDashboardClient("unused", "unused") as client:
            client.page.set_content(html)
            output = StringIO()
            with redirect_stdout(output):
                lessons = client.get_todays_lessons(today=date(2026, 10, 23))
        self.assertEqual([lesson.name for lesson in lessons], ["active-main", "active-exercise"])
        for name in ("postponed-mobile", "postponed-gray", "transferred-out"):
            self.assertIn(f": {name}", output.getvalue())
