"""The calendar reader, on a made-up Firecrawl: no test goes online and no real key is used."""
import csv
import io
import json
import urllib.error

import pytest

import intake
from intake import read_calendar as rc
from intake.store import PageStore

KEY = "fc-SECRET-not-a-real-key-123"
A, B, C = (f"https://denhaag.com/nl/agenda/{x}" for x in "abc")


def page(words="Kerstmarkt, zaterdag 19-12-2026, 12:00"):
    return f"<html><head><title>{words}</title></head><body><h1>{words}</h1></body></html>"


class Fire:
    """A made-up Firecrawl. pages: address -> (the site's status, the address it ended at, html)."""

    def __init__(self, pages=None, robots="User-agent: *\nAllow: /\n", credits=1000, api=None, robots_status=200):
        self.pages, self.robots, self.credits, self.robots_status = pages or {}, robots, credits, robots_status
        self.api = dict(api or {})        # address -> list of API statuses to answer first (402, 429, 500 ...)
        self.calls, self.credit_reads = [], 0

    def post(self, url, body, headers):
        self.calls.append((url, body, headers))
        target = body["url"]
        queued = self.api.get(target)
        if queued:
            return queued.pop(0), {"success": False, "error": "made up"}
        self.credits -= 1
        if target.endswith("/robots.txt"):
            status, final, html = (self.robots_status, target, self.robots) if self.robots is not None else (404, target, "")
        else:
            status, final, html = self.pages.get(target, (404, target, "<html>niet gevonden</html>"))
        return 200, {"success": True, "data": {"rawHtml": html, "metadata": {"statusCode": status, "url": final,
                                                                               "sourceURL": target}}}

    def get(self, url, headers):
        assert url == rc.CREDITS and headers["Authorization"] == f"Bearer {KEY}"
        self.credit_reads += 1
        return 200, {"success": True, "data": {"remainingCredits": self.credits, "planCredits": 3000}}

    def asked(self):
        return [body["url"] for _, body, _ in self.calls]


def links(*urls):
    return [{"listing_id": f"b{i}", "source_id": "denhaag.com", "url": u} for i, u in enumerate(urls, 1)]


class Clock:
    """Time passes only while the reader sleeps, so the gaps it keeps can be read off."""

    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


def run(store, fire, rows, **kw):
    clock = kw.pop("clock", None) or Clock()
    return rc.read_calendar(rows, store, KEY, post=fire.post, get=fire.get, sleep=clock.sleep, clock=clock.now, **kw)


def test_request_body_and_header(tmp_path):
    fire = Fire({A: (200, A, page())})
    run(PageStore(tmp_path), fire, links(A))
    url, body, headers = fire.calls[-1]
    assert url == "https://api.firecrawl.dev/v2/scrape"
    assert body == {"url": A, "formats": ["rawHtml"], "maxAge": 0, "timeout": 60000, "proxy": "basic"}
    assert headers["Authorization"] == f"Bearer {KEY}" and headers["Content-Type"] == "application/json"


def test_a_page_is_read_and_kept(tmp_path):
    store, fire = PageStore(tmp_path), Fire({A: (200, A, page())})
    counts = run(store, fire, links(A))
    assert counts["read"] == 1 and counts["requests"] == 2 and store.done() == {A: "read"}
    assert "Kerstmarkt" in store.open(A)["text"] and store.flags(A)["via"] == "firecrawl"


def test_only_calendar_links_are_read(tmp_path):
    other = "https://zaal.nl/agenda/a"
    store, fire = PageStore(tmp_path), Fire({A: (200, A, page())})
    run(store, fire, links(other, A))
    assert other not in fire.asked() and store.done() == {A: "read"}


def test_robots_is_read_first_and_obeyed(tmp_path):
    no = "https://denhaag.com/nl/zoeken?q=x"
    fire = Fire({A: (200, A, page()), no: (200, no, page())},
                robots="User-agent: FirecrawlAgent\nDisallow: /nl/zoeken\n\nUser-agent: *\nAllow: /\n")
    store = PageStore(tmp_path)
    counts = run(store, fire, links(A, no))
    assert fire.asked() == ["https://denhaag.com/robots.txt", A]
    assert store.done() == {A: "read", no: "robots"} and counts["robots"] == 1


def test_a_rule_for_the_pilot_readers_name_is_obeyed_too(tmp_path):
    fire = Fire({A: (200, A, page())}, robots="User-agent: smaps-research-pilot\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    store = PageStore(tmp_path)
    assert run(store, fire, links(A))["robots"] == 1 and A not in fire.asked()


def test_robots_text_is_unwrapped_from_html(tmp_path):
    wrapped = ('<html><head><meta name="color-scheme" content="light dark"></head><body>'
               '<pre style="word-wrap: break-word;">User-agent: *\nDisallow: /nl/agenda/b\nCrawl-delay: 5\n</pre></body></html>')
    fire = Fire({A: (200, A, page()), B: (200, B, page())}, robots=wrapped)
    store = PageStore(tmp_path)
    run(store, fire, links(A, B))
    assert store.done() == {A: "read", B: "robots"}


def test_a_robots_file_that_cannot_be_read_closes_the_calendar(tmp_path):
    fire = Fire({A: (200, A, page())}, api={"https://denhaag.com/robots.txt": [500]})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(A))
    assert A not in fire.asked() and store.done() == {} and "robots file" in counts["stopped"]


def test_no_robots_file_means_no_rule(tmp_path):
    store, fire = PageStore(tmp_path), Fire({A: (200, A, page())}, robots=None)
    assert run(store, fire, links(A))["read"] == 1


def test_gap_is_five_seconds_or_the_crawl_delay(tmp_path):
    clock = Clock()
    run(PageStore(tmp_path / "a"), Fire({u: (200, u, page()) for u in (A, B, C)}), links(A, B, C), clock=clock)
    assert clock.sleeps == [5.0, 5.0, 5.0]                    # before each page, counted from the request before it
    slow = Clock()
    run(PageStore(tmp_path / "b"), Fire({u: (200, u, page()) for u in (A, B)}, robots="User-agent: *\nCrawl-delay: 12\n"),
        links(A, B), clock=slow)
    assert slow.sleeps == [12.0, 12.0]


def test_site_404_is_gone(tmp_path):
    store, fire = PageStore(tmp_path), Fire()
    assert run(store, fire, links(A))["gone"] == 1 and store.done() == {A: "gone"} and not store.has(A)


def test_site_refusal_stops_the_run(tmp_path):
    fire = Fire({A: (403, A, "<html>Forbidden</html>"), B: (200, B, page())})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(A, B))
    assert counts["blocked"] == 1 and "refused" in counts["stopped"] and B not in fire.asked()
    assert store.done() == {A: "blocked"}


def test_a_bot_check_is_a_refusal(tmp_path):
    fire = Fire({A: (200, A, "<html><title>Just a moment...</title></html>"), B: (200, B, page())})
    store = PageStore(tmp_path)
    assert run(store, fire, links(A, B))["blocked"] == 1 and not store.has(A) and B not in fire.asked()


def test_after_a_refusal_a_new_run_needs_a_word(tmp_path):
    fire = Fire({A: (403, A, "<html>Forbidden</html>"), B: (200, B, page())})
    store = PageStore(tmp_path)
    run(store, fire, links(A, B))
    asked = len(fire.calls)
    counts = run(store, fire, links(A, B))
    assert len(fire.calls) == asked and "refused" in counts["stopped"] and counts["waiting"] == 1
    assert fire.credit_reads == 2                                # the stopped run asked Firecrawl nothing at all
    assert run(store, fire, links(A, B), after_refusal=True)["read"] == 1 and store.done()[B] == "read"
    assert fire.asked().count(A) == 1                            # the refused page is not asked again
    fire.pages[C] = (200, C, page())
    assert run(store, fire, links(A, B, C))["read"] == 1         # the last run was not refused: no word needed


def test_a_refused_robots_file_is_a_refusal(tmp_path):
    fire = Fire({A: (200, A, page())}, robots="Forbidden", robots_status=403)
    store = PageStore(tmp_path)
    counts = run(store, fire, links(A))
    assert A not in fire.asked() and "refused" in counts["stopped"] and store.done() == {}
    assert [(e["outcome"], e["page"]) for e in store.entries()] == [("blocked", False)]
    asked = len(fire.calls)
    counts = run(store, fire, links(A))
    assert len(fire.calls) == asked and "--after-refusal" in counts["stopped"]


def test_five_errors_in_a_row_stop_the_run(tmp_path):
    urls = [f"https://denhaag.com/nl/agenda/{i}" for i in range(8)]
    fire = Fire({u: (200, u, page()) for u in urls}, api={u: [500] for u in urls})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(*urls))
    assert counts["error"] == 5 and "errors in a row" in counts["stopped"] and counts["waiting"] == 3
    assert urls[5] not in fire.asked() and store.done() == {}


def test_errors_apart_do_not_stop_the_run(tmp_path):
    urls = [f"https://denhaag.com/nl/agenda/{i}" for i in range(9)]
    fire = Fire({u: (200, u, page()) for u in urls}, api={u: [500] for u in urls[:4] + urls[5:]})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(*urls))
    assert counts["error"] == 8 and counts["read"] == 1 and not counts.get("stopped")


def test_calendar_stops_cleanly_on_402(tmp_path):
    fire = Fire({u: (200, u, page()) for u in (A, B, C)}, api={B: [402]})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(A, B, C))
    assert counts["stopped"] == "out of credits" and counts["read"] == 1 and C not in fire.asked()
    assert store.done() == {A: "read"} and [e["url"] for e in store.entries() if e.get("page", True)] == [A]
    again = run(store, fire, links(A, B, C))                    # credits topped up: the next run takes up where it stopped
    assert again["read"] == 2 and fire.asked().count(A) == 1 and len(store.done()) == 3


def test_firecrawl_429_waits_once_then_stops(tmp_path):
    clock = Clock()
    fire = Fire({u: (200, u, page()) for u in (A, B)}, api={A: [429]})
    assert run(PageStore(tmp_path / "a"), fire, links(A, B), clock=clock)["read"] == 2 and 30.0 in clock.sleeps
    fire = Fire({u: (200, u, page()) for u in (A, B)}, api={A: [429, 429]})
    counts = run(PageStore(tmp_path / "b"), fire, links(A, B))
    assert "rate limit" in counts["stopped"] and counts["read"] == 0 and B not in fire.asked()


def test_an_error_is_tried_again_on_a_later_run(tmp_path):
    fire = Fire({A: (200, A, page())}, api={A: [500]})
    store = PageStore(tmp_path)
    assert run(store, fire, links(A))["error"] == 1 and store.done() == {}
    assert run(store, fire, links(A))["read"] == 1


def test_a_page_that_ends_on_another_site_is_not_kept(tmp_path):
    store, fire = PageStore(tmp_path), Fire({A: (200, "https://tickets.example/e/1", page())})
    assert run(store, fire, links(A))["moved"] == 1 and not store.has(A)


def test_limit_reads_that_many_pages(tmp_path):
    fire = Fire({u: (200, u, page()) for u in (A, B, C)})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(A, B, C), limit=2)
    assert counts["read"] == 2 and counts["requests"] == 3 and len(store.done()) == 2


def test_credits_before_and_after_are_reported(tmp_path):
    fire = Fire({u: (200, u, page()) for u in (A, B, C)}, credits=500)
    counts = run(PageStore(tmp_path), fire, links(A, B, C))
    assert (counts["credits_before"], counts["credits_after"], counts["credits_used"]) == (500, 496, 4)
    assert fire.credit_reads == 2


def test_resume_skips_pages_already_saved(tmp_path):
    fire = Fire({u: (200, u, page()) for u in (A, B)})
    store = PageStore(tmp_path)
    run(store, fire, links(A))
    store.save(B, page(), B, "firecrawl", 200)                  # written, but the run was cut off before its log line
    asked = len(fire.calls)
    counts = run(store, fire, links(A, B))
    assert len(fire.calls) == asked and counts["already done"] == 1 and counts["read"] == 1
    assert store.done() == {A: "read", B: "read"} and fire.credit_reads == 2      # nothing to read: no credit check


def _a_data_folder(tmp_path, monkeypatch, urls):
    day = tmp_path / "snapshot" / "2026-12-16"
    day.mkdir(parents=True)
    with open(day / "links.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ["listing_id", "source_id", "url"])
        w.writeheader()
        w.writerows(links(*urls))
    monkeypatch.setattr(intake, "DATA", tmp_path)


def test_missing_key_stops_with_instructions(tmp_path, monkeypatch, capsys):
    _a_data_folder(tmp_path, monkeypatch, [A])
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    monkeypatch.setattr(rc, "_post_json", lambda *a, **k: pytest.fail("a request was made without a key"))
    monkeypatch.setattr(rc, "_get_json", lambda *a, **k: pytest.fail("a request was made without a key"))
    assert rc.main([]) == 2
    out = capsys.readouterr().out
    assert "FIRECRAWL_API_KEY" in out and "Edit environment variables" in out


def test_key_is_never_printed_or_logged(tmp_path, monkeypatch, capsys):
    _a_data_folder(tmp_path, monkeypatch, [A, B, C])
    fire = Fire({A: (200, A, page()), C: (403, C, "<html>Forbidden</html>")}, api={B: [500]})
    monkeypatch.setenv("FIRECRAWL_API_KEY", KEY)
    monkeypatch.setattr(rc, "_post_json", fire.post)
    monkeypatch.setattr(rc, "_get_json", fire.get)
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    assert rc.main(["--limit", "3"]) == 0
    printed = capsys.readouterr()
    assert KEY not in printed.out and KEY not in printed.err and '"read": 1' in printed.out
    logged = [e["outcome"] for e in PageStore(tmp_path / "pages").entries()]
    assert logged == ["robots_file", "read", "error", "blocked"]          # every kind of log line was written
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes(), path.name


def test_the_trial_says_so_when_pages_cost_more_than_one_credit(tmp_path, monkeypatch, capsys):
    _a_data_folder(tmp_path, monkeypatch, [A, B, C])
    fire = Fire({u: (200, u, page()) for u in (A, B, C)})
    spend = fire.post

    def dear(url, body, headers):
        fire.credits -= 4                                        # five credits a call in all
        return spend(url, body, headers)

    monkeypatch.setenv("FIRECRAWL_API_KEY", KEY)
    monkeypatch.setattr(rc, "_post_json", dear)
    monkeypatch.setattr(rc, "_get_json", fire.get)
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    rc.main(["--limit", "3"])
    assert "stop here and tell Claude" in capsys.readouterr().out


def test_five_site_errors_in_a_row_stop_the_run(tmp_path):
    urls = [f"https://denhaag.com/nl/agenda/{i}" for i in range(8)]
    fire = Fire({u: (500, u, "<html>storing</html>") for u in urls})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(*urls))
    assert counts["error"] == 5 and "errors in a row" in counts["stopped"] and counts["waiting"] == 3


def test_errors_in_a_row_stop_before_the_next_hosts_robots_file(tmp_path):
    first = [f"https://denhaag.com/nl/agenda/{i}" for i in range(5)]
    second = "https://www.denhaag.com/nl/agenda/x"
    fire = Fire({second: (200, second, page())}, api={u: [500] for u in first})
    store = PageStore(tmp_path)
    counts = run(store, fire, links(*first, second))
    assert "errors in a row" in counts["stopped"] and counts["waiting"] == 1
    assert "https://www.denhaag.com/robots.txt" not in fire.asked()


def test_a_page_with_no_site_status_is_not_kept(tmp_path):
    store, fire = PageStore(tmp_path), Fire({A: (None, A, page())})
    assert run(store, fire, links(A))["error"] == 1 and not store.has(A) and store.done() == {}


def test_gap_is_kept_before_a_second_hosts_robots_file(tmp_path):
    second = "https://www.denhaag.com/nl/agenda/x"
    clock = Clock()
    fire = Fire({A: (200, A, page()), second: (200, second, page())})
    assert run(PageStore(tmp_path), fire, links(A, second), clock=clock)["read"] == 2
    assert clock.sleeps == [5.0, 5.0, 5.0]


def test_a_key_that_is_not_accepted_stops_with_a_plain_reason(tmp_path):
    fire = Fire({A: (200, A, page())}, api={"https://denhaag.com/robots.txt": [401]})
    counts = run(PageStore(tmp_path / "a"), fire, links(A))
    assert "key" in counts["stopped"] and A not in fire.asked()
    fire = Fire({A: (200, A, page()), B: (200, B, page())}, api={A: [401]})
    counts = run(PageStore(tmp_path / "b"), fire, links(A, B))
    assert "key" in counts["stopped"] and B not in fire.asked() and counts["waiting"] == 2


class _Answer:
    """What urlopen gives back, made up: a status and a body."""

    def __init__(self, status, text):
        self.status, self._text = status, text

    def read(self):
        return self._text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_real_call_sends_the_request_and_parses_the_answer(monkeypatch):
    seen = {}

    def opened(request, timeout, context):
        seen.update(url=request.full_url, auth=request.get_header("Authorization"), body=json.loads(request.data),
                    method=request.get_method(), checked=context.check_hostname)
        return _Answer(200, '{"success": true, "data": {"rawHtml": "<p>x</p>"}}')

    monkeypatch.setattr(rc.urllib.request, "urlopen", opened)
    status, body = rc.scrape(A, KEY)
    assert status == 200 and body["data"]["rawHtml"] == "<p>x</p>"
    assert seen == {"url": rc.SCRAPE, "auth": f"Bearer {KEY}", "method": "POST", "checked": True,
                    "body": {"url": A, "formats": ["rawHtml"], "maxAge": 0, "timeout": 60000, "proxy": "basic"}}


def test_the_real_call_reports_firecrawls_own_status(monkeypatch):
    def opened(request, timeout, context):
        raise urllib.error.HTTPError(request.full_url, 402, "Payment Required", {},
                                     io.BytesIO(b'{"success": false, "error": "Insufficient credits"}'))

    monkeypatch.setattr(rc.urllib.request, "urlopen", opened)
    assert rc.scrape(A, KEY) == (402, {"success": False, "error": "Insufficient credits"})


def test_a_failed_call_never_carries_the_key(monkeypatch):
    def opened(request, timeout, context):
        raise OSError(f"could not send {dict(request.header_items())}")

    monkeypatch.setattr(rc.urllib.request, "urlopen", opened)
    status, body = rc.scrape(A, KEY)
    assert status == "error: OSError" and body == {} and KEY not in str(status)
    assert rc.remaining_credits(KEY) is None


def test_a_same_site_redirect_is_noted(tmp_path):
    fire = Fire({A: (200, "https://www.denhaag.com/nl/agenda/overzicht", page()), B: (200, B, page())})
    store = PageStore(tmp_path)
    assert run(store, fire, links(A, B))["read"] == 2
    noted = {e["url"]: e["elsewhere"] for e in store.entries() if e["outcome"] == "read"}
    assert noted == {A: True, B: False}


def test_the_gap_is_kept_from_one_run_to_the_next(tmp_path):
    from datetime import datetime, timedelta, timezone
    t0 = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)
    fire = Fire({A: (200, A, page()), B: (200, B, page())})
    store = PageStore(tmp_path)
    first = Clock()
    run(store, fire, links(A), clock=first, now=lambda: t0)
    assert first.sleeps == [5.0]
    second = Clock()
    assert run(store, fire, links(A, B), clock=second, now=lambda: t0 + timedelta(seconds=2))["read"] == 1
    assert second.sleeps == [3.0, 5.0]                                           # three more seconds before anything


def _at(seconds):
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)
    return lambda: start + timedelta(seconds=seconds)


def test_a_refusal_in_the_other_folder_needs_a_word_here_too(tmp_path):
    fire = Fire({A: (403, A, "<html>Forbidden</html>"), B: (200, B, page()), C: (200, C, page())})
    other, store = PageStore(tmp_path / "pages_final"), PageStore(tmp_path / "pages")
    assert "refused" in run(other, fire, links(A), now=_at(0))["stopped"]         # refused for the other folder
    asked = len(fire.calls)
    counts = run(store, fire, links(B), now=_at(60), beside=[other])
    assert len(fire.calls) == asked and "--after-refusal" in counts["stopped"] and counts["waiting"] == 1
    assert run(store, fire, links(B), now=_at(120), beside=[other], after_refusal=True)["read"] == 1
    assert run(store, fire, links(B, C), now=_at(180), beside=[other])["read"] == 1   # the newest request was not refused


def test_the_newest_request_decides_whichever_log_holds_it(tmp_path):
    fire = Fire({A: (200, A, page()), B: (403, B, "<html>Forbidden</html>"), C: (200, C, page())})
    other, store = PageStore(tmp_path / "pages_final"), PageStore(tmp_path / "pages")
    assert run(store, fire, links(A), now=_at(0))["read"] == 1                    # read here first
    assert "refused" in run(other, fire, links(B), now=_at(60), beside=[store])["stopped"]    # refused there later
    asked = len(fire.calls)
    counts = run(store, fire, links(A, C), now=_at(120), beside=[other])
    assert len(fire.calls) == asked and "--after-refusal" in counts["stopped"] and C not in fire.asked()


def test_the_gap_is_kept_across_the_two_folders(tmp_path):
    fire = Fire({A: (200, A, page()), B: (200, B, page())})
    other, store = PageStore(tmp_path / "pages_final"), PageStore(tmp_path / "pages")
    run(other, fire, links(A), now=_at(0))
    clock = Clock()
    assert run(store, fire, links(B), clock=clock, now=_at(2), beside=[other])["read"] == 1
    assert clock.sleeps == [3.0, 5.0]                            # three more seconds before anything, as in one folder


def test_each_folder_is_read_with_the_other_beside_it(tmp_path, monkeypatch):
    for folder, row in (("snapshot/2026-12-16", "9000001,denhaag.com," + A), ("final_test", "9000002,denhaag.com," + B)):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "links.csv").write_text("listing_id,source_id,url\n" + row + "\n", encoding="utf-8")
    monkeypatch.setattr(intake, "DATA", tmp_path)
    monkeypatch.setenv("FIRECRAWL_API_KEY", KEY)
    seen = []
    monkeypatch.setattr(rc, "read_calendar", lambda rows, store, key, **kw: seen.append((store, kw)) or {})
    assert rc.main([]) == 0 and rc.main(["--final-test"]) == 0
    (build, kw_build), (final, kw_final) = seen
    assert build.root == tmp_path / "pages" and not build.sealed
    assert [(s.root, s.sealed) for s in kw_build["beside"]] == [(tmp_path / "pages_final", True)]
    assert final.root == tmp_path / "pages_final" and final.sealed
    assert [(s.root, s.sealed) for s in kw_final["beside"]] == [(tmp_path / "pages", False)]
