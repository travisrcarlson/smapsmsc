"""T1 with the agent, and way B beside it.

    python -m intake.t1 [--runs DIR] [--out DIR]    # DIR of the runs: data/local/agent/ unless given

Way A is the desk as built: the gate of coded rules and model, then the agent on what the gate sends on. The gate's
stage was counted on every planted copy in part 2 (t1_part2.json). The agent's stage is measured on a sample of the
copies that the gate sends on, and on all the doubtful listings as they are. Way B is the agent on every listing: it
is put together by weights from the same runs and from a sample of the rows that the gate passes.

Every sampled row has one outcome. A planted copy is held, mended (a fix that restores the true value), passed by the
agent or changed wrongly (any other fix); it is caught when it is held or mended. An unchanged listing is held,
passed or changed (any fix). A run that fell back is a hold. A row without a saved run, or whose last run ended on
an error of the API, is `not run` and is in no share.

Shares are put together with part 2's counts as weights, never with the samples' sizes. Runs of other samples, runs
made with more than one version of the agent, and rows of a final set are refused. Only counts are printed.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd

import intake
from intake import samples
from intake.agent import MAX_STEPS
from intake.evidence import is_missing, read_evidence
from intake.guard import refuse_final
from intake.model import share_of
from intake.snapshot import load_listings, snapshot_meta

DECIDING = ("day", "hour", "venue")
TOGETHER = "day, hour and venue"
COPY_OUTCOMES = ("held", "mended", "passed by the agent", "changed wrongly", "not run")
LISTING_OUTCOMES = ("held", "passed by the agent", "changed", "not run")
CAUGHT = ("held", "mended")
BAR_CAUGHT, BAR_SENT = 0.90, 0.10       # set by Travis's confirmation of part 4a, 2026-12-21, before any run
BATCHES = ("real", "t1", "wayb", "again")
Z = 1.959964


def _yes(value) -> bool:
    return value is True or value == "True"


def outcome(row: dict | None, kind: str) -> str:
    """The one outcome of a sampled row: takes its run (or nothing) and its kind."""
    if row is None or (not is_missing(row.get("error")) and str(row["error"])):
        return "not run"
    if row["verdict"] == "hold":
        return "held"
    if row["verdict"] == "pass":
        return "passed by the agent"
    if row["verdict"] == "fix":
        if kind == "unchanged":
            return "changed"
        return "mended" if _yes(row["restored"]) else "changed wrongly"
    raise ValueError("outcome: a run's verdict is pass, fix or hold")


def together(groups: list[tuple]) -> dict:
    """One share put together from groups of (weight, count, of), with a 95% interval.

    The share is the weighted mean of the groups' shares. For the interval each group's variance is taken at
    (count + 2) of (of + 4), so that a group in which all or none count still adds to it. Without a run in a group
    that has a weight, there is no share."""
    groups = [g for g in groups if g[0]]
    if not groups or any(n == 0 for _, _, n in groups):
        return {"share": None, "low": None, "high": None}
    whole = sum(w for w, _, _ in groups)
    middle = sum(w * k / n for w, k, n in groups) / whole
    spread = 0.0
    for w, k, n in groups:
        p = (k + 2) / (n + 4)
        spread += (w / whole) ** 2 * p * (1 - p) / (n + 4)
    half = Z * math.sqrt(spread)
    return {"share": round(middle, 4), "low": round(max(0.0, middle - half), 4), "high": round(min(1.0, middle + half), 4)}


def _times(part: dict, factor: float) -> dict:
    return {key: None if value is None else round(value * factor, 4) for key, value in part.items()}


def _outcomes(results: pd.DataFrame | None, kind: str) -> list[str]:
    return [] if results is None else [outcome(r, kind) for r in results.to_dict("records") if r["kind"] == kind]


def agent_stage(results: pd.DataFrame | None, kind: str) -> list:
    """How many of a kind's runs were caught (held or mended), as [count, of, share, low, high]."""
    done = [o for o in _outcomes(results, kind) if o != "not run"]
    return share_of(sum(o in CAUGHT for o in done), len(done))


def check_runs(runs: dict, drawn: dict) -> None:
    """Refuses runs of other samples, of several versions of the agent, of rows not drawn and of a final set."""
    versions = set()
    for name, batch in runs.items():
        results = batch["results"]
        refuse_final(results["listing_id"], "t1")
        if batch["info"].get("samples_sha256") != samples.SAMPLES_SHA256:
            raise ValueError(f"the runs of {name} were made on other samples")
        rows = [(str(i), kind) for i, kind in zip(results["listing_id"], results["kind"])]
        if set(rows) - {(str(i), kind) for i, kind in drawn["real" if name == "again" else name]}:
            raise ValueError(f"the runs of {name} hold a row that is not in the sample")
        if len(rows) != len(set(rows)):
            raise ValueError(f"the runs of {name} hold a row twice")
        versions |= set(results["inputs_sha"])
    if len(versions) > 1:
        raise ValueError("the runs carry more than one checksum of the agent's inputs")


def _results(runs: dict, name: str) -> pd.DataFrame | None:
    return runs[name]["results"] if name in runs else None


def _tally(results, kind: str, names: tuple, drawn_of: int) -> dict:
    found = _outcomes(results, kind)
    counted = {name: found.count(name) for name in names}
    counted["not run"] += drawn_of - len(found)
    return counted


def _gate(part2: dict) -> tuple[dict, list]:
    """Part 2's counts: for each kind [sent on, of], and the unchanged listings [sent on, of]."""
    check = part2["checks"][f"rules with the {'trees' if part2['kept'] == 'trees' else 'logistic model'}"]
    return {k: v[:2] for k, v in check["caught"].items()}, check["unchanged flagged"][:2]


def _mean_cost(results, kind: str) -> float | None:
    if results is None:
        return None
    costs = [float(r["cost_usd"] or 0) for r in results.to_dict("records") if r["kind"] == kind and outcome(r, kind) != "not run"]
    return sum(costs) / len(costs) if costs else None


def _apart(runs: dict, evidence: pd.DataFrame, rules: pd.DataFrame) -> dict:
    """What is counted beside the rows: [count, of] for each batch, or outcomes by group."""
    page = {str(r["listing_id"]): r for r in evidence.to_dict("records")}
    no_day = {str(i) for i, failed in zip(rules["listing_id"], rules["day_not_on_page"]) if _yes(failed)}
    done = {name: [r for r in runs[name]["results"].to_dict("records") if outcome(r, r["kind"]) != "not run"] for name in BATCHES if name in runs}
    copies = done.get("t1", [])

    def by_outcome(rows) -> dict:
        found = [outcome(r, r["kind"]) for r in rows]
        return {name: found.count(name) for name in COPY_OUTCOMES if name in found}

    def no_fix(row) -> bool:             # the coded check accepts no fix on such a page (intake/verdict.py)
        seen = page.get(str(row["listing_id"]), {})
        return seen.get("ended_elsewhere") is True or (seen.get("shared_by") or 0) > 1

    def own_price(row):
        return page.get(str(row["listing_id"]), {}).get("price_text") is True

    prices = [r for r in copies if r["kind"] == "price"]
    passes = {name: [r for r in rows if r["verdict"] == "pass"] for name, rows in done.items()}
    return {"runs at the limit of model calls": {n: [sum(int(r["model_calls"]) >= MAX_STEPS for r in rows), len(rows)] for n, rows in done.items()},
            "fallbacks": {n: [sum(_yes(r["fallback"]) for r in rows), len(rows)] for n, rows in done.items()},
            "passes not supported by quotes": {n: [sum(not _yes(r["supported"]) for r in rows), len(rows)] for n, rows in passes.items()},
            "copies of listings whose own day is not on the page": by_outcome(r for r in copies if str(r["listing_id"]) in no_day),
            "copies on a page where no fix is accepted": by_outcome(r for r in copies if no_fix(r)),
            "price copies, the listing's own price found on its page": by_outcome(r for r in prices if own_price(r)),
            "price copies, the listing's own price not found": by_outcome(r for r in prices if not own_price(r)),
            "the trials' three listings": {str(r["listing_id"]): outcome(r, "unchanged") for r in done.get("real", [])
                                           if str(r["listing_id"]) in samples.MENDED_ON}}


def _bar(limit: float, measured: float | None, least: bool) -> dict:
    met = None if measured is None else (measured >= limit if least else measured <= limit)
    return {"bar": f"at {'least' if least else 'most'} {limit}", "measured": measured, "met": met}


def t1_agent_rows(t1_part2: dict, runs: dict, drawn: dict, evidence: pd.DataFrame, rules: pd.DataFrame) -> dict:
    """T1's rows for way A. Takes part 2's counts, each batch's {results, info}, the draw, the evidence table and the
    table of coded rules for the listings as they are."""
    check_runs(runs, drawn)
    copies, real = _results(runs, "t1"), _results(runs, "real")
    gate, (doubtful, listings) = _gate(t1_part2)
    stage = {kind: agent_stage(copies, kind) for kind in samples.T1_COPIES}
    tallies = {kind: _tally(copies, kind, COPY_OUTCOMES, sum(k == kind for _, k in drawn["t1"])) for kind in samples.T1_COPIES}
    ran = {kind: sum(tallies[kind].values()) - tallies[kind]["not run"] for kind in tallies}
    desk = {}
    for kind, (_, _, middle, low, high) in stage.items():
        sent, of = gate[kind]
        desk[kind] = _times({"share": middle, "low": low, "high": high}, sent / of)
    three = together([(gate[k][0], stage[k][0], stage[k][1]) for k in DECIDING])
    desk[TOGETHER] = _times(three, sum(gate[k][0] for k in DECIDING) / sum(gate[k][1] for k in DECIDING))
    mended, wrong = (sum(t[name] for t in tallies.values()) for name in ("mended", "changed wrongly"))

    ours = {"passed at the gate": listings - doubtful, **_tally(real, "unchanged", LISTING_OUTCOMES, doubtful)}
    done = doubtful - ours["not run"]
    sent_after = round(ours["held"] / done * doubtful / listings, 4) if done else None
    mean = _mean_cost(real, "unchanged")
    return {"the gate": {**{k: share_of(*gate[k]) for k in samples.T1_COPIES}, TOGETHER: share_of(*gate[TOGETHER])},
            "the agent's stage": {**stage, TOGETHER: three}, "the whole desk": desk,
            "outcomes of the sampled copies": tallies,
            "passed by the agent": {k: share_of(tallies[k]["passed by the agent"], ran[k]) for k in tallies},
            "changed wrongly": {k: share_of(tallies[k]["changed wrongly"], ran[k]) for k in tallies},
            "fixes on copies that restore the true value": share_of(mended, mended + wrong),
            "unchanged": {"listings": ours,
                          "sent to a person in every hundred, before the agent": round(100 * doubtful / listings, 1),
                          "sent to a person in every hundred, after the agent": None if sent_after is None else round(100 * sent_after, 1)},
            "cost": {"runs in every hundred listings": round(100 * doubtful / listings, 1),
                     "USD in every hundred listings": None if mean is None else round(100 * mean * doubtful / listings, 6)},
            "the bars": {"planted day, hour and venue errors caught": _bar(BAR_CAUGHT, desk[TOGETHER]["share"], True),
                         "unchanged listings sent to a person": _bar(BAR_SENT, sent_after, False)},
            "counted apart": _apart(runs, evidence, rules)}


def way_b_rows(t1_part2: dict, runs: dict, drawn: dict) -> dict:
    """The agent on every listing, put together by weights: `t1` and `real` stand for the rows that the gate sends
    on, `wayb` for those that it passes. Title and price errors that the gate missed were not sampled."""
    check_runs(runs, drawn)
    copies, real, passed = (_results(runs, name) for name in ("t1", "real", "wayb"))
    gate, (doubtful, listings) = _gate(t1_part2)

    def groups(kind: str) -> list:
        sent, of = gate[kind]
        return [(sent, *agent_stage(copies, kind)[:2]), (of - sent, *agent_stage(passed, kind)[:2])]

    def listing_share(name: str) -> dict:
        parts = []
        for weight, results in ((doubtful, real), (listings - doubtful, passed)):
            done = [o for o in _outcomes(results, "unchanged") if o != "not run"]
            parts.append((weight, done.count(name), len(done)))
        return together(parts)

    on, off = _mean_cost(real, "unchanged"), _mean_cost(passed, "unchanged")
    saved = None if off is None else round(100 * off * (listings - doubtful) / listings, 6)
    return {"caught": {**{k: together(groups(k)) for k in DECIDING}, TOGETHER: together([g for k in DECIDING for g in groups(k)])},
            "rows that the gate passes": {**{k: agent_stage(passed, k) for k in DECIDING}, "unchanged held": agent_stage(passed, "unchanged")},
            "unchanged held": listing_share("held"), "unchanged changed": listing_share("changed"),
            "cost": {"runs in every hundred listings": 100.0,
                     "USD in every hundred listings": None if None in (on, off) else round(100 * (on * doubtful + off * (listings - doubtful)) / listings, 6),
                     "runs that the gate saves": round(100 * (listings - doubtful) / listings, 1), "USD that the gate saves": saved}}


def again_rows(first: pd.DataFrame, second: pd.DataFrame) -> dict:
    """On how many listings two runs gave the same verdict, and the same verdict, field and value."""
    def answers(results) -> dict:
        return {str(r["listing_id"]): (r["verdict"], *(("", "") if r["verdict"] != "fix" else (r["field"], r["value"])))
                for r in results.to_dict("records") if outcome(r, r["kind"]) != "not run"}

    a, b = answers(first), answers(second)
    both = sorted(a.keys() & b.keys())
    return {"listings run twice": len(both), "same verdict": share_of(sum(a[i][0] == b[i][0] for i in both), len(both)),
            "same verdict, field and value": share_of(sum(a[i] == b[i] for i in both), len(both))}


def filled_prices(results: pd.DataFrame | None, listings: pd.DataFrame) -> list:
    """Of the changes to listings as they are: how many gave a price where the map has none, as [count, of]."""
    empty = lambda value: is_missing(value) or value == ""
    bare = {str(r["id"]) for r in listings.to_dict("records") if all(empty(r[c]) for c in ("price_min", "price_max", "price_text"))}
    changed = [] if results is None else [r for r in results.to_dict("records") if r["kind"] == "unchanged" and outcome(r, "unchanged") == "changed"]
    return [sum(r["field"] == "price" and str(r["listing_id"]) in bare for r in changed), len(changed)]


# ---- the report

def _cell(count: list) -> str:
    k, n, middle, low, high = count
    return "not run" if not n else f"{k} of {n} ({100 * middle:.0f}%; {100 * low:.0f} to {100 * high:.0f})"


def _put(part: dict) -> str:
    return "not run" if part["share"] is None else f"{100 * part['share']:.0f}% ({100 * part['low']:.0f} to {100 * part['high']:.0f})"


def _usd(value) -> str:
    return "not run" if value is None else f"USD {value:.4f}"


def write_report(t1: dict, path: Path) -> None:
    """T1's rows as a Markdown report: counts only."""
    a, b, kinds = t1["way A"], t1["way B"], list(samples.T1_COPIES)
    ran, stage, fixes = t1["rows run"], a["the agent's stage"], a["fixes on copies that restore the true value"]
    lines = ["# T1, part 4: the whole check, and the agent on every listing", "",
             "Runs: " + ", ".join(f"`{name}` {k} of {n}" for name, (k, n) in ran.items()) + ". A row that was not run is in "
             "no share. In brackets: the 95% interval.", "",
             "## The bars", "", "Set before the runs. The first was known then to be out of reach: the gate sends on "
             f"{_cell(a['the gate'][TOGETHER])} of the planted day, hour and venue errors, and the agent sees no others.", "",
             "| Bar | Asked | Measured | |", "|---|---|---|---|"]
    for name, bar in a["the bars"].items():
        measured = "not run" if bar["measured"] is None else f"{100 * bar['measured']:.1f}%"
        met = "not run" if bar["met"] is None else "**met**" if bar["met"] else "**not met**"
        lines.append(f"| {name[0].upper() + name[1:]} | {bar['bar'].replace('0.9', '90%').replace('0.1', '10%')} | {measured} | {met} |")
    lines += ["", "## Way A: the desk as built", "",
              "| Planted error | The gate sends on | The agent catches of those sampled | The whole desk catches | The agent passes | Changed wrongly |",
              "|---|---|---|---|---|---|"]
    for kind in kinds:
        lines.append(f"| {kind} | {_cell(a['the gate'][kind])} | {_cell(stage[kind])} | "
                     f"{_put(a['the whole desk'][kind])} | {_cell(a['passed by the agent'][kind])} | {_cell(a['changed wrongly'][kind])} |")
    lines += [f"| {TOGETHER} | {_cell(a['the gate'][TOGETHER])} | {_put(stage[TOGETHER])} | "
              f"{_put(a['the whole desk'][TOGETHER])} | | |", "",
              "Caught is held or mended. The gate's stage was counted on every copy, so the whole desk's interval is the agent's "
              "alone. Day, hour and venue together are weighted by the number of copies of each kind that the gate sends on.", "",
              f"Of the agent's fixes on copies, {_cell(fixes)} restore the true value." if fixes[1]
              else "The agent made no fix on a sampled copy.", "",
              "| Sampled copies | " + " | ".join(COPY_OUTCOMES) + " |", "|---|" + "---|" * len(COPY_OUTCOMES)]
    lines += [f"| {kind} | " + " | ".join(str(counted[name]) for name in COPY_OUTCOMES) + " |"
              for kind, counted in a["outcomes of the sampled copies"].items()]
    ours = a["unchanged"]
    after = ours["sent to a person in every hundred, after the agent"]
    lines += ["", "| Listings as they are | " + " | ".join(ours["listings"]) + " |", "|---|" + "---|" * len(ours["listings"]),
              f"| {sum(ours['listings'].values())} whose page was read and that were still on | "
              + " | ".join(str(n) for n in ours["listings"].values()) + " |", "",
              f"Sent to a person in every hundred listings: {ours['sent to a person in every hundred, before the agent']} before the "
              f"agent, {'not run' if after is None else after} after it. An unchanged listing is taken as right, so a hold on a listing with a "
              "real mistake counts here as one that was not needed.", "",
              "## Way B: the agent on every listing", "",
              "| | Way A | Way B |", "|---|---|---|"]
    lines += [f"| {kind[0].upper() + kind[1:]} errors caught | {_put(a['the whole desk'][kind])} | {_put(b['caught'][kind])} |" for kind in (*DECIDING, TOGETHER)]
    way_a_held = "not run" if after is None else f"{after}%"
    of_all = sum(ours["listings"].values())
    way_a_changed = "not run" if after is None else f"{100 * ours['listings']['changed'] / of_all:.1f}%"
    lines += [f"| Unchanged listings held | {way_a_held} | {_put(b['unchanged held'])} |",
              f"| Unchanged listings changed | {way_a_changed} | {_put(b['unchanged changed'])} |",
              f"| Agent runs in every hundred listings | {a['cost']['runs in every hundred listings']} | {b['cost']['runs in every hundred listings']} |",
              f"| Counted cost of every hundred listings | {_usd(a['cost']['USD in every hundred listings'])} | {_usd(b['cost']['USD in every hundred listings'])} |", "",
              f"In every hundred listings the gate saves {b['cost']['runs that the gate saves']} runs, {_usd(b['cost']['USD that the gate saves'])} as "
              "counted. Way B is put together by weights from two samples, and title and price errors that the gate missed were not "
              "sampled for it.", "",
              "A change to an unchanged listing is not always a wrong one. Of the changes to listings as they are, "
              + " and ".join("{} of {} in `{}`".format(*counted, name) for name, counted in t1["changes that filled in a price"].items())
              + " gave a price where the map has none.", ""]
    again = t1["again"]
    lines += ["## The same listings twice", ""]
    lines += ["Not run."] if again is None else [
        f"{again['listings run twice']} doubtful listings were run twice with nothing changed in between. Same verdict: "
        f"{_cell(again['same verdict'])}. Same verdict, field and value: {_cell(again['same verdict, field and value'])}."]
    lines += ["", "## Counted apart", "", "| | " + " | ".join(ran) + " |", "|---|" + "---|" * len(ran)]
    apart = a["counted apart"]
    for name in ("runs at the limit of model calls", "fallbacks", "passes not supported by quotes"):
        lines.append(f"| {name[0].upper() + name[1:]} | " + " | ".join("{} of {}".format(*apart[name][n]) if n in apart[name] else "not run" for n in ran) + " |")
    lines += ["", *[f"- {name[0].upper() + name[1:]}: " + (", ".join(f"{k} {v}" for k, v in counted.items()) or "no runs") + "."
                    for name, counted in apart.items() if name.startswith(("copies", "price", "the trials"))], "",
              "Rows of one venue are not independent of each other, so the intervals are somewhat too narrow. The agent was mended "
              "after a first trial with four listings in view; they are in no sample of copies, and three of them are among the "
              "doubtful listings as they are.", ""]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


# ---- the command

def load_runs(folder: Path) -> dict:
    """Each batch's rows and summary, as text, for the batches that have been run."""
    runs = {}
    for name in BATCHES:
        place = Path(folder) / name
        if (place / "results.csv").exists() and (place / "run_info.json").exists():
            runs[name] = {"results": pd.read_csv(place / "results.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig"),
                          "info": json.loads((place / "run_info.json").read_text(encoding="utf-8"))}
    return runs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T1's rows with the agent, and way B beside them.")
    ap.add_argument("--runs", type=Path, default=intake.DATA / "local" / "agent", help="the folder that holds the batches' folders")
    ap.add_argument("--out", type=Path, default=intake.DATA / "local", help="where to write t1_part4.json and t1_part4.md")
    a = ap.parse_args(argv)
    day, runs, drawn = snapshot_meta()["day"], load_runs(a.runs), samples.load_samples()
    part2 = json.loads((intake.DATA / "model" / day / "t1_part2.json").read_text(encoding="utf-8"))
    rules = pd.read_csv(intake.DATA / "evidence" / day / "rules.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    ran = {}
    for name in BATCHES:
        rows = runs[name]["results"].to_dict("records") if name in runs else []
        ran[name] = [sum(outcome(r, r["kind"]) != "not run" for r in rows), len(drawn["real" if name == "again" else name])]
    made = {"samples_sha256": samples.SAMPLES_SHA256,
            "inputs_sha": next((batch["info"].get("inputs_sha") for batch in runs.values()), None), "rows run": ran,
            "way A": t1_agent_rows(part2, runs, drawn, read_evidence(intake.DATA / "evidence" / day / "evidence.csv"), rules),
            "way B": way_b_rows(part2, runs, drawn),
            "changes that filled in a price": {name: filled_prices(_results(runs, name), load_listings()) for name in ("real", "wayb")},
            "again": again_rows(runs["real"]["results"], runs["again"]["results"]) if {"real", "again"} <= runs.keys() else None}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "t1_part4.json").write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_report(made, a.out / "t1_part4.md")
    print(json.dumps({"rows run": ran, "the bars": made["way A"]["the bars"], "written": "t1_part4.json and t1_part4.md"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
