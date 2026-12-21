"""Reads each listing's page once, directly and politely, and saves it in the page store.

The manners are the SMAPS platform's (intake/fetch.py): the reader's name, robots files and their crawl delays,
a gap between requests, a budget of requests for each site, and a refusal that is recorded and never worked around.
Three rules here are stricter than the platform's: a robots file that cannot be read closes the site for the run;
after one refusal a site is not asked again; and a page that ends on another site is not kept, since that site's
robots file was not read. The budget of 32 requests a site holds for any one hour, counted from the read log, so a
run made in slices shares it; a site's gap between requests is kept from one run to the next in the same way, and a
site with more than five seconds of it left waits for a later run. The build set's folder and the final test's
sealed folders count as one for all of this: a site's budget, its gap and a refusal hold across them all. A link
is sent as a browser sends it, with a space or an accented letter percent-coded; an address that Python still
will not send is logged as no request and given up after three tries. The city calendar is not read here (see
intake/read_calendar.py).

"Each link is read once" holds within a folder. The second final set has a sealed folder of its own
(store.sealed_root), so a link that the build or the first forty saved in December is read once more on the day
of the second draw.

    python -m intake.read_direct [--final-test] [--pages DIR] [--max-seconds N]

--pages names the folder that holds pages/ and pages_final/ (data/ unless given): the pages can be saved beside
the earlier ones in another copy of the repository, while the links are always the code's own.

Only the standard library is used, so the reader runs wherever Python 3.10 or later does. It prints counts only.
"""
import argparse
import csv
import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse, urlsplit, urlunsplit

import intake
from intake.fetch import GAP, MAX_BYTES, MAX_REQ, Host, decode, refused, urllib_transport
from intake.guard import refuse_final
from intake.store import PageStore, miscounted, not_sent, same_site, sealed_root, site_of, utc_stamp

CALENDAR_SITES = ("denhaag.com",)        # read through Firecrawl, never directly
NOT_HTML = (b"%PDF-", b"\x89PNG", b"\xff\xd8", b"GIF8", b"PK\x03\x04")
HOUR = timedelta(hours=1)
LONGEST_WAIT = 5.0                       # seconds of a site's gap left over from the last run that a run sits out
KEPT_AS_WRITTEN = "/:@!$&'()*+,;=-._~%"  # what a web address may hold as it is; "%" so that nothing is coded twice


class Counts(dict):
    def __missing__(self, key):
        return 0


def is_calendar(url: str) -> bool:
    site = site_of(url)
    return any(site == c or site.endswith("." + c) for c in CALENDAR_SITES)


def link_rows(links) -> list[dict]:
    """Link rows as plain dictionaries; a pandas DataFrame is accepted too."""
    return links.to_dict("records") if hasattr(links, "to_dict") else list(links)


def distinct_urls(links, calendar: bool) -> list[str]:
    seen, out = set(), []
    for row in link_rows(links):
        url = str(row["url"])
        if url and url not in seen and is_calendar(url) == calendar:
            seen.add(url)
            out.append(url)
    return out


def looks_like_html(body: bytes) -> bool:
    head = body[:2048]
    return not (head.startswith(NOT_HTML) or b"\x00" in head)


def plain_address(url: str) -> str:
    """An address without its scheme, a leading 'www.', a fragment or a trailing slash."""
    p = urlparse(url)
    return site_of(url) + p.path.rstrip("/") + ("?" + p.query if p.query else "")


def request_address(url: str) -> str:
    """The address as it is sent. A space, an accented letter or anything else that RFC 3986 does not allow in a
    path or a query is percent-coded, as a browser codes a space or an accented letter. What is coded already
    stays as it is, a host with an accented letter gets its coded name, and the part after a '#' is never sent."""
    parts = urlsplit(url.strip())
    host = parts.netloc
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            pass
    return urlunsplit((parts.scheme, host, quote(parts.path, safe=KEPT_AS_WRITTEN),
                       quote(parts.query, safe=KEPT_AS_WRITTEN + "?"), ""))


def follow_308() -> None:
    """Python 3.10 stops at a 308 redirect; 3.11 and later follow it like a 307. This gives 3.10 the later rule,
    so that the same page reads the same on both. It changes nothing where the rule is there already."""
    handler = urllib.request.HTTPRedirectHandler
    if hasattr(handler, "http_error_308"):
        return
    as_written = handler.redirect_request

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return as_written(self, req, fp, 307 if code == 308 else code, msg, headers, newurl)

    handler.redirect_request = redirect_request
    handler.http_error_308 = handler.http_error_302


def _moment(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def gap_left(entries: list[dict], is_site, moment: datetime) -> float:
    """Seconds still to wait before the next request to a site: the gap its latest robots file set (1.5 seconds
    where none did), less the time since the latest request on record. The lines may come from more than one log."""
    asked = sorted((e for e in entries if e.get("req") and is_site(e) and not miscounted(e)), key=lambda e: e["at"])
    if not asked:
        return 0.0
    gap = GAP
    for e in asked:
        if e.get("outcome") == "robots_file" and e.get("gap"):
            gap = float(e["gap"])
    return max(0.0, gap - (moment - _moment(asked[-1]["at"])).total_seconds())


def adopt_saved(urls: list[str], store: PageStore, via: str, at: str, counts: Counts) -> list[str]:
    """Logs the pages that were saved in a run cut off before its log line, and returns the rest."""
    pending = []
    for url in urls:
        flags = store.flags(url)
        if flags is None:
            pending.append(url)
            continue
        outcome = "unreadable" if flags.get("script_drawn") else "read"
        final_url = flags.get("final_url") or url
        store.log({"at": at, "url": url, "key": flags["key"], "host": urlparse(url).netloc.lower(), "via": via,
                   "outcome": outcome, "status": flags.get("status"), "final_url": final_url,
                   "elsewhere": plain_address(final_url) != plain_address(url), "bytes": flags.get("bytes"),
                   "chars": flags.get("chars"), "masked": flags.get("masked"),
                   "truncated": bool(flags.get("truncated")), "req": False, "adopted": True})
        counts[outcome] += 1
    return pending


def read_direct(links, store: PageStore, transport=urllib_transport, max_seconds: float | None = None,
                sleep=time.sleep, clock=time.monotonic, now=None, beside=()) -> dict:
    """Reads every distinct address in the link rows that is not yet done; returns counts by outcome.

    `beside` holds the other page stores whose logs count for manners: a refusal, the hour's budget and the gap
    are a site's, whichever folder the request was made for."""
    follow_308()
    now = now or (lambda: datetime.now(timezone.utc))
    counts = Counts()
    done, entries = store.done(), store.entries()
    seen = [e for e in entries + [e for other in beside for e in other.entries()] if not miscounted(e)]
    urls = distinct_urls(links, calendar=False)
    counts["already done"] = sum(u in done for u in urls)
    pending = adopt_saved([u for u in urls if u not in done], store, "direct", utc_stamp(now()), counts)

    refusing = {e["host"] for e in seen if e.get("outcome") == "blocked" and e.get("host")}
    errors = Counts()
    for e in entries:
        if e.get("outcome") == "error" and not miscounted(e):
            errors[e["url"]] += 1
    sent_as = {url: request_address(url) for url in pending}
    by_host: dict[str, list[str]] = {}
    for url in pending:
        by_host.setdefault(urlparse(sent_as[url]).netloc.lower(), []).append(url)

    start = clock()

    def out_of_time() -> bool:
        return max_seconds is not None and clock() - start >= max_seconds

    def log(url: str, host_name: str, outcome: str, **more) -> None:
        store.log({"at": utc_stamp(now()), "url": url, "host": host_name, "via": "direct", "outcome": outcome, **more})
        if outcome != "robots_file":
            counts[outcome] += 1

    for host_name, host_urls in by_host.items():
        if out_of_time():
            counts["stopped"] = "time"
            counts["waiting"] += len(host_urls)
            continue
        if host_name in refusing:
            for url in host_urls:
                log(url, host_name, "blocked", req=False)
            continue
        since = now() - HOUR
        used = sum(1 for e in seen if e.get("host") == host_name and e.get("req") and _moment(e["at"]) > since)
        if MAX_REQ - used < 2:                        # no room for the robots file and one page this hour
            counts["waiting"] += len(host_urls)
            continue
        left = gap_left(seen, lambda e: e.get("host") == host_name, now())
        if left > LONGEST_WAIT:                       # the site's own delay from the last run is not over
            counts["waiting"] += len(host_urls)
            continue
        if left > 0:
            sleep(left)
        scheme = urlparse(sent_as[host_urls[0]]).scheme or "https"
        host = Host(f"{scheme}://{host_name}/", transport, max_requests=MAX_REQ - used, sleep=sleep, clock=clock)
        host.robots()
        status = host.robots_status
        log(f"{scheme}://{host_name}/robots.txt", host_name, "robots_file",
            status=status if isinstance(status, int) else None, req=True, page=False, gap=host.gap)
        if host.refused:
            for url in host_urls:
                log(url, host_name, "blocked", req=False)
            counts["requests"] += len(host.pages)
            continue
        if status not in (200, 404):                 # the robots file could not be read: closed for this run
            counts["waiting"] += len(host_urls)
            counts["requests"] += len(host.pages)
            continue

        for i, url in enumerate(host_urls):
            if out_of_time():
                counts["stopped"] = "time"
                counts["waiting"] += len(host_urls) - i
                break
            wire = sent_as[url]
            asked = {} if wire == url else {"asked": wire}
            if not host.allowed(wire):
                log(url, host_name, "robots", req=False, **asked)
                continue
            status, final_url, body = host.get(wire)
            code = status if isinstance(status, int) else None
            if status == "budget":
                store.log({"at": utc_stamp(now()), "url": url, "host": host_name, "via": "direct",
                           "outcome": "budget", "req": False})
                counts["waiting"] += len(host_urls) - i
                break
            if refused(status, body):
                log(url, host_name, "blocked", status=code, req=True, **asked)
                for later in host_urls[i + 1:]:
                    log(later, host_name, "blocked", req=False)
                break
            if status in (404, 410):
                log(url, host_name, "gone", status=code, req=True, **asked)
            elif status != 200 or body is None:
                errors[url] += 1
                log(url, host_name, "error", status=code, req=not not_sent(status), attempt=errors[url],
                    detail=status if isinstance(status, str) else None, **asked)
            elif not same_site(wire, final_url):
                log(url, host_name, "moved", status=code, req=True, final_url=final_url, **asked)
            elif not looks_like_html(body):
                log(url, host_name, "not_html", status=code, req=True, final_url=final_url, bytes=len(body), **asked)
            else:
                truncated = len(body) >= MAX_BYTES
                flags = store.save(url, decode(body), final_url, "direct", 200, truncated=truncated,
                                   read_at=utc_stamp(now()))
                log(url, host_name, "unreadable" if flags["script_drawn"] else "read", status=code, req=True,
                    key=flags["key"], final_url=final_url, elsewhere=plain_address(final_url) != plain_address(wire),
                    bytes=len(body), chars=flags["chars"], masked=flags["masked"], truncated=truncated, **asked)
        counts["requests"] += len(host.pages)
    return counts


def csv_rows(path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def stores_and_links(final_test: bool, pages: Path | None = None) -> tuple[PageStore, list[dict], list[PageStore]]:
    """The store and link rows for a run, the build set's or the sealed final test's, and the stores beside it.

    `pages` is the folder that holds pages/ and pages_final/ (data/ unless given). The link rows are always the
    code's own. The stores beside are every other page folder there: their logs count for a site's manners."""
    data = intake.DATA
    pages = Path(pages) if pages is not None else data
    build, first = PageStore(pages / "pages"), PageStore(pages / "pages_final", sealed=True)
    in_place = sealed_root(pages, data)
    sealed = [first] if in_place == first.root else [first, PageStore(in_place, sealed=True)]
    if final_test:
        return sealed[-1], csv_rows(data / "final_test" / "links.csv"), [build] + sealed[:-1]
    day = sorted(p for p in (data / "snapshot").iterdir() if p.is_dir())[-1]
    rows = csv_rows(day / "links.csv")
    refuse_final((r["listing_id"] for r in rows), "read_direct")
    return build, rows, sealed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read each listing's page once, directly, and save it.")
    ap.add_argument("--final-test", action="store_true", help="read the forty's pages into the sealed store")
    ap.add_argument("--pages", type=Path, default=None,
                    help="the folder that holds pages/ and pages_final/ (default: data/)")
    ap.add_argument("--max-seconds", type=float, default=None, help="stop cleanly after this many seconds")
    a = ap.parse_args(argv)
    store, rows, beside = stores_and_links(a.final_test, a.pages)
    counts = read_direct(rows, store, max_seconds=a.max_seconds, beside=beside)
    print(json.dumps(dict(sorted(counts.items())), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
