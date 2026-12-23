"""The files of the trials and of part 4a's batches as committed (data/agent/<day>/<name>/): each folder holds the three files that may be
committed and nothing else, and they are the ones that the run's own summary names."""
import csv
import hashlib
import json

import pytest

pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

import intake  # noqa: E402
from intake import agent_run as ar  # noqa: E402
from intake import forms, guard, held_back, samples, t1  # noqa: E402
from intake import verdict as vd  # noqa: E402

TRIALS = intake.DATA / "agent"
THREE = ["register.csv", "results.csv", "run_info.json"]


def folders():
    return sorted(path.parent for path in TRIALS.glob("*/*/run_info.json"))


def rows_of(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def summary_of(folder):
    return json.loads((folder / "run_info.json").read_text(encoding="utf-8"))


def test_both_trials_and_the_four_batches_are_committed():
    assert [f"{folder.parent.name}/{folder.name}" for folder in folders()] == [
        f"2026-12-21/{name}" for name in ("again", "real", "t1", "trial", "trial-2", "wayb")]


def test_a_committed_trial_holds_its_three_files_and_nothing_else():
    assert folders()
    for folder in folders():
        assert sorted(path.name for path in folder.iterdir()) == THREE, folder
    assert sorted(path.name for path in TRIALS.rglob("*") if path.is_file() and path.name not in THREE) == []


def test_committed_rows_and_quotes_are_the_ones_the_summary_names():
    assert folders()
    for folder in folders():
        info = summary_of(folder)
        for name in ("results", "register"):
            assert hashlib.sha256((folder / f"{name}.csv").read_bytes()).hexdigest() == info[f"{name}_sha256"], folder
        results = rows_of(folder / "results.csv")
        assert list(results[0]) == ar.RESULT_COLUMNS and len(results) == info["runs"]
        assert {row["inputs_sha"] for row in results} == {info["inputs_sha"]}
        assert round(sum(float(row["cost_usd"]) for row in results), 6) == info["cost_usd"]


def test_committed_trials_hold_no_note_no_long_quote_and_no_listing_of_a_final_set():
    assert folders()
    for folder in folders():
        results, claims = rows_of(folder / "results.csv"), rows_of(folder / "register.csv")
        assert list(claims[0]) == ar.REGISTER_COLUMNS
        assert "note" not in results[0] and "note" not in summary_of(folder)
        for claim in claims:
            assert len(claim["quote"]) <= vd.QUOTE_MAX and len(vd.normalise(claim["quote"])) >= vd.QUOTE_MIN, folder
        guard.refuse_final({row["listing_id"] for row in results} | {claim["listing_id"] for claim in claims},
                           "the committed trials")


DAY = TRIALS / "2026-12-21"
REPORTS = intake.DATA.parent / "reports"


def test_the_batches_are_whole_and_ran_the_committed_samples():
    drawn = samples.load_samples()
    for name, size in (("real", 54), ("t1", 200), ("wayb", 100), ("again", 54)):
        info, rows = summary_of(DAY / name), rows_of(DAY / name / "results.csv")
        assert (info["batch"], info["runs"], info["errors"], info["samples_sha256"]) == (name, size, 0, samples.SAMPLES_SHA256)
        assert sorted([r["listing_id"], r["kind"]] for r in rows) == sorted(drawn["real" if name == "again" else name])


def test_the_reports_are_made_from_the_committed_runs(tmp_path):
    assert t1.main(["--runs", str(DAY), "--out", str(tmp_path)]) == 0
    assert held_back.main(["--runs", str(DAY), "--out", str(tmp_path)]) == 0
    for name in ("t1_part4", "t6_check"):
        assert (tmp_path / f"{name}.md").read_bytes() == (REPORTS / f"{name}.md").read_bytes(), name


def test_t2s_report_holds_the_counts_of_his_answers():
    answers = forms.read_answers(intake.DATA / "labels" / "flag_check.json", "flag_check")
    flags = forms.pick_flags(t1.load_runs(DAY)["real"]["results"])
    made, report = forms.t2_rows(answers, flags), (REPORTS / "t2.md").read_text(encoding="utf-8")
    assert made["not judged"] == 0
    for group in ("holds", "fixes"):
        for name, count in made[group].items():
            if isinstance(count, list):
                line = f"| {name[0].upper() + name[1:]} | {count[0]} of {count[1]} | {100 * count[3]:.0f} to {100 * count[4]:.0f}% |"
                assert line in report, line
