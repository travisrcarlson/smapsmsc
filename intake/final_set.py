"""The second forty of the final test: drawn once, by code, from the listings a new gathering brought in.

Amendment 2 of the design (approved on 2026-12-21) retires the first forty, of which 15 were over by 20 December
before their fresh check was made, and has a second forty drawn from listings the map did not hold on 16 December
2026: those a gathering run first brought in on or after 21 December, live and shown on the draw day, with a last
day at least seven days after it. The draw is made once, with the seed 20261221 and the first draw's method, and
a listing is passed over when its venue already has two.

Nobody may see one of these listings before the checker is frozen, the builder least of all. So:

- every query is a read-only SELECT that returns one row. A page of a table travels as a hex string of a JSON list
  of lists, behind a pad of 200 characters: the chat saves so large a result to a file and shows its first 200
  characters only, which end inside the pad;
- who can be drawn, the draw and every file are worked out from those saved results by code;
- whatever a function here prints or raises holds counts and file names only, never a title, a link or a day.

The steps, in the order of the draw day:

    python -m intake.final_set sql                           the control totals and the column marks, as queries
    python -m intake.final_set sql --control FILE --day DAY  every page the control totals call for, and the count
    python -m intake.final_set check --results DIR           the saved results against each other
    python -m intake.final_set count --results DIR --day DAY who can be drawn, counted by the code
    python -m intake.final_set draw --results DIR --day DAY  the one draw: writes data/final_test/draw_record.json
    python -m intake.final_set apply --results DIR           the files in place, and the switch of sets
    python -m intake.final_set status [--pages DIR]          which set is in place, and the record's totals;
                                                             with --pages, how the reads of its pages ended

All queries are made first, the control totals at the start and again at the end. The results must carry one data
version and equal control totals, every page must be there once, and each table must match the database's row
count, the summed length of its ids and a mark for every column, before anything is drawn.

The draw was made on 2026-12-21 (data/final_test/draw_record.json). Two things about that day belong here.
The chat saves a result to a file, and previews it, only when the result is long: a page of very few rows would
be short enough to be shown whole, as hex. The pages are sized so that none is; the smallest saved result of the
draw day had 7,780 characters. The three results that hold totals alone are short, were shown, and were written
to files by hand; check holds them to the pages and to each other. And the queries' text is part of the record,
by its checksums, so it is not changed after the draw (tests/test_final_set.py holds the code to the record).
"""
import argparse
import codecs
import csv
import hashlib
import io
import json
import os
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import intake

SEED = 20261221          # the day the second set's listings were first gathered
N = 40
PER_VENUE = 2            # a listing is passed over when its venue already has this many in the draw
AHEAD_DAYS = 7           # a listing's last day is at least this many days after the draw day
NEW_FROM = "2026-12-21"  # first seen on or after this day: the map did not hold it on 16 December
PAD = 200                # as many characters as the chat shows of a saved result
PAGE = {"listing": 300, "occurrence": 800, "listing_source": 800, "venue": 500}    # ids a page; sources: one page

# The build snapshot's columns and file names (tools/export_snapshot.py), so the desk reads both sets alike. The
# source table keeps five columns: the platform's trust weights and its notes on each site stay out of the files.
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
KEY = {"listing": "id", "occurrence": "listing_id", "listing_source": "listing_id", "venue": "id", "source": "id"}
ORDER = {"listing": "id", "occurrence": "listing_id, day, start_time, end_time",
         "listing_source": "listing_id, source_id, url", "venue": "id", "source": "id"}
REAL = {"listing": ("price_min", "price_max"), "venue": ("lat", "lon")}        # columns that hold fractions
META_KEYS = ("region", "name", "tz", "currency", "data_version", "study_until")
FINAL_TABLES = ("listing", "occurrence", "listing_source", "venue")           # what the forty's own files hold
FIRST_FILES = ("ids.json", "listings.csv", "occurrences.csv", "links.csv")    # the first set, as it stood
RECORD = Path("final_test") / "draw_record.json"
IDS = Path("final_test") / "ids.json"
DATABASE = "smaps-hague (Cloudflare D1), read-only SELECT queries"
METHOD = ("The ids of those who can be drawn are put in order as numbers. random.Random(seed) gives each, in that "
          "order, its next number, and they are taken by rising number. One is passed over when its venue already "
          "has per_venue taken. The draw stops at n; with fewer than n to take, nothing is drawn. Without the limit "
          "this is the first draw's method (tools/study_draw/study_draw.py in the SMAPS repository).")

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
_VERSION = "(SELECT value FROM meta WHERE key = 'data_version')"


class Refused(ValueError):
    """A step cannot go on. The message holds counts and file names only, never a row."""


# ---- the queries

def export_sql(table: str, page: int = 0) -> str:
    """The SELECT that returns one page of a table as one row: t, page, at, v (the data version), n, pad, h."""
    if table not in COLUMNS:
        raise ValueError(f"{table!r} is not a table of the snapshot")
    if page < 0 or (table not in PAGE and page != 0):
        raise ValueError(f"{table} has no page {page}")
    where = ""
    if table in PAGE:
        low = page * PAGE[table]
        where = f" WHERE {KEY[table]} >= {low} AND {KEY[table]} < {low + PAGE[table]}"
    return (f"SELECT '{table}' AS t, {page} AS page, {_NOW} AS at, {_VERSION} AS v, count(*) AS n, "
            f"hex(zeroblob({PAD // 2})) AS pad, hex(json_group_array(json_array({', '.join(COLUMNS[table])}))) AS h "
            f"FROM (SELECT * FROM {table}{where} ORDER BY {ORDER[table]})")


def control_sql() -> str:
    """The SELECT of control totals: the data version, the region's facts, each table's rows, the summed length
    of its ids and its highest id, and how many runs and reads the gatherer has logged. Totals only."""
    parts = [f"{_NOW} AS at", f"{_VERSION} AS v"]
    parts += [f"(SELECT value FROM meta WHERE key = '{key}') AS meta_{key}" for key in META_KEYS]
    for table in COLUMNS:
        key = KEY[table]
        parts += [f"(SELECT count(*) FROM {table}) AS {table}_rows",
                  f"(SELECT coalesce(sum(length({key})), 0) FROM {table}) AS {table}_id_len"]
        if table in PAGE:
            parts.append(f"(SELECT coalesce(max({key}), -1) FROM {table}) AS {table}_max")
    parts += [f"(SELECT count(*) FROM {table}) AS {name}" for table, name in (
        ("removal_request", "removal_requests"), ("run", "run_rows"), ("read_log", "read_log_rows"))]
    return "SELECT " + ", ".join(parts)


def _mark_sql(table: str, column: str) -> str:
    if column in REAL.get(table, ()):
        return f"round(total({column}), 3)"
    return f"total(length({column}) + 7 * unicode(substr({column}, -1)) + 31 * unicode(substr({column}, -2)))"


def marks_sql() -> str:
    """The SELECT of one mark for every column of every table, by which the rows read back are held to the
    database's own: a swapped or damaged column shows as a mark that differs. Totals only."""
    parts = [f"(SELECT json_array({', '.join(_mark_sql(table, column) for column in columns)}) FROM {table}) "
             f"AS {table}_marks" for table, columns in COLUMNS.items()]
    return "SELECT " + ", ".join(parts) + f", {_VERSION} AS v, {_NOW} AS at"


def marks(table: str, rows: list[dict]) -> list[float]:
    """The same marks, from rows read back. A value's mark is its length as text, seven times its last character
    and thirty-one times the one before it (the same one where it has a single character); a missing or empty
    value has none. A column of fractions has their sum."""
    def mark(value) -> int:
        text = "" if value is None else str(value)
        return len(text) + 7 * ord(text[-1]) + 31 * ord(text[-2:][0]) if text else 0

    out = []
    for column in COLUMNS[table]:
        values = [row.get(column) for row in rows]
        if column in REAL.get(table, ()):
            out.append(round(sum(float(value) for value in values if value is not None), 3))
        else:
            out.append(float(sum(mark(value) for value in values)))
    return out


def pages_for(control: dict) -> list[tuple[str, int]]:
    """Every page the control totals call for: each paged table up to its highest id, and the sources' one page."""
    pages = []
    for table in COLUMNS:
        last = max(int(control[f"{table}_max"]), 0) // PAGE[table] if table in PAGE else 0
        pages += [(table, page) for page in range(last + 1)]
    return pages


def _iso(day: str) -> date:
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("a day is written yyyy-mm-dd")
    return date.fromisoformat(day)


def far_enough(draw_day: str) -> str:
    """The earliest last day a listing may have to be drawn on this day: AHEAD_DAYS days on."""
    return (_iso(draw_day) + timedelta(days=AHEAD_DAYS)).isoformat()


def local_day(at: str) -> str:
    """The day in the Netherlands in winter (UTC+1) of a time the database gave, such as 2026-12-21T11:00:00Z."""
    return (datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=1)).date().isoformat()


def count_sql(draw_day: str) -> str:
    """The SELECT by which the database itself counts who can be drawn on a day: the totals of totals(), to set
    beside the count made from the saved results."""
    last = ("max(coalesce((SELECT max(substr(day, 1, 10)) FROM occurrence WHERE listing_id = listing.id), "
            "substr(starts_on, 1, 10), ''), coalesce(substr(ends_on, 1, 10), ''))")
    by_venue = (f"SELECT venue_id, count(*) AS n FROM listing WHERE substr(first_seen, 1, 10) >= '{NEW_FROM}' "
                f"AND status = 'live' AND (hidden_at IS NULL OR hidden_at = '') AND {last} >= "
                f"'{far_enough(draw_day)}' GROUP BY venue_id")
    return ("SELECT coalesce(sum(n), 0) AS can_be_drawn, count(venue_id) AS venues, "
            f"coalesce(sum(CASE WHEN venue_id IS NULL THEN n ELSE min(n, {PER_VENUE}) END), 0) "
            "AS with_at_most_two_a_venue, "
            "coalesce(max(CASE WHEN venue_id IS NOT NULL THEN n END), 0) AS largest_venue, "
            "coalesce(sum(CASE WHEN venue_id IS NULL THEN n END), 0) AS without_a_venue, "
            f"'{draw_day}' AS draw_day, {_VERSION} AS v, {_NOW} AS at FROM ({by_venue})")


# ---- reading a saved result

def _payload(path: Path) -> dict:
    """The one result row of a saved query result, whichever way the chat wrapped it."""
    try:
        top = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(top, list) and top and isinstance(top[0], dict) and top[0].get("type") == "text":
            top = json.loads(top[0]["text"])
        rows = top[0]["results"]
        if top[0].get("success") is not True or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError
        return rows[0]
    except (OSError, ValueError, LookupError, TypeError):
        raise Refused(f"{Path(path).name}: not a saved result of one row") from None


def saved_result(path: Path) -> dict:
    """One saved page: its table, page, time, data version and declared count, and its rows as dictionaries."""
    name, p = Path(path).name, _payload(path)
    if any(key not in p for key in ("t", "page", "at", "v", "n", "h")) or p["t"] not in COLUMNS:
        raise Refused(f"{name}: not a saved page of a snapshot table")
    columns = COLUMNS[p["t"]]
    try:
        rows = json.loads(bytes.fromhex(p["h"]).decode("utf-8"))
    except (ValueError, TypeError):
        raise Refused(f"{name}: its rows cannot be read back") from None
    if not isinstance(rows, list) or len(rows) != p["n"] or any(len(r) != len(columns) for r in rows):
        count = len(rows) if isinstance(rows, list) else 0
        raise Refused(f"{name}: {count} rows read, {p['n']} declared, for table {p['t']}")
    return {"t": p["t"], "page": p["page"], "at": p["at"], "v": p["v"], "n": p["n"],
            "rows": [dict(zip(columns, r)) for r in rows]}


@dataclass
class Read:
    """The saved results of one draw day, held to each other and to the database's own totals."""
    tables: dict        # each table's rows as dictionaries, in the order of the files
    control: dict       # the control totals
    counts: dict        # the database's own count of who can be drawn, by draw day
    version: str        # the one data version all results carry
    taken_at: list      # the earliest and the latest time among the results
    pages: dict         # the number of pages read, by table
    results: int
    controls: int


def _sort_key(table: str):
    if table in ("listing", "venue"):
        return lambda row: row["id"]
    if table == "source":
        return lambda row: str(row["id"])
    return lambda row: tuple("" if row[column] is None else row[column] for column in COLUMNS[table])


def read_results(results: Path) -> Read:
    """Reads every saved result of a folder and refuses unless they are one whole state of the map.

    They must carry one data version; the control totals, taken more than once, must agree; every page the
    control totals call for must be there once, with a pad ahead of its rows and every row of its own page; and
    each table's row count, the summed length of its ids and the mark of each of its columns must be the
    database's own."""
    folder = Path(results)
    paths = sorted(path for path in folder.iterdir() if path.is_file()) if folder.is_dir() else []
    if not paths:
        raise Refused(f"{folder.name}: no saved results")
    pages, controls, marked, counts, versions, times, twice = {}, [], [], {}, set(), [], 0
    for path in paths:
        p = _payload(path)
        kind = next((kind for kind, field in (("page", "h"), ("control", "listing_rows"), ("marks", "listing_marks"),
                                             ("count", "can_be_drawn")) if field in p), None)
        if kind is None or "v" not in p or "at" not in p:
            raise Refused(f"{path.name}: not a result of this module's queries")
        versions.add(p["v"])
        times.append(p["at"])
        rest = {key: value for key, value in p.items() if key != "at"}
        if kind == "page":
            if p.get("pad") != "0" * PAD:
                raise Refused(f"{path.name}: no pad of {PAD} ahead of its rows")
            page = saved_result(path)
            twice += (page["t"], page["page"]) in pages
            pages[page["t"], page["page"]] = page["rows"]
        elif kind == "control":
            controls.append(rest)
        elif kind == "marks":
            marked.append(rest)
        elif counts.setdefault(p.get("draw_day"), rest) != rest:
            raise Refused("the database's own count differs between two of the results")
    if len(versions) != 1:
        raise Refused(f"data versions among the results: {len(versions)}; nothing is drawn from two states of the map")
    if not controls:
        raise Refused("no control totals among the results")
    if not marked:
        raise Refused("no column marks among the results")
    if any(other != controls[0] for other in controls) or any(other != marked[0] for other in marked):
        raise Refused("the control totals differ between two of the results: the map moved while it was read")
    control, needed = controls[0], set(pages_for(controls[0]))
    for label, number in (("pages read twice", twice), ("pages missing", len(needed - set(pages))),
                          ("pages that the control totals do not call for", len(set(pages) - needed))):
        if number:
            raise Refused(f"{label}: {number}")
    tables = {}
    for table, columns in COLUMNS.items():
        rows, outside = [], 0
        for (name, page), page_rows in sorted(pages.items()):
            if name != table:
                continue
            if table in PAGE:
                low, key = page * PAGE[table], KEY[table]
                outside += sum(1 for row in page_rows
                               if not (isinstance(row[key], int) and low <= row[key] < low + PAGE[table]))
            rows += page_rows
        if outside:
            raise Refused(f"{table}: rows outside their page: {outside}")
        rows.sort(key=_sort_key(table))
        length = sum(len(str(row[KEY[table]])) for row in rows)
        if (len(rows), length) != (control[f"{table}_rows"], control[f"{table}_id_len"]):
            raise Refused(f"{table}: {len(rows)} rows and an id-length sum of {length} read, where the database "
                          f"counted {control[f'{table}_rows']} rows and {control[f'{table}_id_len']}")
        theirs = json.loads(marked[0][f"{table}_marks"])
        off = [column for column, mine, their in zip(columns, marks(table, rows), theirs) if abs(mine - their) > 0.01]
        if off or len(theirs) != len(columns):
            raise Refused(f"{table}: columns that differ from the database's marks: {len(off)} ({', '.join(off)})")
        tables[table] = rows
    return Read(tables=tables, control=control, counts=counts, version=versions.pop(),
                taken_at=[min(times), max(times)], results=len(paths), controls=len(controls),
                pages={table: sum(1 for name, _ in pages if name == table) for table in COLUMNS})


def check_results(results: Path) -> dict:
    """What a folder of saved results holds, once read_results has held them to each other: counts only."""
    read = read_results(results)
    return {"data_version": read.version, "taken_at": read.taken_at, "results": read.results,
            "controls": read.controls, "pages": read.pages,
            "rows": {table: len(rows) for table, rows in read.tables.items()},
            "counts_for": sorted(day for day in read.counts if day)}


# ---- who can be drawn

def _iso_day(value) -> str | None:
    """A day as yyyy-mm-dd from text; nothing for a missing value."""
    text = "" if value is None else str(value).strip()
    return text[:10] or None


def last_day(listing: dict, days) -> str | None:
    """The last day a listing is on, by the rule of the evidence table (intake/evidence.py): the last of its
    listed days (its start day where none is listed), or its end day when that is later."""
    start, end = _iso_day(listing.get("starts_on")), _iso_day(listing.get("ends_on"))
    listed = sorted({d for d in map(_iso_day, days) if d}) or ([start] if start else [])
    return max([d for d in (*listed, end) if d], default=None)


def can_be_drawn(listings: list[dict], days: dict[str, list[str]], draw_day: str,
                 never: frozenset[str]) -> list[tuple[int, int | None]]:
    """Each listing that can be drawn on the draw day, with its venue, in the order of the ids.

    A listing can be drawn when a gathering run first brought it in on or after NEW_FROM, it is live and shown,
    and its last day is at least AHEAD_DAYS days after the draw day. `days` gives each listing's listed days by
    its id; `never` holds the ids of the build set and of the first forty. One of those among the listings that
    can be drawn means the map's record of first sightings cannot be trusted, and nothing is drawn."""
    until = far_enough(draw_day)
    frame = []
    for row in listings:
        if (_iso_day(row.get("first_seen")) or "") < NEW_FROM:
            continue
        if row.get("status") != "live" or row.get("hidden_at") not in (None, ""):
            continue
        last = last_day(row, days.get(str(row["id"]), ()))
        if last is None or last < until:
            continue
        venue = row.get("venue_id")
        frame.append((int(row["id"]), None if venue in (None, "") else int(venue)))
    held = sum(1 for listing, _ in frame if str(listing) in never)
    if held:
        raise Refused(f"{held} of those who can be drawn are listings the build set or the first forty holds; "
                      "nothing is drawn")
    return sorted(frame, key=lambda pair: pair[0])


def _csv_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _build_dir(data: Path) -> Path:
    """The folder of the build snapshot (the latest under data/snapshot/)."""
    return max((path for path in (Path(data) / "snapshot").iterdir() if path.is_dir()), key=lambda path: path.name)


def _never(data: Path) -> frozenset[str]:
    """The ids that can never be drawn: the build set's and the first forty's."""
    ids = json.loads((Path(data) / IDS).read_text(encoding="utf-8"))
    first = ids["retired"] if ids.get("set") == 2 else ids["ids"]
    build = (row["id"] for row in _csv_rows(_build_dir(data) / FILES["listing"]))
    return frozenset(build) | frozenset(str(i) for i in first)


def _frame(listings: list[dict], occurrences: list[dict], draw_day: str, data: Path):
    days = {}
    for row in occurrences:
        days.setdefault(str(row["listing_id"]), []).append(row["day"])
    return can_be_drawn(listings, days, draw_day, _never(data))


# ---- the draw

def draw(frame, seed: int = SEED, n: int = N, per_venue: int | None = PER_VENUE) -> list[int]:
    """The ids drawn, in the draw's order: n of them, or none.

    The first draw's method (tools/study_draw/study_draw.py of the SMAPS repository): the ids are put in order as
    numbers, each is given the next number of random.Random(seed), and they are taken by rising number. Here a
    listing is passed over when its venue already has `per_venue` taken; a listing without a venue never is.
    With fewer than n to take, nothing is drawn."""
    venue_of = {}
    for listing, venue in frame:
        if int(listing) in venue_of:
            raise Refused("a listing stands twice among those who can be drawn; nothing is drawn")
        venue_of[int(listing)] = venue
    numbers = random.Random(seed)
    numbered = sorted((numbers.random(), listing) for listing in sorted(venue_of))
    drawn, taken = [], Counter()
    for _, listing in numbered:
        venue = venue_of[listing]
        if per_venue is not None and venue is not None:
            if taken[venue] >= per_venue:
                continue
            taken[venue] += 1
        drawn.append(listing)
        if len(drawn) == n:
            return drawn
    raise Refused(f"{len(drawn)} listings can be drawn where {n} are needed; nothing is drawn")


def frame_hash(ids) -> str:
    """sha256 of the ids in order as numbers, one a line: the first draw's mark of who could be drawn."""
    return hashlib.sha256("\n".join(str(i) for i in sorted(int(i) for i in ids)).encode()).hexdigest()


def totals(frame, drawn=None) -> dict:
    """Counts of those who can be drawn, and of the draw when one is given. No id is among them."""
    at_venue = Counter(venue for _, venue in frame if venue is not None)
    loose = sum(1 for _, venue in frame if venue is None)
    out = {"can_be_drawn": len(frame), "venues": len(at_venue),
           "with_at_most_two_a_venue": sum(min(count, PER_VENUE) for count in at_venue.values()) + loose,
           "largest_venue": max(at_venue.values(), default=0), "without_a_venue": loose}
    if drawn is not None:
        venue_of = {int(listing): venue for listing, venue in frame}
        out["drawn"] = len(drawn)
        out["venues_drawn"] = len({venue_of[int(listing)] for listing in drawn} - {None})
    return out


def _same_count(read: Read, frame, draw_day: str, needed: bool) -> str:
    """Sets the database's own count for the day beside the code's; refuses where they differ."""
    theirs = read.counts.get(draw_day)
    if theirs is None:
        if needed:
            raise Refused(f"the database's own count for {draw_day} is not among the results")
        return "was not asked"
    mine = totals(frame)
    off = [f"{key} {theirs.get(key)} against {value}" for key, value in mine.items() if theirs.get(key) != value]
    if off:
        raise Refused("the database and the code count who can be drawn differently: " + ", ".join(off))
    return "counts the same"


def count_step(results: Path, data: Path, draw_day: str) -> dict:
    """Who can be drawn on a day, counted from the saved results and set beside the database's own count."""
    read = read_results(results)
    frame = _frame(read.tables["listing"], read.tables["occurrence"], draw_day, data)
    return dict(totals(frame), draw_day=draw_day, the_database=_same_count(read, frame, draw_day, needed=False))


def _json(value, indent: int = 2) -> bytes:
    return (json.dumps(value, indent=indent, ensure_ascii=False) + "\n").encode("utf-8")


def _queries(control: dict, draw_day: str) -> dict[str, str]:
    """The sha256 of each query's text, as this code writes it."""
    texts = {"control": control_sql(), "marks": marks_sql(), "count": count_sql(draw_day)}
    texts.update({f"{table}/{page}": export_sql(table, page) for table, page in pages_for(control)})
    return {name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()}


def make_draw(results: Path, data: Path, draw_day: str, now: datetime | None = None) -> dict:
    """The one draw. Works out who can be drawn from the saved results, draws, and writes the record
    data/final_test/draw_record.json: the seed, the day, the rules, counts and checksums, and the ids drawn in
    their order. It puts no row anywhere and returns totals. With a record in place it refuses."""
    path = Path(data) / RECORD
    if path.exists():
        raise Refused("a draw is recorded; there is one draw, and a second is refused")
    read = read_results(results)
    until, taken = far_enough(draw_day), local_day(read.taken_at[1])
    if taken != draw_day:
        raise Refused(f"the results were taken on {taken}; the draw day is the day they are taken")
    frame = _frame(read.tables["listing"], read.tables["occurrence"], draw_day, data)
    _same_count(read, frame, draw_day, needed=True)
    drawn = draw(frame, seed=SEED, n=N, per_venue=PER_VENUE)
    counted = totals(frame, drawn)
    frame_counts = {key: counted[key] for key in ("venues", "with_at_most_two_a_venue", "largest_venue",
                                                  "without_a_venue")}
    record = {
        "set": 2,
        "seed": SEED,
        "draw_day": draw_day,
        "drawn_at": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": METHOD,
        "rules": {"first_seen_on_or_after": NEW_FROM, "status": "live", "hidden": False,
                  "last_day_on_or_after": until, "per_venue": PER_VENUE, "n": N},
        "frame": dict(frame_counts, n=len(frame), sha256=frame_hash(listing for listing, _ in frame)),
        "database_count": {key: read.counts[draw_day][key] for key in totals(frame)},
        "drawn": {"n": len(drawn), "venues": counted["venues_drawn"]},
        "data_version": read.version,
        "taken_at": read.taken_at,
        "control": {"tables": {table: {"rows": read.control[f"{table}_rows"],
                                       "id_len_sum": read.control[f"{table}_id_len"]} for table in COLUMNS},
                    "removal_requests": read.control["removal_requests"], "runs": read.control["run_rows"],
                    "read_log_rows": read.control["read_log_rows"]},
        "queries": _queries(read.control, draw_day),
        "sample": drawn,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as f:                         # "x": never over a record that is there
        f.write(_json(record))
    return dict(counted, draw_day=draw_day, data_version=read.version)


# ---- the files in place, and the switch of sets

def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _put(path: Path, content: bytes) -> bool:
    """Writes a file unless it already holds exactly this; says whether it wrote."""
    path = Path(path)
    if path.exists() and path.read_bytes() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(content)
    os.replace(part, path)
    return True


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> bool:
    """A table as the build snapshot's files are written (tools/export_snapshot.py): UTF-8 with a byte-order
    mark, so Excel reads the letters, and a missing value as an empty cell. Says whether the file changed."""
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(columns)
    for row in rows:
        writer.writerow(["" if row.get(column) is None else row.get(column) for column in columns])
    return _put(path, codecs.BOM_UTF8 + text.getvalue().encode("utf-8"))


def _keep_first(data: Path) -> int:
    """Copies the first set's four files to final_test/first/, byte for byte; returns how many it wrote.

    The files in place must be the first set's as the build snapshot recorded them, unless first/ already holds
    them so: then a run before this one came this far, and the files in place may be the second set's."""
    final, kept = Path(data) / "final_test", Path(data) / "final_test" / "first"
    recorded = json.loads((_build_dir(data) / "meta.json").read_text(encoding="utf-8"))

    def differing(folder: Path) -> int:
        off = 0
        for name in FIRST_FILES:
            path = folder / name
            if not path.exists():
                off += 1
            elif name == "ids.json":
                ids = json.loads(path.read_text(encoding="utf-8"))
                mark = hashlib.sha256("\n".join(sorted(str(i) for i in ids.get("ids", ()))).encode()).hexdigest()
                off += "set" in ids or mark != recorded["final_ids"]["sha256_of_sorted_ids"]
            else:
                off += _sha(path) != recorded["files"][f"final_test/{name}"]
        return off

    if differing(kept) == 0:
        return 0
    off = differing(final)
    if off:
        raise Refused(f"files of the first set that differ from the build snapshot's record: {off}")
    return sum(_put(kept / name, (final / name).read_bytes()) for name in FIRST_FILES)


def _drawn_again(frame, record: dict) -> list[int] | None:
    try:
        return draw(frame, seed=record["seed"], n=record["rules"]["n"], per_venue=record["rules"]["per_venue"])
    except Refused:
        return None


def apply_draw(results: Path, data: Path, now: datetime | None = None) -> dict:
    """Puts the files of the recorded draw in place, and makes the switch of sets. Returns totals.

    The first set's four files go to data/final_test/first/, byte for byte. The whole region as the map held it
    on the draw day goes to data/final_test/snapshot/<draw day>/, sealed: no build step reads under
    data/final_test/. The forty's rows, and their venues', go to data/final_test/. Last, ids.json names the
    second forty and keeps the first as retired, and the record takes each file's checksum. A file that already
    holds what it should is left alone, so a second run changes nothing, and a run after a fault finishes."""
    data = Path(data)
    final, record_path = data / "final_test", data / RECORD
    if not record_path.exists():
        raise Refused("no draw is recorded; there is nothing to put in place")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    read = read_results(results)
    day, tables = record["draw_day"], read.tables
    frame = _frame(tables["listing"], tables["occurrence"], day, data)
    if (read.version != record["data_version"] or frame_hash(listing for listing, _ in frame)
            != record["frame"]["sha256"] or _drawn_again(frame, record) != record["sample"]):
        raise Refused("these are not the results the draw was made from; nothing is put in place")
    changed = _keep_first(data)

    drawn = set(record["sample"])
    venues = {row["venue_id"] for row in tables["listing"] if row["id"] in drawn}
    part = {"listing": [row for row in tables["listing"] if row["id"] in drawn],
            "occurrence": [row for row in tables["occurrence"] if row["listing_id"] in drawn],
            "listing_source": [row for row in tables["listing_source"] if row["listing_id"] in drawn],
            "venue": [row for row in tables["venue"] if row["id"] in venues]}
    sealed = f"final_test/snapshot/{day}"
    written = {f"{sealed}/{FILES[table]}": rows for table, rows in tables.items()}
    written.update({f"final_test/{FILES[table]}": part[table] for table in FINAL_TABLES})
    for (name, rows), table in zip(written.items(), (*COLUMNS, *FINAL_TABLES)):
        changed += _write_csv(data / name, COLUMNS[table], rows)

    ids = [str(listing) for listing in sorted(drawn)]
    ids_mark = hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()
    comes_from = (f"the draw of {day} with seed {record['seed']}, from the listings that a gathering run first "
                  f"brought in on or after {NEW_FROM} (data/final_test/draw_record.json)")
    control = read.control
    meta = {
        "day": day,
        "taken_at": read.taken_at,
        "database": DATABASE,
        "region": {key: control[f"meta_{key}"] for key in META_KEYS},
        "sealed": "The whole region as the map held it on the draw day of the second final set. No build step "
                  "reads under data/final_test/; these files are opened at the freeze.",
        "counts": {table: len(rows) for table, rows in tables.items()},
        "control": {table: {"rows": control[f"{table}_rows"], "id_len_sum": control[f"{table}_id_len"]}
                    for table in COLUMNS},
        "removal_requests": control["removal_requests"],
        "final_ids": {"set": 2, "n": len(ids), "sha256_of_sorted_ids": ids_mark, "from": comes_from},
        "columns": COLUMNS,
        "files": {name: _sha(data / name) for name in written},
    }
    changed += _put(data / sealed / "meta.json", _json(meta))

    first = json.loads((final / "first" / "ids.json").read_text(encoding="utf-8"))
    changed += _put(final / "ids.json", _json({
        "set": 2,
        "n": len(ids),
        "ids": ids,
        "sha256_of_sorted_ids": ids_mark,
        "from": comes_from,
        "rule": "No build step loads these listings' rows, pages or answers before the freeze (intake/guard.py).",
        "draw_order": [str(listing) for listing in record["sample"]],
        "draw_order_from": "the draw record's sample, in its order",
        "retired": [str(listing) for listing in first["ids"]],
        "retired_from": first.get("from", ""),
        "retired_rule": "The first forty are no longer this project's final test (the design's Amendment 2). They "
                        "stay shut out of every build step, and their files are kept in data/final_test/first/.",
    }, indent=1))

    files = dict(meta["files"])
    files.update({name: _sha(data / name) for name in (f"{sealed}/meta.json", "final_test/ids.json",
                                                       *(f"final_test/first/{kept}" for kept in FIRST_FILES))})
    stamp = record.get("applied_at") or (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    changed += _put(record_path, _json(dict(record, files=files, applied_at=stamp)))
    return {"set": 2, "draw_day": day, "sealed_map": meta["counts"],
            "final": {table: len(part[table]) for table in FINAL_TABLES},
            "first_kept": len(FIRST_FILES), "changed": changed}


def remake(data: Path) -> dict:
    """Makes the recorded draw again from the sealed map of the draw day, and says yes or no three times.

    frame: those who can be drawn are the record's, by number and by hash. sample: the draw gives the record's
    ids in their order. files: every file the record names has the checksum it names."""
    data = Path(data)
    record = json.loads((data / RECORD).read_text(encoding="utf-8"))
    if "files" not in record:
        raise Refused("a draw is recorded and its files are not in place")
    sealed = data / "final_test" / "snapshot" / record["draw_day"]
    try:
        frame = _frame(_csv_rows(sealed / FILES["listing"]), _csv_rows(sealed / FILES["occurrence"]),
                       record["draw_day"], data)
        same_frame = (len(frame), frame_hash(listing for listing, _ in frame)) == (record["frame"]["n"],
                                                                                   record["frame"]["sha256"])
        same_sample = _drawn_again(frame, record) == record["sample"]
    except (OSError, ValueError, LookupError):
        same_frame = same_sample = False
    files = all((data / name).exists() and _sha(data / name) == mark for name, mark in record["files"].items())
    return {"frame": same_frame, "sample": same_sample, "files": files}


def status(data: Path, pages: Path | None = None) -> dict:
    """Which set is in place, and the totals of the recorded draw: counts, and yes or no.

    With `pages`, the folder that holds pages/ and pages_final/, also how the reads of the set's pages ended, as
    counts by kind from the sealed folder's log. No page is opened and no link is given."""
    data = Path(data)
    ids = json.loads((data / IDS).read_text(encoding="utf-8"))
    out = {"set": ids.get("set", 1), "n": len(ids["ids"]), "retired": len(ids.get("retired", ())), "draw": None}
    if (data / RECORD).exists():
        record = json.loads((data / RECORD).read_text(encoding="utf-8"))
        out["draw"] = {"draw_day": record["draw_day"], "seed": record["seed"],
                       "data_version": record["data_version"], "can_be_drawn": record["frame"]["n"],
                       "venues": record["frame"]["venues"],
                       "with_at_most_two_a_venue": record["frame"]["with_at_most_two_a_venue"],
                       "drawn": record["drawn"]["n"], "venues_drawn": record["drawn"]["venues"]}
        out["applied"] = "files" in record
        if out["applied"]:
            out["the_draw_made_again"] = remake(data)
    if pages is not None:
        from intake.store import PageStore, sealed_root      # here, so the draw's own steps need no page store
        folder = sealed_root(pages, data)
        done = PageStore(folder, sealed=True).done()
        links = {row["url"] for row in _csv_rows(data / "final_test" / FILES["listing_source"])}
        out["pages"] = {"folder": folder.relative_to(Path(pages)).as_posix(),
                        "links": len(_csv_rows(data / "final_test" / FILES["listing_source"])), "pages": len(links),
                        "by_outcome": dict(Counter(done.get(url, "not_read") for url in sorted(links)))}
    return out


# ---- the command

def _run(args) -> str:
    def said(value) -> str:
        return json.dumps(value, indent=1)

    if args.step == "sql":
        if args.control is None:
            return "\n".join(["-- control (make it first, and again last)", control_sql(), "-- marks", marks_sql()])
        control = _payload(args.control)
        if "listing_rows" not in control:
            raise Refused(f"{args.control.name}: not the control totals")
        lines = [line for table, page in pages_for(control)
                 for line in (f"-- {table} {page}", export_sql(table, page))]
        return "\n".join(lines + ([f"-- count for {args.day}", count_sql(args.day)] if args.day else []))
    if args.step == "check":
        return said(check_results(args.results))
    if args.step == "count":
        return said(count_step(args.results, intake.DATA, args.day))
    if args.step == "draw":
        got = make_draw(args.results, intake.DATA, args.day)
        return f"{got['drawn']} drawn\n" + said(got)
    if args.step == "apply":
        return said(apply_draw(args.results, intake.DATA))
    return said(status(intake.DATA, args.pages))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m intake.final_set", description=__doc__.split("\n")[0])
    steps = parser.add_subparsers(dest="step", required=True)
    sql = steps.add_parser("sql", help="print the queries to make")
    sql.add_argument("--control", type=Path, help="the saved control totals: print every page they call for")
    sql.add_argument("--day", help="with --control: also print the database's own count for this draw day")
    for name, text in (("check", "hold the saved results to each other"), ("count", "count who can be drawn"),
                       ("draw", "make the one draw"), ("apply", "put the files in place")):
        step = steps.add_parser(name, help=text)
        step.add_argument("--results", type=Path, required=True, help="the folder of saved results")
        if name in ("count", "draw"):
            step.add_argument("--day", required=True, help="the draw day, yyyy-mm-dd")
    steps.add_parser("status", help="which set is in place, and the record's totals").add_argument(
        "--pages", type=Path, help="the folder that holds pages/ and pages_final/: count how the reads ended")
    args = parser.parse_args(argv)
    try:
        said = _run(args)
    except Refused as refusal:
        print(f"{args.step}: {refusal}", file=sys.stderr)
        return 1
    except Exception as fault:                          # a fault's own words may hold a row: its kind only
        print(f"{args.step}: stopped by {type(fault).__name__}; nothing of it is shown", file=sys.stderr)
        return 1
    print(said)
    return 0


if __name__ == "__main__":
    sys.exit(main())
