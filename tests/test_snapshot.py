"""The snapshot: reading saved query results, splitting off the final test, loading and cleaning."""
import csv
import json
import sys

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import DATA, ROOT  # noqa: E402
from intake import snapshot  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import export_snapshot as ex  # noqa: E402


def _listing(i, title="Avond"):
    row = dict.fromkeys(ex.COLUMNS["listing"])
    row.update(id=i, title=title, venue_id=1, suits='["date", "solo"]', learn=0, kids=1, starts_on="2026-12-20",
               start_time="20:00", price_min=12.5, status="live")
    return row


def _tables(n=10):
    return {
        "listing": [_listing(i) for i in range(1, n + 1)],
        "occurrence": [{"listing_id": i, "day": "2026-12-20", "start_time": "20:00", "end_time": None}
                       for i in range(1, n + 1)],
        "listing_source": [{"listing_id": i, "source_id": "paard.nl", "url": f"https://paard.nl/e/{i}"}
                           for i in range(1, n + 1)],
        "venue": [dict(dict.fromkeys(ex.COLUMNS["venue"]), id=1, name="Paard", lat=52.07, lon=4.31, size_class="m")],
        "source": [{"id": "paard.nl", "name": "Paard", "base_url": "https://paard.nl/", "kind": "venue-site",
                    "reader": "direct"}],
    }


def _saved_result(path, table, rows, wrapped):
    cols = ex.COLUMNS[table]
    hexed = json.dumps([[r.get(c) for c in cols] for r in rows], ensure_ascii=False).encode("utf-8").hex().upper()
    inner = json.dumps([{"results": [{"pad": "00", "t": table, "page": 0, "at": "2026-12-16T13:03:30Z",
                                      "n": len(rows), "h": hexed}], "success": True}])
    path.write_text(json.dumps([{"type": "text", "text": inner}]) if wrapped else inner, encoding="utf-8")
    return path


def test_rows_from_result_reads_a_saved_page(tmp_path):
    rows = _tables(3)["listing"]
    for wrapped in (False, True):
        got = ex.rows_from_result(_saved_result(tmp_path / f"r{wrapped}.txt", "listing", rows, wrapped))
        assert [r["id"] for r in got] == [1, 2, 3]
        assert got[0]["title"] == "Avond" and got[0]["suits"] == '["date", "solo"]' and got[0]["price_min"] == 12.5
    info = ex.result_info(tmp_path / "rTrue.txt")
    assert (info["t"], info["n"], info["at"]) == ("listing", 3, "2026-12-16T13:03:30Z")


def test_write_snapshot_splits_final_rows(tmp_path):
    counts = ex.write_snapshot(_tables(), frozenset({"3", "7"}), tmp_path, "2026-12-16")
    assert counts["listing"] == {"build": 8, "final": 2}
    assert counts["occurrence"] == {"build": 8, "final": 2} and counts["listing_source"] == {"build": 8, "final": 2}
    assert counts["venue"] == {"build": 1, "final": 0} and counts["source"] == {"build": 1, "final": 0}
    with open(tmp_path / "final_test" / "listings.csv", encoding="utf-8-sig", newline="") as f:
        assert sorted(r["id"] for r in csv.DictReader(f)) == ["3", "7"]
    assert not (tmp_path / "final_test" / "venues.csv").exists()


def test_loaders_return_no_final_id(tmp_path):
    ex.write_snapshot(_tables(), frozenset({"3", "7"}), tmp_path, "2026-12-16")
    assert set(snapshot.load_listings(root=tmp_path)["id"]) == {"1", "2", "4", "5", "6", "8", "9", "10"}
    for frame in (snapshot.load_occurrences(root=tmp_path), snapshot.load_links(root=tmp_path)):
        assert not {"3", "7"} & set(frame["listing_id"])


def test_loaders_give_cleaned_types(tmp_path):
    ex.write_snapshot(_tables(2), frozenset(), tmp_path, "2026-12-16")
    row = snapshot.load_listings(root=tmp_path).iloc[0]
    assert row["suits"] == ["date", "solo"] and row["kids"] is True and row["learn"] is False
    assert row["starts_on"] == pd.Timestamp("2026-12-20") and pd.isna(row["ends_on"])
    assert row["start_time"] == "20:00" and row["end_time"] is None and row["price_min"] == 12.5
    assert row["price_text"] is None and row["title"] == "Avond"
    assert snapshot.load_venues(root=tmp_path).iloc[0]["lat"] == 52.07


def test_clean_functions():
    assert snapshot.clean_text("  een   avond \n uit ") == "een avond uit"
    assert snapshot.clean_text("") is None and snapshot.clean_text(None) is None
    assert snapshot.parse_day("2026-12-20") == pd.Timestamp("2026-12-20")
    assert pd.isna(snapshot.parse_day("")) and pd.isna(snapshot.parse_day("20-12-2026"))
    assert snapshot.parse_time("20:00") == "20:00" and snapshot.parse_time("09:05") == "09:05"
    assert snapshot.parse_time("") is None and snapshot.parse_time("25:00") is None and snapshot.parse_time("9u") is None
    assert snapshot.split_suits('["date", "solo"]') == ["date", "solo"] and snapshot.split_suits('["kids"]') == ["kids"]
    assert snapshot.split_suits("[]") == [] and snapshot.split_suits("") == [] and snapshot.split_suits(None) == []


def test_csv_keeps_dutch_letters(tmp_path):
    tables = _tables(2)
    tables["listing"][0]["title"] = "Café Zoë: één avond, “live”"
    ex.write_snapshot(tables, frozenset(), tmp_path, "2026-12-16")
    path = tmp_path / "snapshot" / "2026-12-16" / "listings.csv"
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert snapshot.load_listings(root=tmp_path).iloc[0]["title"] == "Café Zoë: één avond, “live”"


def test_snapshot_counts_match_control_totals():
    """The build set and the first final set together are what the database held on the snapshot's day. Once a
    second final set is in place, the first set's files are kept in data/final_test/first/."""
    meta = snapshot.snapshot_meta()
    day = DATA / "snapshot" / meta["day"]
    first = DATA / "final_test" / "first"
    first = first if first.exists() else DATA / "final_test"
    for table, name in ex.FILES.items():
        rows = []
        for path in (day / name, first / name):
            if path.exists():
                with open(path, encoding="utf-8-sig", newline="") as f:
                    rows += list(csv.DictReader(f))
        key = ex.ID_COL.get(table, "id")
        counted = {"rows": len(rows), "id_len_sum": sum(len(r[key]) for r in rows)}      # numbers, never a row
        assert counted == meta["control"][table], table
