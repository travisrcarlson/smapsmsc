"""The evidence table: for every build listing, what its own saved page shows of it.

One row a listing. A row says where the read of the listing's page ended, and then, from the saved page alone,
whether the page shows the listing's title, its days, its start time, its venue and its lowest price: in the
page's text, in its schema.org data and in its <time> marks. The finders are those of intake/match.py.

Four rules hold for every row.
- No column holds page text, a title, an address or a link: a column is a number, True or False, or one of a
  fixed list of words. The table can therefore be committed, and everything after it runs from the table alone.
- A fact that cannot be judged is missing, never False: the page was not read, the listing has no such value, or
  the page carries no schema.org event or <time> mark to judge by.
- On a page of under 500 characters a value that is found counts, and one that is not found is missing: so short
  a page does not show that a value is absent.
- Only a day still to come when the page was read is looked for. A page drops the days that have passed, so the
  listing's days before the read's day are left out, and its next day stands where its start day would. A
  listing whose last day had passed is over (`ended`): its page is often gone or changed, and it has no day to
  look for. Neither has a run that began before the read with no day listed.

    python -m intake.evidence [--pages DIR] [--out DIR]

reads the saved pages (data/pages/ unless --pages names another folder) and writes evidence.csv and meta.json
(to data/evidence/<snapshot day>/ unless --out names another folder). It prints counts only.
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

import intake
from intake import match
from intake.guard import FinalTestLocked, refuse_final
from intake.read_direct import plain_address
from intake.read_summary import reads_table
from intake.snapshot import load_links, load_listings, load_occurrences, load_venues, snapshot_meta
from intake.store import FINAL, PageStore

THIN = 500                       # characters of page text; under this a page says too little to show absence
COLUMNS = ["listing_id", "outcome", "via", "shared_by", "ended_elsewhere", "chars", "thin", "ended",
           "days_listed", "days_coming", "days_found", "days_any", "title_whole", "title_words", "title_head",
           "day_text", "day_form", "day_schema", "day_mark", "day_any", "end_day_text",
           "time_text", "time_schema", "time_mark", "time_any", "schema_hour_off",
           "venue_name", "venue_street", "venue_town", "price_text", "price_schema", "schema_event", "schema_name"]
ABOUT_THE_READ = ["listing_id", "outcome", "via", "shared_by", "days_listed"]
PAGE_FACTS = [c for c in COLUMNS if c not in ABOUT_THE_READ]             # missing when the page cannot be judged
FOUND = ["title_whole", "day_text", "day_schema", "day_mark", "day_any", "end_day_text", "time_text", "time_schema",
         "time_mark", "time_any", "venue_name", "venue_street", "venue_town", "price_text", "price_schema"]
TEXT_VALUES = {"outcome": [*FINAL, "error", "not_read", "none"], "via": ["direct", "firecrawl"],
               "day_form": ["words", "digits", "iso"]}
TRUE_FALSE = ["ended_elsewhere", "thin", "ended", "schema_hour_off", "schema_event", *FOUND]
NUMBERS = [c for c in COLUMNS if c not in TRUE_FALSE and c not in TEXT_VALUES and c != "listing_id"]


def is_missing(value) -> bool:
    """True for nothing, NaN and a missing date."""
    return value is None or (not isinstance(value, (str, list, dict)) and pd.isna(value))


def iso_day(value) -> str | None:
    """A day as yyyy-mm-dd, from a date, a pandas timestamp or text; nothing for a missing value."""
    if is_missing(value):
        return None
    return value[:10] if isinstance(value, str) else value.strftime("%Y-%m-%d")


def _street(address) -> str | None:
    """The street's name in an address, without the house number and what follows it."""
    if is_missing(address):
        return None
    name = re.split(r"\s+\d", str(address).split(",")[0], maxsplit=1)[0].strip()
    return name if len(match.norm(name)) >= 4 else None


def _minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def _in_text(wanted, page: str) -> bool | None:
    plain = match.norm(None if is_missing(wanted) else wanted)
    return (plain in page) if plain else None


def _any(*found) -> bool:
    return any(f is True for f in found)


def evidence_row(listing: dict, days: list[str], venue: dict | None, record: dict | None, read: dict | None,
                 shared_by: int) -> dict:
    """One row of the table.

    Takes a listing (a row of the cleaned listings as a dictionary), its listed days as yyyy-mm-dd, its venue
    (name, address, town) or nothing, the saved record of its page or nothing, how the read of that page ended
    (outcome and via) or nothing when the listing has no link, and the number of build listings on that link.
    Gives a dictionary with the table's columns in order. The page is judged only when it was read and kept."""
    outcome = read["outcome"] if read else "none"
    start, end = iso_day(listing.get("starts_on")), iso_day(listing.get("ends_on"))
    listed = sorted(set(days)) or ([start] if start else [])
    row = dict.fromkeys(COLUMNS)
    row.update(listing_id=str(listing["id"]), outcome=outcome, via=read.get("via") if read else None,
               shared_by=int(shared_by), days_listed=len(listed))
    if outcome != "read" or record is None:
        return row

    text = record.get("text") or ""
    plain, page = match.visible(text), match.norm(match.visible(text))
    events, marks = match.schema_events(record.get("jsonld")), match.time_marks(text)
    meta = record.get("meta") or {}
    title = None if is_missing(listing.get("title")) else listing.get("title")
    time_of_day = None if is_missing(listing.get("start_time")) else listing.get("start_time")
    price = None if is_missing(listing.get("price_min")) else float(listing["price_min"])
    chars = int(record.get("chars") or len(text))
    row.update(chars=chars, thin=chars < THIN,
               ended_elsewhere=plain_address(record.get("final_url") or record["url"]) != plain_address(record["url"]))
    last, read_on = last_day(listing, days), (record.get("read_at") or "")[:10] or None
    if last and read_on:
        row["ended"] = last < read_on
    coming = [d for d in listed if not read_on or d >= read_on]         # a page drops the days that have passed
    look = coming[0] if coming else None                                # the listing's next day
    row["days_coming"] = len(coming)

    # the title
    row.update({f"title_{k}": v for k, v in match.title_evidence(title, plain, [meta.get("title"), meta.get("og:title")]).items()})
    names = [e["name"] for e in events if e["name"]]
    if title and names:
        row["schema_name"] = max(match.title_evidence(title, "", [n])["head"] for n in names)
    row["schema_event"] = bool(events)

    # the days
    def in_text(day: str) -> str | None:
        return match.find_day(plain, date.fromisoformat(day))

    def in_schema(day: str) -> bool:
        return any(e["start_day"] == day or (e["start_day"] and e["end_day"] and e["start_day"] <= day <= e["end_day"])
                   for e in events)

    marked = {day for day, _ in marks}
    declared = any(e["start_day"] for e in events)
    if coming:
        row["days_found"] = sum(in_text(d) is not None for d in coming)
        row["days_any"] = sum(in_text(d) is not None or in_schema(d) or d in marked for d in coming)
    if look:
        row["day_form"] = in_text(look)
        row["day_text"] = row["day_form"] is not None
        row["day_schema"] = in_schema(look) if declared else None
        row["day_mark"] = (look in marked) if marks else None
        row["day_any"] = _any(row["day_text"], row["day_schema"], row["day_mark"])
    if start and end and end != start and not (read_on and end < read_on):
        row["end_day_text"] = in_text(end) is not None

    # the start time
    if time_of_day:
        timed = [e for e in events if e["start_time"]]
        on_day = [e for e in timed if look and e["start_day"] == look]
        marked_times = [(d, t) for d, t in marks if t]
        marks_on_day = [t for d, t in marked_times if look and d == look]
        row["time_text"] = match.find_time(plain, time_of_day)
        if timed:
            row["time_schema"] = any(e["start_time"] == time_of_day for e in (on_day or timed))
        if marked_times:
            row["time_mark"] = time_of_day in (marks_on_day or [t for _, t in marked_times])
        row["time_any"] = _any(row["time_text"], row["time_schema"], row["time_mark"])
        if on_day:
            row["schema_hour_off"] = any(abs(_minutes(e["start_time"]) - _minutes(time_of_day)) == 60 for e in on_day)

    # the place and the price
    if venue:
        row.update(venue_name=_in_text(venue.get("name"), page), venue_street=_in_text(_street(venue.get("address")), page),
                   venue_town=_in_text(venue.get("town"), page))
    if price is not None:
        declared_prices = [p for e in events for p in e["prices"]]
        row["price_text"] = match.find_price(plain, price)
        if declared_prices:
            row["price_schema"] = any(abs(p - price) < 0.005 for p in declared_prices)

    if row["thin"]:                                  # so short a page does not show that a value is absent
        for column in FOUND:
            if row[column] is False:
                row[column] = None
    return row


def build_evidence(listings: pd.DataFrame, occurrences: pd.DataFrame, links: pd.DataFrame, venues: pd.DataFrame,
                   store: PageStore) -> pd.DataFrame:
    """The table for the build set: one row a listing, in the listings' order.

    Takes the cleaned listings, listed days, links and venues of the snapshot and the store of saved pages. A
    listing with several links is judged by the first whose page was read. None of the forty final-test listings
    may be among the rows, and the sealed store is refused."""
    refuse_final(listings["id"], "build_evidence")
    if store.sealed:
        raise FinalTestLocked("build_evidence: the sealed store of the final test is not for the evidence table")
    judged_by = chosen_pages(links, store)
    days_of: dict[str, list[str]] = {}
    for row in occurrences.to_dict("records"):
        if iso_day(row["day"]):
            days_of.setdefault(str(row["listing_id"]), []).append(iso_day(row["day"]))
    venue_of = {str(v["id"]): v for v in venues.to_dict("records")}
    rows = []
    for listing in listings.to_dict("records"):
        url, read, shared_by = judged_by.get(str(listing["id"]), (None, None, 0))
        rows.append(evidence_row(listing, days_of.get(str(listing["id"]), []), venue_of.get(str(listing.get("venue_id"))),
                                 saved_page(store, url, read), read, shared_by))
    return as_table(rows)


def last_day(listing: dict, days) -> str | None:
    """The last day a listing is on: the last of its listed days (its start day where none is listed), or its end
    day when that is later.

    Takes a listing and its listed days as ISO days; gives an ISO day, or nothing where the listing has no day. A
    listing is over when this day is before the day its page was read (by the read's UTC date)."""
    start, end = iso_day(listing.get("starts_on")), iso_day(listing.get("ends_on"))
    listed = sorted(set(days)) or ([start] if start else [])
    return max([d for d in (*listed, end) if d], default=None)


def chosen_pages(links: pd.DataFrame, store: PageStore) -> dict[str, tuple[str, dict, int]]:
    """For each listing that has a link: the link it is judged by, how the read of that page ended, and how many
    build listings share the link. A listing with several links is judged by the first whose page was read,
    else by its first link."""
    reads = reads_table(store, links)
    links_of: dict[str, list[tuple[str, dict]]] = {}
    for link, read in zip(links.to_dict("records"), reads.to_dict("records")):
        links_of.setdefault(str(link["listing_id"]), []).append((str(link["url"]), read))
    on_link = links.groupby("url")["listing_id"].nunique().to_dict()
    chosen = {}
    for listing_id, mine in links_of.items():
        url, read = next(((u, r) for u, r in mine if r["outcome"] == "read"), mine[0])
        chosen[listing_id] = (url, read, int(on_link.get(url, 0)))
    return chosen


def saved_page(store: PageStore, url: str | None, read: dict | None) -> dict | None:
    """The saved record of a page that was read and kept, else nothing."""
    return store.open(url) if url and read and read["outcome"] == "read" and store.has(url) else None


def as_table(rows: list[dict]) -> pd.DataFrame:
    """Rows as a table whose True, False and missing values stay what they are."""
    return pd.DataFrame({c: pd.Series([None if is_missing(r.get(c)) else r.get(c) for r in rows], dtype=object)
                         for c in COLUMNS}, columns=COLUMNS)


def write_csv(frame: pd.DataFrame, path: Path) -> str:
    """Writes a table as CSV with a byte-order mark and plain line ends; returns the file's sha256."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (chr(0xFEFF) + frame.to_csv(index=False, lineterminator="\n")).encode("utf-8")
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def write_evidence(frame: pd.DataFrame, out: Path, day: str | None = None, name: str = "evidence") -> dict:
    """Writes the table as <name>.csv, with a byte-order mark, and what it is as meta.json; returns the latter.

    Takes the table, the folder to write to and the snapshot's day (the latest snapshot's when not given). The
    same table gives the same bytes."""
    out = Path(out)
    digest = write_csv(frame, out / f"{name}.csv")
    outcomes = frame["outcome"].tolist()
    meta = {"table": name, "snapshot": day or snapshot_meta()["day"], "commit": _commit(), "rows": int(len(frame)),
            "read": int(sum(o == "read" for o in outcomes)), "columns": list(frame.columns),
            "sha256": digest}
    (out / ("meta.json" if name == "evidence" else f"{name}_meta.json")).write_text(
        json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
    return meta


def _commit() -> str | None:
    from intake.guard import _head_commit
    return _head_commit()


def read_evidence(path: Path) -> pd.DataFrame:
    """Reads a table written by write_evidence back: True, False and missing as they were, numbers as numbers."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig").astype(object)
    for column in table.columns:
        values = table[column].tolist()
        if column in TRUE_FALSE:
            table[column] = pd.Series([{"True": True, "False": False}.get(v) for v in values], dtype=object)
        elif column in NUMBERS:
            table[column] = pd.Series([float(v) if v != "" else None for v in values], dtype=object)
        else:
            table[column] = pd.Series([v if v != "" else None for v in values], dtype=object)
    return table


def summary(frame: pd.DataFrame) -> dict:
    """Counts for the command's printout: no row, title or address."""
    read = frame[frame["outcome"] == "read"]

    def share(column: str) -> str:
        judged = [v for v in read[column].tolist() if v is True or v is False]
        return f"{sum(v is True for v in judged)} of {len(judged)}"

    return {"rows": int(len(frame)), "read": int(len(read)),
            "by outcome": {o: int(n) for o, n in frame["outcome"].value_counts().sort_index().items()},
            "thin": int(sum(v is True for v in read["thin"].tolist())),
            "found": {c: share(c) for c in ("title_whole", "day_any", "time_any", "venue_name", "price_text")}}


def _count(value) -> int | None:
    return None if is_missing(value) else int(value)


def day_counts(frame: pd.DataFrame) -> dict:
    """Counts for the report: what the read pages show of the listings' days. No row, title or address.

    Takes the evidence table. Gives how many read listings were over and how many were still on; of those, how
    many have a day to look for; for these, the form in which the next day is found; and the pages on which none
    of the days still to come is found, by the kind of page (the kinds can overlap)."""
    rows = frame[frame["outcome"] == "read"].to_dict("records")
    over = [r for r in rows if r["ended"] is True]
    on = [r for r in rows if r["ended"] is not True]
    to_look = [r for r in on if (_count(r["days_coming"]) or 0) > 0]
    next_day = dict.fromkeys(("words", "digits", "iso", "in the page's data only", "not found", "page too short to say"), 0)
    for r in to_look:
        found = {True: "in the page's data only", False: "not found"}.get(r["day_any"], "page too short to say")
        next_day[r["day_form"] if r["day_form"] in ("words", "digits", "iso") else found] += 1
    none = [r for r in to_look if _count(r["days_any"]) == 0]
    kinds = {"page too short to say": lambda r: r["thin"] is True,
             "shared with other listings": lambda r: (_count(r["shared_by"]) or 0) > 1,
             "ended at another address": lambda r: r["ended_elsewhere"] is True}
    return {"read": len(rows),
            "over": {"listings": len(over), "ended at another address": sum(r["ended_elsewhere"] is True for r in over)},
            "still on": len(on), "no day to look for": len(on) - len(to_look), "a day to look for": len(to_look),
            "its next day": next_day,
            "none of its days to come found": {"listings": len(none), **{k: sum(map(test, none)) for k, test in kinds.items()},
                                               "none of these": sum(not any(test(r) for test in kinds.values()) for r in none)}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the evidence table from the saved pages.")
    ap.add_argument("--pages", type=Path, default=None, help="the folder of saved pages (default: data/pages/)")
    ap.add_argument("--out", type=Path, default=None, help="where to write (default: data/evidence/<snapshot day>/)")
    a = ap.parse_args(argv)
    day = snapshot_meta()["day"]
    store = PageStore(a.pages or intake.DATA / "pages")
    frame = build_evidence(load_listings(), load_occurrences(), load_links(), load_venues(), store)
    meta = write_evidence(frame, a.out or intake.DATA / "evidence" / day, day=day)
    print(json.dumps({**summary(frame), "days": day_counts(frame), "sha256": meta["sha256"][:16]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
