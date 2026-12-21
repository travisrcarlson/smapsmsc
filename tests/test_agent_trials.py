"""The trials' files as committed (data/agent/<day>/<name>/): each folder holds the three files that may be
committed and nothing else, and they are the ones that the run's own summary names."""
import csv
import hashlib
import json

import pytest

pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

import intake  # noqa: E402
from intake import agent_run as ar  # noqa: E402
from intake import guard  # noqa: E402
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


def test_both_trials_of_21_december_are_committed():
    assert [f"{folder.parent.name}/{folder.name}" for folder in folders()] == ["2026-12-21/trial", "2026-12-21/trial-2"]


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
