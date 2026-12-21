"""T6 for the check: who is sent to a person, by the venue's size and by the kind of source."""
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

import intake  # noqa: E402
from intake import agent_run as ar  # noqa: E402
from intake import guard, held_back as hb, samples  # noqa: E402
from intake.evidence import read_evidence, write_csv  # noqa: E402
from intake.snapshot import load_links, load_listings, load_sources, load_venues  # noqa: E402

DAY = "2026-12-16"


def run(listing_id, verdict="hold", **more):
    row = dict.fromkeys(ar.RESULT_COLUMNS, "")
    row.update(listing_id=listing_id, kind="unchanged", verdict=verdict, fallback="False", inputs_sha="abc", **more)
    return row


def a_small_world():
    """Eight listings: four at small venues, three at medium ones, one at a venue with no size."""
    listings = pd.DataFrame({"id": [str(i) for i in range(201, 209)], "venue_id": ["s", "s", "s", "s", "m", "m", "m", "x"]})
    venues = pd.DataFrame({"id": ["s", "m", "x"], "size_class": ["s", "m", None]})
    links = pd.DataFrame({"listing_id": listings["id"], "source_id": ["h"] * 4 + ["v"] * 4, "url": "https://zaal.nl"})
    sources = pd.DataFrame({"id": ["h", "v"], "kind": ["hand", "venue-site"]})
    outcome = ["failed", "failed", "read", "read", "read", "read", "failed", "read"]
    evidence = pd.DataFrame({"listing_id": listings["id"], "outcome": outcome,
                             "ended": [None, None, False, True, False, False, None, False]})
    scores = pd.DataFrame([{"listing_id": i, "kind": "unchanged", "rule_failed": "False", "flag_trees": str(i in ("203", "205"))}
                           for i in ("203", "205", "206", "208")])
    results = pd.DataFrame([run("203", "hold"), run("205", "pass")])
    return dict(listings=listings, venues=venues, links=links, sources=sources, evidence=evidence, scores=scores, results=results)


def test_a_listing_with_no_page_is_sent_to_a_person():
    assert hb.sent_to_a_person("no_page", None) is True and hb.sent_to_a_person("pass", None) is False
    assert hb.sent_to_a_person("agent", run("1", "hold")) is True and hb.sent_to_a_person("agent", run("1", "pass")) is False
    assert hb.sent_to_a_person("agent", run("1", "fix")) is False
    assert hb.sent_to_a_person("agent", None) is None                                  # not run, so not known
    assert hb.sent_to_a_person("agent", run("1", "hold", error="APIConnectionError")) is None
    with pytest.raises(ValueError):
        hb.sent_to_a_person("over", None)


def test_a_listing_that_was_over_is_no_row():
    made = hb.held_back(**a_small_world())
    assert made["listings still on"] == 7 and made["by venue size"]["small"]["listings"] == 3


def test_groups_add_up_to_the_listings_still_on():
    made = hb.held_back(**a_small_world())
    for name in ("by venue size", "by kind of source"):
        groups = made[name].values()
        assert sum(g["listings"] for g in groups) == 7
        assert sum(g["sent to a person"][0] for g in groups) == 4 == made["all"]["sent to a person"][0]
        for g in groups:
            assert g["no page"][0] + g["held by the agent"][0] == g["sent to a person"][0]
    small = made["by venue size"]["small"]
    assert small["no page"][:2] == [2, 3] and small["held by the agent"][:2] == [1, 3] and small["sent to a person"][:2] == [3, 3]
    assert made["by venue size"]["no size"]["listings"] == 1 and set(made["by kind of source"]) == {"by hand", "a venue's site"}


def test_rows_that_were_not_run_are_left_out_and_counted():
    world = a_small_world()
    world["results"] = world["results"].iloc[:0]
    made = hb.held_back(**world)
    assert made["not run"] == 2 and made["by venue size"]["small"]["sent to a person"][:2] == [2, 2]
    assert made["small against medium"]["p"] is None                                   # no test on part of the rows


def test_fisher_matches_scipy_on_a_known_table():
    from scipy.stats import fisher_exact
    made = hb.fisher([38, 118], [14, 344])
    assert made["p"] == pytest.approx(fisher_exact([[38, 80], [14, 330]]).pvalue) and made["p"] < 0.001
    assert hb.fisher([1, 4], [3, 4])["p"] == pytest.approx(0.4857142857)                # 34 of 70 tables, by hand
    assert hb.fisher([0, 0], [3, 4])["p"] is None


def committed_tables():
    evidence = intake.DATA / "evidence" / DAY
    return dict(listings=load_listings(), venues=load_venues(), links=load_links(), sources=load_sources(),
                evidence=read_evidence(evidence / "evidence.csv"), scores=ar.tables()[0])


def test_sizes_on_the_committed_tables():
    results = pd.DataFrame([run(i, "pass") for i, _ in samples.load_samples()["real"]])
    made = hb.held_back(**committed_tables(), results=results)
    assert made["listings still on"] == 619 and made["not run"] == 0
    assert {k: g["listings"] for k, g in made["by venue size"].items()} == {"small": 118, "medium": 344, "large": 4, "no size": 153}
    assert {k: g["listings"] for k, g in made["by kind of source"].items()} == {"by hand": 313, "a venue's site": 295, "a listing site": 11}
    assert made["by venue size"]["small"]["no page"][:2] == [38, 118] and made["by venue size"]["medium"]["no page"][:2] == [14, 344]
    assert made["small against medium"]["small"] == [38, 118] and made["small against medium"]["medium"] == [14, 344]


def test_final_ids_are_refused(monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"203"}))
    with pytest.raises(guard.FinalTestLocked):
        hb.held_back(**a_small_world())


def test_the_command_writes_a_report_of_counts(tmp_path, capsys):
    real = tmp_path / "runs" / "real"
    write_csv(pd.DataFrame([run(i, "hold" if n % 2 else "pass") for n, (i, _) in enumerate(samples.load_samples()["real"])]), real / "results.csv")
    args = ["--runs", str(tmp_path / "runs"), "--out", str(tmp_path / "out")]
    (real / "run_info.json").write_text(json.dumps({"samples_sha256": "another"}), encoding="utf-8")
    assert hb.main(args) == 1 and "other samples" in capsys.readouterr().out
    (real / "run_info.json").write_text(json.dumps({"samples_sha256": samples.SAMPLES_SHA256}), encoding="utf-8")
    assert hb.main(args) == 0
    made = json.loads((tmp_path / "out" / "t6_check.json").read_text(encoding="utf-8"))
    assert made["all"]["held by the agent"][:2] == [27, 619] and made["small against medium"]["p"] < 0.05
    report = (tmp_path / "out" / "t6_check.md").read_text(encoding="utf-8")
    assert report.isascii() and "| small | 118 |" in report and "Fisher" in report and "None" not in report
    assert hb.main(["--runs", str(tmp_path / "none"), "--out", str(tmp_path / "out")]) == 1
