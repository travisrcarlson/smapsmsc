"""The cases: each doubtful listing put together with its own saved page, for the agent to check.

A listing goes one of four ways. One that was over when its page was read is left alone (`over`); one whose page
was not read has nothing to be checked against (`no_page`); one that fails a coded rule or that the kept model
flags goes to the agent (`agent`); every other listing passes (`pass`).

A case holds what the agent may know and what it may be asked about, and nothing else: the listing as the map
has it, why it is doubtful, the text of its own saved page as a reader sees it, the venue's other listings and
the listings that the platform's rule calls the same event. For a planted copy the case holds the copy, and
`truth` says which field was changed and what its true value is. `truth` is for scoring only: it is never put
in front of the agent.

The page's text is the visible text: the values of its <time> elements and its schema.org data are left out. A
quote is the page's own words as a reader sees them, and a time in a page's data can be written in another time
zone. None of the final-test listings may be among the cases, and the sealed store is refused.
"""
from dataclasses import dataclass

import pandas as pd

from intake import checks, match
from intake.evidence import chosen_pages, is_missing, iso_day, saved_page
from intake.guard import FinalTestLocked, refuse_final
from intake.planted import COPY_COLUMNS
from intake.read_direct import plain_address
from intake.store import PageStore

OTHERS_MAX = 20                  # of the venue's other listings in a case
PAGE_TITLE_MAX = 120             # characters of the page's own title in a case
TRUTH_FIELD = {"day": "day", "hour": "time", "price": "price", "venue": "place", "title": "title"}


@dataclass
class Case:
    listing_id: str
    kind: str                    # 'unchanged', or the kind of a planted copy
    listing: dict                # title, venue, address, town, days, start_time, end_time, price_min, price_max
    why: str                     # the failed rules' names and then 'model', joined by '; '; may be empty
    text: str                    # the saved page's visible text
    page_title: str
    read_on: str | None          # the day the page was read
    shared_by: int               # build listings on this page
    ended_elsewhere: bool        # the read ended at another address of the site
    others: list                 # the venue's other listings: title, day, time
    doubles: list                # the same event by the platform's rule: title, day, time, price, differs
    truth: dict | None = None    # a copy's changed field and its true value; never shown to the agent


def _flag(value) -> bool:
    return value is True or value == "True" or (not isinstance(value, str) and not is_missing(value) and bool(value))


def route(evidence_row: dict | None, rule_failed: bool, flagged: bool) -> str:
    """Which way a listing goes: 'over', 'no_page', 'agent' or 'pass'.

    Takes the listing's row of the evidence table (or nothing), whether a coded rule failed and whether the kept
    model flagged it."""
    e = evidence_row or {}
    if _flag(e.get("ended")):
        return "over"
    if e.get("outcome") != "read":
        return "no_page"
    return "agent" if (rule_failed or flagged) else "pass"


def doubtful(scores: pd.DataFrame, rules: pd.DataFrame, planted_rules: pd.DataFrame, model: str) -> pd.DataFrame:
    """The rows of the scores table that go to the agent.

    Takes the held-out scores (one row for each listing whose page was read and that was still on, and for each
    of its copies), the two tables of coded rules and the name of the kept model. Gives listing_id, kind and why
    for every row that failed a rule or that the model flagged, in the scores' order. `why` holds the failed
    rules' names and then 'model', joined by '; '."""
    refuse_final(scores["listing_id"], "doubtful")
    why_of = {(str(r["listing_id"]), "unchanged"): r.get("why") for r in rules.to_dict("records")}
    why_of.update({(str(r["listing_id"]), r["kind"]): r.get("why") for r in planted_rules.to_dict("records")})
    rows = []
    for r in scores.to_dict("records"):
        key, flagged = (str(r["listing_id"]), r["kind"]), _flag(r[f"flag_{model}"])
        if not (_flag(r["rule_failed"]) or flagged):
            continue
        named = why_of.get(key)
        failed = [] if is_missing(named) else [name for name in str(named).split("; ") if name]
        rows.append({"listing_id": key[0], "kind": key[1], "why": "; ".join(failed + (["model"] if flagged else []))})
    return pd.DataFrame({c: pd.Series([r[c] for r in rows], dtype=object) for c in ("listing_id", "kind", "why")},
                        columns=["listing_id", "kind", "why"])


def _text(value) -> str | None:
    return None if is_missing(value) else str(value)


def _number(value) -> float | None:
    return None if is_missing(value) else float(value)


def _coming(row: dict, days: list[str], read_on: str | None) -> list[str]:
    """A listing's days still to come when its page was read: its listed days, or its start day where none is
    listed, on or after the read's day."""
    start = iso_day(row.get("starts_on"))
    listed = sorted(set(days)) or ([start] if start else [])
    return [d for d in listed if not read_on or d >= read_on]


def build_cases(which: pd.DataFrame, listings: pd.DataFrame, occurrences: pd.DataFrame, venues: pd.DataFrame,
                links: pd.DataFrame, store: PageStore, copies: pd.DataFrame | None = None) -> list[Case]:
    """The cases for the rows of `which` (listing_id, kind, why), in their order.

    Takes the cleaned listings, listed days, venues and links of the snapshot, the store of saved pages and, for
    planted copies, the copies (intake.planted.plant). A row whose listing has no page that was read gives no
    case. A copy stands in its listing's place: its case holds the copy's fields, its venue's other listings and
    the listings that are the same event as the copy; `truth` holds the changed field and its true value."""
    refuse_final(which["listing_id"], "build_cases")
    refuse_final(listings["id"], "build_cases")
    if copies is not None:
        refuse_final(copies["listing_id"], "build_cases")
    if store.sealed:
        raise FinalTestLocked("build_cases: the sealed store of the final test is not for the agent's cases")
    judged_by = chosen_pages(links, store)
    rows = {str(r["id"]): r for r in listings.to_dict("records")}
    days_of: dict[str, list[str]] = {}
    for r in occurrences.to_dict("records"):
        if iso_day(r["day"]):
            days_of.setdefault(str(r["listing_id"]), []).append(iso_day(r["day"]))
    venue_of = {str(v["id"]): v for v in venues.to_dict("records")}
    copy_of = {} if copies is None else {(str(c["listing_id"]), c["kind"]): c for c in copies.to_dict("records")}
    rule, facts = checks._Rule(venues), {i: checks._facts(r) for i, r in rows.items()}
    at_venue: dict[str, list[str]] = {}
    for i, r in rows.items():
        if not is_missing(r.get("venue_id")):
            at_venue.setdefault(str(r["venue_id"]), []).append(i)

    out = []
    for w in which.to_dict("records"):
        listing_id, kind = str(w["listing_id"]), w["kind"]
        url, read, shared_by = judged_by.get(listing_id, (None, None, 0))
        record = saved_page(store, url, read) if listing_id in rows else None
        if record is None:
            continue
        true_row, true_days = rows[listing_id], days_of.get(listing_id, [])
        if kind == "unchanged":
            row, days = true_row, true_days
        else:
            copy = copy_of.get((listing_id, kind))
            if copy is None:
                raise ValueError(f"build_cases: no copy was given for the {kind} case of listing {listing_id}")
            row = {**{c: copy[c] for c in COPY_COLUMNS[3:-1]}, "id": listing_id}
            days = [d for d in str(copy["days"] or "").split("|") if d]
        read_on = (record.get("read_at") or "")[:10] or None
        venue = venue_of.get(str(row.get("venue_id")), {})
        listing = {"title": _text(row.get("title")), "venue": _text(venue.get("name")),
                   "address": _text(venue.get("address")), "town": _text(venue.get("town")),
                   "days": _coming(row, days, read_on), "start_time": _text(row.get("start_time")),
                   "end_time": _text(row.get("end_time")), "price_min": _number(row.get("price_min")),
                   "price_max": _number(row.get("price_max"))}

        others = []
        for other in at_venue.get(str(row.get("venue_id")), []):
            coming = _coming(rows[other], days_of.get(other, []), read_on)
            if other != listing_id and coming:
                others.append({"title": _text(rows[other].get("title")), "day": coming[0],
                               "time": _text(rows[other].get("start_time"))})
        others.sort(key=lambda o: (o["day"], o["time"] or "", o["title"] or ""))

        mine, same = checks._facts(row), []
        for other, theirs in facts.items():
            if other != listing_id and rule.same_event(mine, theirs) is not None:
                same.append({"title": theirs["title"], "day": theirs["start"], "time": theirs["time"],
                             "price": theirs["price"], "differs": checks.differences(mine, theirs)})

        truth = None
        if kind != "unchanged":
            true_venue = venue_of.get(str(true_row.get("venue_id")), {})
            value = {"day": (_coming(true_row, true_days, read_on) or [None])[0], "hour": _text(true_row.get("start_time")),
                     "price": _number(true_row.get("price_min")), "venue": _text(true_venue.get("name")),
                     "title": _text(true_row.get("title"))}[kind]
            truth = {"field": TRUTH_FIELD[kind], "value": value}
        meta = record.get("meta") or {}
        title = " ".join(str(meta.get("title") or meta.get("og:title") or "").split())[:PAGE_TITLE_MAX]
        out.append(Case(listing_id=listing_id, kind=kind, listing=listing, why=_text(w.get("why")) or "",
                        text=match.visible(record.get("text") or ""), page_title=title, read_on=read_on,
                        shared_by=int(shared_by),
                        ended_elsewhere=plain_address(record.get("final_url") or record["url"]) != plain_address(record["url"]),
                        others=others[:OTHERS_MAX], doubles=same, truth=truth))
    return out
