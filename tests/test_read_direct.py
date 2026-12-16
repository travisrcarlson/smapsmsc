"""The direct reader, on a made-up web: no test goes online."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from intake.fetch import MAX_BYTES, MAX_REQ
from intake.read_direct import read_direct
from intake.store import PageStore

T0 = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


def page(words="Kerstconcert, zondag 20-12-2026, 20:00"):
    return f"<html><head><title>{words}</title></head><body><h1>{words}</h1></body></html>".encode("utf-8")


class Web:
    """A made-up web: an address answers (status, the address it ended at, body). Unknown addresses answer 404."""

    def __init__(self, pages=None, robots=None):
        self.pages, self.robots, self.calls = pages or {}, robots or {}, []

    def __call__(self, url, headers):
        self.calls.append(url)
        assert headers["User-Agent"].startswith("smaps-research-pilot/")
        if url.endswith("/robots.txt"):
            status, body = self.robots.get(urlparse(url).netloc, (404, b""))
            return status, url, body
        return self.pages.get(url, (404, url, b"not found"))

    def asked(self, url):
        return self.calls.count(url)


def links(*urls):
    return [{"listing_id": str(i), "source_id": "s", "url": u} for i, u in enumerate(urls, 1)]


def run(store, web, rows, at=T0, **kw):
    ticks = iter(range(10**9))
    return read_direct(rows, store, transport=web, sleep=lambda s: None, clock=lambda: next(ticks) * 0.001,
                       now=lambda: at, **kw)


def test_a_page_is_read_and_kept(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (200, u, page())})
    counts = run(store, web, links(u))
    assert counts["read"] == 1 and counts["requests"] == 2 and store.done() == {u: "read"}
    assert "Kerstconcert" in store.open(u)["text"]
    assert web.calls == ["https://zaal.nl/robots.txt", u]


def test_shared_link_is_read_once(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (200, u, page())})
    assert run(store, web, links(u, u, u))["read"] == 1 and web.asked(u) == 1


def test_calendar_links_are_skipped(tmp_path):
    cal, cal2 = "https://denhaag.com/nl/agenda/x", "https://www.denhaag.com/nl/agenda/y"
    store, web = PageStore(tmp_path), Web()
    counts = run(store, web, links(cal, cal2))
    assert web.calls == [] and store.done() == {} and counts.get("read", 0) == 0


def test_robots_disallow_is_logged_not_requested(tmp_path):
    ok, no = "https://zaal.nl/agenda/a", "https://zaal.nl/private/b"
    web = Web({ok: (200, ok, page()), no: (200, no, page())}, {"zaal.nl": (200, b"User-agent: *\nDisallow: /private/\n")})
    store = PageStore(tmp_path)
    counts = run(store, web, links(ok, no))
    assert store.done() == {ok: "read", no: "robots"} and web.asked(no) == 0 and counts["robots"] == 1


def test_unreadable_robots_closes_the_site_for_the_run(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (200, u, page())}, {"zaal.nl": (500, b"")})
    counts = run(store, web, links(u))
    assert web.asked(u) == 0 and store.done() == {} and counts["waiting"] == 1
    web.robots = {}                                                     # an hour later the robots file answers 404
    assert run(store, web, links(u), at=T0 + timedelta(hours=1, minutes=1))["read"] == 1


def test_refusal_closes_the_site_for_good(tmp_path):
    a, b, c = (f"https://zaal.nl/agenda/{x}" for x in "abc")
    web = Web({a: (403, a, b"no"), b: (200, b, page()), c: (200, c, page())})
    store = PageStore(tmp_path)
    counts = run(store, web, links(a, b, c))
    assert counts["blocked"] == 3 and store.done() == {a: "blocked", b: "blocked", c: "blocked"}
    assert web.calls == ["https://zaal.nl/robots.txt", a]
    run(store, web, links(a, b, c, "https://zaal.nl/agenda/d"), at=T0 + timedelta(days=1))
    assert len(web.calls) == 2 and store.done()["https://zaal.nl/agenda/d"] == "blocked"


def test_a_refused_robots_file_blocks_the_site(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (200, u, page())}, {"zaal.nl": (403, b"")})
    assert run(store, web, links(u))["blocked"] == 1 and web.asked(u) == 0 and store.done() == {u: "blocked"}


def test_a_bot_check_counts_as_a_refusal(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (200, u, b"<html><title>Just a moment...</title></html>")})
    assert run(store, web, links(u))["blocked"] == 1 and not store.has(u)


def test_budget_leaves_pages_for_the_next_run(tmp_path):
    urls = [f"https://zaal.nl/agenda/{i}" for i in range(40)]
    web = Web({u: (200, u, page()) for u in urls})
    store = PageStore(tmp_path)
    counts = run(store, web, links(*urls))
    assert counts["read"] == MAX_REQ - 1 == 31 and counts["waiting"] == 9 and counts["requests"] == MAX_REQ
    assert len(store.done()) == 31


def test_budget_is_shared_by_slices_within_the_hour(tmp_path):
    urls = [f"https://zaal.nl/agenda/{i}" for i in range(40)]
    web = Web({u: (200, u, page()) for u in urls})
    store = PageStore(tmp_path)
    run(store, web, links(*urls))
    asked = len(web.calls)
    counts = run(store, web, links(*urls), at=T0 + timedelta(minutes=20))
    assert len(web.calls) == asked and counts["waiting"] == 9           # the hour's budget is spent: nothing asked
    counts = run(store, web, links(*urls), at=T0 + timedelta(minutes=61))
    assert counts["read"] == 9 and len(store.done()) == 40 and len(web.calls) == asked + 10


def test_redirect_to_other_site_is_not_kept(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (200, "https://tickets.example/e/123", page())})
    assert run(store, web, links(u))["moved"] == 1
    assert not store.has(u) and store.done() == {u: "moved"}
    assert [e["final_url"] for e in store.entries() if e["url"] == u] == ["https://tickets.example/e/123"]


def test_same_site_redirect_keeps_final_url(tmp_path):
    u = "http://zaal.nl/agenda/avond"
    store, web = PageStore(tmp_path), Web({u: (200, "https://www.zaal.nl/agenda", page("Agenda"))})
    assert run(store, web, links(u))["read"] == 1
    entry = [e for e in store.entries() if e["url"] == u][0]
    assert entry["final_url"] == "https://www.zaal.nl/agenda" and entry["elsewhere"] is True
    assert store.flags(u)["final_url"] == "https://www.zaal.nl/agenda"


def test_a_plain_https_upgrade_is_not_elsewhere(tmp_path):
    u = "http://zaal.nl/agenda/avond"
    store, web = PageStore(tmp_path), Web({u: (200, "https://www.zaal.nl/agenda/avond/", page())})
    run(store, web, links(u))
    assert [e["elsewhere"] for e in store.entries() if e["url"] == u] == [False]


def test_pdf_is_not_kept(tmp_path):
    u = "https://zaal.nl/files/programma.pdf"
    store, web = PageStore(tmp_path), Web({u: (200, u, b"%PDF-1.7\n%\xe2\xe3\xcf\xd3 ...")})
    assert run(store, web, links(u))["not_html"] == 1 and not store.has(u) and store.done() == {u: "not_html"}


def test_truncated_page_is_flagged(tmp_path):
    u = "https://zaal.nl/agenda/lang"
    body = (b"<html><body><p>" + b"woord " * 600_000)[:MAX_BYTES]
    store, web = PageStore(tmp_path), Web({u: (200, u, body)})
    assert run(store, web, links(u))["read"] == 1
    assert [e["truncated"] for e in store.entries() if e["url"] == u] == [True] and store.flags(u)["truncated"] is True


def test_cp1252_page_decodes(tmp_path):
    u = "https://zaal.nl/agenda/cafe"
    body = "<html><body><h1>Café Zoë: één avond</h1></body></html>".encode("cp1252")
    store, web = PageStore(tmp_path), Web({u: (200, u, body)})
    run(store, web, links(u))
    assert "Café Zoë: één avond" in store.open(u)["text"]


def test_script_drawn_page_is_unreadable(tmp_path):
    u = "https://zaal.nl/agenda/app"
    body = ("<html><body><div id='app'></div><script>" + "x" * 6000 + "</script></body></html>").encode()
    store, web = PageStore(tmp_path), Web({u: (200, u, body)})
    assert run(store, web, links(u))["unreadable"] == 1 and store.done() == {u: "unreadable"}


def test_gone_page_is_final(tmp_path):
    u = "https://zaal.nl/agenda/weg"
    store, web = PageStore(tmp_path), Web()
    assert run(store, web, links(u))["gone"] == 1
    run(store, web, links(u), at=T0 + timedelta(days=1))
    assert web.asked(u) == 1


def test_resume_does_not_request_logged_urls(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    store, web = PageStore(tmp_path), Web({a: (200, a, page()), b: (200, b, page())})
    run(store, web, links(a, b))
    asked, logged = list(web.calls), len(store.entries())
    counts = run(store, web, links(a, b), at=T0 + timedelta(hours=2))
    assert web.calls == asked and len(store.entries()) == logged and counts["already done"] == 2


def test_interrupted_save_is_adopted_not_refetched(tmp_path):
    u = "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({u: (500, u, b"")})
    store.save(u, page().decode(), u, "direct", 200)                   # the page was written, the log line was not
    counts = run(store, web, links(u))
    assert counts["read"] == 1 and web.calls == [] and store.done() == {u: "read"}
    assert [e.get("adopted") for e in store.entries()] == [True]
    adopted = store.entries()[0]
    assert adopted["chars"] > 20 and adopted["bytes"] > 20 and adopted["elsewhere"] is False and adopted["truncated"] is False


def test_max_seconds_stops_between_requests(tmp_path):
    urls = [f"https://zaal{i}.nl/agenda/a" for i in range(6)]
    web = Web({u: (200, u, page()) for u in urls})
    store = PageStore(tmp_path)
    ticks = iter(range(10**6))
    counts = read_direct(links(*urls), store, transport=web, sleep=lambda s: None, clock=lambda: next(ticks) * 10.0,
                         now=lambda: T0, max_seconds=100)
    assert counts["stopped"] == "time" and 0 < counts["read"] < 6 and counts["read"] + counts["waiting"] == 6
    assert len(store.done()) == counts["read"]


def test_error_is_tried_three_times_at_most(tmp_path):
    u = "https://zaal.nl/agenda/stuk"
    store, web = PageStore(tmp_path), Web({u: (500, u, b"oops")})
    for day in range(5):
        run(store, web, links(u), at=T0 + timedelta(days=day))
    assert web.asked(u) == 3 and store.done() == {u: "error"}


def test_a_slow_site_gives_one_page_a_run(tmp_path):
    a, b = "https://traag.nl/agenda/a", "https://traag.nl/agenda/b"
    web = Web({a: (200, a, page()), b: (200, b, page())}, {"traag.nl": (200, b"User-agent: *\nCrawl-delay: 30\n")})
    store = PageStore(tmp_path)
    assert run(store, web, links(a, b))["read"] == 1 and store.done() == {a: "read"}


def test_a_slice_gets_only_what_is_left_of_the_hours_budget(tmp_path):
    urls = [f"https://zaal.nl/agenda/{i}" for i in range(40)]
    web = Web({u: (200, u, page()) for u in urls})
    store = PageStore(tmp_path)
    assert run(store, web, links(*urls[:10]))["read"] == 10 and len(web.calls) == 11
    counts = run(store, web, links(*urls), at=T0 + timedelta(minutes=20))
    assert counts["read"] == 20 and len(web.calls) == MAX_REQ            # 21 were left: the robots file and 20 pages


def test_no_robots_request_when_no_page_could_follow(tmp_path):
    urls = [f"https://zaal.nl/agenda/{i}" for i in range(40)]
    web = Web({u: (200, u, page()) for u in urls})
    store = PageStore(tmp_path)
    run(store, web, links(*urls[:30]))                                   # 31 requests: one is left this hour
    assert len(web.calls) == 31
    counts = run(store, web, links(*urls), at=T0 + timedelta(minutes=20))
    assert len(web.calls) == 31 and counts["waiting"] == 10


def run_timed(store, web, rows, at):
    """A run whose clock moves only while the reader sleeps, so the waits it keeps can be read off."""
    sleeps, t = [], [0.0]

    def sleep(seconds):
        sleeps.append(round(seconds, 3))
        t[0] += seconds

    counts = read_direct(rows, store, transport=web, sleep=sleep, clock=lambda: t[0], now=lambda: at)
    return counts, sleeps


def test_the_gap_is_kept_from_one_run_to_the_next(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    store, web = PageStore(tmp_path), Web({a: (200, a, page()), b: (200, b, page())})
    assert run_timed(store, web, links(a), T0)[1] == [1.5]                       # the robots file, a wait, the page
    counts, sleeps = run_timed(store, web, links(a, b), T0 + timedelta(seconds=0.5))
    assert counts["read"] == 1 and sleeps == [1.0, 1.5]                         # one more second first, then as usual


def test_a_crawl_delay_is_kept_from_one_run_to_the_next(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    web = Web({a: (200, a, page()), b: (200, b, page())}, {"zaal.nl": (200, b"User-agent: *\nCrawl-delay: 4\n")})
    store = PageStore(tmp_path)
    assert run_timed(store, web, links(a), T0)[1] == [4.0]
    counts, sleeps = run_timed(store, web, links(a, b), T0 + timedelta(seconds=1))
    assert counts["read"] == 1 and sleeps == [3.0, 4.0]


def test_a_site_whose_delay_is_not_over_waits_for_a_later_run(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    web = Web({a: (200, a, page()), b: (200, b, page())}, {"zaal.nl": (200, b"User-agent: *\nCrawl-delay: 15\n")})
    store = PageStore(tmp_path)
    run_timed(store, web, links(a), T0)
    asked = len(web.calls)
    counts, sleeps = run_timed(store, web, links(a, b), T0 + timedelta(seconds=2))
    assert len(web.calls) == asked and counts["waiting"] == 1 and sleeps == []   # thirteen seconds left: a later run
    counts, sleeps = run_timed(store, web, links(a, b), T0 + timedelta(seconds=16))
    assert counts["read"] == 1 and sleeps == [15.0]
