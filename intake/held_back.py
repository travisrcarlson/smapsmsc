"""T6 for the check: which listings are sent to a person, by the venue's size and by the kind of source.

    python -m intake.held_back [--runs DIR] [--out DIR]    # DIR of the runs: data/local/agent/ unless given

A listing is sent to a person when it has no page that was read, or when the agent holds it. The rows are the build
listings that were still on when they were read for; one that was over is no row. A doubtful listing whose run is
missing, or ended on an error of the API, is counted as not run and is in no share.

One test was fixed before the runs: Fisher's exact test, two-sided, of small against medium venues on sent to a person
or not. It is made only when every doubtful listing was run. Only counts are printed.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd
from scipy.stats import fisher_exact

import intake
from intake import samples
from intake.agent_run import tables
from intake.cases import route
from intake.evidence import is_missing, read_evidence
from intake.guard import refuse_final
from intake.model import share_of
from intake.snapshot import load_links, load_listings, load_sources, load_venues, snapshot_meta
from intake.t1 import load_runs, outcome

SIZES = {"s": "small", "m": "medium", "l": "large"}     # the snapshot's size classes
SOURCES = {"hand": "by hand", "venue-site": "a venue's site", "listing-site": "a listing site"}


def sent_to_a_person(way: str, row: dict | None) -> bool | None:
    """Whether a listing that goes this way (intake.cases.route) is sent to a person; nothing when its run is missing."""
    if way == "over":
        raise ValueError("sent_to_a_person: a listing that was over is no row")
    if way != "agent":
        return way == "no_page"
    answer = outcome(row, "unchanged")
    return None if answer == "not run" else answer == "held"


def fisher(small: list, medium: list) -> dict:
    """Fisher's exact test, two-sided, on two groups of [sent, of]."""
    if not small[1] or not medium[1]:
        return {"small": small, "medium": medium, "p": None}
    table = [[k, n - k] for k, n in (small, medium)]
    return {"small": small, "medium": medium, "p": float(fisher_exact(table).pvalue)}


def _group(rows: list[dict]) -> dict:
    known = [r for r in rows if r["sent"] is not None]
    return {"listings": len(rows), "not run": len(rows) - len(known),
            "no page": share_of(sum(r["way"] == "no_page" for r in known), len(known)),
            "held by the agent": share_of(sum(r["way"] == "agent" and r["sent"] for r in known), len(known)),
            "sent to a person": share_of(sum(r["sent"] for r in known), len(known))}


def held_back(listings: pd.DataFrame, venues: pd.DataFrame, links: pd.DataFrame, sources: pd.DataFrame, evidence: pd.DataFrame,
              scores: pd.DataFrame, results: pd.DataFrame, model: str = "trees") -> dict:
    """T6's rows for the check. Takes the snapshot's tables, the evidence table, the held-out scores with the kept
    model's name, and the rows of the batch `real`."""
    refuse_final(listings["id"], "held_back")
    yes = lambda value: value is True or value == "True"
    size_of = dict(zip(venues["id"].astype(str), venues["size_class"]))
    kind_of = dict(zip(sources["id"].astype(str), sources["kind"]))
    source_of = {str(r["listing_id"]): str(r["source_id"]) for r in reversed(links.to_dict("records"))}     # the first link's
    page = {str(r["listing_id"]): r for r in evidence.to_dict("records")}
    score = {str(r["listing_id"]): r for r in scores.to_dict("records") if r["kind"] == "unchanged"}
    run = {str(r["listing_id"]): r for r in results.to_dict("records") if r["kind"] == "unchanged"}
    rows = []
    for listing in listings.to_dict("records"):
        listing_id = str(listing["id"])
        s = score.get(listing_id, {})
        way = route(page.get(listing_id), yes(s.get("rule_failed")), yes(s.get(f"flag_{model}")))
        if way == "over":
            continue
        size, kind = size_of.get(str(listing.get("venue_id"))), kind_of.get(source_of.get(listing_id))
        rows.append({"way": way, "sent": sent_to_a_person(way, run.get(listing_id)), "size": "no size" if is_missing(size) else SIZES[size],
                     "source": SOURCES.get(kind, "no source")})

    def by(key: str, names) -> dict:
        groups = {name: [r for r in rows if r[key] == name] for name in names}
        return {name: _group(group) for name, group in groups.items() if group}

    sizes = by("size", (*SIZES.values(), "no size"))
    everyone = _group(rows)
    pair = [sizes[name]["sent to a person"][:2] if name in sizes else [0, 0] for name in ("small", "medium")]
    test = fisher(*pair)
    if everyone["not run"]:
        test["p"] = None
    return {"listings still on": len(rows), "not run": everyone["not run"], "all": everyone, "by venue size": sizes,
            "by kind of source": by("source", (*SOURCES.values(), "no source")), "small against medium": test}


def write_report(t6: dict, path: Path) -> None:
    """T6's rows as a Markdown report: counts only."""
    def cell(count: list) -> str:
        k, n, share, low, high = count
        return "none" if not n else f"{k} of {n} ({100 * share:.0f}%; {100 * low:.0f} to {100 * high:.0f})"

    def lines_of(groups: dict) -> list[str]:
        return [f"| {name} | {g['listings']} | {cell(g['no page'])} | {cell(g['held by the agent'])} | {cell(g['sent to a person'])} |"
                for name, g in groups.items()]

    head = ["| | Listings | No page that was read | Held by the agent | Sent to a person |", "|---|---|---|---|---|"]
    test = t6["small against medium"]
    lines = ["# T6: who is sent to a person by the check", "",
             f"Rows: the {t6['listings still on']} build listings that were still on. {t6['not run']} doubtful listings were not run and "
             "are in no share. In brackets: the share, and its Wilson 95% interval.", "",
             "## By the venue's size", "", *head, *lines_of(t6["by venue size"]), *lines_of({"all": t6["all"]}), "",
             "## By the kind of source", "", *head, *lines_of(t6["by kind of source"]), "",
             "## Small against medium venues", "",
             "Fisher's exact test, two-sided, on sent to a person or not; fixed before the runs. "
             + ("It was not made, because not every doubtful listing was run." if test["p"] is None else
                f"Small {test['small'][0]} of {test['small'][1]}, medium {test['medium'][0]} of {test['medium'][1]}: "
                + ("p below 0.0001." if test["p"] < 0.0001 else f"p = {test['p']:.4f}.")), "",
             "The share with no page was known before the runs; the agent's holds were not. Rows of one venue are not independent of "
             "each other, so the intervals are somewhat too narrow and the p-value somewhat too small. The differences by kind of "
             "source are shown and not tested.", ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T6's rows for the check: who is sent to a person.")
    ap.add_argument("--runs", type=Path, default=intake.DATA / "local" / "agent", help="the folder that holds the batches' folders")
    ap.add_argument("--out", type=Path, default=intake.DATA / "local", help="where to write t6_check.json and t6_check.md")
    a = ap.parse_args(argv)
    real = load_runs(a.runs).get("real")
    if real is None:
        print("There are no runs of the doubtful listings yet: run python -m intake.agent_run --real first.")
        return 1
    if real["info"].get("samples_sha256") != samples.SAMPLES_SHA256:
        print("Nothing was counted: these runs were made on other samples.")
        return 1
    scores, _, _, kept, _ = tables()
    evidence = read_evidence(intake.DATA / "evidence" / snapshot_meta()["day"] / "evidence.csv")
    made = held_back(load_listings(), load_venues(), load_links(), load_sources(), evidence, scores, real["results"], model=kept)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "t6_check.json").write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_report(made, a.out / "t6_check.md")
    print(json.dumps({"listings still on": made["listings still on"], "not run": made["not run"],
                      "sent to a person": made["all"]["sent to a person"], "small against medium": made["small against medium"],
                      "written": "t6_check.json and t6_check.md"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
