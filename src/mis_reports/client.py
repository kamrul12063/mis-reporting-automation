"""Small HTTP client for the factory MIS (an ASP.NET web application).

The MIS had no export API, so reports were pulled from the same JSON
endpoints the web pages call. Credentials are never stored in code: they
come from environment variables or an interactive prompt.
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Iterator

import requests

from .config import Settings

log = logging.getLogger(__name__)


class MisClient:
    def __init__(self, settings: Settings, session: requests.Session | None = None):
        self.settings = settings
        self.session = session or requests.Session()
        self.session.headers.update({"X-Requested-With": "XMLHttpRequest"})

    def login(self) -> None:
        resp = self.session.post(
            self.settings.base_url,
            data={"EmployeeId": self.settings.user, "password": self.settings.password},
            timeout=self.settings.timeout,
        )
        resp.raise_for_status()
        if "ASP.NET_SessionId" not in self.session.cookies:
            raise RuntimeError("Login failed: no session cookie returned")
        log.info("Logged in to MIS")

    def post_json(self, endpoint: str, payload: dict, retries: int = 3):
        url = self.settings.base_url.rstrip("/") + "/" + endpoint.lstrip("/")
        for attempt in range(1, retries + 1):
            try:
                resp = self.session.post(url, json=payload, timeout=self.settings.timeout)
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError) as exc:
                if attempt == retries:
                    raise
                wait = 2**attempt
                log.warning("%s failed (%s), retry in %ss", endpoint, exc, wait)
                time.sleep(wait)


def date_windows(start: date, end: date, days: int = 90) -> Iterator[tuple[date, date]]:
    """Split a long period into windows (the MIS times out on large ranges)."""
    window_end = end
    while window_end >= start:
        window_start = max(start, window_end - timedelta(days=days))
        yield window_start, window_end
        window_end = window_start - timedelta(days=1)


def mis_date(d: date) -> str:
    return d.strftime("%d-%b-%Y")
