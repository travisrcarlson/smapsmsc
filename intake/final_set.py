"""The second forty of the final test: drawn once, by code, from the listings a new gathering brought in.

Amendment 2 of the design (approved on 2026-12-21) retires the first forty, whose days had mostly passed, and has
a second forty drawn from listings the map did not hold on 16 December 2026: those a gathering run first brought
in on or after 21 December, live and shown on the draw day, with a last day at least seven days after it. The
draw is made once, with the seed 20261221 and the first draw's method, and a listing is passed over when its
venue already has two.

Nobody may see one of these listings before the checker is frozen, the builder least of all. So:

- every query is a read-only SELECT that returns one row. A page of a table travels as a hex string of a JSON list
  of lists, behind a pad of 200 characters: the chat saves so large a result to a file and shows its first 200
  characters only, which end inside the pad;
- who can be drawn, the draw and every file are worked out from those saved results by code;
- whatever a function here prints or raises holds counts and file names only, never a title, a link or a day.
"""
import hashlib
import json
import random
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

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
META_KEYS = ("region", "name", "tz", "currency", "data_version", "study_until")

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
    columns = ", ".join(COLUMNS[table])
    where = ""
    if table in PAGE:
        low = page * PAGE[table]
        where = f" WHERE {KEY[table]} >= {low} AND {KEY[table]} < {low + PAGE[table]}"
    return (f"SELECT '{table}' AS t, {page} AS page, {_NOW} AS at, {_VERSION} AS v, count(*) AS n, "
            f"'{'0' * PAD}' AS pad, hex(json_group_array(json_array({columns}))) AS h "
            f"FROM (SELECT {columns} FROM {table}{where} ORDER BY {ORDER[table]})")


def control_sql() -> str:
    """The SELECT of control totals: the data version, the region's facts, and each table's rows, the summed
    length of its ids and its highest id. It returns totals only."""
    parts = [f"{_NOW} AS at", f"{_VERSION} AS v"]
    parts += [f"(SELECT value FROM meta WHERE key = '{key}') AS meta_{key}" for key in META_KEYS]
    for table in COLUMNS:
        key = KEY[table]
        parts += [f"(SELECT count(*) FROM {table}) AS {table}_rows",
                  f"(SELECT coalesce(sum(length({key})), 0) FROM {table}) AS {table}_id_len"]
        if table in PAGE:
            parts.append(f"(SELECT coalesce(max({key}), -1) FROM {table}) AS {table}_max")
    parts.append("(SELECT count(*) FROM removal_request) AS removal_requests")
    return "SELECT " + ", ".join(parts)


def _iso(day: str) -> date:
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("a day is written yyyy-mm-dd")
    return date.fromisoformat(day)


def far_enough(draw_day: str) -> str:
    """The earliest last day a listing may have to be drawn on this day: AHEAD_DAYS days on."""
    return (_iso(draw_day) + timedelta(days=AHEAD_DAYS)).isoformat()


def count_sql(draw_day: str) -> str:
    """The SELECT by which the database itself counts who can be drawn on a day: the totals of totals(), to set
    beside the count made from the saved results."""
    last = ("max(coalesce((SELECT max(substr(day, 1, 10)) FROM occurrence WHERE listing_id = listing.id), "
            "substr(starts_on, 1, 10), ''), coalesce(substr(ends_on, 1, 10), ''))")
    frame = (f"SELECT id, venue_id FROM listing WHERE substr(first_seen, 1, 10) >= '{NEW_FROM}' "
             f"AND status = 'live' AND (hidden_at IS NULL OR hidden_at = '') AND {last} >= '{far_enough(draw_day)}'")
    by_venue = f"SELECT venue_id, count(*) AS n FROM ({frame}) WHERE venue_id IS NOT NULL GROUP BY venue_id"
    loose = f"(SELECT count(*) FROM ({frame}) WHERE venue_id IS NULL)"
    return (f"SELECT (SELECT count(*) FROM ({frame})) AS can_be_drawn, "
            f"(SELECT count(*) FROM ({by_venue})) AS venues, "
            f"(SELECT coalesce(sum(min(n, {PER_VENUE})), 0) FROM ({by_venue})) + {loose} "
            "AS with_at_most_two_a_venue, "
            f"(SELECT coalesce(max(n), 0) FROM ({by_venue})) AS largest_venue, "
            f"{loose} AS without_a_venue, {_VERSION} AS v, {_NOW} AS at")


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
