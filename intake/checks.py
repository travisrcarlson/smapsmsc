"""The coded rules: what a listing fails before any model looks at it.

Four rules, each a plain test on the listing's own fields, on its row of the evidence table, or on the other
listings of the build set.

- no_start_day: the listing has no start day.
- end_before_start: its end day is before its start day. Times of day are not compared, so a show that ends
  after midnight passes.
- day_not_on_page: its page was read, says enough to judge by (500 characters or more), and shows none of the
  listed days: not in its text, not in its schema.org data and not in a <time> mark.
- double_disagrees: by the SMAPS platform's own rule it is the same event as another listing (venues within 250
  metres, overlapping days, similar titles; intake/merge.py is the platform's file), and the two differ in
  start day, start time or lowest price. Two values are compared only where both listings have one.

A listing that fails a rule is doubtful, and `why` names the rules it failed. The desk reports doubles; merging
them stays the gatherer's work. None of the forty final-test listings may reach a rule.

    python -m intake.checks [--evidence FILE] [--out DIR]

reads the evidence table (data/evidence/<snapshot day>/evidence.csv unless --evidence names another file) and
writes rules.csv beside it (or to --out). It needs no saved page, and prints counts only.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

import intake
from intake.evidence import is_missing, iso_day, read_evidence, write_csv
from intake.snapshot import load_listings, load_venues, snapshot_meta
from intake.guard import refuse_final
from intake.merge import SAME_EVENT_M, overlap, similar
from intake.place import dist

RULES = ["no_start_day", "end_before_start", "day_not_on_page", "double_disagrees"]


def _facts(row: dict) -> dict:
    """What the rules need of a listing or of a copy of one: its id, title, venue, days, start time and price."""
    start = iso_day(row.get("starts_on"))
    return {"id": str(row["id"] if "id" in row else row["listing_id"]),
            "title": None if is_missing(row.get("title")) else str(row["title"]),
            "venue": None if is_missing(row.get("venue_id")) else str(row["venue_id"]),
            "start": start, "end": iso_day(row.get("ends_on")) or start,
            "time": None if is_missing(row.get("start_time")) else str(row["start_time"]),
            "price": None if is_missing(row.get("price_min")) else float(row["price_min"])}


def _places(venues: pd.DataFrame) -> dict[str, tuple[float, float]]:
    """Each venue's place on the map, for the venues that have one."""
    return {str(v["id"]): (float(v["lat"]), float(v["lon"])) for v in venues.to_dict("records")
            if not is_missing(v.get("lat")) and not is_missing(v.get("lon"))}


class _Rule:
    """The platform's rule for the same event from two sources, with the distances between venues kept."""

    def __init__(self, venues: pd.DataFrame):
        self.places = _places(venues)
        self.metres: dict[tuple[str, str], float] = {}

    def same_event(self, a: dict, b: dict) -> float | None:
        """The metres between two listings' venues when the rule calls them one event, else nothing."""
        if not (a["start"] and b["start"] and a["title"] and b["title"]):
            return None
        at, bt = self.places.get(a["venue"]), self.places.get(b["venue"])
        if at is None or bt is None:
            return None
        pair = (a["venue"], b["venue"])
        if pair not in self.metres:
            self.metres[pair] = self.metres[pair[::-1]] = dist(at[0], at[1], bt[0], bt[1])
        if self.metres[pair] > SAME_EVENT_M or not overlap(a["start"], a["end"], b["start"], b["end"]):
            return None
        return self.metres[pair] if similar(a["title"], b["title"]) else None


def differences(a: dict, b: dict) -> list[str]:
    """In which of start day, start time and lowest price two listings differ, where both have a value."""
    out = ["day"] if a["start"] != b["start"] else []
    if a["time"] and b["time"] and a["time"] != b["time"]:
        out.append("time")
    if a["price"] is not None and b["price"] is not None and abs(a["price"] - b["price"]) >= 0.005:
        out.append("price")
    return out


def doubles(listings: pd.DataFrame, venues: pd.DataFrame) -> pd.DataFrame:
    """The pairs of build listings that the platform's rule calls one event.

    Takes the cleaned listings and the venues. Gives one row a pair, in the listings' order: the two ids (a, b),
    the metres between their venues, and `differs`: 'day', 'time' and 'price' where the two differ, joined by
    '; ', or an empty text when they agree."""
    refuse_final(listings["id"], "doubles")
    rule, facts = _Rule(venues), [_facts(row) for row in listings.to_dict("records")]
    rows = []
    for i, a in enumerate(facts):
        for b in facts[i + 1:]:
            metres = rule.same_event(a, b)
            if metres is not None:
                rows.append({"a": a["id"], "b": b["id"], "metres": metres, "differs": "; ".join(differences(a, b))})
    return pd.DataFrame(rows, columns=["a", "b", "metres", "differs"])


def _number(value) -> float | None:
    return None if is_missing(value) else float(value)


def page_shows_no_listed_day(evidence_row: dict | None) -> bool:
    """The rule day_not_on_page, on a row of the evidence table (or nothing, for a listing without a row)."""
    e = evidence_row or {}
    coming, found = _number(e.get("days_coming")), _number(e.get("days_any"))
    return e.get("outcome") == "read" and e.get("thin") is not True and bool(coming) and found == 0


def _by_number(ids) -> list[str]:
    return sorted(ids, key=lambda s: (len(s), s))


def _table(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series([r[c] for r in rows], dtype=object) for c in columns}, columns=columns)


def _verdict(fails: dict) -> dict:
    failed = [rule for rule in RULES if fails[rule]]
    return {**fails, "failed": bool(failed), "why": "; ".join(failed) or None}


def rules_table(listings: pd.DataFrame, evidence: pd.DataFrame, venues: pd.DataFrame) -> pd.DataFrame:
    """Every build listing against the four rules.

    Takes the cleaned listings, the evidence table and the venues. Gives one row a listing, in the listings'
    order: listing_id, True or False for each rule, `failed` (any rule), `why` (the failed rules' names, joined by
    '; ') and `double_of` (the ids of the listings it is the same event as, whether they agree or not)."""
    refuse_final(listings["id"], "rules_table")
    of, disagreeing = {}, set()
    for pair in doubles(listings, venues).to_dict("records"):
        of.setdefault(pair["a"], set()).add(pair["b"])
        of.setdefault(pair["b"], set()).add(pair["a"])
        if pair["differs"]:
            disagreeing.update((pair["a"], pair["b"]))
    page = {str(e["listing_id"]): e for e in evidence.to_dict("records")}
    rows = []
    for row in listings.to_dict("records"):
        f, end = _facts(row), iso_day(row.get("ends_on"))
        fails = {"no_start_day": f["start"] is None,
                 "end_before_start": bool(f["start"] and end and end < f["start"]),
                 "day_not_on_page": page_shows_no_listed_day(page.get(f["id"])),
                 "double_disagrees": f["id"] in disagreeing}
        rows.append({"listing_id": f["id"], **_verdict(fails),
                     "double_of": "; ".join(_by_number(of.get(f["id"], ()))) or None})
    return _table(rows, ["listing_id", *RULES, "failed", "why", "double_of"])


def copy_rules(copies: pd.DataFrame, listings: pd.DataFrame, venues: pd.DataFrame,
               planted_evidence: pd.DataFrame) -> pd.DataFrame:
    """Every planted copy against the four rules, as if it stood in the build set in its listing's place.

    Takes the copies (a listing's fields with one of them changed, and listing_id and kind), the cleaned listings,
    the venues and the copies' rows of evidence. A copy is compared with every build listing but its own. Gives
    one row a copy, in the copies' order: listing_id, kind, the four rules, `failed` and `why`."""
    refuse_final(listings["id"], "copy_rules")
    refuse_final(copies["listing_id"], "copy_rules")
    rule, build = _Rule(venues), [_facts(row) for row in listings.to_dict("records")]
    page = {(str(e["listing_id"]), e["kind"]): e for e in planted_evidence.to_dict("records")}
    rows = []
    for row in copies.to_dict("records"):
        f, end = _facts(row), iso_day(row.get("ends_on"))
        fails = {"no_start_day": f["start"] is None,
                 "end_before_start": bool(f["start"] and end and end < f["start"]),
                 "day_not_on_page": page_shows_no_listed_day(page.get((f["id"], row["kind"]))),
                 "double_disagrees": any(b["id"] != f["id"] and rule.same_event(f, b) is not None
                                         and differences(f, b) for b in build)}
        rows.append({"listing_id": f["id"], "kind": row["kind"], **_verdict(fails)})
    return _table(rows, ["listing_id", "kind", *RULES, "failed", "why"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check every build listing against the coded rules.")
    ap.add_argument("--evidence", type=Path, default=None, help="the evidence table (default: the snapshot day's)")
    ap.add_argument("--out", type=Path, default=None, help="where to write rules.csv (default: beside the evidence)")
    a = ap.parse_args(argv)
    source = a.evidence or intake.DATA / "evidence" / snapshot_meta()["day"] / "evidence.csv"
    table = rules_table(load_listings(), read_evidence(source), load_venues())
    digest = write_csv(table, (a.out or source.parent) / "rules.csv")
    counts = {rule: int(sum(v is True for v in table[rule].tolist())) for rule in [*RULES, "failed"]}
    doubled = int(sum(v is not None for v in table["double_of"].tolist()))
    print(json.dumps({"listings": int(len(table)), **counts, "in a double": doubled, "sha256": digest[:16]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
