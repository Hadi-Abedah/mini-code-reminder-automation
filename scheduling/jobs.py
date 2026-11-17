"""Job functions called by the reminder scheduler."""

import os
from pathlib import Path

from dotenv import load_dotenv

from dashboard.client import HubSpotDashboardClient
from whatsapp import send_links


def send_lesson_link(group_id: str) -> None:
    """Fetch the current class link and send it to the stored destination group.

    Missing links and browser errors fail the job; retries are not configured.
    """
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    email = os.environ.get("HUBSPOT_EMAIL")
    password = os.environ.get("HUBSPOT_PASSWORD")
    if not email or not password:
        raise RuntimeError("Set HUBSPOT_EMAIL and HUBSPOT_PASSWORD before running")

    with HubSpotDashboardClient(email, password, headless=True) as client:
        client.authenticate()
        url = client.get_current_join_url()

    if url is None:
        raise RuntimeError("The class link is not available after waiting for the dashboard")
    send_links(group_id, url)
