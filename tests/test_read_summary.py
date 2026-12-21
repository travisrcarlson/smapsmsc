"""The read summary: one row a link and counts for the report, never a page's text, title or address."""
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import guard  # noqa: E402
from intake.read_summary import COLUMNS, final_totals, read_days, reads_table, summarise, write_summary  # noqa: E402
from intake.store import PageStore, page_key  # noqa: E402

U = [f"https://zaal.nl/agenda/{n}" for n in range(8)]
CAL = "https://denhaag.com/nl/agenda/kerstmarkt"
CAL2 = "https://denhaag.com/nl/agenda/nieuwjaarsduik"
WORDS = "Kerstconcert in de Grote Zaal"


def page():
    return f"<html><head><title>{WORDS}</title></head><body><h1>{WORDS}</h1><p>Zondag 20-12-2026, 20:00.</p></body></html>"


def entry(url, outcome, via="direct", at="2026-12-17T09:00:00Z", **more):
    host = url.split("/")[2]
    return {"at": at, "url": url, "host": host, "via": via, "outcome": outcome, "req": True, **more}


def a_store(root, sealed=False):
    """Ten addresses in every state a read can end in."""
    s = PageStore(root, sealed=sealed)
    for url, via, elsewhere in ((U[0], "direct", False), (U[1], "direct", True), (CAL, "firecrawl", False)):
        flags = s.save(url, page(), url + ("/nieuw" if elsewhere else ""), via, 200, read_at="2026-12-17T09:00:00Z")
        s.log(entry(url, "read", via, status=200, key=flags["key"], bytes=flags["bytes"], chars=flags["chars"],
                    masked=flags["masked"], truncated=False, elsewhere=elsewhere))
    s.log(entry(U[2], "gone", status=404))
    s.log(entry(U[3], "blocked", status=403))
    for attempt in (1, 2, 3):
        s.log(entry(U[4], "error", status=500, attempt=attempt))          # three failures: over
    s.log(entry(U[5], "error", status=500, attempt=1))                     # one failure: still to read
    s.log(entry(U[6], "robots", req=False))
    s.log({"at": "2026-12-17T09:00:00Z", "url": "https://zaal.nl/robots.txt", "host": "zaal.nl", "via": "direct",
           "outcome": "robots_file", "req": True, "page": False})
    return s                                                                 # U[7] and CAL2 were never asked for


def some_links():
    rows = [("9001", "s1", U[0]), ("9002", "s1", U[0]),                      # two listings on one page
            ("9003", "s1", U[1]), ("9004", "s1", U[2]), ("9005", "s2", U[3]), ("9006", "s2", U[4]),
            ("9007", "s2", U[5]), ("9008", "s3", U[6]), ("9009", "s3", U[7]),
            ("9010", "cal", CAL), ("9011", "cal", CAL2)]
    return pd.DataFrame(rows, columns=["listing_id", "source_id", "url"])


def some_listings():
    ids = [str(n) for n in range(9001, 9012)]
    day = pd.to_datetime
    frame = pd.DataFrame({"id": ids, "title": [f"Titel {i}" for i in ids],
                          "venue_id": ["v1", "v1", "v1", "v2", "v2", "v2", "v3", "v3", "v3", "v4", "v4"],
                          "starts_on": day(["2026-12-20"] * 4 + ["2026-12-01"] * 4 + [None, "2026-12-10", "2026-12-10"]),
                          "ends_on": day([None] * 4 + ["2026-12-05"] * 4 + [None, "2026-12-17", None]),
                          "last_listed_day": day([None] * 10 + ["2026-12-12"])})
    return frame


def some_venues():
    return pd.DataFrame({"id": ["v1", "v2", "v3", "v4"], "size_class": ["s", "m", None, "l"]})


def some_sources():
    return pd.DataFrame({"id": ["s1", "s2", "cal"], "kind": ["venue-site", "venue-site", "listing-site"]})


def test_reads_table_has_one_row_a_link_and_no_text_columns(tmp_path):
    table = reads_table(a_store(tmp_path), some_links())
    assert list(table.columns) == COLUMNS and len(table) == 11
    assert not {"text", "title", "url", "final_url", "meta", "jsonld", "host"} & set(table.columns)
    everything = table.to_csv(index=False)
    assert "Kerstconcert" not in everything and "zaal.nl" not in everything and "agenda" not in everything


def test_reads_table_says_how_each_read_ended(tmp_path):
    table = reads_table(a_store(tmp_path), some_links()).set_index("listing_id")
    assert table["outcome"].to_dict() == {
        "9001": "read", "9002": "read", "9003": "read", "9004": "gone", "9005": "blocked", "9006": "error",
        "9007": "not_read", "9008": "robots", "9009": "not_read", "9010": "read", "9011": "not_read"}
    assert table.loc["9001", "key"] == table.loc["9002", "key"] == page_key(U[0])
    assert table["via"].to_dict()["9010"] == "firecrawl" and table.loc["9011", "via"] == "firecrawl"
    assert table.loc["9009", "via"] == "direct"
    assert bool(table.loc["9003", "ended_elsewhere_on_site"]) and not bool(table.loc["9001", "ended_elsewhere_on_site"])
    assert table["attempts"].to_dict() == {"9001": 1, "9002": 1, "9003": 1, "9004": 1, "9005": 1, "9006": 3,
                                           "9007": 1, "9008": 0, "9009": 0, "9010": 1, "9011": 0}
    assert table.loc["9001", "chars"] > 20 and table.loc["9001", "status"] == 200
    assert table.loc["9004", "status"] == 404 and pd.isna(table.loc["9009", "status"])
    assert table.loc["9001", "read_at"] == "2026-12-17T09:00:00Z" and pd.isna(table.loc["9009", "read_at"])
    assert pd.isna(table.loc["9007", "status"]) and pd.isna(table.loc["9007", "read_at"])   # one failed try is not an end


def test_summary_counts_add_up(tmp_path):
    table = reads_table(a_store(tmp_path), some_links())
    s = summarise(table, some_listings(), some_venues(), some_sources(), as_of="2026-12-17")
    assert s["as_of"] == "2026-12-17"
    assert s["pages"]["n"] == 10 and sum(s["pages"]["by_outcome"].values()) == 10      # every page in one outcome
    assert s["pages"]["by_outcome"] == {"read": 3, "gone": 1, "blocked": 1, "error": 1, "robots": 1, "not_read": 3}
    assert s["pages"]["by_reader"] == {"direct": {"read": 2, "gone": 1, "blocked": 1, "error": 1, "robots": 1,
                                                  "not_read": 2},
                                       "firecrawl": {"read": 1, "not_read": 1}}
    assert s["listings"]["n"] == 11 and sum(s["listings"]["by_outcome"].values()) == 11
    assert s["listings"]["readable"] == 4
    parts = [s["listings"][k] for k in ("still_on", "ended", "no_day")]
    assert sum(p["n"] for p in parts) == 11 and sum(p["readable"] for p in parts) == 4
    assert s["listings"]["still_on"] == {"n": 5, "readable": 4}      # 9001 to 9004 start on the 20th; 9010's last day is the 17th itself
    assert s["listings"]["ended"] == {"n": 5, "readable": 0}         # 9005 to 9008 ended on the 5th; 9011's last day was the 12th
    assert s["listings"]["no_day"] == {"n": 1, "readable": 0}
    assert s["by_source_kind"] == {"venue-site": {"listings": 7, "readable": 3}, "listing-site": {"listings": 2, "readable": 1},
                                   "unknown": {"listings": 2, "readable": 0}}
    assert s["by_venue_size"] == {"s": {"listings": 3, "readable": 3}, "m": {"listings": 3, "readable": 0},
                                  "l": {"listings": 2, "readable": 1}, "unknown": {"listings": 3, "readable": 0}}


def test_a_listing_without_a_link_row_counts_as_not_read(tmp_path):
    table = reads_table(a_store(tmp_path), some_links().drop(index=9))          # 9010, whose page was read
    s = summarise(table, some_listings(), some_venues(), some_sources(), as_of="2026-12-17")
    assert s["listings"]["n"] == 11 and s["listings"]["by_outcome"]["not_read"] == 4 and s["listings"]["readable"] == 3
    assert s["by_source_kind"]["unknown"] == {"listings": 3, "readable": 0}


def test_as_of_defaults_to_the_day_of_the_latest_read(tmp_path):
    table = reads_table(a_store(tmp_path), some_links())
    assert summarise(table, some_listings(), some_venues(), some_sources())["as_of"] == "2026-12-17"


def test_the_command_writes_both_files(tmp_path, monkeypatch):
    import intake
    from intake import read_summary as rs
    a_store(tmp_path / "data" / "pages")
    monkeypatch.setattr(intake, "DATA", tmp_path / "data")
    monkeypatch.setattr(intake, "ROOT", tmp_path)
    for name, frame in (("load_links", some_links()), ("load_listings", some_listings()),
                        ("load_venues", some_venues()), ("load_sources", some_sources())):
        monkeypatch.setattr(rs, name, lambda frame=frame: frame)
    assert rs.main([]) == 0
    written = pd.read_csv(tmp_path / "data" / "reads.csv", dtype=str)
    assert list(written.columns) == COLUMNS and len(written) == 11 and written.loc[0, "status"] == "200"
    report = (tmp_path / "reports" / "read_summary.md").read_text(encoding="utf-8")
    assert "| read | 3 |" in report and "The forty" not in report              # no sealed store yet: no section


def test_reads_table_refuses_a_final_id(tmp_path):
    links = some_links()
    links.loc[0, "listing_id"] = next(iter(guard.FINAL_IDS))
    with pytest.raises(guard.FinalTestLocked, match="reads_table"):
        reads_table(a_store(tmp_path), links)


def test_final_reads_are_totals_only(tmp_path):
    sealed = a_store(tmp_path, sealed=True)
    with pytest.raises(guard.FinalTestLocked, match="totals"):
        reads_table(sealed, some_links())
    totals = final_totals(sealed, some_links().to_dict("records"))
    assert totals == {"links": 11, "pages": 10,
                      "by_outcome": {"read": 3, "gone": 1, "blocked": 1, "error": 1, "robots": 1, "not_read": 3}}


def test_write_summary_writes_counts_only(tmp_path):
    table = reads_table(a_store(tmp_path / "pages"), some_links())
    s = summarise(table, some_listings(), some_venues(), some_sources(), as_of="2026-12-17")
    s["final_test"] = {"links": 40, "pages": 40, "by_outcome": {"read": 31, "gone": 9}}
    out = tmp_path / "reports" / "read_summary.md"
    write_summary(s, out)
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Read summary") and "2026-12-17" in text
    assert "| read | 3 |" in text and "| not read | 3 |" in text and "| firecrawl |" in text
    assert "The forty" in text and "| read | 31 |" in text
    assert "http" not in text and "Titel" not in text and "Kerstconcert" not in text and "zaal" not in text
    write_summary(s, out)                                             # written again: the same file, no error
    assert out.read_text(encoding="utf-8") == text


def test_write_summary_names_the_set_in_place_and_keeps_the_retired_sets_totals(tmp_path):
    """With a second forty in place the report says which forty each table is of, and keeps the first set's."""
    table = reads_table(a_store(tmp_path / "pages"), some_links())
    s = summarise(table, some_listings(), some_venues(), some_sources(), as_of="2026-12-17")
    s["final_test"] = {"set": 2, "drawn_on": "2026-12-21", "read_on": ["2026-12-21", "2026-12-21"],
                       "links": 40, "pages": 40, "by_outcome": {"read": 38, "blocked": 2}}
    s["final_test_retired"] = {"links": 40, "pages": 40,
                               "by_outcome": {"read": 36, "gone": 1, "blocked": 2, "robots": 1}}
    out = tmp_path / "reports" / "read_summary.md"
    write_summary(s, out)
    text = out.read_text(encoding="utf-8")
    second, heading, first = text.partition("## The first forty, retired from the final test (totals only)")
    assert heading and "## The second forty of the final test (totals only)" in second
    assert "drawn on 2026-12-21" in second and "read on 2026-12-21" in second and "| read | 38 |" in second
    assert "| read | 36 |" in first and "| robots | 1 |" in first and "| read | 38 |" not in first
    assert "## The forty final-test listings" not in text
    assert "http" not in text and "Titel" not in text and "zaal" not in text
    s["final_test"]["read_on"] = ["2026-12-21", "2026-12-22"]                  # read over two days: both are said
    write_summary(s, out)
    assert "read from 2026-12-21 to 2026-12-22" in out.read_text(encoding="utf-8")


def test_read_days_are_the_days_of_the_pages(tmp_path):
    """A robots file asked on an earlier day is no read of a page; an empty log has no days."""
    store = PageStore(tmp_path / "pages_final" / "second", sealed=True)
    assert read_days(store) == []
    store.log({"at": "2026-12-20T23:59:00Z", "url": "https://zaal.nl/robots.txt", "host": "zaal.nl", "via": "direct",
               "outcome": "robots_file", "req": True, "page": False})
    store.log(entry(U[0], "gone", at="2026-12-21T00:01:00Z", status=404))
    store.log(entry(U[1], "blocked", at="2026-12-22T09:00:00Z", status=403))
    assert read_days(store) == ["2026-12-21", "2026-12-22"]


def test_read_summary_takes_a_pages_folder(tmp_path, monkeypatch, capsys):
    """--pages names the folder that holds pages/ and pages_final/; the tables and the report stay the code's own."""
    import intake
    from intake import read_summary as rs
    data, kept = tmp_path / "data", tmp_path / "his_clone" / "data"
    a_store(kept / "pages")
    a_store(kept / "pages_final" / "second", sealed=True)
    (data / "final_test").mkdir(parents=True)
    some_links().to_csv(data / "final_test" / "links.csv", index=False)
    (data / "final_test" / "ids.json").write_text(json.dumps({"set": 2, "ids": ["9001"], "retired": ["8001"]}),
                                                  encoding="utf-8")
    monkeypatch.setattr(intake, "DATA", data)
    monkeypatch.setattr(intake, "ROOT", tmp_path)
    for name, frame in (("load_links", some_links()), ("load_listings", some_listings()),
                        ("load_venues", some_venues()), ("load_sources", some_sources())):
        monkeypatch.setattr(rs, name, lambda frame=frame: frame)
    assert rs.main(["--pages", str(kept)]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["pages"]["read"] == 3 and said["final_test"]["by_outcome"]["read"] == 3
    assert (data / "reads.csv").exists() and (tmp_path / "reports" / "read_summary.md").exists()
    assert not (kept / "reads.csv").exists() and not (data / "pages").exists()


def test_a_listing_with_two_links_counts_once_by_its_best_page(tmp_path):
    links = pd.DataFrame([("9001", "s1", U[2]), ("9001", "s1", U[0]), ("9004", "s1", U[3])],
                         columns=["listing_id", "source_id", "url"])
    listings = some_listings().iloc[[0, 3]]
    s = summarise(reads_table(a_store(tmp_path), links), listings, some_venues(), some_sources(), as_of="2026-12-17")
    assert s["pages"]["n"] == 3 and s["listings"]["n"] == 2
    assert s["listings"]["by_outcome"] == {"read": 1, "blocked": 1} and s["listings"]["readable"] == 1


def test_read_summary_counts_the_set_in_place(tmp_path, monkeypatch, capsys):
    import intake
    from intake import read_summary as rs
    data = tmp_path / "data"
    a_store(data / "pages")
    PageStore(data / "pages_final", sealed=True).log(entry(U[0], "gone", status=404))    # the first set's folder
    a_store(data / "pages_final" / "second", sealed=True)                               # the second set's
    (data / "final_test").mkdir(parents=True)
    some_links().to_csv(data / "final_test" / "links.csv", index=False)
    ids = data / "final_test" / "ids.json"
    ids.write_text(json.dumps({"set": 2, "ids": ["9001"], "retired": ["8001"]}), encoding="utf-8")
    monkeypatch.setattr(intake, "DATA", data)
    monkeypatch.setattr(intake, "ROOT", tmp_path)
    for name, frame in (("load_links", some_links()), ("load_listings", some_listings()),
                        ("load_venues", some_venues()), ("load_sources", some_sources())):
        monkeypatch.setattr(rs, name, lambda frame=frame: frame)
    (data / "final_test" / "first").mkdir()
    some_links().head(4).to_csv(data / "final_test" / "first" / "links.csv", index=False)   # the first set's links, kept
    (data / "final_test" / "draw_record.json").write_text(json.dumps({"draw_day": "2026-12-21"}), encoding="utf-8")
    assert rs.main([]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["final_test"] == {
        "links": 11, "pages": 10,
        "by_outcome": {"read": 3, "gone": 1, "blocked": 1, "error": 1, "robots": 1, "not_read": 3},
        "set": 2, "drawn_on": "2026-12-21", "read_on": ["2026-12-17", "2026-12-17"]}
    assert said["final_test_retired"] == {"links": 4, "pages": 3, "by_outcome": {"gone": 1, "not_read": 2}}
    report = (tmp_path / "reports" / "read_summary.md").read_text(encoding="utf-8")
    assert "## The second forty of the final test" in report and "## The first forty, retired" in report
    ids.write_text(json.dumps({"ids": ["9001"]}), encoding="utf-8")                     # the first set in place
    assert rs.main([]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["final_test"]["by_outcome"] == {"gone": 1, "not_read": 9} and said["final_test"]["set"] == 1
    assert "final_test_retired" not in said
    report = (tmp_path / "reports" / "read_summary.md").read_text(encoding="utf-8")
    assert "## The forty final-test listings (totals only)" in report and "second forty" not in report
