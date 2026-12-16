"""Turns saved query results from the SMAPS database into the snapshot's CSV files.

The queries are read-only SELECTs, made through the Cloudflare connection of Claude's chat. Each returns one row:
the table's name, the page, the time, the number of rows, and the rows themselves as a hex string of a JSON list
of lists (one list a row, in the order of COLUMNS). Results that large are saved to a file by the chat and never
shown, and hex keeps even an accidental glance from reading a row. This tool reads those files, splits the forty
final-test listings from the build set, and writes the CSV files with their control totals.

Only the columns in COLUMNS are asked for. The source table keeps five: the platform's trust weights and its notes
on each site stay out of a public repository.

    python tools/export_snapshot.py --results DIR --draw-record FILE --control FILE --day 2026-12-16
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

COLUMNS = {
    "listing": ["id", "title", "venue_id", "source_category", "type", "type_from", "part", "learn", "kids", "suits",
                "price_min", "price_max", "price_text", "price_note", "ticket_url", "starts_on", "ends_on",
                "start_time", "end_time", "rule", "last_listed_day", "days_total", "schedule_text", "first_seen",
                "last_checked", "status", "size_rule", "hidden_at"],
    "occurrence": ["listing_id", "day", "start_time", "end_time"],
    "listing_source": ["listing_id", "source_id", "url"],
    "venue": ["id", "name", "place_name", "address", "lat", "lon", "capacity", "size_class", "kind", "placed_how",
              "osm_ref", "town"],
    "source": ["id", "name", "base_url", "kind", "reader"],
}
FILES = {"listing": "listings.csv", "occurrence": "occurrences.csv", "listing_source": "links.csv",
         "venue": "venues.csv", "source": "sources.csv"}
ID_COL = {"listing": "id", "occurrence": "listing_id", "listing_source": "listing_id"}   # tables split by listing


def _payload(path: Path) -> dict:
    """The one result row of a saved query result, whichever way the chat wrapped it."""
    top = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(top, list) and top and isinstance(top[0], dict) and top[0].get("type") == "text":
        top = json.loads(top[0]["text"])
    return top[0]["results"][0]


def result_info(path: Path) -> dict:
    """The table, page, time and row count a saved result declares (no rows)."""
    p = _payload(path)
    return {"t": p["t"], "page": p["page"], "at": p["at"], "n": p["n"]}


def rows_from_result(path: Path) -> list[dict]:
    """The rows of one saved query result, as dictionaries keyed by the table's columns."""
    p = _payload(path)
    cols = COLUMNS[p["t"]]
    rows = json.loads(bytes.fromhex(p["h"]).decode("utf-8"))
    if len(rows) != p["n"] or any(len(r) != len(cols) for r in rows):
        raise ValueError(f"{Path(path).name}: {len(rows)} rows read, {p['n']} declared, for table {p['t']}")
    return [dict(zip(cols, r)) for r in rows]


def _cell(value):
    return "" if value is None else value


def _write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:   # a byte-order mark, so Excel reads the letters
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_cell(r.get(c)) for c in cols])


def write_snapshot(tables: dict[str, list[dict]], final_ids: frozenset[str], out: Path, day: str) -> dict:
    """Writes out/snapshot/<day>/*.csv (the build set) and out/final_test/*.csv (the forty); returns the counts."""
    out = Path(out)
    counts = {}
    for table, rows in tables.items():
        key = ID_COL.get(table)
        final = [r for r in rows if key and str(r[key]) in final_ids]
        build = [r for r in rows if not (key and str(r[key]) in final_ids)]
        _write_csv(out / "snapshot" / day / FILES[table], COLUMNS[table], build)
        if key:
            _write_csv(out / "final_test" / FILES[table], COLUMNS[table], final)
        counts[table] = {"build": len(build), "final": len(final)}
    return counts


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", required=True, type=Path, help="folder of saved query results")
    ap.add_argument("--draw-record", required=True, type=Path, help="the accuracy draw's record (the forty's ids)")
    ap.add_argument("--control", required=True, type=Path, help="JSON of control totals and meta read by query")
    ap.add_argument("--day", required=True)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data")
    a = ap.parse_args(argv)

    record = json.loads(a.draw_record.read_text(encoding="utf-8"))
    final_ids = frozenset(str(s["listing"]) for s in record["sample"])
    control = json.loads(a.control.read_text(encoding="utf-8"))

    tables, taken = {}, []
    for path in sorted(a.results.iterdir()):
        info = result_info(path)
        tables.setdefault(info["t"], []).extend(rows_from_result(path))
        taken.append(info["at"])
    for table, rows in tables.items():
        key = ID_COL.get(table, "id")
        want = control["control"][table]
        got = {"rows": len(rows), "id_len_sum": sum(len(str(r[key])) for r in rows)}
        if got != want:
            print(f"{table}: read {got}, the database said {want}", file=sys.stderr)
            return 1
    found = final_ids & {str(r["id"]) for r in tables["listing"]}
    counts = write_snapshot(tables, final_ids, a.out, a.day)

    day_dir = a.out / "snapshot" / a.day
    files = {f"snapshot/{a.day}/{n}": _sha256(day_dir / n) for n in FILES.values()}
    files.update({f"final_test/{FILES[t]}": _sha256(a.out / "final_test" / FILES[t]) for t in ID_COL})
    meta = {
        "day": a.day,
        "taken_at": [min(taken), max(taken)],
        "database": "smaps-hague (Cloudflare D1), read-only SELECT queries",
        "region": control["meta"],
        "counts": counts,
        "control": control["control"],
        "removal_requests": control["removal_requests"],
        "final_ids": {"n": len(final_ids), "found": len(found),
                      "sha256_of_sorted_ids": hashlib.sha256("\n".join(sorted(final_ids)).encode()).hexdigest(),
                      "from": f"accuracy draw of {record['drawn_at']}, seed {record['seed']}"},
        "columns": COLUMNS,
        "files": files,
    }
    (day_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"counts": counts, "final ids found": len(found), "taken_at": meta["taken_at"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
