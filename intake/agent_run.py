"""The agent's runner: it runs a batch of cases, keeps finished runs, stops at a money limit and writes what may
be committed.

    python -m intake.agent_run --trial            # six cases: three doubtful listings and one planted day,
                                                  # hour and venue error. Needs OPENAI_API_KEY in the terminal
    python -m intake.agent_run --real             # the doubtful listings as they are
    python -m intake.agent_run --t1               # part 4a's sample of planted copies (intake/samples.py)
    python -m intake.agent_run --wayb             # part 4a's sample of rows that the gate passes
    python -m intake.agent_run --again            # the doubtful listings once more, beside their first runs
    python -m intake.agent_run --trial --standin  # the chosen cases with a scripted model: no key, nothing sent,
                                                  # nothing saved, counts only
    python -m intake.agent_run --show ID          # the shape of a saved run: never the text a tool returned

--pages DIR names the folder of saved pages (data/pages/ unless given), --cap-usd the batch's limit in dollars
(BATCHES unless given) and --folder where the runs are saved (data/local/agent/<batch>/ unless given).

A run's files stay on the computer that ran it, in a folder that git ignores: <listing id>_<kind>_result.json
(the run's row, the agent's note and its register) and <listing id>_<kind>_trace.jsonl. A trace holds what the
tools returned, which is page text, so it is never committed and never printed. After a batch three files are
written beside the runs, and these may be committed: results.csv (one row a run, without the note and with an
error's kind only), register.csv (one row a kept claim, its quote at most 120 characters) and run_info.json.

Before each run the batch stops when what the folder's runs have cost, plus what one more run can cost at most,
would pass the cap. A run saved with the same inputs and no error is kept and not paid for twice; a run that
ended on an error is run again; and a refusal by the API (a wrong key, no permission, an unknown model, a bad
request, no credit, a limit on spending reached) stops the batch. The command prints counts, verdicts, tokens and cost: no title, no page
text and no key. The key is read by OpenAI's library from the environment and is never read here.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import statistics
import sys
from pathlib import Path

import pandas as pd

import intake
from intake import agent, cases, samples
from intake import verdict as vd
from intake.evidence import chosen_pages, is_missing, write_csv
from intake.guard import _head_commit, refuse_final
from intake.planted import KINDS, plant
from intake.snapshot import load_links, load_listings, load_occurrences, load_venues, snapshot_meta
from intake.store import PageStore

WORST_RUN_USD = 0.06             # what one run can cost at the limits of intake/agent.py
CAP_USD = 0.50                   # the limit of the trial and of the doubtful listings
BATCHES = {"trial": CAP_USD, "real": CAP_USD, "t1": 1.50, "wayb": 0.75, "again": CAP_USD}   # each batch's limit in dollars
TRIAL = {"unchanged": 3, "day": 1, "hour": 1, "venue": 1}
FATAL_ERRORS = ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "BadRequestError")
# Error codes with which the API refuses every further call until something is changed at OpenAI: no credit, or a
# limit on spending reached (the organization's, the project's or the key's). From OpenAI's guide to spend limits
# as read on 2026-12-21; `insufficient_quota` is the code that the sixth project knew.
REFUSAL_CODES = ("insufficient_quota", "credit_balance_exhausted", "spend_limit_exceeded", "usage_limit_exceeded")
INPUT_FILES = [intake.ROOT / "intake" / name for name in ("cases.py", "verdict.py", "agent.py", "agent_run.py")]
RESULT_COLUMNS = ["listing_id", "kind", "why", "verdict", "field", "value", "reason", "supported", "fallback", "error",
                  "restored", "claims", "quote_failures", "vetoes", "tool_errors", "instructions", "model_calls",
                  "tool_calls", "input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens",
                  "reasoning_tokens", "cost_usd", "seconds", "model", "inputs_sha"]
REGISTER_COLUMNS = ["listing_id", "kind", "n", "field", "value", "quote", "agrees", "step"]
CLAIM_KEYS = ["n", "field", "value", "quote", "agrees", "step"]
STANDIN_NOTE = "Stand-in run: no model was asked."


def default_folder(name: str) -> Path:
    """Where a batch's runs are saved unless --folder says otherwise: a folder that git ignores."""
    return intake.DATA / "local" / "agent" / name


def inputs_sha() -> str:
    """One checksum over the prompt in use, the four modules, the model's name and the effort: a saved run is
    kept only while none of them has changed."""
    digest = hashlib.sha256(agent.SYSTEM_PROMPT.encode("utf-8"))
    for path in INPUT_FILES:
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode())
    digest.update(f"{agent.MODEL}|{agent.REASONING_EFFORT}".encode())
    return digest.hexdigest()[:12]


def _stem(case) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", f"{case.listing_id}_{case.kind}")


def result_row(case, session, usage: dict, stats: dict) -> dict:
    """A run's row. `restored` is filled for a copy that was answered with a fix: whether the fix gives the true
    value of the field that was changed."""
    final, restored = session.final, None
    if case.truth and final["verdict"] == "fix":
        true = case.truth.get("value")
        fixed = vd.parse_value(final["field"], final["value"])
        restored = bool(final["field"] == case.truth.get("field") and true is not None and fixed is not None
                        and vd._same(final["field"], fixed, true))
    return {"listing_id": case.listing_id, "kind": case.kind, "why": case.why, "verdict": final["verdict"],
            "field": final["field"], "value": final["value"], "reason": final["reason"],
            "supported": final["supported"], "fallback": final["fallback"], "error": stats["error"],
            "restored": restored, "claims": len(session.register), "quote_failures": len(session.quote_failures),
            "vetoes": len(session.vetoes), "tool_errors": len(session.tool_errors), "instructions": session.instructions,
            "model_calls": stats["model_calls"], "tool_calls": stats["tool_calls"],
            "input_tokens": usage["input_tokens"], "cached_tokens": usage["cached_tokens"],
            "cache_write_tokens": usage["cache_write_tokens"], "output_tokens": usage["output_tokens"],
            "reasoning_tokens": usage["reasoning_tokens"], "cost_usd": agent.run_cost(usage), "seconds": stats["seconds"],
            "model": agent.MODEL, "inputs_sha": inputs_sha()}


def save_run(folder: Path, case, session, trace: list[dict], row: dict) -> None:
    """Writes a run's trace and its result into the batch's folder, and its cost into the folder's ledger."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    now = agent.utc_now()
    with open(folder / f"{_stem(case)}_trace.jsonl", "w", encoding="utf-8", newline="\n") as file:
        for event in trace:
            file.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    result = {**row, "saved": now, "note": session.final["note"],
              "register": [{key: item[key] for key in CLAIM_KEYS} for item in session.register]}
    (folder / f"{_stem(case)}_result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                                                       encoding="utf-8", newline="\n")
    with open(folder / "costs.jsonl", "a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps({"listing_id": case.listing_id, "kind": case.kind, "cost_usd": row["cost_usd"] or 0.0,
                               "time": now}) + "\n")


def load_saved_row(folder: Path, case, sha: str) -> dict | None:
    """A run saved earlier with the same inputs and no error, or nothing."""
    path = Path(folder) / f"{_stem(case)}_result.json"
    if not path.exists():
        return None
    row = json.loads(path.read_text(encoding="utf-8"))
    if row.get("error") or row.get("model") != agent.MODEL or row.get("inputs_sha") != sha:
        return None
    return row


def spent(folder: Path) -> float:
    """What the folder's runs have cost, runs that were made again included: the sum of its ledger."""
    path = Path(folder) / "costs.jsonl"
    if not path.exists():
        return 0.0
    return sum(float(json.loads(line).get("cost_usd") or 0.0) for line in path.read_text(encoding="utf-8").splitlines()
               if line.strip())


def _table(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series([r.get(c) for r in rows], dtype=object) for c in columns}, columns=columns)


def refused(error: str) -> bool:
    """True when the API refused the request, so that a further run would be refused too."""
    return bool(error) and (error.startswith(FATAL_ERRORS) or any(code in error for code in REFUSAL_CODES))


def run_batch(cases_: list, client, folder: Path, cap_usd: float, log=print) -> pd.DataFrame:
    """Runs the cases in order and returns their rows. None of the final-test listings may be among them."""
    refuse_final([case.listing_id for case in cases_], "run_batch")
    folder, sha, rows = Path(folder), inputs_sha(), []
    for case in cases_:
        name = f"{case.listing_id} {case.kind}"
        saved = load_saved_row(folder, case, sha)
        if saved is not None:
            rows.append(saved)
            log(f"{name}: saved earlier with the same inputs, so not run again")
            continue
        so_far = spent(folder)
        if so_far + WORST_RUN_USD > cap_usd + 1e-9:
            log(f"Stopped before {name}: USD {so_far:.4f} is spent, and one more run could pass the cap of "
                f"USD {cap_usd:.2f}.")
            break
        session, trace, usage, stats = agent.run_agent(case, client)
        row = result_row(case, session, usage, stats)
        save_run(folder, case, session, trace, row)
        rows.append(row)
        answer = " ".join(str(part) for part in (row["verdict"], row["field"], row["value"]) if part)
        cost = f"${row['cost_usd']:.4f}" if row["cost_usd"] is not None else "cost unknown"
        log(f"{name}: {answer}{' (fallback)' if row['fallback'] else ''}  model calls {row['model_calls']}  "
            f"tool calls {row['tool_calls']}  vetoes {row['vetoes']}  tokens {row['input_tokens']} in, "
            f"{row['output_tokens']} out  {cost}  {row['seconds']} s" + (f"  ERROR {row['error'][:200]}" if row["error"] else ""))
        if refused(row["error"]):
            log("Stopped: the API refused the request. Check the key, the account's credit, its limits on spending "
                "and the model's name.")
            break
    return _table(rows, RESULT_COLUMNS)


def _order(row: dict) -> tuple:
    kinds = ["unchanged", *KINDS]
    listing_id = str(row.get("listing_id"))
    return len(listing_id), listing_id, kinds.index(row["kind"]) if row.get("kind") in kinds else len(kinds)


def publish(folder: Path, out: Path) -> dict:
    """Writes what may be committed of a batch: results.csv, register.csv and run_info.json. Returns the latter.

    No file holds the agent's note, a trace or an error's text, and a quote of more than 120 characters is
    refused."""
    folder, out = Path(folder), Path(out)
    saved = sorted((json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*_result.json")), key=_order)
    rows, claims = [], []
    for run in saved:
        row = {column: run.get(column) for column in RESULT_COLUMNS}
        row["error"] = str(run.get("error") or "").split(":", 1)[0][:40]
        rows.append(row)
        for item in run.get("register") or []:
            if len(str(item["quote"])) > vd.QUOTE_MAX:
                raise ValueError(f"publish: a quote of more than {vd.QUOTE_MAX} characters is not written")
            claims.append({"listing_id": row["listing_id"], "kind": row["kind"], **{key: item[key] for key in CLAIM_KEYS}})
    batch_file = folder / "batch.json"
    batch = json.loads(batch_file.read_text(encoding="utf-8")) if batch_file.exists() else {}
    verdicts: dict[str, int] = {}
    for row in rows:
        verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
    info = {"batch": batch.get("batch"), "samples_sha256": batch.get("samples_sha256"),
            "model": agent.MODEL, "reasoning_effort": agent.REASONING_EFFORT,
            "openai_library": batch.get("openai_library"), "python": batch.get("python"), "commit": batch.get("commit"),
            "inputs_sha": inputs_sha(), "runs": len(rows),
            "runs_with_these_inputs": sum(row["inputs_sha"] == inputs_sha() for row in rows),
            "errors": sum(bool(row["error"]) for row in rows), "fallbacks": sum(bool(row["fallback"]) for row in rows),
            "verdicts": dict(sorted(verdicts.items())),
            "cost_usd": round(sum(float(row["cost_usd"] or 0.0) for row in rows), 6), "spent_usd": round(spent(folder), 6),
            "cap_usd": batch.get("cap_usd"), "finished": max((str(run.get("saved") or "") for run in saved), default="")}
    info["results_sha256"] = write_csv(_table(rows, RESULT_COLUMNS), out / "results.csv")
    info["register_sha256"] = write_csv(_table(claims, REGISTER_COLUMNS), out / "register.csv")
    (out / "run_info.json").write_text(json.dumps(info, indent=1) + "\n", encoding="utf-8", newline="\n")
    return info


def _cut(text: str, size: int = 80) -> str:
    return text if len(text) <= size else text[:size] + "..."


def shape_of(trace: list[dict]) -> list[str]:
    """A saved run's shape, one line an event: for each tool call the tool, its arguments cut to 80 characters,
    the size of its result and the check's own words (a refusal's reason, a veto's reasons). Never the text that
    a tool returned, and of the agent's note only its length."""
    lines = []
    for event in trace:
        kind = event.get("event")
        if kind == "start":
            lines.append(f"start: {event.get('kind')} listing {event.get('listing_id')}, model {event.get('model')}, "
                         f"an opening message of {len(event.get('message') or '')} characters, "
                         f"{event.get('instruction_lines_found', 0)} instruction-like sentence(s) on the page")
        elif kind == "model":
            output, usage = event.get("output") or [], event.get("usage") or {}
            calls = sum(item.get("type") == "function_call" for item in output)
            lines.append(f"step {event.get('step')} model: {calls} tool call(s) and {len(output) - calls} other item(s); "
                         f"tokens {usage.get('input_tokens', 0)} in, {usage.get('output_tokens', 0)} out")
        elif kind == "tool":
            result, args = event.get("result") or {}, event.get("arguments")
            if isinstance(args, dict) and "note" in args:
                args = {**args, "note": f"[{len(str(args['note']))} characters]"}
            said = [f"{label} {result[key]}" for key, label in (("found", "found"), ("more", "more"), ("from", "from"),
                                                                 ("to", "to"), ("of", "of"), ("recorded", "recorded"),
                                                                 ("agrees_with_listing", "agrees"), ("claims", "claims"),
                                                                 ("accepted", "accepted")) if key in result]
            said += [f"{len(result[key])} {key}" for key in ("listings", "doubles") if key in result]
            if "reason" in result:
                said.append(f"reason: {result['reason']}")
            if "reasons" in result:
                said.append("reasons: " + " | ".join(result["reasons"]))
            if "error" in result:
                said.append(f"error: {_cut(str(result['error']), 160)}")
            lines.append(f"step {event.get('step')} {event.get('name')}({_cut(json.dumps(args, ensure_ascii=False))}) -> "
                         f"{len(json.dumps(result, ensure_ascii=False))} characters; " + ", ".join(said))
        elif kind == "error":
            lines.append(f"step {event.get('step')} error: {_cut(str(event.get('error')), 200)}")
        elif kind == "end":
            final, stats, usage = event.get("final") or {}, event.get("stats") or {}, event.get("usage") or {}
            answer = " ".join(str(part) for part in (final.get("verdict"), final.get("field"), final.get("value")) if part)
            lines.append(f"end: {answer}" + (f", reason {final['reason']}" if final.get("reason") else "")
                         + f"; supported {final.get('supported')}, fallback {final.get('fallback')}, a note of "
                         f"{len(final.get('note') or '')} characters; {stats.get('model_calls')} model call(s), "
                         f"{stats.get('tool_calls')} tool call(s), tokens {usage.get('input_tokens', 0)} in, "
                         f"{usage.get('output_tokens', 0)} out, {stats.get('seconds')} s"
                         + (f"; error {_cut(str(stats['error']), 200)}" if stats.get("error") else ""))
    return lines


# ---- the command --------------------------------------------------------------------

def tables() -> tuple:
    """The committed tables that say which listings are doubtful: the scores, the two tables of coded rules, the
    name of the kept model and the record of the planted copies."""
    day = snapshot_meta()["day"]
    evidence, model = intake.DATA / "evidence" / day, intake.DATA / "model" / day

    def read(path: Path) -> pd.DataFrame:
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")

    kept = json.loads((model / "t1_part2.json").read_text(encoding="utf-8"))["kept"]
    record = json.loads((evidence / "planted_record.json").read_text(encoding="utf-8"))
    return read(model / "scores.csv"), read(evidence / "rules.csv"), read(evidence / "planted_rules.csv"), kept, record


def _by_number(frame: pd.DataFrame) -> pd.DataFrame:
    ids = [str(i) for i in frame["listing_id"]]
    return frame.iloc[sorted(range(len(ids)), key=lambda n: (len(ids[n]), ids[n]))]


def pick(doubtful: pd.DataFrame, which: str) -> pd.DataFrame:
    """The rows of a batch, in order: for 'real' the doubtful listings as they are, by listing id; for 'trial' the
    first by listing id among the doubtful rows of each kind in TRIAL."""
    if which == "real":
        return _by_number(doubtful[doubtful["kind"] == "unchanged"]).reset_index(drop=True)
    return pd.concat([_by_number(doubtful[doubtful["kind"] == kind]).head(n) for kind, n in TRIAL.items()],
                     ignore_index=True)


def batch_rows(name: str, doubtful: pd.DataFrame, drawn: dict | None) -> pd.DataFrame:
    """The rows of a batch. The trial's are picked by rule; those of part 4a's batches are the draw's. The doubtful
    listings as they are can be run without a draw, and must be the draw's where there is one."""
    if name == "trial":
        return pick(doubtful, name)
    if drawn is None:
        if name != "real":
            raise ValueError("the samples file (data/samples/part4a.json) is missing")
        return pick(doubtful, name)
    rows = samples.rows_of(drawn, name, doubtful)
    if name in ("real", "again") and list(rows["listing_id"]) != list(pick(doubtful, "real")["listing_id"]):
        raise ValueError("the doubtful listings are not those of the samples file")
    return rows


def make_cases(rows: pd.DataFrame, store: PageStore, record: dict | None = None) -> list:
    """The cases of a batch's rows. Planted copies are made again from the snapshot and the saved pages, as
    intake.planted made them; when their counts are not those of the committed record, nothing is run."""
    listings, occurrences, venues, links = load_listings(), load_occurrences(), load_venues(), load_links()
    copies = None
    if (rows["kind"] != "unchanged").any():
        reads = {i: read for i, (_, read, _) in chosen_pages(links, store).items() if read["outcome"] == "read"}
        read_day = {i: str(read["read_at"])[:10] for i, read in reads.items() if not is_missing(read.get("read_at"))}
        copies, made = plant(listings, occurrences, venues, links, set(reads), read_day=read_day)
        if record is not None and (made["copies"], made["by_kind"]) != (record.get("copies"), record.get("by_kind")):
            raise ValueError(f"the copies made from these saved pages ({made['copies']}) are not those of the committed "
                             f"tables ({record.get('copies')}): the folder of saved pages is not the one the tables were "
                             "made from")
    return cases.build_cases(rows, listings, occurrences, venues, links, store, copies=copies)


def standin_turns(case) -> list:
    """The stand-in's script for a case: it looks for the title's first three words, asks for the venue's
    listings and the double, reads the start of the page, and holds."""
    words = " ".join((case.listing.get("title") or "").split()[:3])[:agent.WORDS_MAX]
    return [[("find_on_page", {"words": words}), ("venue_listings", {}), ("see_double", {}), ("read_around", {"at": 0})],
            [("submit", {"verdict": "hold", "field": "none", "value": "", "reason": "other", "note": STANDIN_NOTE})]]


def _three(values: list) -> list:
    return [min(values), statistics.median(values), max(values)] if values else []


def standin_counts(made: list) -> dict:
    """Tries the tools on the cases with the scripted model and counts what came back: no title and no page text."""
    refuse_final([case.listing_id for case in made], "standin_counts")
    found, sizes, fallbacks, errors, told = [], {}, 0, 0, 0
    for case in made:
        session, trace, _, _ = agent.run_agent(case, agent.StandInModel(standin_turns(case)))
        for event in trace:
            if event["event"] == "tool":
                size = len(json.dumps(event["result"], ensure_ascii=False))
                sizes[event["name"]] = max(sizes.get(event["name"], 0), size)
                if event["name"] == "find_on_page":
                    found.append(int(event["result"].get("found") or 0))
        fallbacks += bool(session.final["fallback"])
        errors += len(session.tool_errors)
        told += session.instructions > 0
    by_kind: dict[str, int] = {}
    for case in made:
        by_kind[case.kind] = by_kind.get(case.kind, 0) + 1
    return {"cases": len(made), "by kind": by_kind,
            "title's first words found on the page": f"{sum(n > 0 for n in found)} of {len(made)}",
            "places found: least, median, most": _three(found),
            "page length in characters: least, median, most": _three([len(case.text) for case in made]),
            "pages under 500 characters": sum(len(case.text) < 500 for case in made),
            "pages shared with other listings": sum(case.shared_by > 1 for case in made),
            "pages whose read ended at another address": sum(bool(case.ended_elsewhere) for case in made),
            "pages with an instruction-like sentence": told,
            "cases with other listings at the venue": sum(bool(case.others) for case in made),
            "cases with a double": sum(bool(case.doubles) for case in made),
            "largest tool result, in characters": dict(sorted(sizes.items())),
            "fallbacks": fallbacks, "tool errors": errors}


def client() -> tuple:
    """The real client and the library's version. The library is imported only here, and it reads the key from
    the environment itself."""
    import openai
    return openai.OpenAI(max_retries=5, timeout=180), openai.__version__


def _show(folder: Path, listing_id: str) -> int:
    traces = sorted(Path(folder).glob(f"{re.sub(r'[^A-Za-z0-9_-]', '_', listing_id)}_*_trace.jsonl"))
    if not traces:
        print(f"No saved run of listing {listing_id} in {folder}.")
        return 1
    for path in traces:
        events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        print("\n".join(shape_of(events)))
        print()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run the agent on a batch of doubtful listings, or show a saved run's shape.")
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--trial", action="store_true", help="six cases: three doubtful listings and one planted day, hour and venue error")
    which.add_argument("--real", action="store_true", help="the doubtful listings as they are")
    which.add_argument("--t1", action="store_true", help="part 4a's sample of doubtful planted copies")
    which.add_argument("--wayb", action="store_true", help="part 4a's sample of rows that the gate passes")
    which.add_argument("--again", action="store_true", help="the doubtful listings once more, in a folder of their own")
    ap.add_argument("--pages", type=Path, default=None, help="the folder of saved pages (default: data/pages/)")
    ap.add_argument("--cap-usd", type=float, default=None, help="the batch's limit in US dollars (default: the batch's own)")
    ap.add_argument("--standin", action="store_true", help="a scripted model: no key, nothing sent, nothing saved")
    ap.add_argument("--show", metavar="ID", default=None, help="print the shape of the saved runs of a listing")
    ap.add_argument("--folder", type=Path, default=None, help="where the runs are saved (default: data/local/agent/<batch>/)")
    a = ap.parse_args(argv)
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:          # a console that cannot show a letter prints its code point and goes on
        reconfigure(errors="backslashreplace")
    name = next((n for n in BATCHES if getattr(a, n)), None)
    folder = a.folder or default_folder(name or "trial")
    if a.show is not None:
        return _show(folder, a.show)
    if name is None:
        ap.error("give a batch (" + ", ".join(f"--{n}" for n in BATCHES) + "), or --show ID")
    cap = BATCHES[name] if a.cap_usd is None else a.cap_usd
    if not a.standin and not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY is not set in this terminal, so nothing was run. Without a key only --standin and "
              "--show run.")
        return 2
    pages = Path(a.pages or intake.DATA / "pages")
    if "pages_final" in pages.parts:
        print("Nothing was run: a sealed folder of the final test is not for the agent before the freeze.")
        return 3
    scores, rules, planted_rules, kept, record = tables()
    try:
        drawn = samples.load_samples() if name != "trial" and samples.SAMPLES_FILE.exists() else None
        rows = batch_rows(name, cases.doubtful(scores, rules, planted_rules, kept), drawn)
        made = make_cases(rows, PageStore(pages), record)
    except ValueError as error:
        print(f"Nothing was run: {error}.")
        return 3
    print(f"{len(rows)} rows were picked, and {len(made)} of them have a page that was read.")
    if a.standin:
        print(json.dumps(standin_counts(made), indent=1))
        return 0
    model, library = client()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "batch.json").write_text(json.dumps({"batch": name, "cap_usd": cap, "samples_sha256":
                                                   samples.SAMPLES_SHA256 if drawn else None, "openai_library": library,
                                                   "python": platform.python_version(), "commit": _head_commit(),
                                                   "started": agent.utc_now()}, indent=1) + "\n",
                                       encoding="utf-8", newline="\n")
    table = run_batch(made, model, folder, cap)
    info = publish(folder, folder)
    print(json.dumps({"runs in this batch": int(len(table)), "runs in the folder": info["runs"],
                      "verdicts": info["verdicts"], "fallbacks": info["fallbacks"], "errors": info["errors"],
                      "tokens in": int(sum(int(n or 0) for n in table["input_tokens"])),
                      "tokens out": int(sum(int(n or 0) for n in table["output_tokens"])),
                      "cost_usd": info["cost_usd"], "spent_usd": info["spent_usd"], "cap_usd": info["cap_usd"],
                      "written": "results.csv, register.csv and run_info.json, beside the runs"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
