"""HTTP client shared by every source: a generic User-Agent, per-host throttling
and bounded image downloads.

The User-Agent carries no personal details. Wikimedia and the Art Institute of
Chicago ask for contact details in it; set MATCH_CUT_CONTACT to a project URL or
shared mailbox if you want to add one.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import time
from urllib.parse import urljoin, urlparse

import requests

VERSION = "0.1.0"


def user_agent() -> str:
    contact = os.environ.get("MATCH_CUT_CONTACT", "").strip()
    base = f"match-cut/{VERSION} (public-domain image search tool"
    base += f"; {contact})" if contact else ")"
    # No library token: the Art Institute of Chicago's image server returns 403
    # to User-Agents containing "python-requests".
    return base


class HttpError(Exception):
    """A failed request, described by host and status only."""


class UnsafeUrl(ValueError):
    """A URL from third-party metadata that points somewhere we will not fetch."""


def check_url(url: str) -> None:
    """Fetch only https URLs whose host resolves to public addresses. Image URLs
    come from third-party metadata (Europeana's edmIsShownBy can be any host), so
    this keeps a hostile record from aiming us at localhost or the LAN."""
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise UnsafeUrl(f"refusing non-https URL on {u.hostname or '?'}")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise HttpError(f"{u.hostname}: DNS lookup failed") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise UnsafeUrl(f"refusing {u.hostname}: resolves to non-public address {ip}")


def check_peer(r: requests.Response) -> None:
    """Re-check the address the socket actually connected to. check_url resolves
    the name before connecting; a DNS answer that changes between the two
    (rebinding) is caught here, before the body is read."""
    conn = getattr(r.raw, "connection", None)
    sock = getattr(conn, "sock", None) if conn else None
    if sock is None:
        if r.is_redirect:
            return  # empty body, connection already released; the target is checked on the next hop
        r.close()
        raise UnsafeUrl(f"{urlparse(r.url).hostname}: cannot confirm the connected address")
    ip = ipaddress.ip_address(sock.getpeername()[0].split("%")[0])
    if not ip.is_global:
        r.close()
        raise UnsafeUrl(f"{urlparse(r.url).hostname}: connected to non-public address {ip}")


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

    def _get(self, url: str, **kw) -> requests.Response:
        """GET with redirects followed by hand, so every hop passes check_url.
        Errors name the host and status only: never the URL, which can carry a key."""
        origin = urlparse(url).hostname
        kw["stream"] = True  # read the peer address before any body is read
        for _ in range(6):
            check_url(url)
            self._wait(url)
            r = self.s.get(url, allow_redirects=False, timeout=self.timeout, **kw)
            check_peer(r)
            if r.is_redirect or r.status_code in (301, 302, 303, 307, 308):
                loc = r.headers.get("location")
                r.close()
                if not loc:
                    raise HttpError(f"{urlparse(url).hostname}: redirect without a location")
                url = urljoin(url, loc)
                kw.pop("params", None)  # the redirect target carries its own query
                if urlparse(url).hostname != origin and kw.get("headers"):
                    # Never carry a key to another host.
                    kw["headers"] = {k: v for k, v in kw["headers"].items()
                                     if k.lower() not in ("x-api-key", "authorization", "cookie")}
                continue
            return r
        raise HttpError(f"{urlparse(url).hostname}: too many redirects")

    def get_json(self, url: str, params=None, headers=None):
        r = self._get(url, params=params, headers=headers)
        host = urlparse(r.url).hostname
        ctype = r.headers.get("content-type", "")
        if r.status_code == 429 or (r.status_code in (200, 403, 503) and "html" in ctype and "json" not in ctype):
            raise RateLimited(f"{host}: HTTP {r.status_code} ({ctype or 'no content-type'})")
        if r.status_code >= 400:
            raise HttpError(f"{host}: HTTP {r.status_code}")
        return r.json()

    def download(self, url: str, dest: str, max_bytes: int = 30_000_000) -> int:
        """Stream an image to dest. Refuses non-image responses and oversized files."""
        with self._get(url) as r:
            host = urlparse(r.url).hostname
            if r.status_code == 429:
                raise RateLimited(f"{host}: HTTP 429")
            if r.status_code >= 400:
                raise HttpError(f"{host}: HTTP {r.status_code}")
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
