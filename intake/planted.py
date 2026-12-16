"""Planted errors: copies of build listings with one thing changed.

The check has to be taught and tested on listings that are known to be wrong, and the build set has no such
list. So every build listing whose page was read is copied once for each kind of mistake that applies to it,
with exactly one thing changed, and the copy is read against the same saved page as its listing.

A listing that was over when its page was read (its last day before the read's day) is not copied: the desk
checks a listing when it is gathered, and the page of an event that is over is often gone or changed. For the
same reason a day error is drawn only among the sizes that leave the copy's last day on or after the read's day.

| Kind  | What changes                                          | Sizes                                              |
| day   | every listed day, and the start and end day with them | 1 or 7 days, earlier or later                      |
| hour  | the start time, and the end time with it              | 60 or 120 minutes earlier, 30 or 60 minutes later  |
| venue | the venue                                             | another venue of the same source, else any other   |
| title | the title                                             | another title of the same source, else any other   |
| price | the lowest price, and the highest with it             | 5.00 more, doubled, made free; free becomes 10.00  |

A moved hour stays in its day. A swapped venue has another name, and a swapped title is not similar to the
listing's own by the platform's rule. The sizes are drawn with numpy's default generator from one seed, over the
listing ids in order, so the same snapshot gives the same copies. 60 minutes earlier is the gatherer's mistake on
record (a venue's times read as UTC); the sizes for days and prices are Claude's picks, flagged in the plan.

    python -m intake.planted [--pages DIR] [--out DIR]

writes planted.csv (the copies' rows of evidence, with kind and size), planted_rules.csv (the copies against the
coded rules) and planted_record.json (seed and counts). No file holds a title or page text; it prints counts only.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import intake
from intake import checks
from intake.evidence import (COLUMNS, as_table, chosen_pages, evidence_row, is_missing, iso_day, last_day, saved_page,
                             write_csv)
from intake.guard import _head_commit, refuse_final
from intake.match import norm
from intake.merge import similar
from intake.snapshot import load_links, load_listings, load_occurrences, load_venues, snapshot_meta
from intake.store import PageStore

SEED = 20261217
KINDS = ["day", "hour", "venue", "title", "price"]
DAY_SIZES = [-7, -1, 1, 7]                       # days
HOUR_SIZES = [-120, -60, 30, 60]                 # minutes
PRICE_SIZES = ["+5", "x2", "to_free"]            # for a listing with a price; a free one becomes 10.00
COPY_COLUMNS = ["listing_id", "kind", "size", "title", "venue_id", "starts_on", "ends_on", "start_time", "end_time",
                "price_min", "price_max", "days"]


def _by_number(ids) -> list[str]:
    return sorted((str(i) for i in ids), key=lambda s: (len(s), s))


def _shift_day(value, days: int):
    return value if is_missing(value) else value + pd.Timedelta(days=days)


def _move(day: str, days: int) -> str:
    return (pd.Timestamp(day) + pd.Timedelta(days=days)).strftime("%Y-%m-%d")


def _shift_time(hhmm, minutes: int):
    if is_missing(hhmm):
        return hhmm
    total = (int(hhmm[:2]) * 60 + int(hhmm[3:5]) + minutes) % 1440
    return f"{total // 60:02d}:{total % 60:02d}"


def _pick(rng: np.random.Generator, options: list):
    return options[int(rng.integers(len(options)))]


def plant(listings: pd.DataFrame, occurrences: pd.DataFrame, venues: pd.DataFrame, links: pd.DataFrame,
          read_ids, seed: int = SEED, read_day: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """The copies, and a record of how they were drawn.

    Takes the cleaned listings, listed days, venues and links of the snapshot, the ids of the listings whose page
    was read, a seed and, for each such listing, the day its page was read (an ISO day). Gives one row a copy (the
    listing's id, the kind, the size drawn, and the listing's fields with one of them changed; `days` holds its
    listed days joined by '|'), in the order of the ids and of KINDS, and a record: the seed, the commit, the
    counts by kind and size, and how many listings were left out as over. Only listings in read_ids are copied,
    and none of the forty final-test listings may be among the rows. Where a read day is given, a listing whose
    last day is before it gets no copy, and its day error keeps the copy's last day on or after it."""
    refuse_final(listings["id"], "plant")
    rng = np.random.default_rng(seed)
    rows = {str(r["id"]): r for r in listings.to_dict("records")}
    days_of: dict[str, list[str]] = {}
    for r in occurrences.to_dict("records"):
        if iso_day(r["day"]):
            days_of.setdefault(str(r["listing_id"]), []).append(iso_day(r["day"]))
    source_of = {}
    for r in links.to_dict("records"):
        source_of.setdefault(str(r["listing_id"]), str(r["source_id"]))
    name_of = {str(v["id"]): norm(None if is_missing(v.get("name")) else v["name"]) for v in venues.to_dict("records")}
    of_source: dict[str, list[str]] = {}
    for listing_id in _by_number(rows):
        of_source.setdefault(source_of.get(listing_id), []).append(listing_id)
    used_venues = _by_number({str(r["venue_id"]) for r in rows.values() if not is_missing(r.get("venue_id"))})

    def other_venues(listing_id: str, pool: list[str]) -> list[str]:
        own = str(rows[listing_id]["venue_id"])
        return [v for v in pool if v != own and name_of.get(v) and name_of.get(v) != name_of.get(own)]

    def other_titles(listing_id: str, pool: list[str]) -> list[str]:
        own = rows[listing_id]["title"]
        titles = {str(rows[i]["title"]) for i in pool if i != listing_id and not is_missing(rows[i].get("title"))}
        return sorted(t for t in titles if not similar(t, own))

    copies, over = [], 0
    for listing_id in _by_number(set(rows) & {str(i) for i in read_ids}):
        row = rows[listing_id]
        days = sorted(set(days_of.get(listing_id, [])))
        read, last = (read_day or {}).get(listing_id), last_day(row, days)
        if read and last and last < read:
            over += 1
            continue
        same_source = [i for i in of_source.get(source_of.get(listing_id), []) if source_of.get(listing_id)]

        def copy(kind: str, size, **changed) -> None:
            base = {c: row.get(c) for c in COPY_COLUMNS[3:-1]}
            copies.append({"listing_id": listing_id, "kind": kind, "size": str(size), **base, "days": "|".join(days),
                           **changed})

        if not is_missing(row.get("starts_on")):
            step = _pick(rng, [s for s in DAY_SIZES if not (read and last) or _move(last, s) >= read])
            copy("day", step, starts_on=_shift_day(row["starts_on"], step), ends_on=_shift_day(row.get("ends_on"), step),
                 days="|".join(_move(d, step) for d in days))
        if not is_missing(row.get("start_time")):
            at = int(row["start_time"][:2]) * 60 + int(row["start_time"][3:5])
            step = _pick(rng, [s for s in HOUR_SIZES if 0 <= at + s < 1440])
            copy("hour", step, start_time=_shift_time(row["start_time"], step), end_time=_shift_time(row.get("end_time"), step))
        if not is_missing(row.get("venue_id")):
            near = other_venues(listing_id, _by_number({str(rows[i]["venue_id"]) for i in same_source
                                                        if not is_missing(rows[i].get("venue_id"))}))
            pool, size = (near, "same_source") if near else (other_venues(listing_id, used_venues), "random")
            if pool:
                copy("venue", size, venue_id=_pick(rng, pool))
        if not is_missing(row.get("title")):
            near = other_titles(listing_id, same_source)
            pool, size = (near, "same_source") if near else (other_titles(listing_id, _by_number(rows)), "random")
            if pool:
                copy("title", size, title=_pick(rng, pool))
        if not is_missing(row.get("price_min")):
            low, top = float(row["price_min"]), row.get("price_max")
            size = "free_to_10" if low == 0 else _pick(rng, PRICE_SIZES)
            change = {"+5": lambda p: p + 5.0, "x2": lambda p: p * 2.0, "to_free": lambda p: 0.0,
                      "free_to_10": lambda p: 10.0}[size]
            copy("price", size, price_min=change(low), price_max=top if is_missing(top) else change(float(top)))

    frame = pd.DataFrame({c: pd.Series([r[c] for r in copies], dtype=object) for c in COPY_COLUMNS}, columns=COPY_COLUMNS)
    by_kind = {kind: {} for kind in KINDS}
    for r in copies:
        by_kind[r["kind"]][r["size"]] = by_kind[r["kind"]].get(r["size"], 0) + 1
    record = {"seed": int(seed), "commit": _head_commit(), "listings": len({r["listing_id"] for r in copies}),
              "copies": len(copies), "over": over, "by_kind": {k: dict(sorted(v.items())) for k, v in by_kind.items()}}
    return frame, record


def planted_evidence(copies: pd.DataFrame, links: pd.DataFrame, venues: pd.DataFrame, store: PageStore) -> pd.DataFrame:
    """The copies' rows of evidence: each copy read against its own listing's saved page.

    Takes the copies, the snapshot's links and venues and the store of saved pages. Gives the evidence table's
    columns for each copy, in the copies' order, with `kind` and `size` added."""
    refuse_final(copies["listing_id"], "planted_evidence")
    judged_by = chosen_pages(links, store)
    venue_of = {str(v["id"]): v for v in venues.to_dict("records")}
    pages: dict[str, dict | None] = {}
    rows = []
    for copy in copies.to_dict("records"):
        listing_id = str(copy["listing_id"])
        url, read, shared_by = judged_by.get(listing_id, (None, None, 0))
        if listing_id not in pages:
            pages[listing_id] = saved_page(store, url, read)
        listing = {**{c: copy[c] for c in COPY_COLUMNS[3:-1]}, "id": listing_id}
        days = [d for d in str(copy["days"] or "").split("|") if d]
        row = evidence_row(listing, days, venue_of.get(str(copy["venue_id"])), pages[listing_id], read, shared_by)
        rows.append({**row, "kind": copy["kind"], "size": copy["size"]})
    table = as_table(rows)
    table["kind"] = pd.Series([r["kind"] for r in rows], dtype=object)
    table["size"] = pd.Series([r["size"] for r in rows], dtype=object)
    return table[[*COLUMNS, "kind", "size"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Plant one error of each kind in every build listing whose page was read.")
    ap.add_argument("--pages", type=Path, default=None, help="the folder of saved pages (default: data/pages/)")
    ap.add_argument("--out", type=Path, default=None, help="where to write (default: data/evidence/<snapshot day>/)")
    a = ap.parse_args(argv)
    out = a.out or intake.DATA / "evidence" / snapshot_meta()["day"]
    store = PageStore(a.pages or intake.DATA / "pages")
    listings, links, venues = load_listings(), load_links(), load_venues()
    reads = {i: read for i, (_, read, _) in chosen_pages(links, store).items() if read["outcome"] == "read"}
    read_day = {i: str(read["read_at"])[:10] for i, read in reads.items() if not is_missing(read.get("read_at"))}
    copies, record = plant(listings, load_occurrences(), venues, links, set(reads), read_day=read_day)
    table = planted_evidence(copies, links, venues, store)
    rules = checks.copy_rules(copies, listings, venues, table)
    record["planted_sha256"] = write_csv(table, Path(out) / "planted.csv")
    record["rules_sha256"] = write_csv(rules, Path(out) / "planted_rules.csv")
    (Path(out) / "planted_record.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    caught = {kind: f"{int(sum(f is True for f, k in zip(rules['failed'], rules['kind']) if k == kind))} of "
                    f"{int(sum(k == kind for k in rules['kind']))}" for kind in KINDS}
    print(json.dumps({"listings": record["listings"], "over, not copied": record["over"], "copies": record["copies"],
                      "by_kind": record["by_kind"],
                      "failing a coded rule": caught}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
