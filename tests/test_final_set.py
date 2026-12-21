"""The second forty of the final test: the queries, who can be drawn, the draw, and the switch of sets.

All on made-up tables. The queries are run on an in-memory SQLite database and saved as the chat saves them."""
import csv
import hashlib
import json
import random
import re
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import intake
from intake import DATA, ROOT
from intake import final_set as fs

sys.path.insert(0, str(ROOT / "tools"))
import export_snapshot as ex  # noqa: E402  (the tool that wrote the build snapshot; standard library only)

VERSION = "20261221T0357Z"
WRITES = ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "REPLACE", "ATTACH", "DETACH", "PRAGMA", "VACUUM")


def a_listing(i, venue=1, first_seen="2026-12-21", status="live", hidden_at=None, starts_on="2027-01-05",
              ends_on=None, title=None):
    row = dict.fromkeys(fs.COLUMNS["listing"])
    row.update(id=i, title=title or f"SECRETTITLE {i}", venue_id=venue, first_seen=first_seen, status=status,
               hidden_at=hidden_at, starts_on=starts_on, ends_on=ends_on, rule="list", start_time="20:00")
    return row


def as_saved(path, select, rows, page=0, table=None, n=None, version=VERSION, at="2026-12-21T11:00:00Z"):
    """A saved result as the chat writes it: the result's fields stand in the order of the query."""
    names = re.findall(r" AS (\w+)", select.split(" FROM (")[0])
    table = table or re.search(r"SELECT '(\w+)' AS t", select).group(1)
    cols = fs.COLUMNS[table]
    hexed = json.dumps([[r.get(c) for c in cols] for r in rows], ensure_ascii=False).encode("utf-8").hex().upper()
    values = {"t": table, "page": page, "at": at, "v": version, "n": len(rows) if n is None else n,
              "pad": "0" * fs.PAD, "h": hexed}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([{"results": [{name: values[name] for name in names}], "success": True,
                                 "meta": {"rows_read": 1}}]), encoding="utf-8")
    return path


def test_columns_and_files_are_those_of_the_build_snapshot():
    """The second set is kept in the build snapshot's own shape, so the desk reads both alike."""
    assert fs.COLUMNS == ex.COLUMNS and fs.FILES == ex.FILES
    meta = json.loads((DATA / "snapshot" / "2026-12-16" / "meta.json").read_text(encoding="utf-8"))
    assert fs.COLUMNS == meta["columns"]
    assert set(fs.PAGE) | {"source"} == set(fs.COLUMNS) and set(fs.KEY) == set(fs.COLUMNS) == set(fs.ORDER)


# ---- the queries

def test_export_sql_is_one_select_a_page_with_the_pad_first():
    for table in fs.COLUMNS:
        sql = fs.export_sql(table, 0)
        assert sql.startswith("SELECT ") and ";" not in sql
        assert not [w for w in WRITES if re.search(rf"\b{w}\b", sql, flags=re.I)]
        names = re.findall(r" AS (\w+)", sql.split(" FROM (")[0])
        assert names == ["t", "page", "at", "v", "n", "pad", "h"]
        assert "hex(zeroblob(100)) AS pad" in sql and fs.PAD == 200       # 200 characters, short to type
        named = sql.split("json_array(")[1].split(")")[0]
        assert named == ", ".join(fs.COLUMNS[table]) and f" FROM (SELECT * FROM {table}" in sql
    assert "id >= 600 AND id < 900" in fs.export_sql("listing", 2)
    assert "listing_id >= 800 AND listing_id < 1600" in fs.export_sql("occurrence", 1)
    assert "WHERE" not in fs.export_sql("source", 0).split(" FROM (", 1)[1]      # the sources are one page
    with pytest.raises(ValueError):
        fs.export_sql("source", 1)                       # the sources are one page
    with pytest.raises(ValueError):
        fs.export_sql("run", 0)                          # not a table of the snapshot


def test_the_pad_comes_before_the_rows(tmp_path):
    rows = [a_listing(863), a_listing(864)]
    path = as_saved(tmp_path / "r.txt", fs.export_sql("listing", 2), rows, page=2)
    text = path.read_text(encoding="utf-8")
    hexed = json.loads(text)[0]["results"][0]["h"]
    shown = text[:200]                                   # what the chat previews of a saved result
    assert hexed[:12] not in shown and "SECRETTITLE".encode().hex().upper() not in shown
    assert shown.endswith("0" * 40)                      # the preview ends inside the pad


def test_control_and_count_sql_are_one_select_of_totals():
    for sql in (fs.control_sql(), fs.count_sql("2026-12-21"), fs.marks_sql()):
        assert sql.startswith("SELECT ") and ";" not in sql
        assert not [w for w in WRITES if re.search(rf"\b{w}\b", sql, flags=re.I)]
        assert "hex(" not in sql and "group_concat" not in sql and "json_group" not in sql
    for sql in (fs.control_sql(), fs.count_sql("2026-12-21")):
        assert "title" not in sql and "url" not in sql
    assert fs.marks_sql().count("total(") == sum(len(columns) for columns in fs.COLUMNS.values()) == 52
    assert "listing_rows" in fs.control_sql() and "venue_max" in fs.control_sql()


def test_count_sql_takes_the_day_seven_days_on():
    assert "'2026-12-28'" in fs.count_sql("2026-12-21") and "'2026-12-21' AS draw_day" in fs.count_sql("2026-12-21")
    assert "'2027-01-04'" in fs.count_sql("2026-12-28")
    for bad in ("21-12-2026", "2026-12-32", "2026-12-21'; DROP TABLE listing; --", ""):
        with pytest.raises(ValueError):
            fs.count_sql(bad)


def test_saved_result_gives_the_rows_of_a_page(tmp_path):
    select = fs.export_sql("listing", 2)
    got = fs.saved_result(as_saved(tmp_path / "a.txt", select, [a_listing(863), a_listing(864)], page=2))
    assert (got["t"], got["page"], got["v"], got["n"]) == ("listing", 2, VERSION, 2)
    assert [r["id"] for r in got["rows"]] == [863, 864] and got["rows"][0]["title"] == "SECRETTITLE 863"


def test_saved_result_refuses_a_wrong_row_count(tmp_path):
    select = fs.export_sql("listing", 2)
    with pytest.raises(ValueError) as err:
        fs.saved_result(as_saved(tmp_path / "b.txt", select, [a_listing(863)], page=2, n=5))
    assert "1 rows read, 5 declared" in str(err.value) and "SECRETTITLE" not in str(err.value)


def test_saved_result_reads_a_result_the_chat_wrapped(tmp_path):
    plain = as_saved(tmp_path / "a.txt", fs.export_sql("venue", 0), [{"id": 7, "name": "SECRETVENUE"}])
    wrapped = tmp_path / "w.txt"
    wrapped.write_text(json.dumps([{"type": "text", "text": plain.read_text(encoding="utf-8")}]), encoding="utf-8")
    assert fs.saved_result(wrapped) == fs.saved_result(plain)
    assert fs.saved_result(plain)["rows"] == [dict(dict.fromkeys(fs.COLUMNS["venue"]), id=7, name="SECRETVENUE")]


def test_a_file_that_is_no_saved_page_is_refused_without_its_content(tmp_path):
    failed = tmp_path / "failed.txt"
    failed.write_text(json.dumps([{"results": [], "success": False, "errors": ["SECRETTITLE"]}]), encoding="utf-8")
    torn = tmp_path / "torn.txt"
    torn.write_text('[{"results":[{"t":"listing","page":0,"h":"5B5B22534543524554', encoding="utf-8")
    short = as_saved(tmp_path / "short.txt", fs.export_sql("listing", 0), [a_listing(1)])
    payload = json.loads(short.read_text(encoding="utf-8"))
    payload[0]["results"][0]["h"] = payload[0]["results"][0]["h"][:-7]              # a hex string cut short
    short.write_text(json.dumps(payload), encoding="utf-8")
    other = as_saved(tmp_path / "other.txt", fs.export_sql("listing", 0), [], table="listing")
    payload = json.loads(other.read_text(encoding="utf-8"))
    payload[0]["results"][0]["t"] = "read_log"
    other.write_text(json.dumps(payload), encoding="utf-8")
    for path in (failed, torn, short, other, tmp_path / "missing.txt"):
        with pytest.raises(ValueError) as err:
            fs.saved_result(path)
        assert path.name in str(err.value)
        assert "SECRET" not in str(err.value) and "534543" not in str(err.value)


# ---- the queries, run on SQLite

def a_database(listing=(), occurrence=(), listing_source=(), venue=(), source=()):
    """The tables the queries read, in memory, with made-up rows."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    db.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("data_version", VERSION), ("region", "hague"), ("name", "Greater Hague area"), ("tz", "Europe/Amsterdam"),
        ("currency", "EUR"), ("study_until", "2027-01-11"), ("map_view", "not asked for")])
    for other in ("removal_request", "run", "read_log"):
        db.execute(f"CREATE TABLE {other} (id INTEGER PRIMARY KEY)")
    tables = {"listing": listing, "occurrence": occurrence, "listing_source": listing_source, "venue": venue,
              "source": source}
    for table, rows in tables.items():
        columns = fs.COLUMNS[table]
        db.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
        db.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(columns))})",
                       [[row.get(c) for c in columns] for row in rows])
    return db


def one_row(db, sql) -> dict:
    cursor = db.execute(sql)
    rows = cursor.fetchall()
    assert len(rows) == 1
    return dict(zip([d[0] for d in cursor.description], rows[0]))


def saved_from(db, sql, path):
    """A query's result as the chat saves it: one line of JSON, the fields in the query's order."""
    path.write_text(json.dumps([{"results": [one_row(db, sql)], "success": True, "meta": {"rows_read": 1}}],
                               separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return path


def some_new_and_old_listings():
    listing = [
        a_listing(10, first_seen="2026-12-12", starts_on="2027-02-01"),                 # the map held it before
        a_listing(900, venue=1), a_listing(901, venue=1), a_listing(902, venue=1),      # three at one venue
        a_listing(903, venue=2, starts_on="2026-12-28"),                                # exactly seven days on
        a_listing(904, venue=2, starts_on="2026-12-27"),                                # a day short
        a_listing(905, venue=3, starts_on="2026-12-01", ends_on="2027-03-01"),          # runs on
        a_listing(906, venue=3, starts_on="2026-12-22"),                                # its listed days decide
        a_listing(907, venue=None, starts_on="2027-01-10"),                             # no venue
        a_listing(908, venue=4, status="ended"), a_listing(909, venue=4, hidden_at="2026-12-21T05:00:00Z"),
        a_listing(910, venue=5, starts_on=None),                                        # no day at all
        a_listing(911, venue=6, starts_on="2027-03-01"),                                # listed days end too soon
    ]
    occurrence = [{"listing_id": 906, "day": "2026-12-22", "start_time": "20:00"},
                  {"listing_id": 906, "day": "2027-01-03", "start_time": "20:00"},
                  {"listing_id": 911, "day": "2026-12-23", "start_time": "19:00"},
                  {"listing_id": 904, "day": "2026-12-27", "start_time": "19:00"}]
    return listing, occurrence


def test_a_page_goes_through_sqlite_and_comes_back_whole(tmp_path):
    rows = [dict(a_listing(600, title="Caf\u00e9 Ren\u00e9 \u2013 \u201cKerst\u201d, 'quiz' & meer"), price_min=12.5,
                 learn=0, kids=1, suits='["date", "solo"]'),
            a_listing(601, venue=None, starts_on=None), a_listing(899)]
    db = a_database(listing=rows + [a_listing(900), a_listing(599)])
    path = saved_from(db, fs.export_sql("listing", 2), tmp_path / "p.txt")
    got = fs.saved_result(path)
    assert (got["t"], got["page"], got["n"], got["v"]) == ("listing", 2, 3, VERSION)
    assert got["rows"] == rows                                    # every value, in the order of the ids
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", got["at"])
    assert fs._payload(path)["pad"] == "0" * 200
    shown = path.read_text(encoding="utf-8")[:200]                # what the chat previews
    assert shown.endswith("0" * 60) and "h" not in json.loads(shown + '"}]}]')[0]["results"][0]
    assert fs.saved_result(saved_from(db, fs.export_sql("listing", 7), tmp_path / "q.txt"))["rows"] == []


def test_every_table_has_a_query_that_runs(tmp_path):
    db = a_database(listing=[a_listing(1)], occurrence=[{"listing_id": 1, "day": "2027-01-05"}],
                    listing_source=[{"listing_id": 1, "source_id": "zaal.nl", "url": "https://zaal.nl/agenda/1"}],
                    venue=[{"id": 1, "name": "Zaal", "lat": 52.07, "lon": 4.31}],
                    source=[{"id": "zaal.nl", "name": "Zaal", "base_url": "https://zaal.nl/", "kind": "venue-site",
                             "reader": "direct"}])
    for table in fs.COLUMNS:
        got = fs.saved_result(saved_from(db, fs.export_sql(table, 0), tmp_path / f"{table}.txt"))
        assert (got["t"], got["n"]) == (table, 1) and set(got["rows"][0]) == set(fs.COLUMNS[table])


def test_control_totals_are_those_of_the_tables():
    listing, occurrence = some_new_and_old_listings()
    db = a_database(listing=listing, occurrence=occurrence,
                    source=[{"id": "zaal.nl"}, {"id": "caf\u00e9-ren\u00e9.nl"}], venue=[{"id": 4}, {"id": 12}])
    control = one_row(db, fs.control_sql())
    assert control["v"] == VERSION and control["meta_region"] == "hague" and control["meta_study_until"] == "2027-01-11"
    assert control["listing_rows"] == 13 and control["listing_max"] == 911
    assert control["listing_id_len"] == sum(len(str(row["id"])) for row in listing) == 38
    assert (control["occurrence_rows"], control["occurrence_id_len"], control["occurrence_max"]) == (4, 12, 911)
    assert (control["listing_source_rows"], control["listing_source_id_len"], control["listing_source_max"]) == (0, 0, -1)
    assert (control["venue_rows"], control["venue_id_len"], control["venue_max"]) == (2, 3, 12)
    assert (control["source_rows"], control["source_id_len"]) == (2, 7 + 12) and "source_max" not in control
    assert (control["removal_requests"], control["run_rows"], control["read_log_rows"]) == (0, 0, 0)
    db.execute("INSERT INTO read_log DEFAULT VALUES")                    # the gatherer at work
    assert one_row(db, fs.control_sql())["read_log_rows"] == 1


def test_the_database_and_the_code_count_alike():
    listing, occurrence = some_new_and_old_listings()
    db = a_database(listing=listing, occurrence=occurrence)
    days = {}
    for row in occurrence:
        days.setdefault(str(row["listing_id"]), []).append(row["day"])
    for draw_day, expected in (("2026-12-21", 7), ("2026-12-22", 6), ("2026-12-28", 5), ("2027-02-22", 1),
                               ("2027-03-01", 0)):
        counted = one_row(db, fs.count_sql(draw_day))
        frame = fs.can_be_drawn(listing, days, draw_day, frozenset({"10"}))
        assert len(frame) == expected
        assert {key: counted[key] for key in fs.totals(frame)} == fs.totals(frame)
        assert (counted["v"], counted["draw_day"]) == (VERSION, draw_day)
    assert fs.totals(fs.can_be_drawn(listing, days, "2026-12-21", frozenset())) == {
        "can_be_drawn": 7, "venues": 3, "with_at_most_two_a_venue": 6, "largest_venue": 3, "without_a_venue": 1}


# ---- who can be drawn

def test_only_new_live_shown_listings_far_enough_ahead_can_be_drawn():
    listings = [
        a_listing(900),                                           # can be drawn
        a_listing(901, first_seen="2026-12-16"),                  # the map held it before
        a_listing(902, status="ended"),
        a_listing(903, hidden_at="2026-12-21T04:00:00Z"),
        a_listing(904, starts_on="2026-12-27"),                   # one day short of seven days on
        a_listing(905, starts_on="2026-12-28", venue=2),          # exactly seven days on
        a_listing(906, starts_on=None),                           # no day at all
        a_listing(907, starts_on="2026-12-22", venue=None),       # its listed days decide, not its start
    ]
    days = {"907": ["2026-12-22", "2027-01-02"], "904": ["2026-12-27"]}
    assert fs.can_be_drawn(listings, days, "2026-12-21", frozenset()) == [(900, 1), (905, 2), (907, None)]
    assert fs.can_be_drawn(listings, days, "2026-12-27", frozenset()) == [(900, 1)]


def test_a_listing_that_runs_daily_is_judged_by_its_end_day():
    listings = [a_listing(910, starts_on="2026-12-01", ends_on="2027-02-01"),
                a_listing(911, starts_on="2026-12-01", ends_on="2026-12-24"),
                a_listing(912, starts_on="2026-12-01", ends_on=None)]
    assert fs.can_be_drawn(listings, {}, "2026-12-21", frozenset()) == [(910, 1)]


def test_last_day_is_the_evidence_tables_rule():
    pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")
    from intake import evidence
    cases = [({"starts_on": "2026-12-22", "ends_on": None}, []),
             ({"starts_on": "2026-12-22", "ends_on": "2027-01-31"}, []),
             ({"starts_on": "2026-12-22", "ends_on": "2026-12-20"}, ["2026-12-22", "2027-01-02", "2026-12-30"]),
             ({"starts_on": "2027-03-01", "ends_on": None}, ["2026-12-22"]),          # the listed days decide
             ({"starts_on": None, "ends_on": "2027-01-05"}, []),
             ({"starts_on": None, "ends_on": None}, [])]
    for listing, days in cases:
        assert fs.last_day(listing, days) == evidence.last_day(listing, days)
    assert [fs.last_day(*case) for case in cases] == ["2026-12-22", "2027-01-31", "2027-01-02", "2026-12-22",
                                                      "2027-01-05", None]


def test_an_id_of_the_build_or_the_first_forty_is_refused():
    with pytest.raises(ValueError) as err:
        fs.can_be_drawn([a_listing(900), a_listing(901)], {}, "2026-12-21", frozenset({"901", "17"}))
    assert "1 of those who can be drawn" in str(err.value) and "SECRETTITLE" not in str(err.value)


# ---- the draw

def spread(n, venues):
    return [(1000 + i, i % venues) for i in range(n)]


def test_draw_is_the_same_for_the_same_seed_and_frame():
    frame = spread(200, 50)
    first = fs.draw(frame)
    shuffled = frame[:]
    random.Random(1).shuffle(shuffled)
    assert fs.draw(shuffled) == first and len(first) == 40 == len(set(first))
    assert fs.SEED == 20261221 and fs.N == 40 and fs.PER_VENUE == 2 and fs.AHEAD_DAYS == 7


def test_draw_changes_with_the_seed():
    frame = spread(200, 50)
    assert fs.draw(frame, seed=1) != fs.draw(frame, seed=2)


def test_at_most_two_a_venue():
    frame = [(i, 1) for i in range(1, 101)] + [(1000 + i, 10 + i) for i in range(60)]     # one venue with 100
    drawn = fs.draw(frame)
    venue_of = dict(frame)
    counts = {}
    for i in drawn:
        counts[venue_of[i]] = counts.get(venue_of[i], 0) + 1
    assert len(drawn) == 40 and max(counts.values()) <= 2 and counts.get(1, 0) == 2
    assert len(fs.draw([(i, None) for i in range(1, 60)])) == 40       # no venue: nothing to pass over


def test_without_a_limit_it_is_the_first_draws_method():
    ids = [21, 3, 20, 10, 11]
    numbers = random.Random(7)
    by_number = sorted((numbers.random(), i) for i in sorted(ids))
    assert fs.draw([(i, 1) for i in ids], seed=7, n=2, per_venue=None) == [i for _, i in by_number[:2]] == [20, 10]
    # as the first draw's own script gives them (tools/study_draw/study_draw.py in the SMAPS repository)
    assert fs.draw([(i, 1) for i in range(1, 13)], seed=20261221, n=5, per_venue=None) == [1, 7, 4, 2, 6]
    assert fs.frame_hash([10, 9, 2]) == "139d6e41d0a0fb7e1f464c8d587ab6d9ca134cca3eb8ad76b4a9051c77efe207"


def test_ids_are_ordered_as_numbers():
    as_numbers = fs.draw([(i, i) for i in (9, 10, 100, 11)], seed=3, n=4, per_venue=None)
    as_text = fs.draw([(i, int(i)) for i in ("9", "10", "100", "11")], seed=3, n=4, per_venue=None)
    assert as_numbers == as_text and fs.frame_hash(["10", "9", 2]) == fs.frame_hash([2, 9, 10])


def test_a_listing_twice_among_those_who_can_be_drawn_is_refused():
    with pytest.raises(ValueError):
        fs.draw([(i, i) for i in range(50)] + [(7, 7)])


def test_fewer_than_forty_draws_nothing():
    with pytest.raises(ValueError) as err:
        fs.draw([(i, i % 15) for i in range(200)])       # fifteen venues, two each: thirty at most
    assert "30" in str(err.value) and "nothing is drawn" in str(err.value)
    with pytest.raises(ValueError):
        fs.draw(spread(39, 39))


def test_totals_hold_no_id():
    frame = [(5001, 1), (5002, 1), (5003, 1), (5004, 2), (5005, None)]
    totals = fs.totals(frame, drawn=[5001, 5004])
    assert totals == {"can_be_drawn": 5, "venues": 2, "with_at_most_two_a_venue": 4, "largest_venue": 3,
                      "without_a_venue": 1, "drawn": 2, "venues_drawn": 2}
    assert fs.totals(frame) == {"can_be_drawn": 5, "venues": 2, "with_at_most_two_a_venue": 4,
                                "largest_venue": 3, "without_a_venue": 1}


# ---- marks and pages

def test_pages_follow_the_highest_ids():
    control = {"listing_max": 1515, "occurrence_max": 1515, "listing_source_max": 1499, "venue_max": 936}
    pages = fs.pages_for(control)
    assert [page for table, page in pages if table == "listing"] == [0, 1, 2, 3, 4, 5]
    assert [page for table, page in pages if table == "occurrence"] == [0, 1]
    assert [page for table, page in pages if table == "listing_source"] == [0, 1]
    assert [page for table, page in pages if table == "venue"] == [0, 1]
    assert ("source", 0) in pages and len(pages) == 13
    assert [page for table, page in fs.pages_for(dict(control, listing_max=-1)) if table == "listing"] == [0]


def test_the_databases_marks_are_the_codes_marks():
    listing = [dict(a_listing(1, title="a"), price_min=12.5, price_max=20, learn=0, kids=1, suits="[]"),
               dict(a_listing(22, title="", venue=None), schedule_text="x" + chr(128512), days_total=3),
               dict(a_listing(333, title="Zo 21 dec"), price_min=0.1, price_max=0.2, hidden_at="2026-12-21T04:10:00Z")]
    venue = [dict(dict.fromkeys(fs.COLUMNS["venue"]), id=4, name="Zaal", lat=52.0705, lon=4.3),
             dict(dict.fromkeys(fs.COLUMNS["venue"]), id=12)]
    got = one_row(a_database(listing=listing, venue=venue), fs.marks_sql())
    for table, rows in (("listing", listing), ("venue", venue)):
        theirs = json.loads(got[f"{table}_marks"])
        assert all(isinstance(mark, float) for mark in theirs)                                # numbers, no value
        assert len(theirs) == len(fs.COLUMNS[table]) and fs.marks(table, rows) == pytest.approx(theirs, abs=0.01)
    assert json.loads(got["occurrence_marks"]) == [0.0] * 4 and got["v"] == VERSION       # an empty table
    learn, kids = (fs.COLUMNS["listing"].index(c) for c in ("learn", "kids"))
    assert fs.marks("listing", listing)[learn] != fs.marks("listing", listing)[kids]


# ---- the draw day, on a made-up map

T0 = "2026-12-21T11:00:00Z"
DAY = "2026-12-21"
FIRST = (2, 5, 7, 9)                    # the made-up first final set
SECRETS = ("SECRETTITLE", "SECRETVENUE", "secret.example", "OLDTITLE", "old.example")
SMALL_PAGES = {"listing": 8, "occurrence": 16, "listing_source": 16, "venue": 4}
ALL_ROWS = {"listing": 30, "occurrence": 13, "listing_source": 30, "venue": 10, "source": 2}


def older_tables():
    """The made-up map of 16 December: ten listings at three venues, from one source."""
    return {
        "listing": [a_listing(i, venue=i % 3 + 1, first_seen="2026-12-12", starts_on="2026-12-20",
                              ends_on="2026-12-20", title=f"OLDTITLE {i}") for i in range(10)],
        "occurrence": [{"listing_id": i, "day": "2026-12-20", "start_time": "20:00", "end_time": None}
                       for i in range(10)],
        "listing_source": [{"listing_id": i, "source_id": "old.example", "url": f"https://old.example/agenda/{i}"}
                           for i in range(10)],
        "venue": [dict(dict.fromkeys(fs.COLUMNS["venue"]), id=v, name=f"Zaal {v}", lat=52.07, lon=4.31,
                       town="Den Haag") for v in (1, 2, 3)],
        "source": [{"id": "old.example", "name": "Old", "base_url": "https://old.example/", "kind": "venue-site",
                    "reader": "direct"}],
    }


def the_sixteenth(root):
    """A made-up build snapshot of 16 December with a first final set of four, written by the export tool itself."""
    tables = older_tables()
    for table, rows in tables.items():
        as_saved(root / "results16" / f"{table}.txt", fs.export_sql(table, 0), rows, at="2026-12-16T13:03:30Z",
                 version="20261212T1322Z")
    (root / "record16.json").write_text(json.dumps(
        {"sample": [{"listing": i} for i in FIRST], "drawn_at": "2026-12-15T15:54:25+01:00", "seed": 20261215}),
        encoding="utf-8")
    (root / "control16.json").write_text(json.dumps({
        "control": {table: {"rows": len(rows), "id_len_sum": sum(len(str(row[fs.KEY[table]])) for row in rows)}
                    for table, rows in tables.items()},
        "meta": {"region": "hague", "data_version": "20261212T1322Z"}, "removal_requests": 0}), encoding="utf-8")
    assert ex.main(["--results", str(root / "results16"), "--draw-record", str(root / "record16.json"),
                    "--control", str(root / "control16.json"), "--day", "2026-12-16",
                    "--out", str(root / "data")]) == 0
    ids = [str(i) for i in FIRST]
    (root / "data" / "final_test" / "ids.json").write_text(json.dumps({
        "n": len(ids), "ids": ids,
        "sha256_of_sorted_ids": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest(),
        "from": "a made-up first draw", "rule": "No build step loads these listings.",
        "draw_order": ["7", "2", "9", "5"], "draw_order_from": "the made-up record"}, indent=1) + "\n",
        encoding="utf-8")
    return root / "data"


def the_draw_day():
    """The made-up map on the draw day: the ten older listings and twenty new ones at seven venues.

    Seventeen of the new can be drawn, ids 13 to 29: 10 has ended, 11 is hidden, 12 is too soon."""
    tables = older_tables()
    for row in tables["listing"][:3]:
        row.update(status="ended")
    new = [a_listing(i, venue=10 + i % 7, title=f"SECRETTITLE {i}") for i in range(10, 30)]
    new[0].update(status="ended")
    new[1].update(hidden_at="2026-12-21T04:10:00Z")
    new[2].update(starts_on="2026-12-24", ends_on="2026-12-24")
    new[3].update(starts_on="2026-12-22", ends_on="2026-12-22")              # its listed days carry it
    tables["listing"] += new
    tables["occurrence"] += [{"listing_id": 12, "day": "2026-12-24", "start_time": "19:30", "end_time": None},
                             {"listing_id": 13, "day": "2026-12-22", "start_time": "20:00", "end_time": "22:00"},
                             {"listing_id": 13, "day": "2027-01-08", "start_time": "20:00", "end_time": "22:00"}]
    tables["listing_source"] += [{"listing_id": i, "source_id": "secret.example",
                                  "url": f"https://secret.example/agenda/{i}"} for i in range(10, 30)]
    tables["venue"] += [dict(dict.fromkeys(fs.COLUMNS["venue"]), id=v, name=f"SECRETVENUE {v}",
                             address=f"Straat {v}", lat=52.0 + v / 100, lon=4.3, town="Den Haag")
                        for v in range(10, 17)]
    tables["source"] += [{"id": "secret.example", "name": "Secret", "base_url": "https://secret.example/",
                          "kind": "venue-site", "reader": "direct"}]
    return tables


def gather(db, folder, day=DAY):
    """Every query of the draw day, run on the made-up database and saved as the chat saves them."""
    folder.mkdir(parents=True, exist_ok=True)
    saved_from(db, fs.control_sql(), folder / "control-before.txt")
    for table, page in fs.pages_for(one_row(db, fs.control_sql())):
        saved_from(db, fs.export_sql(table, page), folder / f"{table}-{page}.txt")
    saved_from(db, fs.marks_sql(), folder / "marks.txt")
    saved_from(db, fs.count_sql(day), folder / "count.txt")
    saved_from(db, fs.control_sql(), folder / "control-after.txt")
    return folder


def rewritten(path, change):
    """Saves a page again with its rows changed, as a fault between the database and the file would leave it."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    row = payload[0]["results"][0]
    rows = json.loads(bytes.fromhex(row["h"]).decode("utf-8"))
    change(rows)
    row["h"], row["n"] = json.dumps(rows, ensure_ascii=False).encode("utf-8").hex().upper(), len(rows)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def rows_of(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def day(tmp_path, monkeypatch, capsys):
    """The made-up sixteenth and the draw day's saved results: small pages, a stopped clock, six drawn for forty."""
    monkeypatch.setattr(fs, "_NOW", f"'{T0}'")
    monkeypatch.setattr(fs, "PAGE", SMALL_PAGES)
    monkeypatch.setattr(fs, "N", 6)
    data = the_sixteenth(tmp_path)
    tables = the_draw_day()
    results = gather(a_database(**tables), tmp_path / "results")
    capsys.readouterr()
    return SimpleNamespace(root=tmp_path, data=data, results=results, tables=tables, final=data / "final_test",
                           record=data / "final_test" / "draw_record.json")


# ---- check: the saved results against each other

def test_check_counts_what_was_read_and_shows_no_row(day):
    got = fs.check_results(day.results)
    assert got == {"data_version": VERSION, "taken_at": [T0, T0], "results": 17, "controls": 2,
                   "pages": {"listing": 4, "occurrence": 1, "listing_source": 2, "venue": 5, "source": 1},
                   "rows": ALL_ROWS, "counts_for": [DAY]}


def test_results_of_two_data_versions_are_refused(day):
    db = a_database(**day.tables)
    db.execute("UPDATE meta SET value = '20261222T0401Z' WHERE key = 'data_version'")
    saved_from(db, fs.export_sql("venue", 0), day.results / "venue-0.txt")     # asked for after a nightly run
    with pytest.raises(fs.Refused, match="data versions among the results: 2"):
        fs.check_results(day.results)
    with pytest.raises(fs.Refused):
        fs.make_draw(day.results, day.data, DAY)
    assert not day.record.exists()


def test_a_missing_or_doubled_page_is_refused(day):
    page = day.results / "listing-1.txt"
    kept = page.read_bytes()
    page.unlink()
    with pytest.raises(fs.Refused, match="pages missing: 1"):
        fs.check_results(day.results)
    page.write_bytes(kept)
    (day.results / "once-more.txt").write_bytes(kept)
    with pytest.raises(fs.Refused, match="pages read twice: 1"):
        fs.check_results(day.results)
    (day.results / "once-more.txt").unlink()
    saved_from(a_database(**day.tables), fs.export_sql("listing", 9), day.results / "far.txt")
    with pytest.raises(fs.Refused, match="pages that the control totals do not call for: 1"):
        fs.check_results(day.results)


def test_counts_must_match_the_control_totals(day):
    db = a_database(**day.tables)
    db.execute("DELETE FROM listing WHERE id = 17")                          # a row lost on the way
    saved_from(db, fs.export_sql("listing", 2), day.results / "listing-2.txt")
    with pytest.raises(fs.Refused) as err:
        fs.check_results(day.results)
    assert "listing: 29 rows" in str(err.value) and "30 rows" in str(err.value)
    assert not any(secret in str(err.value) for secret in SECRETS)


def test_a_row_outside_its_page_is_refused(day):
    def moved(rows):
        rows[0][0] = 99                                                      # an id of another page
    rewritten(day.results / "listing-2.txt", moved)
    with pytest.raises(fs.Refused, match="listing: rows outside their page: 1"):
        fs.check_results(day.results)


def test_marks_tell_a_swapped_column(day):
    starts, ends = (fs.COLUMNS["listing"].index(c) for c in ("starts_on", "ends_on"))

    def swapped(rows):
        for row in rows:
            row[starts], row[ends] = row[ends], row[starts]
    rewritten(day.results / "listing-1.txt", swapped)
    with pytest.raises(fs.Refused) as err:
        fs.check_results(day.results)
    assert str(err.value) == "listing: columns that differ from the database's marks: 2 (starts_on, ends_on)"


def test_a_page_without_the_pad_is_refused(day):
    path = day.results / "venue-0.txt"
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload[0]["results"][0]["pad"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(fs.Refused, match="venue-0.txt: no pad of 200 ahead of its rows"):
        fs.check_results(day.results)


def test_the_first_and_the_last_control_totals_must_agree(day):
    db = a_database(**day.tables)
    db.execute("INSERT INTO read_log DEFAULT VALUES")                        # the gatherer read a page meanwhile
    saved_from(db, fs.control_sql(), day.results / "control-after.txt")
    with pytest.raises(fs.Refused, match="the control totals differ between two of the results"):
        fs.check_results(day.results)
    for name in ("control-before.txt", "control-after.txt"):
        (day.results / name).unlink()
    with pytest.raises(fs.Refused, match="no control totals among the results"):
        fs.check_results(day.results)


def test_a_folder_with_something_else_in_it_is_refused(day):
    (day.results / "notes.txt").write_text("SECRETTITLE 13", encoding="utf-8")
    with pytest.raises(fs.Refused) as err:
        fs.check_results(day.results)
    assert str(err.value) == "notes.txt: not a saved result of one row"
    with pytest.raises(fs.Refused, match="no saved results"):
        fs.check_results(day.root / "nowhere")


# ---- the one draw

def test_the_draw_takes_six_of_the_seventeen_and_says_totals(day):
    got = fs.make_draw(day.results, day.data, DAY)
    venues = got.pop("venues_drawn")
    assert got == {"can_be_drawn": 17, "venues": 7, "with_at_most_two_a_venue": 14, "largest_venue": 3,
                   "without_a_venue": 0, "drawn": 6, "draw_day": DAY, "data_version": VERSION}
    assert 3 <= venues <= 6
    record = json.loads(day.record.read_text(encoding="utf-8"))
    frame = [(i, 10 + i % 7) for i in range(13, 30)]
    assert record["sample"] == fs.draw(frame, n=6) and record["frame"]["sha256"] == fs.frame_hash(range(13, 30))
    assert json.loads((day.final / "ids.json").read_text(encoding="utf-8")).get("set") is None    # no switch yet


def test_the_record_holds_no_row(day):
    fs.make_draw(day.results, day.data, DAY)
    text = day.record.read_text(encoding="utf-8")
    record = json.loads(text)
    assert not any(secret in text for secret in SECRETS) and "http" not in text
    assert set(record) == {"set", "seed", "draw_day", "drawn_at", "method", "rules", "frame", "database_count",
                           "drawn", "data_version", "taken_at", "control", "queries", "sample"}
    assert (record["set"], record["seed"], record["draw_day"], record["data_version"]) == (2, 20261221, DAY, VERSION)
    assert record["rules"] == {"first_seen_on_or_after": "2026-12-21", "status": "live", "hidden": False,
                               "last_day_on_or_after": "2026-12-28", "per_venue": 2, "n": 6}
    counts = {"venues": 7, "with_at_most_two_a_venue": 14, "largest_venue": 3, "without_a_venue": 0}
    assert record["frame"] == dict(counts, n=17, sha256=fs.frame_hash(range(13, 30)))
    assert record["database_count"] == dict(counts, can_be_drawn=17)
    assert record["drawn"]["n"] == 6 == len(set(record["sample"])) and 3 <= record["drawn"]["venues"] <= 6
    assert all(isinstance(i, int) and 13 <= i <= 29 for i in record["sample"])
    assert record["taken_at"] == [T0, T0] and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", record["drawn_at"])
    assert record["control"] == {"tables": {"listing": {"rows": 30, "id_len_sum": 50},
                                            "occurrence": {"rows": 13, "id_len_sum": 16},
                                            "listing_source": {"rows": 30, "id_len_sum": 50},
                                            "venue": {"rows": 10, "id_len_sum": 17},
                                            "source": {"rows": 2, "id_len_sum": 25}},
                                 "removal_requests": 0, "runs": 0, "read_log_rows": 0}
    pages = {f"{table}/{page}" for table, page in fs.pages_for(fs._payload(day.results / "control-before.txt"))}
    assert set(record["queries"]) == {"control", "marks", "count"} | pages and len(pages) == 13
    assert record["queries"]["count"] == hashlib.sha256(fs.count_sql(DAY).encode()).hexdigest()
    assert record["queries"]["listing/2"] == hashlib.sha256(fs.export_sql("listing", 2).encode()).hexdigest()


def test_a_second_draw_is_refused(day):
    fs.make_draw(day.results, day.data, DAY)
    first = day.record.read_bytes()
    with pytest.raises(fs.Refused, match="a draw is recorded"):
        fs.make_draw(day.results, day.data, DAY)
    assert day.record.read_bytes() == first


def test_the_draw_needs_the_databases_own_count_for_the_day(day):
    (day.results / "count.txt").unlink()
    with pytest.raises(fs.Refused, match="the database's own count for 2026-12-21 is not among the results"):
        fs.make_draw(day.results, day.data, DAY)
    saved_from(a_database(**day.tables), fs.count_sql("2026-12-22"), day.results / "count.txt")
    with pytest.raises(fs.Refused, match="the database's own count for 2026-12-21 is not among the results"):
        fs.make_draw(day.results, day.data, DAY)
    assert not day.record.exists()


def test_the_draw_stops_where_the_database_counts_otherwise(day):
    path = day.results / "count.txt"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[0]["results"][0]["can_be_drawn"] += 1
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(fs.Refused, match="can_be_drawn 18 against 17"):
        fs.make_draw(day.results, day.data, DAY)
    assert not day.record.exists()


def test_the_draw_day_is_the_day_the_results_were_taken(day):
    with pytest.raises(fs.Refused, match="the results were taken on 2026-12-21"):
        fs.make_draw(day.results, day.data, "2026-12-22")
    assert not day.record.exists()
    assert fs.local_day("2026-12-21T22:59:59Z") == "2026-12-21" and fs.local_day("2026-12-21T23:00:00Z") == "2026-12-22"


def test_an_older_listing_among_the_new_stops_the_draw(day):
    """A first sighting written again in the database: a listing of the build, or of the first set, dressed as
    a new one."""
    for older in (4, 5):
        assert (older in FIRST) == (older == 5)
        tables = the_draw_day()
        tables["listing"][older].update(first_seen="2026-12-21", starts_on="2027-01-05", ends_on="2027-01-05")
        results = gather(a_database(**tables), day.root / f"results-{older}")
        with pytest.raises(fs.Refused, match="1 of those who can be drawn"):
            fs.make_draw(results, day.data, DAY)
        assert not day.record.exists()


def test_the_recorded_draw_keeps_to_two_a_venue(day):
    """Twelve of the seventeen at one venue: without the limit the draw would take more than two of them."""
    tables = the_draw_day()
    for row in tables["listing"]:
        if 13 <= row["id"] <= 24:
            row["venue_id"] = 10
        elif row["id"] >= 25:
            row["venue_id"] = row["id"] - 14                                 # 11 to 15, one each
    results = gather(a_database(**tables), day.root / "results-b")
    got = fs.make_draw(results, day.data, DAY)
    assert (got["can_be_drawn"], got["venues"], got["with_at_most_two_a_venue"], got["largest_venue"]) == (17, 6, 7, 12)
    sample = json.loads(day.record.read_text(encoding="utf-8"))["sample"]
    frame = [(i, 10 if i <= 24 else i - 14) for i in range(13, 30)]
    assert sample == fs.draw(frame, n=6) != fs.draw(frame, n=6, per_venue=None)
    assert sum(1 for listing in sample if listing <= 24) == 2 and got["venues_drawn"] == 5


# ---- the switch of sets

def test_apply_puts_every_row_in_its_place(day):
    before = {name: (day.final / name).read_bytes() for name in fs.FIRST_FILES}
    fs.make_draw(day.results, day.data, DAY)
    got = fs.apply_draw(day.results, day.data)
    sample = json.loads(day.record.read_text(encoding="utf-8"))["sample"]
    assert {name: (day.final / "first" / name).read_bytes() for name in before} == before      # byte for byte
    sealed = day.final / "snapshot" / DAY
    assert [row["id"] for row in rows_of(sealed / "listings.csv")] == [str(i) for i in range(30)]
    assert [len(rows_of(sealed / name)) for name in ("occurrences.csv", "links.csv", "venues.csv", "sources.csv")] \
        == [13, 30, 10, 2]
    drawn = [str(i) for i in sorted(sample)]
    assert [row["id"] for row in rows_of(day.final / "listings.csv")] == drawn
    assert [row["listing_id"] for row in rows_of(day.final / "links.csv")] == drawn
    assert {row["listing_id"] for row in rows_of(day.final / "occurrences.csv")} <= set(drawn)
    whole = {row["id"]: row for row in rows_of(sealed / "listings.csv")}
    assert all(row == whole[row["id"]] for row in rows_of(day.final / "listings.csv"))
    assert all(row["title"] == f"SECRETTITLE {row['id']}" for row in rows_of(day.final / "listings.csv"))
    ids = json.loads((day.final / "ids.json").read_text(encoding="utf-8"))
    assert (ids["set"], ids["n"], ids["ids"], ids["draw_order"]) == (2, 6, drawn, [str(i) for i in sample])
    assert ids["retired"] == ["2", "5", "7", "9"]
    assert hashlib.sha256("\n".join(sorted(ids["ids"])).encode()).hexdigest() == ids["sha256_of_sorted_ids"]
    assert got == {"set": 2, "draw_day": DAY, "sealed_map": ALL_ROWS,
                   "final": {"listing": 6, "occurrence": got["final"]["occurrence"], "listing_source": 6,
                             "venue": got["final"]["venue"]},
                   "first_kept": 4, "changed": 16}


def test_the_drawn_listings_venues_come_with_them(day):
    fs.make_draw(day.results, day.data, DAY)
    fs.apply_draw(day.results, day.data)
    listings, venues = rows_of(day.final / "listings.csv"), rows_of(day.final / "venues.csv")
    assert {venue["id"] for venue in venues} == {row["venue_id"] for row in listings}
    assert [venue["id"] for venue in venues] == sorted((venue["id"] for venue in venues), key=int)
    assert all(venue["name"] == f"SECRETVENUE {venue['id']}" for venue in venues)
    assert list(venues[0]) == fs.COLUMNS["venue"]


def test_meta_counts_and_checksums_match_the_files(day):
    fs.make_draw(day.results, day.data, DAY)
    fs.apply_draw(day.results, day.data)
    sealed = f"final_test/snapshot/{DAY}"
    meta = json.loads((day.data / sealed / "meta.json").read_text(encoding="utf-8"))
    assert (meta["day"], meta["counts"], meta["columns"]) == (DAY, ALL_ROWS, fs.COLUMNS)
    assert meta["region"] == {"region": "hague", "name": "Greater Hague area", "tz": "Europe/Amsterdam",
                              "currency": "EUR", "data_version": VERSION, "study_until": "2027-01-11"}
    assert meta["control"]["listing"] == {"rows": 30, "id_len_sum": 50} and meta["taken_at"] == [T0, T0]
    in_meta = {f"{sealed}/{name}" for name in fs.FILES.values()} | {
        f"final_test/{name}" for name in ("listings.csv", "occurrences.csv", "links.csv", "venues.csv")}
    assert set(meta["files"]) == in_meta
    record = json.loads(day.record.read_text(encoding="utf-8"))
    assert set(record["files"]) == in_meta | {f"{sealed}/meta.json", "final_test/ids.json"} | {
        f"final_test/first/{name}" for name in fs.FIRST_FILES}
    for name, digest in {**meta["files"], **record["files"]}.items():
        assert sha(day.data / name) == digest, name
    assert not any(secret in json.dumps(meta) for secret in SECRETS)


def test_apply_twice_changes_nothing(day):
    fs.make_draw(day.results, day.data, DAY)
    fs.apply_draw(day.results, day.data)

    def state():
        return {str(path.relative_to(day.data)): (path.read_bytes(), path.stat().st_mtime_ns)
                for path in sorted(day.data.rglob("*")) if path.is_file()}
    first = state()
    assert fs.apply_draw(day.results, day.data)["changed"] == 0
    assert state() == first


def test_apply_needs_a_draw_and_the_draws_own_results(day):
    with pytest.raises(fs.Refused, match="no draw is recorded"):
        fs.apply_draw(day.results, day.data)
    fs.make_draw(day.results, day.data, DAY)
    tables = the_draw_day()
    tables["listing"].append(a_listing(30, venue=16, title="SECRETTITLE 30"))
    tables["listing_source"].append({"listing_id": 30, "source_id": "secret.example",
                                     "url": "https://secret.example/agenda/30"})
    other = gather(a_database(**tables), day.root / "results-b")
    with pytest.raises(fs.Refused, match="not the results the draw was made from"):
        fs.apply_draw(other, day.data)
    assert json.loads((day.final / "ids.json").read_text(encoding="utf-8")).get("set") is None


def test_the_first_sets_files_must_be_as_the_build_snapshot_recorded_them(day):
    fs.make_draw(day.results, day.data, DAY)
    with open(day.final / "links.csv", "ab") as f:
        f.write(b"x")
    with pytest.raises(fs.Refused, match="files of the first set that differ from the build snapshot's record: 1"):
        fs.apply_draw(day.results, day.data)
    assert not (day.final / "first").exists() and not (day.final / "snapshot").exists()


def test_the_draw_can_be_made_again_from_the_sealed_map(day):
    fs.make_draw(day.results, day.data, DAY)
    fs.apply_draw(day.results, day.data)
    assert fs.remake(day.data) == {"frame": True, "sample": True, "files": True}
    path = day.final / "snapshot" / DAY / "listings.csv"
    path.write_bytes(path.read_bytes().replace(b"SECRETTITLE 29", b"SECRETTITLE 92"))        # a title touched
    assert fs.remake(day.data) == {"frame": True, "sample": True, "files": False}
    path.write_bytes(path.read_bytes().replace(b"2027-01-05", b"2026-12-23"))                  # days moved
    assert fs.remake(day.data) == {"frame": False, "sample": False, "files": False}


def test_the_files_are_written_as_the_build_snapshots_are(tmp_path):
    rows = the_draw_day()["venue"] + [dict(dict.fromkeys(fs.COLUMNS["venue"]), id=99, name='Zaal "X", boven')]
    assert fs._write_csv(tmp_path / "mine.csv", fs.COLUMNS["venue"], rows) is True
    ex._write_csv(tmp_path / "theirs.csv", ex.COLUMNS["venue"], rows)
    assert (tmp_path / "mine.csv").read_bytes() == (tmp_path / "theirs.csv").read_bytes()
    assert fs._write_csv(tmp_path / "mine.csv", fs.COLUMNS["venue"], rows) is False             # nothing to change


def test_build_loaders_still_give_the_build_alone(day, monkeypatch):
    pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")
    from intake import guard, snapshot
    fs.make_draw(day.results, day.data, DAY)
    fs.apply_draw(day.results, day.data)
    monkeypatch.setattr(guard, "FINAL_IDS", guard._load_ids(root=day.data))
    assert snapshot.snapshot_dir(root=day.data).name == "2026-12-16"         # the sealed map is no snapshot to load
    listings = snapshot.load_listings(root=day.data)
    assert sorted(int(i) for i in listings["id"]) == [0, 1, 3, 4, 6, 8]
    assert not listings["title"].str.contains("SECRET").any()
    assert len(snapshot.load_links(root=day.data)) == 6 and len(snapshot.load_venues(root=day.data)) == 3
    sample = json.loads(day.record.read_text(encoding="utf-8"))["sample"]
    assert guard.FINAL_IDS == frozenset(str(i) for i in (*FIRST, *sample))


# ---- the command

def test_the_command_prints_totals_only(day, monkeypatch, capsys):
    monkeypatch.setattr(intake, "DATA", day.data)
    results, control = str(day.results), str(day.results / "control-before.txt")
    said = {}
    for step in (["sql"], ["sql", "--control", control, "--day", DAY], ["status"], ["check", "--results", results],
                 ["count", "--results", results, "--day", DAY], ["draw", "--results", results, "--day", DAY],
                 ["status"], ["apply", "--results", results], ["apply", "--results", results], ["status"]):
        assert fs.main(step) == 0, step
        printed = capsys.readouterr()
        assert printed.err == "" and not any(secret in printed.out for secret in SECRETS), step
        said.setdefault(step[0], []).append(printed.out)
    first, pages = (text.splitlines() for text in said["sql"])
    assert [line for line in first if line.startswith("-- ")] == ["-- control (make it first, and again last)",
                                                                  "-- marks"]
    assert fs.control_sql() in first and fs.marks_sql() in first
    assert len([line for line in pages if line.startswith("-- ")]) == 14 and pages[-2] == f"-- count for {DAY}"
    assert pages[-1] == fs.count_sql(DAY) and fs.export_sql("venue", 4) in pages
    assert json.loads(said["check"][0])["rows"] == ALL_ROWS
    assert json.loads(said["count"][0]) == {"can_be_drawn": 17, "venues": 7, "with_at_most_two_a_venue": 14,
                                            "largest_venue": 3, "without_a_venue": 0, "draw_day": DAY,
                                            "the_database": "counts the same"}
    assert said["draw"][0].startswith("6 drawn\n") and json.loads(said["draw"][0].split("\n", 1)[1])["drawn"] == 6
    assert [json.loads(text)["changed"] for text in said["apply"]] == [16, 0]
    before, drawn, after = (json.loads(text) for text in said["status"])
    assert before == {"set": 1, "n": 4, "retired": 0, "draw": None}
    assert (drawn["set"], drawn["draw"]["drawn"], drawn["applied"]) == (1, 6, False)
    assert (after["set"], after["n"], after["retired"], after["applied"]) == (2, 6, 4, True)
    assert after["the_draw_made_again"] == {"frame": True, "sample": True, "files": True}


def test_a_refusal_is_said_in_counts_and_stops_the_step(day, monkeypatch, capsys):
    monkeypatch.setattr(intake, "DATA", day.data)
    (day.results / "listing-3.txt").unlink()
    assert fs.main(["draw", "--results", str(day.results), "--day", DAY]) == 1
    printed = capsys.readouterr()
    assert (printed.out, printed.err) == ("", "draw: pages missing: 1\n") and not day.record.exists()


def test_a_fault_in_apply_shows_no_row(day, monkeypatch, capsys):
    monkeypatch.setattr(intake, "DATA", day.data)
    assert fs.main(["draw", "--results", str(day.results), "--day", DAY]) == 0
    written = fs._write_csv

    def torn(path, columns, rows):
        raise RuntimeError(f"could not write {rows[0]}")                     # a fault that carries a row
    monkeypatch.setattr(fs, "_write_csv", torn)
    capsys.readouterr()
    assert fs.main(["apply", "--results", str(day.results)]) == 1
    printed = capsys.readouterr()
    assert (printed.out, printed.err) == ("", "apply: stopped by RuntimeError; nothing of it is shown\n")
    assert json.loads((day.final / "ids.json").read_text(encoding="utf-8")).get("set") is None    # no switch
    monkeypatch.setattr(fs, "_write_csv", written)                           # mended: a second run finishes it
    assert fs.main(["apply", "--results", str(day.results)]) == 0
    assert fs.remake(day.data) == {"frame": True, "sample": True, "files": True}


def test_the_recorded_draw_matches_the_sealed_map():
    """On the repository's own files, once the second forty are drawn. It says yes or no only: no row, no id."""
    if not (DATA / "final_test" / "draw_record.json").exists():
        pytest.skip("the second forty are not drawn yet")
    assert fs.remake(DATA) == {"frame": True, "sample": True, "files": True}


def test_status_counts_the_second_folders_reads_by_kind(day, monkeypatch, capsys):
    """With --pages: how the reads of the forty's pages ended, as counts by kind, from the sealed folder's log."""
    from intake.store import PageStore
    monkeypatch.setattr(intake, "DATA", day.data)
    fs.make_draw(day.results, day.data, DAY)
    fs.apply_draw(day.results, day.data)
    links = [row["url"] for row in rows_of(day.final / "links.csv")]
    clone = day.root / "clone" / "data"
    second = PageStore(clone / "pages_final" / "second", sealed=True)
    for url, outcome in zip(links, ("read", "read", "read", "blocked", "gone")):
        second.log({"at": T0, "url": url, "host": "secret.example", "via": "direct", "outcome": outcome, "req": True})
    PageStore(clone / "pages_final", sealed=True).log(
        {"at": T0, "url": links[5], "host": "secret.example", "via": "direct", "outcome": "read", "req": True})
    assert fs.main(["status", "--pages", str(clone)]) == 0
    printed = capsys.readouterr()
    said = json.loads(printed.out)
    assert said["pages"] == {"folder": "pages_final/second", "links": 6, "pages": 6,
                             "by_outcome": {"read": 3, "blocked": 1, "gone": 1, "not_read": 1}}
    assert printed.err == "" and not any(secret in printed.out for secret in SECRETS)


def test_the_recorded_queries_are_the_codes_own():
    """The queries of the draw day are part of its record, by their checksums. Their text is fixed with it: a
    query changed afterwards no longer has the checksum the record names, and this test says so."""
    path = DATA / "final_test" / "draw_record.json"
    if not path.exists():
        pytest.skip("the second forty are not drawn yet")
    record = json.loads(path.read_text(encoding="utf-8"))
    texts = {"control": fs.control_sql(), "marks": fs.marks_sql(), "count": fs.count_sql(record["draw_day"])}
    for name in record["queries"]:
        if "/" in name:
            table, page = name.split("/")
            texts[name] = fs.export_sql(table, int(page))
    assert {name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()} == record["queries"]
    assert len(texts) == 16
