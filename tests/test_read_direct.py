"""The direct reader, on a made-up web: no test goes online."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import email
import io
import json
import urllib.request
import urllib.response

import pytest

import intake
from intake import read_direct as rd
from intake.fetch import MAX_BYTES, MAX_REQ
from intake.guard import FinalTestLocked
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


def run_timed(store, web, rows, at, **kw):
    """A run whose clock moves only while the reader sleeps, so the waits it keeps can be read off."""
    sleeps, t = [], [0.0]

    def sleep(seconds):
        sleeps.append(round(seconds, 3))
        t[0] += seconds

    counts = read_direct(rows, store, transport=web, sleep=sleep, clock=lambda: t[0], now=lambda: at, **kw)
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



# ---- found on the first real run, 2026-12-16: links with spaces, a 308 redirect, and the two folders

def test_a_space_in_a_link_is_sent_as_a_browser_sends_it(tmp_path):
    u = "https://zaal.nl/agenda/een avond met Zoë?dag=za 20"                 # as the gatherer stored it
    sent = "https://zaal.nl/agenda/een%20avond%20met%20Zo%C3%AB?dag=za%2020"
    store, web = PageStore(tmp_path), Web({sent: (200, sent, page())})
    counts = run(store, web, links(u))
    assert web.calls == ["https://zaal.nl/robots.txt", sent]
    assert counts["read"] == 1 and store.done() == {u: "read"} and "Kerstconcert" in store.open(u)["text"]
    line = [e for e in store.entries() if e["outcome"] == "read"][0]
    assert line["url"] == u and line["asked"] == sent and line["elsewhere"] is False


def test_a_coded_link_is_not_coded_twice(tmp_path):
    u = "https://zaal.nl/agenda/een%20avond?x=1&y=a%2Bb"
    store, web = PageStore(tmp_path), Web({u: (200, u, page())})
    assert run(store, web, links(u))["read"] == 1 and web.calls[-1] == u
    assert "asked" not in [e for e in store.entries() if e["outcome"] == "read"][0]
    assert rd.request_address(" https://zaal.nl/a b#kaarten ") == "https://zaal.nl/a%20b"       # no fragment is sent
    assert rd.request_address("https://zaal.nl/100%") == "https://zaal.nl/100%"


def test_a_link_with_a_space_at_either_end_is_read(tmp_path):
    u, sent = " https://zaal.nl/agenda/a ", "https://zaal.nl/agenda/a"
    store, web = PageStore(tmp_path), Web({sent: (200, sent, page())})
    assert run(store, web, links(u))["read"] == 1 and web.calls == ["https://zaal.nl/robots.txt", sent]
    assert store.done() == {u: "read"}


def test_a_host_with_an_accented_letter_is_asked_by_its_coded_name(tmp_path):
    u, sent = "https://bücher.example/agenda/a", "https://xn--bcher-kva.example/agenda/a"
    store, web = PageStore(tmp_path), Web({sent: (200, sent, page())})
    assert run(store, web, links(u))["read"] == 1 and store.done() == {u: "read"}
    assert web.calls == ["https://xn--bcher-kva.example/robots.txt", sent]


def test_a_robots_rule_holds_for_a_link_with_a_space(tmp_path):
    no = "https://zaal.nl/besloten deel/b"
    web = Web({}, {"zaal.nl": (200, b"User-agent: *\nDisallow: /besloten%20deel/\n")})
    store = PageStore(tmp_path)
    assert run(store, web, links(no))["robots"] == 1 and web.calls == ["https://zaal.nl/robots.txt"]


def first_run_line(url, minute):
    """A line as the first run's reader wrote it on 2026-12-16 for a link with a space: Python refused the address
    before anything was sent, and the reader still logged a request."""
    return {"at": (T0 - timedelta(minutes=minute)).isoformat().replace("+00:00", "Z"), "url": url, "host": "zaal.nl",
            "via": "direct", "outcome": "error", "status": None, "req": True, "attempt": 1, "detail": "error: InvalidURL"}


def test_an_address_never_sent_uses_up_neither_its_tries_nor_the_hours_budget(tmp_path):
    u, sent = "https://zaal.nl/agenda/een avond", "https://zaal.nl/agenda/een%20avond"
    store, web = PageStore(tmp_path), Web({sent: (200, sent, page())})
    for minute in range(1, MAX_REQ + 3):                                      # more such lines than the hour allows
        store.log(first_run_line(u, minute))
    assert store.done() == {}                                                 # not given up: it was never asked
    counts = run(store, web, links(u))
    assert counts["read"] == 1 and web.calls == ["https://zaal.nl/robots.txt", sent] and store.done() == {u: "read"}


def test_the_first_runs_lines_do_not_number_a_later_try(tmp_path):
    u, sent = "https://zaal.nl/agenda/een avond", "https://zaal.nl/agenda/een%20avond"
    store, web = PageStore(tmp_path), Web({sent: (500, sent, b"oops")})
    store.log(first_run_line(u, 30))
    store.log(first_run_line(u, 20))
    run(store, web, links(u))
    assert [(e["attempt"], e["req"]) for e in store.entries() if e.get("status") == 500] == [(1, True)]
    assert store.done() == {}                                                 # one real try: two are left


def test_a_host_that_cannot_be_coded_does_not_stop_the_run(tmp_path):
    odd, ok = "https://bü" + "x" * 70 + ".example/agenda/a", "https://zaal.nl/agenda/a"   # a name part over 63 letters
    store, web = PageStore(tmp_path), Web({ok: (200, ok, page())})
    assert run(store, web, links(odd, ok))["read"] == 1 and store.done()[ok] == "read"


def test_an_address_python_will_not_send_is_no_request_and_ends_after_three_tries(tmp_path):
    u = "https://zaal.nl/agenda/stuk"
    store, web = PageStore(tmp_path), Web({u: ("error: InvalidURL", u, None)})    # the transport's words for it
    for day in range(5):
        run(store, web, links(u), at=T0 + timedelta(days=day))
    lines = [e for e in store.entries() if e["url"] == u]
    assert [(e["outcome"], e["req"], e["attempt"]) for e in lines] == [("error", False, n) for n in (1, 2, 3)]
    assert store.done() == {u: "error"}


def test_a_refusal_in_the_other_folder_closes_the_site_here_too(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    build, final = PageStore(tmp_path / "pages"), PageStore(tmp_path / "pages_final", sealed=True)
    web = Web({a: (403, a, b"Forbidden"), b: (200, b, page())})
    run(build, web, links(a))
    assert build.done() == {a: "blocked"}
    asked = len(web.calls)
    counts = run(final, web, links(b), beside=[build])
    assert len(web.calls) == asked and counts["blocked"] == 1 and final.done() == {b: "blocked"}


def test_the_hours_budget_is_shared_by_the_two_folders(tmp_path):
    first = [f"https://zaal.nl/agenda/{i}" for i in range(40)]
    extra = [f"https://zaal.nl/toets/{i}" for i in range(3)]
    web = Web({u: (200, u, page()) for u in first + extra})
    build, final = PageStore(tmp_path / "pages"), PageStore(tmp_path / "pages_final", sealed=True)
    run(build, web, links(*first))                                            # the robots file and 31 pages
    assert len(web.calls) == MAX_REQ
    counts = run(final, web, links(*extra), at=T0 + timedelta(minutes=10), beside=[build])
    assert len(web.calls) == MAX_REQ and counts["waiting"] == 3               # no room this hour, in either folder
    counts = run(final, web, links(*extra), at=T0 + timedelta(minutes=61), beside=[build])
    assert counts["read"] == 3 and len(web.calls) == MAX_REQ + 4


def test_the_gap_is_kept_across_the_two_folders(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    web = Web({a: (200, a, page()), b: (200, b, page())}, {"zaal.nl": (200, b"User-agent: *\nCrawl-delay: 4\n")})
    build, final = PageStore(tmp_path / "pages"), PageStore(tmp_path / "pages_final", sealed=True)
    run_timed(build, web, links(a), T0)
    counts, sleeps = run_timed(final, web, links(b), T0 + timedelta(seconds=1), beside=[build])
    assert counts["read"] == 1 and sleeps == [3.0, 4.0]                       # three seconds of the site's delay first


def test_the_latest_request_counts_whichever_log_holds_it(tmp_path):
    a, b, c = (f"https://zaal.nl/agenda/{x}" for x in "abc")
    web = Web({u: (200, u, page()) for u in (a, b, c)}, {"zaal.nl": (200, b"User-agent: *\nCrawl-delay: 4\n")})
    build, final = PageStore(tmp_path / "pages"), PageStore(tmp_path / "pages_final", sealed=True)
    run_timed(build, web, links(a), T0)
    run_timed(final, web, links(b), T0 + timedelta(seconds=10), beside=[build])
    counts, sleeps = run_timed(final, web, links(b, c), T0 + timedelta(seconds=11), beside=[build])
    assert counts["read"] == 1 and sleeps == [3.0, 4.0]                       # its own log holds the later request


def test_each_folder_is_read_with_the_other_beside_it(tmp_path, monkeypatch):
    for folder, row in (("snapshot/2026-12-16", "9000001,s,https://zaal.nl/agenda/a"),
                        ("final_test", "9000002,s,https://zaal.nl/agenda/b")):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "links.csv").write_text("listing_id,source_id,url\n" + row + "\n", encoding="utf-8")
    monkeypatch.setattr(intake, "DATA", tmp_path)
    seen = []
    monkeypatch.setattr(rd, "read_direct", lambda rows, store, **kw: seen.append((store, kw)) or {})
    assert rd.main([]) == 0 and rd.main(["--final-test"]) == 0
    (build, kw_build), (final, kw_final) = seen
    assert build.root == tmp_path / "pages" and not build.sealed
    assert [(s.root, s.sealed) for s in kw_build["beside"]] == [(tmp_path / "pages_final", True)]
    assert final.root == tmp_path / "pages_final" and final.sealed
    assert [(s.root, s.sealed) for s in kw_final["beside"]] == [(tmp_path / "pages", False)]


def test_the_reader_sets_the_308_rule_before_its_first_request(tmp_path, monkeypatch):
    u, order = "https://zaal.nl/agenda/a", []
    web = Web({u: (200, u, page())})
    monkeypatch.setattr(rd, "follow_308", lambda: order.append("rule"))
    counts = run(PageStore(tmp_path), lambda url, headers: order.append("request") or web(url, headers), links(u))
    assert counts["read"] == 1 and order == ["rule", "request", "request"]


def test_a_308_redirect_is_followed_on_every_python():
    """Python 3.10 stops at a 308; 3.11 and later follow it. The shell that runs the read has 3.10."""
    rd.follow_308()

    class Canned(urllib.request.BaseHandler):
        handler_order = 100                                   # ahead of the handler that would open a connection

        def https_open(self, req):
            moved = req.full_url == "https://zaal.nl/agenda/a"
            head = email.message_from_string("Location: /agenda/a/\n\n" if moved else "Content-Type: text/html\n\n")
            answer = urllib.response.addinfourl(io.BytesIO(b"" if moved else page()), head, req.full_url,
                                                308 if moved else 200)
            answer.msg = "Permanent Redirect" if moved else "OK"
            return answer

    with urllib.request.build_opener(Canned()).open("https://zaal.nl/agenda/a") as r:
        assert r.status == 200 and r.geturl() == "https://zaal.nl/agenda/a/" and b"Kerstconcert" in r.read()


# ---- three folders: the build's, the first set's and the second set's

def three_stores(root):
    return (PageStore(root / "pages"), PageStore(root / "pages_final", sealed=True),
            PageStore(root / "pages_final" / "second", sealed=True))


def test_an_earlier_folders_page_does_not_count_as_done(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://zaal.nl/agenda/b"
    web = Web({a: (200, a, page()), b: (200, b, page())})
    build, first, second = three_stores(tmp_path)
    run(build, web, links(a))                                                 # saved for the build on the 16th
    run(first, web, links(b), at=T0 + timedelta(hours=2), beside=[build])     # and for the first set
    asked = len(web.calls)
    counts = run(second, web, links(a, b), at=T0 + timedelta(days=5), beside=[build, first])
    assert counts["read"] == 2 and counts["already done"] == 0
    assert web.calls[asked:] == ["https://zaal.nl/robots.txt", a, b]           # each read once more, on the draw day
    assert second.done() == {a: "read", b: "read"} and build.done() == {a: "read"} and first.done() == {b: "read"}
    counts = run(second, web, links(a, b), at=T0 + timedelta(days=5, hours=2), beside=[build, first])
    assert counts["already done"] == 2 and len(web.calls) == asked + 3         # and once only in its own folder


def test_a_refusal_in_any_folder_still_closes_the_site(tmp_path):
    a, b = "https://zaal.nl/agenda/a", "https://anders.nl/agenda/b"
    a2, b2 = "https://zaal.nl/agenda/a2", "https://anders.nl/agenda/b2"
    web = Web({a: (403, a, b"Forbidden"), b: (403, b, b"Forbidden"), a2: (200, a2, page()), b2: (200, b2, page())})
    build, first, second = three_stores(tmp_path)
    run(build, web, links(a))                                                 # zaal.nl refused the build's read
    run(first, web, links(b), beside=[build])                                 # anders.nl refused the first set's
    asked = len(web.calls)
    counts = run(second, web, links(a2, b2), at=T0 + timedelta(days=5), beside=[build, first])
    assert len(web.calls) == asked and counts["blocked"] == 2
    assert second.done() == {a2: "blocked", b2: "blocked"}


def test_the_hours_budget_counts_all_three_folders(tmp_path):
    for_build = [f"https://zaal.nl/agenda/{i}" for i in range(15)]
    for_first = [f"https://zaal.nl/toets/{i}" for i in range(14)]
    for_second = [f"https://zaal.nl/nieuw/{i}" for i in range(3)]
    web = Web({u: (200, u, page()) for u in for_build + for_first + for_second})
    build, first, second = three_stores(tmp_path)
    run(build, web, links(*for_build))                                        # the robots file and 15 pages
    run(first, web, links(*for_first), at=T0 + timedelta(minutes=5), beside=[build])      # and 15 requests more
    assert len(web.calls) == MAX_REQ - 1 == 31
    counts = run(second, web, links(*for_second), at=T0 + timedelta(minutes=10), beside=[build, first])
    assert len(web.calls) == 31 and counts["waiting"] == 3                    # one request left this hour: no room
    counts = run(second, web, links(*for_second), at=T0 + timedelta(minutes=61), beside=[build, first])
    assert counts["read"] == 3 and len(web.calls) == 35                       # the build's sixteen are an hour old


def a_data_folder(root, second: bool):
    """A made-up data folder: the build snapshot's links, the final set's links, and the id file."""
    for folder, row in (("snapshot/2026-12-16", "9000001,s,https://zaal.nl/agenda/a"),
                        ("final_test", "9000002,s,https://zaal.nl/agenda/b")):
        (root / folder).mkdir(parents=True)
        (root / folder / "links.csv").write_text("listing_id,source_id,url\n" + row + "\n", encoding="utf-8")
    ids = {"set": 2, "ids": ["9000002"], "retired": ["9000003"]} if second else {"ids": ["9000002"]}
    (root / "final_test" / "ids.json").write_text(json.dumps(ids), encoding="utf-8")
    return root


def test_pages_option_saves_into_another_folder(tmp_path, monkeypatch):
    data, clone = a_data_folder(tmp_path / "data", second=True), tmp_path / "clone" / "data"
    monkeypatch.setattr(intake, "DATA", data)
    seen = []
    monkeypatch.setattr(rd, "read_direct", lambda rows, store, **kw: seen.append((rows, store, kw)) or {})
    assert rd.main(["--final-test", "--pages", str(clone)]) == 0 and rd.main(["--final-test"]) == 0
    assert rd.main(["--pages", str(clone)]) == 0
    (rows, there, kw_there), (_, here, kw_here), (build_rows, build, kw_build) = seen
    assert there.root == clone / "pages_final" / "second" and there.sealed
    assert [(s.root, s.sealed) for s in kw_there["beside"]] == [(clone / "pages", False),
                                                                 (clone / "pages_final", True)]
    assert [row["url"] for row in rows] == ["https://zaal.nl/agenda/b"]        # the links are the code's own
    assert here.root == data / "pages_final" / "second"
    assert [s.root for s in kw_here["beside"]] == [data / "pages", data / "pages_final"]
    assert build.root == clone / "pages" and not build.sealed
    assert [(s.root, s.sealed) for s in kw_build["beside"]] == [(clone / "pages_final", True),
                                                                 (clone / "pages_final" / "second", True)]
    assert [row["url"] for row in build_rows] == ["https://zaal.nl/agenda/a"]


def test_the_second_sealed_folder_cannot_be_opened_before_the_freeze(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "DATA", a_data_folder(tmp_path / "data", second=True))
    second, rows, beside = rd.stores_and_links(final_test=True)
    u = rows[0]["url"]
    assert run(second, Web({u: (200, u, page())}), rows, beside=beside)["read"] == 1
    assert second.root == tmp_path / "data" / "pages_final" / "second" and second.has(u)
    with pytest.raises(FinalTestLocked, match="sealed"):
        second.open(u)
