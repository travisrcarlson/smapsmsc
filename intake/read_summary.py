"""What the reads came to: one row a link saying how its page was read, and counts for the report.

Nothing here carries a page's text, its title or its address. A row names the listing, the source and the page's
key, and the counts are counts. The sealed store of the forty final-test listings is summarised as totals by
outcome only: no row of it is made. Once a second forty is in place (intake/final_set.py), the report says which
forty each table is of, and keeps the totals of the first forty, retired, beside those of the second.

    python -m intake.read_summary [--pages DIR]

writes data/reads.csv and reports/read_summary.md and prints the totals. --pages names the folder that holds
pages/ and pages_final/ (data/ unless given), as for the readers: the logs can be read in another copy of the
repository, while the tables and the report are written in this one.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import intake
from intake.guard import FinalTestLocked, refuse_final
from intake.read_direct import Counts, csv_rows, is_calendar, link_rows
from intake.snapshot import load_links, load_listings, load_sources, load_venues
from intake.store import FINAL, PageStore, page_key, sealed_root

COLUMNS = ["listing_id", "source_id", "key", "via", "outcome", "status", "read_at", "bytes", "chars", "masked",
           "truncated", "ended_elsewhere_on_site", "attempts"]
OUTCOMES = [*FINAL, "error", "not_read"]
MEANS = {"read": "the page's text is kept", "unreadable": "the page came back, but a script draws its text",
         "gone": "the site answered 404 or 410", "blocked": "the site refused the reader",
         "robots": "the site's robots file closes the page", "moved": "the page ended on another site and was not kept",
         "not_html": "a PDF, a picture or another file", "error": "three tries failed",
         "not_read": "not asked for yet, or waiting for a next run"}


def _by_outcome(outcomes) -> dict[str, int]:
    """Counts by outcome in a fixed order, leaving out the outcomes that did not happen."""
    counted = Counts()
    for outcome in outcomes:
        counted[str(outcome)] += 1
    return {o: counted[o] for o in OUTCOMES if counted[o]}


def _log_facts(store: PageStore) -> tuple[dict, Counts]:
    """For each address: the newest log line that ended a try, and the number of requests made for it."""
    last, attempts = {}, Counts()
    for e in store.entries():
        if e.get("page", True) is False:
            continue
        if e.get("req"):
            attempts[e["url"]] += 1
        if e.get("outcome") in FINAL or e.get("outcome") == "error":
            last[e["url"]] = e
    return last, attempts


def reads_table(store: PageStore, links: pd.DataFrame) -> pd.DataFrame:
    """One row a link: how its page was read. No text, no title and no address."""
    if store.sealed:
        raise FinalTestLocked("reads_table: the sealed store is summarised as totals only")
    refuse_final(links["listing_id"], "reads_table")
    done = store.done()
    last, attempts = _log_facts(store)
    rows = []
    for row in links.to_dict("records"):
        url = str(row["url"])
        outcome = done.get(url, "not_read")
        e = last.get(url, {}) if outcome != "not_read" else {}
        rows.append({"listing_id": str(row["listing_id"]), "source_id": str(row["source_id"]), "key": page_key(url),
                     "via": e.get("via") or ("firecrawl" if is_calendar(url) else "direct"), "outcome": outcome,
                     "status": e.get("status"), "read_at": e.get("at"), "bytes": e.get("bytes"),
                     "chars": e.get("chars"), "masked": e.get("masked"), "truncated": bool(e.get("truncated")),
                     "ended_elsewhere_on_site": bool(e.get("elsewhere")), "attempts": attempts[url]})
    table = pd.DataFrame(rows, columns=COLUMNS)
    for column in ("status", "bytes", "chars", "masked", "attempts"):
        table[column] = pd.to_numeric(table[column], errors="coerce").astype("Int64")
    return table


def final_totals(store: PageStore, links) -> dict:
    """The sealed store's totals by outcome, from its read log alone: no row and no page is opened."""
    urls = [str(row["url"]) for row in link_rows(links)]
    done = store.done()
    return {"links": len(urls), "pages": len(set(urls)),
            "by_outcome": _by_outcome(done.get(u, "not_read") for u in set(urls))}


def read_days(store: PageStore) -> list[str]:
    """The first and the last day on which a page of a store was asked for or settled, from its log: two days, or
    none where the log holds no page."""
    days = sorted(str(e["at"])[:10] for e in store.entries() if e.get("at") and e.get("page", True) is not False)
    return [days[0], days[-1]] if days else []


def _split(frame: pd.DataFrame, by: str) -> dict:
    return {str(name): {"listings": int(len(group)), "readable": int((group["outcome"] == "read").sum())}
            for name, group in frame.groupby(by, sort=False)}


def summarise(reads: pd.DataFrame, listings: pd.DataFrame, venues: pd.DataFrame, sources: pd.DataFrame,
              as_of: str | None = None) -> dict:
    """Counts of pages and listings by outcome, reader, kind of source and venue size, and by whether a listing
    is still on on the day `as_of` (by default the day of the latest read)."""
    if as_of is None:
        stamps = pd.to_datetime(reads["read_at"].dropna(), utc=True)
        as_of = (stamps.max() if len(stamps) else datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    day = pd.Timestamp(as_of)

    pages = reads.drop_duplicates("key")
    by_reader = {str(via): _by_outcome(group["outcome"]) for via, group in pages.groupby("via", sort=True)}

    best = reads.assign(_not_read=reads["outcome"] != "read").sort_values("_not_read", kind="stable")
    best = best.drop_duplicates("listing_id")[["listing_id", "source_id", "outcome"]]
    per = listings[["id", "venue_id", "starts_on", "ends_on", "last_listed_day"]].merge(
        best, left_on="id", right_on="listing_id", how="left")
    per["outcome"] = per["outcome"].fillna("not_read")
    last_day = per[["starts_on", "ends_on", "last_listed_day"]].max(axis=1)
    per["state"] = "ended"
    per.loc[last_day >= day, "state"] = "still_on"
    per.loc[last_day.isna(), "state"] = "no_day"
    per["kind"] = per["source_id"].map(sources.set_index("id")["kind"]).fillna("unknown")
    per["size"] = per["venue_id"].map(venues.set_index("id")["size_class"]).fillna("unknown")
    states = _split(per, "state")
    empty = {"listings": 0, "readable": 0}

    return {
        "as_of": as_of,
        "pages": {"n": int(len(pages)), "by_outcome": _by_outcome(pages["outcome"]), "by_reader": by_reader},
        "listings": {"n": int(len(per)), "by_outcome": _by_outcome(per["outcome"]),
                     "readable": int((per["outcome"] == "read").sum()),
                     **{state: {"n": states.get(state, empty)["listings"],
                                "readable": states.get(state, empty)["readable"]}
                        for state in ("still_on", "ended", "no_day")}},
        "by_source_kind": _split(per, "kind"),
        "by_venue_size": _split(per, "size"),
    }


def _table(head: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return lines + ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows] + [""]


def write_summary(summary: dict, path: Path) -> None:
    """Writes the counts as a Markdown report. Counts only: no title, text or address is in a summary."""
    pages, listings, day = summary["pages"], summary["listings"], summary["as_of"]
    seen = [o for o in OUTCOMES if o in pages["by_outcome"] or o in listings["by_outcome"]]
    label = lambda outcome: outcome.replace("_", " ")
    out = ["# Read summary", "",
           f"What the readers got, counted on {day}. Written by `python -m intake.read_summary` from the read log; "
           "it holds counts only, and no page's text, title or address.", "",
           "## Pages and listings by outcome", ""]
    out += _table(["Outcome", "Pages", "Listings", "What it means"],
                  [[label(o), pages["by_outcome"].get(o, 0), listings["by_outcome"].get(o, 0), MEANS[o]] for o in seen]
                  + [["all", pages["n"], listings["n"], ""]])
    out += ["## Pages by reader", ""]
    out += _table(["Reader"] + [label(o) for o in seen] + ["all"],
                  [[reader] + [counts.get(o, 0) for o in seen] + [sum(counts.values())]
                   for reader, counts in pages["by_reader"].items()])
    out += ["## Listings with a readable page", ""]
    out += _table(["Listings", "All", "With a readable page"],
                  [[f"still on on {day}", listings["still_on"]["n"], listings["still_on"]["readable"]],
                   [f"ended before {day}", listings["ended"]["n"], listings["ended"]["readable"]],
                   ["no day given", listings["no_day"]["n"], listings["no_day"]["readable"]],
                   ["all", listings["n"], listings["readable"]]])
    for title, head, key in (("## Listings by kind of source", "Kind of source", "by_source_kind"),
                             ("## Listings by venue size", "Venue size", "by_venue_size")):
        out += [title, ""]
        out += _table([head, "Listings", "With a readable page"],
                      [[name, part["listings"], part["readable"]] for name, part in summary[key].items()])
    final, retired = summary.get("final_test"), summary.get("final_test_retired")
    if final and final.get("set") == 2:
        days = final.get("read_on") or []
        read = "" if not days else (f", read on {days[0]}" if days[0] == days[-1]
                                    else f", read from {days[0]} to {days[-1]}")
        drawn = f" They were drawn on {final['drawn_on']}." if final.get("drawn_on") else ""
        out += ["## The second forty of the final test (totals only)", "",
                f"{final['links']} links on {final['pages']} pages{read}.{drawn} "
                "Their pages stay sealed until the checker is frozen.", ""]
        out += _table(["Outcome", "Pages"], [[label(o), n] for o, n in final["by_outcome"].items()])
    elif final:
        out += ["## The forty final-test listings (totals only)", "",
                f"{final['links']} links on {final['pages']} pages. "
                "Their pages stay sealed until the checker is frozen.", ""]
        out += _table(["Outcome", "Pages"], [[label(o), n] for o, n in final["by_outcome"].items()])
    if retired:
        out += ["## The first forty, retired from the final test (totals only)", "",
                f"{retired['links']} links on {retired['pages']} pages. They are no longer this project's final test; "
                "their pages stay sealed.", ""]
        out += _table(["Outcome", "Pages"], [[label(o), n] for o, n in retired["by_outcome"].items()])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8", newline="\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Count how the reads ended; write data/reads.csv and the report.")
    ap.add_argument("--pages", type=Path, default=None,
                    help="the folder that holds pages/ and pages_final/ (default: data/)")
    a = ap.parse_args(argv)
    data = intake.DATA
    pages = a.pages if a.pages is not None else data
    table = reads_table(PageStore(pages / "pages"), load_links())
    data.mkdir(parents=True, exist_ok=True)
    table.to_csv(data / "reads.csv", index=False, encoding="utf-8", lineterminator="\n")
    summary = summarise(table, load_listings(), load_venues(), load_sources())
    final, first = data / "final_test", pages / "pages_final"
    sealed = sealed_root(pages, data)                   # the folder of the final set in place
    if sealed.exists():
        ids = json.loads((final / "ids.json").read_text(encoding="utf-8")) if (final / "ids.json").exists() else {}
        record = final / "draw_record.json"
        store = PageStore(sealed, sealed=True)
        summary["final_test"] = dict(
            final_totals(store, csv_rows(final / "links.csv")), set=ids.get("set", 1), read_on=read_days(store),
            drawn_on=json.loads(record.read_text(encoding="utf-8")).get("draw_day") if record.exists() else None)
        kept = final / "first" / "links.csv"            # the first forty's links, kept when a second set came
        if sealed != first and first.exists() and kept.exists():
            summary["final_test_retired"] = final_totals(PageStore(first, sealed=True), csv_rows(kept))
    write_summary(summary, intake.ROOT / "reports" / "read_summary.md")
    said = {"as_of": summary["as_of"], "pages": summary["pages"]["by_outcome"],
            "listings_readable": summary["listings"]["readable"], "final_test": summary.get("final_test")}
    if summary.get("final_test_retired"):
        said["final_test_retired"] = summary["final_test_retired"]
    print(json.dumps(said, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
