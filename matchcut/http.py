"""HTTP client shared by every source: a generic User-Agent, per-host throttling
and bounded image downloads.

The User-Agent carries no personal details. Wikimedia and the Art Institute of
Chicago ask for contact details in it; set MATCH_CUT_CONTACT to a project URL or
shared mailbox if you want to add one.
"""

from __future__ import annotations

import os
import time
from urllib.parse import urlparse

import requests

VERSION = "0.1.0"


def user_agent() -> str:
    contact = os.environ.get("MATCH_CUT_CONTACT", "").strip()
    base = f"match-cut/{VERSION} (public-domain image search tool"
    base += f"; {contact})" if contact else ")"
    # No library token: the Art Institute of Chicago's image server returns 403
    # to User-Agents containing "python-requests".
    return base


class RateLimited(Exception):
    """The source refused us (429 or a CAPTCHA page). Stop calling it this run."""


class Client:
    # Minimum seconds between requests, per host. Values come from each API's
    # published limit, with headroom (see implementation-notes.md).
    DEFAULT_INTERVALS = {
        "www.loc.gov": 3.5,             # 20 requests/minute, 1 h block if exceeded
        "tile.loc.gov": 0.5,            # 150/minute for storage services
        "api.artic.edu": 1.1,           # 60/minute anonymous
        "www.artic.edu": 1.1,
        "collectionapi.metmuseum.org": 0.1,  # 80/second
        "images.metmuseum.org": 0.1,
        "commons.wikimedia.org": 0.5,
        "upload.wikimedia.org": 0.5,
        "archive.org": 1.0,
        "openaccess-api.clevelandart.org": 0.3,
        "openaccess-cdn.clevelandart.org": 0.2,
        "api.si.edu": 0.5,
        "api.europeana.eu": 0.5,
    }

    def __init__(self, intervals: dict[str, float] | None = None, timeout: float = 30.0):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = user_agent()
        self.intervals = dict(self.DEFAULT_INTERVALS)
        if intervals:
            self.intervals.update(intervals)
        self.timeout = timeout
        self._last: dict[str, float] = {}

    def _wait(self, url: str) -> None:
        host = urlparse(url).hostname or ""
        gap = self.intervals.get(host, 0.5)
        last = self._last.get(host)
        if last is not None:
            sleep = gap - (time.monotonic() - last)
            if sleep > 0:
                time.sleep(sleep)
        self._last[host] = time.monotonic()

    def get_json(self, url: str, params=None, headers=None):
        self._wait(url)
        r = self.s.get(url, params=params, headers=headers, timeout=self.timeout)
        ctype = r.headers.get("content-type", "")
        if r.status_code == 429 or (r.status_code in (200, 403, 503) and "html" in ctype and "json" not in ctype):
            raise RateLimited(f"{urlparse(url).hostname}: HTTP {r.status_code} ({ctype or 'no content-type'})")
        r.raise_for_status()
        return r.json()

    def download(self, url: str, dest: str, max_bytes: int = 30_000_000) -> int:
        """Stream an image to dest. Refuses non-image responses and oversized files."""
        self._wait(url)
        with self.s.get(url, stream=True, timeout=self.timeout) as r:
            if r.status_code == 429:
                raise RateLimited(f"{urlparse(url).hostname}: HTTP 429")
            r.raise_for_status()
            ctype = r.headers.get("content-type", "")
            if not ctype.startswith("image/"):
                raise ValueError(f"not an image: {ctype}")
            n = 0
            with open(dest, "wb") as f:
                for chunk in r.iter_content(65536):
                    n += len(chunk)
                    if n > max_bytes:
                        raise ValueError("image too large")
                    f.write(chunk)
        return n
