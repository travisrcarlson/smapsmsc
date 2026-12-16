"""Reads the city calendar's pages through Firecrawl, once each, and saves them in the page store.

The calendar (denhaag.com) refuses the direct reader, and Travis chose on 12 December 2026 to read it through
Firecrawl. The calendar's robots file is read first, through the same call, and obeyed for three names: the pilot
reader's, Firecrawl's reader's and '*'. At least 5 seconds pass between two requests, and more if the robots file
asks for more. A page or a robots file that the site refuses stops the run, and the next run needs a person's word
(--after-refusal); the refused page is not asked for again. Five errors in a row stop the run too. The gap and a
refusal are the calendar's, whichever of the two folders the request was made for: each run reads the other
folder's log beside its own. No other site is ever read here: a venue's site that refused the direct reader is
left alone.

Each page is asked for once, fresh (maxAge 0), through Firecrawl's basic proxy. Firecrawl's default ("auto") tries
again through a second kind of proxy when the first is refused, which would hide a refusal from this reader.

The key comes from the environment variable FIRECRAWL_API_KEY and from nowhere else. It is never printed, logged
or written to a file.

    python -m intake.read_calendar [--limit N] [--final-test] [--after-refusal]

Only the standard library is used. The command prints counts only.
"""
import argparse
import html as html_lib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import intake
from intake.fetch import refused, ssl_context
from intake.read_direct import (Counts, adopt_saved, distinct_urls, gap_left, is_calendar, plain_address,
                                stores_and_links)
from intake.store import PageStore, same_site, utc_stamp

SCRAPE = "https://api.firecrawl.dev/v2/scrape"
CREDITS = "https://api.firecrawl.dev/v2/team/credit-usage"
KEY_NAME = "FIRECRAWL_API_KEY"
CAL_GAP = 5.0                 # seconds between two requests, at least
RATE_WAIT = 30.0              # seconds to wait once when Firecrawl answers 429
ERRORS_IN_A_ROW = 5           # this many errors one after another stop the run
NEEDS_WORD = "the site refused the last request; a new run needs --after-refusal"
STOPS = {401: "Firecrawl did not accept the key (401)", 402: "out of credits",
         403: "Firecrawl refused the call (403)", 429: "Firecrawl's rate limit"}     # Firecrawl's own answers
ROBOT_NAMES = ("smaps-research-pilot", "FirecrawlAgent", "*")
NO_KEY = f"""No key found. The calendar reader takes its key from the environment variable {KEY_NAME}.
Set it once: open Start, search for "Edit environment variables for your account", and under User variables
choose New, with the name {KEY_NAME} and the key as its value. Then open a new PowerShell window and run this
command again. The key is never printed, logged or written to a file."""


class CalendarClosed(RuntimeError):
    """The calendar's robots file could not be read, so nothing is read from the site."""

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


def _send(request: urllib.request.Request, timeout: float) -> tuple[int | str, dict]:
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=ssl_context()) as r:
            body = json.loads(r.read().decode("utf-8") or "{}")
            return r.status, body if isinstance(body, dict) else {}
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8") or "{}")
        except Exception:
            body = {}
        return e.code, body if isinstance(body, dict) else {}
    except Exception as e:                       # the message never holds the request's headers
        return f"error: {type(e).__name__}", {}


def _post_json(url: str, body: dict, headers: dict, timeout: float = 120) -> tuple[int | str, dict]:
    return _send(urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"),
                 timeout)


def _get_json(url: str, headers: dict, timeout: float = 30) -> tuple[int | str, dict]:
    return _send(urllib.request.Request(url, headers=headers, method="GET"), timeout)


def scrape(url: str, key: str, post=None) -> tuple[int | str, dict]:
    """One Firecrawl scrape call for the page's HTML, read fresh; returns the call's status and its body."""
    body = {"url": url, "formats": ["rawHtml"], "maxAge": 0, "timeout": 60000, "proxy": "basic"}
    return (post or _post_json)(SCRAPE, body, {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})


def remaining_credits(key: str, get=None) -> int | None:
    """The credits left on the account, or None when Firecrawl does not say."""
    status, body = (get or _get_json)(CREDITS, {"Authorization": f"Bearer {key}"})
    try:
        return int(body["data"]["remainingCredits"]) if status == 200 else None
    except (KeyError, TypeError, ValueError):
        return None


def robots_text(raw: str) -> str:
    """A robots file as plain lines, also when a browser wrapped it in HTML."""
    if "<" not in raw:
        return raw
    return html_lib.unescape(re.sub(r"<[^>]*>", "", raw))


def calendar_robots(host: str, key: str, post=None, scheme: str = "https") -> RobotFileParser:
    """The site's robots file, read through Firecrawl. Raises CalendarClosed when it cannot be read."""
    status, body = scrape(f"{scheme}://{host}/robots.txt", key, post)
    data = body.get("data") if isinstance(body, dict) else None
    if status in STOPS:
        raise CalendarClosed(STOPS[status])
    if status != 200 or not isinstance(data, dict):
        raise CalendarClosed(f"the calendar's robots file could not be read (Firecrawl answered {status})")
    site_status = (data.get("metadata") or {}).get("statusCode")
    raw = data.get("rawHtml") or ""
    rules = RobotFileParser()
    if site_status == 404:                       # no robots file: no rule
        rules.allow_all = True
        return rules
    if refused(site_status, raw.encode("utf-8")):
        raise CalendarClosed(f"the site refused its robots file (it answered {site_status})", refused=True)
    if site_status != 200:
        raise CalendarClosed(f"the calendar's robots file could not be read (the site answered {site_status})")
    rules.parse(robots_text(raw).splitlines())
    return rules


def allowed(rules: RobotFileParser, url: str) -> bool:
    return all(rules.can_fetch(name, url) for name in ROBOT_NAMES)


def gap_for(rules: RobotFileParser) -> float:
    return max([CAL_GAP] + [float(rules.crawl_delay(name) or 0) for name in ROBOT_NAMES])


def refused_last(entries: list[dict]) -> bool:
    """True when the newest request to the calendar on record was refused by the site. The lines are in the order
    they were written, oldest first."""
    for e in reversed(entries):
        if e.get("req") and is_calendar(e.get("url", "")):
            return e.get("outcome") == "blocked"
    return False


def read_calendar(links, store: PageStore, key: str, limit: int | None = None, post=None, get=None, sleep=None,
                  clock=time.monotonic, now=None, after_refusal: bool = False, beside=()) -> dict:
    """Reads the calendar addresses in the link rows that are not yet done; returns counts by outcome.

    `beside` holds the other page stores whose logs count for manners: the gap and a refusal are the calendar's,
    whichever folder the request was made for."""
    sleep = sleep or time.sleep
    now = now or (lambda: datetime.now(timezone.utc))
    counts = Counts()
    done, entries = store.done(), store.entries()
    seen = sorted(entries + [e for other in beside for e in other.entries()], key=lambda e: e.get("at", ""))
    urls = distinct_urls(links, calendar=True)
    counts["already done"] = sum(u in done for u in urls)
    pending = adopt_saved([u for u in urls if u not in done], store, "firecrawl", utc_stamp(now()), counts)
    if limit is not None:
        pending = pending[:limit]
    if not pending:
        return counts

    if refused_last(seen) and not after_refusal:
        counts["waiting"] = len(pending)
        counts["stopped"] = NEEDS_WORD
        return counts
    errors = Counts()
    for e in entries:
        if e.get("outcome") == "error":
            errors[e["url"]] += 1
    by_host: dict[str, list[str]] = {}
    for url in pending:
        by_host.setdefault(urlparse(url).netloc.lower(), []).append(url)

    counts["credits_before"] = remaining_credits(key, get)
    last = [None]
    in_a_row = 0
    left = gap_left(seen, lambda e: is_calendar(e.get("url", "")), now())         # the gap since the last run
    if left > 0:
        sleep(left)

    def wait(gap: float) -> None:
        if last[0] is not None and gap - (clock() - last[0]) > 0:
            sleep(gap - (clock() - last[0]))

    def call(url: str, gap: float):
        wait(gap)
        result = scrape(url, key, post)
        counts["requests"] += 1
        last[0] = clock()
        return result

    def log(url: str, host_name: str, outcome: str, **more) -> None:
        store.log({"at": utc_stamp(now()), "url": url, "host": host_name, "via": "firecrawl", "outcome": outcome,
                   **more})
        counts[outcome] += 1

    for host_name, host_urls in by_host.items():
        if in_a_row >= ERRORS_IN_A_ROW and not counts["stopped"]:
            counts["stopped"] = f"{ERRORS_IN_A_ROW} errors in a row"
        if counts["stopped"]:
            counts["waiting"] += len(host_urls)
            continue
        scheme = urlparse(host_urls[0]).scheme or "https"
        wait(CAL_GAP)
        try:
            rules = calendar_robots(host_name, key, post, scheme)
        except CalendarClosed as closed:
            last[0] = clock()
            counts["requests"] += 1
            counts["waiting"] += len(host_urls)
            counts["stopped"] = str(closed)
            if closed.refused:
                store.log({"at": utc_stamp(now()), "url": f"{scheme}://{host_name}/robots.txt", "host": host_name,
                           "via": "firecrawl", "outcome": "blocked", "req": True, "page": False})
            continue
        counts["requests"] += 1
        last[0] = clock()
        gap = gap_for(rules)
        store.log({"at": utc_stamp(now()), "url": f"{scheme}://{host_name}/robots.txt", "host": host_name,
                   "via": "firecrawl", "outcome": "robots_file", "req": True, "page": False, "gap": gap})

        for i, url in enumerate(host_urls):
            if in_a_row >= ERRORS_IN_A_ROW:
                counts["stopped"] = f"{ERRORS_IN_A_ROW} errors in a row"
                counts["waiting"] += len(host_urls) - i
                break
            if not allowed(rules, url):
                log(url, host_name, "robots", req=False)
                continue
            status, body = call(url, gap)
            if status == 429:                    # Firecrawl's own rate limit: wait once, try once more
                sleep(RATE_WAIT)
                status, body = call(url, 0)
            if status in STOPS:
                counts["stopped"] = STOPS[status]
                counts["waiting"] += len(host_urls) - i
                break
            data = body.get("data") if isinstance(body, dict) else None
            if status != 200 or not body.get("success") or not isinstance(data, dict):
                errors[url] += 1
                in_a_row += 1
                log(url, host_name, "error", req=True, attempt=errors[url], detail=f"Firecrawl answered {status}")
                continue
            meta = data.get("metadata") or {}
            site_status, raw = meta.get("statusCode"), data.get("rawHtml") or ""
            final_url = meta.get("url") or meta.get("sourceURL") or url
            if site_status in (404, 410):
                in_a_row = 0
                log(url, host_name, "gone", status=site_status, req=True)
            elif refused(site_status, raw.encode("utf-8")):
                log(url, host_name, "blocked", status=site_status, req=True)
                counts["stopped"] = "the site refused a page"
                counts["waiting"] += len(host_urls) - i - 1
                break
            elif site_status != 200 or not raw:              # no status from the site counts as an error too
                errors[url] += 1
                in_a_row += 1
                log(url, host_name, "error", status=site_status, req=True, attempt=errors[url])
            elif not same_site(url, final_url):
                in_a_row = 0
                log(url, host_name, "moved", status=site_status, req=True, final_url=final_url)
            else:
                in_a_row = 0
                flags = store.save(url, raw, final_url, "firecrawl", 200, read_at=utc_stamp(now()))
                log(url, host_name, "unreadable" if flags["script_drawn"] else "read", status=200, req=True,
                    key=flags["key"], final_url=final_url, elsewhere=plain_address(final_url) != plain_address(url),
                    bytes=flags["bytes"], chars=flags["chars"], masked=flags["masked"], truncated=False)

    counts["credits_after"] = remaining_credits(key, get)
    if isinstance(counts["credits_before"], int) and isinstance(counts["credits_after"], int):
        counts["credits_used"] = counts["credits_before"] - counts["credits_after"]
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read the city calendar's pages through Firecrawl and save them.")
    ap.add_argument("--limit", type=int, default=None, help="read this many pages at most (a trial: --limit 3)")
    ap.add_argument("--final-test", action="store_true", help="read the forty's pages into the sealed store")
    ap.add_argument("--after-refusal", action="store_true", help="try again after the site refused a page")
    a = ap.parse_args(argv)
    key = os.environ.get(KEY_NAME, "").strip()
    if not key:
        print(NO_KEY)
        return 2
    store, rows = stores_and_links(a.final_test)
    other = PageStore(intake.DATA / ("pages" if a.final_test else "pages_final"), sealed=not a.final_test)
    counts = read_calendar(rows, store, key, limit=a.limit, after_refusal=a.after_refusal, beside=[other])
    print(json.dumps(dict(sorted(counts.items())), indent=1))
    used, asked = counts.get("credits_used"), counts.get("requests", 0)
    if isinstance(used, int) and used > asked:
        print(f"{used} credits left the account during {asked} requests, more than one a request "
              "(unless something else used the account meanwhile): stop here and tell Claude.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
