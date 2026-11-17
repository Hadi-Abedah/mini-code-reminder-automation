"""Verify reminder jobs without live dashboard or WhatsApp connections."""

import unittest
from unittest.mock import patch

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from scheduling.jobs import send_lesson_link


class SendLessonLinkTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict('os.environ', {
            'HUBSPOT_EMAIL': 'test@example.com', 'HUBSPOT_PASSWORD': 'test-password',
        }, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        for name in ('load_dotenv', 'HubSpotDashboardClient', 'send_links'):
            patcher = patch(f'scheduling.jobs.{name}')
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.context = self.HubSpotDashboardClient.return_value
        self.context.__exit__.return_value = False
        self.client = self.context.__enter__.return_value

    def test_sends_exact_url_after_browser_closes(self):
        url = 'https://meet.example/room?a=1&b=2'
        self.client.get_current_join_url.return_value = url

        def check_send(group_id, text):
            self.context.__exit__.assert_called_once_with(None, None, None)
            self.assertEqual((group_id, text), ('123@g.us', url))

        self.send_links.side_effect = check_send
        send_lesson_link('123@g.us')
        self.HubSpotDashboardClient.assert_called_once_with(
            'test@example.com', 'test-password', headless=True,
        )
        self.client.authenticate.assert_called_once_with()
        self.client.get_current_join_url.assert_called_once_with()
        self.send_links.assert_called_once_with('123@g.us', url)

    def test_missing_credentials_do_not_open_browser(self):
        with patch.dict('os.environ', {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'HUBSPOT_EMAIL'):
                send_lesson_link('123@g.us')
        self.HubSpotDashboardClient.assert_not_called()
        self.send_links.assert_not_called()

    def test_missing_link_closes_browser_without_sending(self):
        self.client.get_current_join_url.return_value = None
        with self.assertRaisesRegex(RuntimeError, 'link is not available'):
            send_lesson_link('123@g.us')
        self.context.__exit__.assert_called_once()
        self.send_links.assert_not_called()

    def test_browser_timeouts_propagate_without_sending(self):
        for method in ('authenticate', 'get_current_join_url'):
            with self.subTest(method=method):
                self.context.__exit__.reset_mock()
                operation = getattr(self.client, method)
                operation.side_effect = PlaywrightTimeoutError('timed out')
                with self.assertRaises(PlaywrightTimeoutError):
                    send_lesson_link('123@g.us')
                self.context.__exit__.assert_called_once()
                self.send_links.assert_not_called()
                operation.side_effect = None
