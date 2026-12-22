"""T1 with the agent, and way B beside it: made-up runs, no key and no page."""
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

import intake  # noqa: E402
from intake import agent_run as ar  # noqa: E402
from intake import guard, samples, t1  # noqa: E402
from intake.evidence import read_evidence, write_csv  # noqa: E402

PART2 = json.loads((intake.DATA / "model" / "2026-12-16" / "t1_part2.json").read_text(encoding="utf-8"))
DRAWN = samples.load_samples()
EVIDENCE = read_evidence(intake.DATA / "evidence" / "2026-12-16" / "evidence.csv")
RULES = pd.read_csv(intake.DATA / "evidence" / "2026-12-16" / "rules.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
ANSWERS = {"held": {"verdict": "hold", "reason": "page_unclear"}, "passed by the agent": {"verdict": "pass", "supported": "True"},
           "mended": {"verdict": "fix", "field": "time", "value": "20:00", "restored": "True"},
           "changed wrongly": {"verdict": "fix", "field": "time", "value": "19:30", "restored": "False"},
           "changed": {"verdict": "fix", "field": "time", "value": "19:30"}}


def run(listing_id, kind, answer, **more):
    """A row of results.csv, as text, which is how it is read back."""
    row = dict.fromkeys(ar.RESULT_COLUMNS, "")
    row.update(listing_id=listing_id, kind=kind, fallback="False", supported="False", cost_usd="0.002", model_calls="5",
               inputs_sha="abc")
    row.update({**ANSWERS[answer], **more})
    return row


def table(rows):
    return pd.DataFrame(rows, columns=ar.RESULT_COLUMNS)


def info(**more):
    return {"inputs_sha": "abc", "samples_sha256": samples.SAMPLES_SHA256, **more}


def a_batch(name, caught, rest="passed by the agent", drawn=DRAWN):
    """Runs of a whole sample: for each kind the first `caught[kind]` rows are held, the others answered `rest`."""
    seen, rows = {}, []
    for listing_id, kind in drawn["real" if name == "again" else name]:
        seen[kind] = seen.get(kind, 0) + 1
        rows.append(run(listing_id, kind, "held" if seen[kind] <= caught.get(kind, 0) else rest))
    return {"results": table(rows), "info": info(batch=name)}


def some_runs():
    return {"real": a_batch("real", {"unchanged": 27}),
            "t1": a_batch("t1", {"day": 45, "hour": 40, "venue": 48, "title": 20, "price": 5}),
            "wayb": a_batch("wayb", {"unchanged": 6, "day": 5, "hour": 5, "venue": 12}),
            "again": a_batch("again", {"unchanged": 30})}


def way_a(runs):
    return t1.t1_agent_rows(PART2, runs, DRAWN, EVIDENCE, RULES)


# ---- outcomes

def test_every_row_has_one_outcome():
    assert t1.outcome(run("1", "day", "held"), "day") == "held"
    assert t1.outcome(run("1", "day", "passed by the agent"), "day") == "passed by the agent"
    assert t1.outcome(run("1", "unchanged", "held"), "unchanged") == "held"
    made = way_a(some_runs())
    for kind, counted in made["outcomes of the sampled copies"].items():
        assert sum(counted.values()) == samples.T1_COPIES[kind]
    assert sum(made["unchanged"]["listings"].values()) == 555
    with pytest.raises(ValueError):
        t1.outcome({**run("1", "day", "held"), "verdict": "maybe"}, "day")


def test_a_fallback_is_a_hold():
    assert t1.outcome(run("1", "hour", "held", fallback="True", reason=""), "hour") == "held"
    assert t1.outcome(run("1", "unchanged", "held", fallback="True"), "unchanged") == "held"


def test_a_fix_is_a_catch_only_when_it_restores_the_true_value():
    assert t1.outcome(run("1", "hour", "mended"), "hour") == "mended"
    assert t1.outcome(run("1", "hour", "changed wrongly"), "hour") == "changed wrongly"
    assert t1.outcome({**run("1", "hour", "mended"), "restored": True}, "hour") == "mended"      # not yet written as text
    rows = table([run("1", "hour", "mended"), run("2", "hour", "changed wrongly"), run("3", "hour", "held"), run("4", "day", "held")])
    assert t1.agent_stage(rows, "hour")[:3] == [2, 3, 0.6667]


def test_a_fix_on_an_unchanged_listing_is_a_change():
    assert t1.outcome(run("1", "unchanged", "changed"), "unchanged") == "changed"
    runs = some_runs()
    runs["real"] = a_batch("real", {"unchanged": 27}, rest="changed")
    assert way_a(runs)["unchanged"]["listings"] == {"passed at the gate": 501, "passed by the agent": 0, "held": 27, "changed": 27, "not run": 0}


def test_a_row_that_was_not_run_is_not_an_outcome():
    assert t1.outcome(None, "day") == "not run"
    assert t1.outcome(run("1", "day", "held", fallback="True", error="APIConnectionError"), "day") == "not run"
    runs = some_runs()
    cut = runs["t1"]["results"]
    runs["t1"]["results"] = cut[cut["kind"] != "hour"].reset_index(drop=True)
    made = way_a(runs)
    assert made["outcomes of the sampled copies"]["hour"]["not run"] == 50
    assert made["the agent's stage"]["hour"][:3] == [0, 0, None] and made["the whole desk"]["hour"]["share"] is None
    assert made["the whole desk"]["day, hour and venue"]["share"] is None                # not put together without a kind
    assert made["the bars"]["planted day, hour and venue errors caught"]["met"] is None
    assert made["the whole desk"]["day"]["share"] is not None
    assert way_a({})["unchanged"]["sent to a person in every hundred, after the agent"] is None   # nothing was run yet


# ---- shares put together

def test_the_whole_desk_is_the_gate_times_the_agent():
    made = way_a(some_runs())
    assert made["the agent's stage"]["day"][:3] == [45, 50, 0.9]
    desk = made["the whole desk"]["day"]
    assert desk["share"] == pytest.approx(453 / 554 * 0.9, abs=1e-4)
    assert desk["low"] == pytest.approx(453 / 554 * 0.7864, abs=1e-3) and desk["high"] == pytest.approx(453 / 554 * 0.9565, abs=1e-3)


def test_day_hour_and_venue_are_weighted_by_their_doubtful_counts():
    made = way_a(some_runs())
    assert made["the agent's stage"]["day, hour and venue"]["share"] == 0.8828
    whole = made["the whole desk"]["day, hour and venue"]
    assert whole["share"] == 0.6704 and whole["low"] < 0.6704 < whole["high"] <= 1247 / 1642


def test_a_share_of_all_or_none_still_has_an_interval():
    all_caught = t1.together([(100, 50, 50), (100, 50, 50)])
    assert all_caught["share"] == 1.0 and all_caught["high"] == 1.0 and 0.9 < all_caught["low"] < 1.0
    assert t1.together([(0, 0, 0), (10, 5, 10)])["share"] == 0.5                          # a group of weight 0 needs no run
    assert t1.together([(1, 0, 0), (10, 5, 10)])["share"] is None


def test_way_b_is_put_together_by_weights():
    made = t1.way_b_rows(PART2, some_runs(), DRAWN)
    assert made["caught"]["venue"]["share"] == 0.8348
    day, hour = (453 * 0.9 + 101 * 0.5) / 554, (432 * 0.8 + 101 * 0.5) / 533
    assert made["caught"]["day"]["share"] == pytest.approx(day, abs=1e-4)
    assert made["caught"]["day, hour and venue"]["share"] == pytest.approx((554 * day + 533 * hour + 555 * 0.8348) / 1642, abs=1e-4)
    assert made["unchanged held"]["share"] == pytest.approx((27 + 501 * 0.1) / 555, abs=1e-4)
    assert set(made["caught"]) == {"day", "hour", "venue", "day, hour and venue"}        # no title or price row was sampled


def test_cost_for_every_hundred_listings():
    runs = some_runs()
    runs["wayb"]["results"]["cost_usd"] = "0.001"
    a, b = way_a(runs)["cost"], t1.way_b_rows(PART2, runs, DRAWN)["cost"]
    assert a == {"runs in every hundred listings": 9.7, "USD in every hundred listings": pytest.approx(100 * 54 * 0.002 / 555, abs=1e-6)}
    assert b["runs in every hundred listings"] == 100.0
    assert b["USD in every hundred listings"] == pytest.approx(100 * (54 * 0.002 + 501 * 0.001) / 555, abs=1e-6)
    assert b["runs that the gate saves"] == 90.3
    assert b["USD that the gate saves"] == pytest.approx(100 * 501 * 0.001 / 555, abs=1e-6)


# ---- what is refused

def test_rows_refuse_runs_with_more_than_one_checksum_of_inputs():
    runs = some_runs()
    runs["t1"]["results"].loc[3, "inputs_sha"] = "older"
    with pytest.raises(ValueError, match="checksum of the agent's inputs"):
        way_a(runs)
    runs = some_runs()
    runs["wayb"]["results"]["inputs_sha"] = "older"
    with pytest.raises(ValueError, match="checksum of the agent's inputs"):
        t1.way_b_rows(PART2, runs, DRAWN)


def test_rows_refuse_runs_of_other_samples(monkeypatch):
    for wrong in ("another", None):
        runs = some_runs()
        runs["t1"]["info"]["samples_sha256"] = wrong
        with pytest.raises(ValueError, match="other samples"):
            way_a(runs)
    runs = some_runs()
    runs["t1"]["results"].loc[0, "listing_id"] = "0"
    with pytest.raises(ValueError, match="not in the sample"):
        way_a(runs)
    runs = some_runs()
    runs["t1"]["results"] = pd.concat([runs["t1"]["results"]] * 2, ignore_index=True)
    with pytest.raises(ValueError, match="twice"):
        way_a(runs)
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({DRAWN["t1"][0][0]}))
    with pytest.raises(guard.FinalTestLocked):
        way_a(some_runs())


# ---- counted apart

def test_the_trials_listings_are_counted_apart():
    runs = some_runs()
    apart = way_a(runs)["counted apart"]
    assert set(apart["the trials' three listings"]) == {"6", "37", "65"}
    assert set(apart["the trials' three listings"].values()) <= {"held", "passed by the agent"}


def test_limits_fallbacks_and_unsupported_passes_are_counted():
    runs = some_runs()
    results = runs["t1"]["results"]
    results.loc[0, ["model_calls", "fallback"]] = ["12", "True"]
    results.loc[results["verdict"] == "pass", "supported"] = "False"
    apart = way_a(runs)["counted apart"]
    assert apart["runs at the limit of model calls"]["t1"] == [1, 200] and apart["fallbacks"]["t1"] == [1, 200]
    assert apart["passes not supported by quotes"]["t1"] == [42, 42] and apart["passes not supported by quotes"]["real"] == [0, 27]
    found = {str(i) for i, seen in zip(EVIDENCE["listing_id"], EVIDENCE["price_text"]) if seen is True}
    prices = [i for i, kind in DRAWN["t1"] if kind == "price"]
    shown = sum(apart["price copies, the listing's own price found on its page"].values())
    assert shown == sum(i in found for i in prices) and 0 < shown < 25
    assert sum(apart["price copies, the listing's own price not found"].values()) == 25 - shown
    assert set(apart) >= {"copies of listings whose own day is not on the page", "copies on a page where no fix is accepted"}


def test_fixes_that_restore_the_true_value():
    runs = some_runs()
    runs["t1"] = a_batch("t1", {"day": 10}, rest="mended")
    runs["t1"]["results"].loc[[60, 61], "restored"] = "False"
    made = way_a(runs)
    assert made["fixes on copies that restore the true value"][:2] == [188, 190]
    assert made["changed wrongly"]["hour"][:2] == [2, 50] and made["passed by the agent"]["hour"][:2] == [0, 50]


def test_again_counts_the_same_answers():
    first = table([run("1", "unchanged", "held"), run("2", "unchanged", "changed"), run("3", "unchanged", "changed"),
                   run("4", "unchanged", "held"), run("5", "unchanged", "held")])
    second = table([run("1", "unchanged", "held", reason="other"), run("2", "unchanged", "changed"),
                    run("3", "unchanged", "changed", value="21:00"), run("4", "unchanged", "passed by the agent"),
                    run("5", "unchanged", "held", error="APIConnectionError")])
    made = t1.again_rows(first, second)
    assert made["listings run twice"] == 4
    assert made["same verdict"][:2] == [3, 4] and made["same verdict, field and value"][:2] == [2, 4]


def test_prices_filled_in_where_the_map_has_none_are_counted():
    listings = pd.DataFrame([{"id": "1", "price_min": None, "price_max": None, "price_text": None},
                             {"id": "2", "price_min": 12.5, "price_max": 12.5, "price_text": "12,50"},
                             {"id": "3", "price_min": None, "price_max": None, "price_text": ""}])
    results = table([run("1", "unchanged", "changed", field="price", value="10.00"), run("2", "unchanged", "changed", field="price", value="10.00"),
                     run("3", "unchanged", "changed", field="price", value="0.00"), run("1", "price", "mended", field="price"),
                     run("2", "unchanged", "changed", field="time"), run("3", "unchanged", "held")])
    assert t1.filled_prices(results, listings) == [2, 4]


# ---- the report and the command

def saved(tmp_path, runs):
    for name, made in runs.items():
        write_csv(made["results"], tmp_path / name / "results.csv")
        (tmp_path / name / "run_info.json").write_text(json.dumps(made["info"]), encoding="utf-8")
    return tmp_path


def test_the_report_says_whether_each_bar_is_met(tmp_path, capsys):
    folder = saved(tmp_path / "agent", some_runs())
    assert t1.main(["--runs", str(folder), "--out", str(tmp_path / "out")]) == 0
    printed = capsys.readouterr().out
    made = json.loads((tmp_path / "out" / "t1_part4.json").read_text(encoding="utf-8"))
    bars = made["way A"]["the bars"]
    assert bars["planted day, hour and venue errors caught"] == {"bar": "at least 0.9", "measured": 0.6704, "met": False}
    assert bars["unchanged listings sent to a person"] == {"bar": "at most 0.1", "measured": pytest.approx(27 / 555, abs=1e-4), "met": True}
    report = (tmp_path / "out" / "t1_part4.md").read_text(encoding="utf-8")
    assert "**not met**" in report and "**met**" in report and "67%" in report and "not independent" in report
    assert "The agent made no fix on a sampled copy." in report
    assert "| Unchanged listings changed | 0.0% | 0% (0 to " in report and "gave a price where the map has none" in report
    assert report.isascii() and "None" not in report and "nan" not in report
    assert "[To confirm" not in report and json.loads(printed)["rows run"] == {"real": [54, 54], "t1": [200, 200], "wayb": [100, 100], "again": [54, 54]}


def test_a_report_can_be_made_from_part_of_the_batches(tmp_path, capsys):
    runs = some_runs()
    folder = saved(tmp_path / "agent", {"real": runs["real"]})
    assert t1.main(["--runs", str(folder), "--out", str(tmp_path / "out")]) == 0
    assert json.loads(capsys.readouterr().out)["rows run"]["t1"] == [0, 200]
    report = (tmp_path / "out" / "t1_part4.md").read_text(encoding="utf-8")
    assert "not run" in report and "None" not in report
