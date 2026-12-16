# Copied from the SMAPS platform's gatherer: travisrcarlson/smaps-platform at 7340e7e,
# services/api/gatherer/smaps_gatherer/fetch.py. Below the marker line the file is the platform's, unchanged.
# --- the platform's file ---
"""Fetching politely (design section 7.3), ported from the venue websites trial's Host (pass2.py, 12 December 2026).

Robots files are obeyed with their crawl delays; at least 1.5 seconds pass between two requests to a site, and
one request is made at a time; a crawl delay over 20 seconds means the home page only; at most 32 requests a site;
certificates are always checked. A refusal (401, 403, 429, 451, or a bot check) is recorded and never worked
around. Pages are not kept: the body goes back to the caller and nothing is written to disk.
"""
import re
import ssl
import time
import urllib.error
import urllib.request
import urllib.robotparser
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import urlparse

# The reader's name. Its address leads to "About this pilot", which carries Travis's contact line (plan 3, spec 5.5).
# Robots files that name smaps-research-pilot still match it: robotparser compares the part before the first "/".
UA = 'smaps-research-pilot/0.1 (+https://smaps-api.travisrcarlson.workers.dev/#pilot)'
GAP = 1.5
MAX_REQ = 32
SLOW_OVER = 20          # seconds of crawl delay above which only the home page is read
MAX_BYTES = 3_000_000
TIMEOUT = 30
CHALLENGE = re.compile(r'(just a moment|cf-chl|challenge-platform|attention required|are you a robot|ddos-guard|'
                       r'sucuri website firewall|checking your browser|bunny-shield|establishing a secure connection)',
                       re.I)

# A transport answers (status or error text, the address after redirects, body).
Transport = Callable[[str, dict[str, str]], tuple[int | str, str, bytes | None]]


def ssl_context() -> ssl.SSLContext:
    """The default context: certificates and host names are checked, never switched off."""
    return ssl.create_default_context()


def urllib_transport(url: str, headers: dict[str, str]) -> tuple[int | str, str, bytes | None]:
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ssl_context()) as r:
            return r.status, r.geturl(), r.read(MAX_BYTES)
    except urllib.error.HTTPError as e:
        body = None
        try:
            body = e.read(100_000)
        except Exception:
            pass
        return e.code, url, body
    except Exception as e:
        return f'error: {type(e).__name__}', url, None


def refused(status: int | str, body: bytes | None) -> bool:
    """A refusal: 401, 403, 429 or 451, or a bot-check page (even one that answers 200)."""
    if status in (401, 403, 429, 451):
        return True
    if body and status in (200, 503) and len(body) < 60_000 and CHALLENGE.search(body.decode('utf-8', 'replace')):
        return True
    return False


def decode(body: bytes) -> str:
    for enc in ('utf-8', 'cp1252'):
        try:
            return body.decode(enc)
        except UnicodeDecodeError:
            continue
    return body.decode('utf-8', 'replace')


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class Host:
    """One site, read one request at a time with a gap between requests and a budget of requests."""

    def __init__(self, base_url: str, transport: Transport, *, gap: float = GAP, max_requests: int = MAX_REQ,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        p = urlparse(base_url)
        self.scheme, self.host = p.scheme or 'https', p.netloc
        self.transport, self.sleep, self.clock = transport, sleep, clock
        self.gap, self.max_requests = gap, max_requests
        self.last: float | None = None
        self.requests = 0
        self.rp: urllib.robotparser.RobotFileParser | None = None
        self.robots_status: int | str | None = None
        self.robots_allows: bool | None = None
        self.crawl_delay: float | None = None
        self.refused = False
        self.slow = False
        self.sitemaps: list[str] = []
        self.pages: list[dict] = []
        self.cache: dict[str, tuple[int | str, str, bytes | None]] = {}

    @property
    def base_url(self) -> str:
        return f'{self.scheme}://{self.host}/'

    def get(self, url: str, accept: str | None = None) -> tuple[int | str, str, bytes | None]:
        if url in self.cache:
            return self.cache[url]
        if self.requests >= self.max_requests or (self.slow and self.requests >= 2):
            return 'budget', url, None
        if self.last is not None:
            wait = self.gap - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
        self.last = self.clock()
        self.requests += 1
        headers = {'User-Agent': UA, 'Accept-Language': 'nl,en;q=0.8'}
        if accept:
            headers['Accept'] = accept
        result = self.transport(url, headers)
        status, _, body = result
        outcome = 'blocked' if refused(status, body) else 'read' if status == 200 else 'error'
        self.pages.append({'url': url, 'at': _utc_now(), 'status': status if isinstance(status, int) else None,
                           'outcome': outcome, 'credits': 0})
        if status == 200:
            self.cache[url] = result
        return result

    def robots(self) -> None:
        """Reads the site's robots file: its rules, its crawl delay and its site maps."""
        status, _, body = self.get(f'{self.scheme}://{self.host}/robots.txt')
        rp = urllib.robotparser.RobotFileParser()
        if status == 200 and body is not None:
            lines = body.decode('utf-8', 'replace').splitlines()
            rp.parse(lines)
            self.sitemaps = [line.split(':', 1)[1].strip() for line in lines if line.lower().startswith('sitemap:')]
            delay = rp.crawl_delay(UA)
            if delay:
                self.crawl_delay = float(delay)
                self.gap = max(GAP, float(delay))
                if self.gap > SLOW_OVER:  # obeyed, but then only the home page is read
                    self.slow = True
        elif status in (401, 403):
            rp.disallow_all = True
        else:
            rp.allow_all = True
        self.rp, self.robots_status = rp, status
        self.refused = refused(status, body)
        self.robots_allows = False if self.refused else rp.can_fetch(UA, self.base_url)

    def allowed(self, url: str) -> bool:
        return self.rp.can_fetch(UA, url) if self.rp else False
