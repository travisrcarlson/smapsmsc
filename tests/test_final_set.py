"""The second forty of the final test: the queries, who can be drawn, and the draw. All on made-up tables."""
import json
import random
import re
import sqlite3
import sys

import pytest

from intake import DATA, ROOT
from intake import final_set as fs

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
    sys.path.insert(0, str(ROOT / "tools"))
    import export_snapshot as ex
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
        assert f"'{'0' * fs.PAD}' AS pad" in sql and fs.PAD == 200
        assert all(column in sql for column in fs.COLUMNS[table])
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
    for sql in (fs.control_sql(), fs.count_sql("2026-12-21")):
        assert sql.startswith("SELECT ") and ";" not in sql
        assert not [w for w in WRITES if re.search(rf"\b{w}\b", sql, flags=re.I)]
        assert "hex(" not in sql and "title" not in sql and "url" not in sql
    assert "listing_rows" in fs.control_sql() and "venue_max" in fs.control_sql()


def test_count_sql_takes_the_day_seven_days_on():
    assert "'2026-12-28'" in fs.count_sql("2026-12-21") and "'2026-12-21'" in fs.count_sql("2026-12-21")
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
    db.execute("CREATE TABLE removal_request (id INTEGER PRIMARY KEY)")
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
    assert control["removal_requests"] == 0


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
        assert counted["v"] == VERSION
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
