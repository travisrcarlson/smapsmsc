"""The model: planted errors against unchanged listings, on venues the model never saw."""
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")
np = pytest.importorskip("numpy")
pytest.importorskip("sklearn", reason="needs scikit-learn, pinned in requirements.txt")

from intake import evidence as ev  # noqa: E402
from intake import guard, model  # noqa: E402

KINDS = ["day", "hour"]


def page_row(listing_id, rng, kind=None):
    """A made-up row of evidence: an unchanged listing finds most of its facts, a copy misses the one it changed."""
    row = dict.fromkeys(ev.COLUMNS)
    found = lambda p: bool(rng.random() < p)                                     # noqa: E731
    row.update(listing_id=str(listing_id), outcome="read", via="direct", shared_by=1, ended_elsewhere=False,
               chars=int(rng.integers(900, 9000)), thin=False, ended=False, days_listed=1, days_coming=1,
               title_whole=found(0.95), title_words=1.0, title_head=float(rng.uniform(0.5, 1.0)),
               day_text=found(0.97), time_text=found(0.97), venue_name=found(0.7), venue_street=found(0.5),
               venue_town=True, schema_event=False)
    if kind == "day":
        row["day_text"] = found(0.03)
    if kind == "hour":
        row["time_text"] = found(0.05)
    row.update(days_found=int(row["day_text"]), days_any=int(row["day_text"]), day_any=row["day_text"],
               time_any=row["time_text"])
    return row


def some_tables(listings=48, venues=12, seed=7):
    """An evidence table, the copies' table, the two rule tables and the listings, with four listings a venue."""
    rng = np.random.default_rng(seed)
    ids = [str(9000 + n) for n in range(listings)]
    table = ev.as_table([page_row(i, rng) for i in ids] + [{**dict.fromkeys(ev.COLUMNS), "listing_id": "8000",
                                                           "outcome": "gone", "shared_by": 1, "days_listed": 1}])
    copies = ev.as_table([page_row(i, rng, kind) for i in ids for kind in KINDS])
    copies["kind"] = pd.Series([kind for _ in ids for kind in KINDS], dtype=object)
    copies["size"] = pd.Series(["1"] * len(copies), dtype=object)
    rules = pd.DataFrame({"listing_id": [*ids, "8000"], "failed": [n % 16 == 0 for n in range(listings)] + [False]})
    copy_rules = pd.DataFrame({"listing_id": copies["listing_id"], "kind": copies["kind"],
                               "failed": [k == "day" and int(i) % 2 == 0 for i, k in zip(copies["listing_id"], copies["kind"])]})
    frame = pd.DataFrame({"id": [*ids, "8000"], "venue_id": [f"v{n % venues}" for n in range(listings)] + ["v0"]})
    return table, copies, rules.astype(object), copy_rules.astype(object), frame


def rows_and_groups(**kw):
    return model.training_rows(*some_tables(**kw))


def test_the_rows_are_read_pages_and_their_copies():
    rows, groups = rows_and_groups()
    assert len(rows) == 48 * 3 and "8000" not in set(rows["listing_id"])            # the unread listing is left out
    assert rows["kind"].value_counts().to_dict() == {"unchanged": 48, "day": 48, "hour": 48}
    assert rows["label"].tolist() == [0] * 48 + [1] * 96 and len(groups) == len(rows)
    assert groups.iloc[0] == "v0" and groups.iloc[48] == "v0" and groups.iloc[49] == "v0" and groups.iloc[50] == "v1"
    assert int(rows["rule_failed"].sum()) == 3 + 24


def test_listings_that_were_over_are_not_rows():
    """A listing whose last day had passed when its page was read is counted apart, with its copies."""
    table, copies, rules, copy_rules, frame = some_tables()
    table.loc[table["listing_id"].isin(["9001", "9002"]), "ended"] = True
    table.loc[table["listing_id"] == "9005", "ended"] = None                     # not known to be over: stays
    copies.loc[(copies["listing_id"] == "9007") & (copies["kind"] == "day"), "ended"] = True     # a copy moved back
    rows, groups = model.training_rows(table, copies, rules, copy_rules, frame)
    assert not {"9001", "9002"} & set(rows["listing_id"]) and "9005" in set(rows["listing_id"])
    assert rows["kind"].value_counts().to_dict() == {"unchanged": 46, "hour": 46, "day": 45}
    assert len(groups) == len(rows) == 137


def test_the_rows_refuse_the_forty(monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"8000"}))                 # in the evidence only, and not read
    with pytest.raises(guard.FinalTestLocked):
        rows_and_groups()
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"9003"}))
    table, copies, rules, copy_rules, frame = some_tables()
    with pytest.raises(guard.FinalTestLocked):                                   # among the copies only
        model.training_rows(table[table["listing_id"] != "9003"], copies, rules, copy_rules, frame)


def test_features_hold_no_id():
    rows, _ = rows_and_groups()
    X = model.features(rows)
    assert list(X.columns) == model.FEATURES and len(X) == len(rows)
    for banned in ("listing_id", "venue_id", "outcome", "kind", "size", "label", "rule_failed", "day_form", "ended"):
        assert banned not in X.columns                  # "ended": no row is over, so it could only mark a moved copy
    assert all(str(dtype) == "float64" for dtype in X.dtypes)
    first = model.features(pd.DataFrame([{**dict.fromkeys(ev.COLUMNS), "via": "firecrawl", "title_whole": True,
                                          "day_text": False, "days_listed": 9, "days_coming": 4, "days_found": 1,
                                          "days_any": 2,
                                          "chars": 1200}])).iloc[0]
    assert (first["title_whole"], first["day_text"], first["by_calendar"]) == (1.0, 0.0, 1.0)
    assert (first["days_found_share"], first["days_any_share"], first["chars"]) == (0.25, 0.5, 1200.0)
    assert first["days_coming"] == 4.0 and "days_listed" not in X.columns        # the days the page can show
    assert np.isnan(first["time_text"]) and np.isnan(first["price_text"])       # missing stays missing


def test_missing_values_are_marked_for_the_logistic_model():
    makers = model.models()
    assert list(makers) == ["logistic", "trees"]
    X = pd.DataFrame({"a": [1.0, np.nan, 3.0, 4.0], "b": [np.nan, np.nan, np.nan, np.nan]})
    filled = makers["logistic"][0].fit_transform(X)
    assert filled[:, 0].tolist() == [1.0, 0.0, 3.0, 4.0] and filled[:, 1].tolist() == [0.0] * 4     # missing becomes 0
    assert filled.shape[1] == 4 and filled[:, 2].tolist() == [0.0, 1.0, 0.0, 0.0]                   # and a column marks it
    assert makers["logistic"][-1].class_weight == "balanced" and makers["trees"][-1].class_weight == "balanced"
    makers["trees"].fit(X.assign(b=[0.0, 1.0, np.nan, 1.0]).to_numpy(), [0, 1, 0, 1])                # trees take it as it is


def test_the_trees_take_a_column_that_is_missing_in_every_row():
    """scikit-learn 1.9.1's trees stop on such a column; the model leaves it out and keeps the others' gaps."""
    rng = np.random.default_rng(0)
    X = rng.normal(size=(80, 3))
    y = (X[:, 0] > 0).astype(int)
    X[::7, 1] = np.nan                                             # some values missing in a column that is kept
    with_empty = np.c_[X, np.full(80, np.nan)]
    trees = model.models()["trees"].fit(with_empty, y)
    assert trees[0].keep_.tolist() == [True, True, True, False]
    scores = trees.predict_proba(np.c_[X, rng.normal(size=80)])[:, 1]       # a value there later changes nothing
    assert scores.shape == (80,) and ((scores > 0.5).astype(int) == y).mean() > 0.9
    assert np.isnan(trees[0].transform(with_empty)[::7, 1]).all()            # the gaps reach the trees as gaps


def quick():
    """The logistic model alone: the folds and thresholds do not depend on which model is scored."""
    return {"logistic": model.models()["logistic"]}


def test_copies_stay_in_their_listings_fold():
    rows, groups = rows_and_groups()
    scores = model.held_out_scores(rows, groups, folds=4, inner=3, makers=quick())
    assert len(scores) == len(rows) and scores[["listing_id", "kind"]].values.tolist() == rows[["listing_id", "kind"]].values.tolist()
    assert (scores.groupby("listing_id")["fold"].nunique() == 1).all()


def test_every_venue_is_held_out_once():
    rows, groups = rows_and_groups()
    scores = model.held_out_scores(rows, groups, folds=4, inner=3, makers=quick())
    by_venue = scores.assign(venue=groups.to_numpy()).groupby("venue")["fold"].nunique()
    assert (by_venue == 1).all() and sorted(scores["fold"].unique()) == [0, 1, 2, 3]
    assert scores["score_logistic"].notna().all() and scores["score_logistic"].between(0, 1).all()


def test_threshold_keeps_the_share_of_unchanged_flagged():
    scores = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 0.95, 0.05])
    unchanged = np.array([True] * 10 + [False] * 2)
    t = model.threshold(scores, unchanged, share=0.10)
    assert int((scores[unchanged] >= t).sum()) == 1 and 0.9 < t <= 1.0           # one in ten, and no lower than needed
    assert int((scores[unchanged] >= model.threshold(scores, unchanged, share=0.30)).sum()) == 3
    ties = np.array([0.5] * 10)
    assert int((ties >= model.threshold(ties, np.array([True] * 10), share=0.10)).sum()) == 0   # never more than the share
    assert int((scores[unchanged] >= model.threshold(scores, unchanged, share=0.0)).sum()) == 0
    with pytest.raises(ValueError):
        model.threshold(scores, np.array([False] * 12))


def test_threshold_uses_training_venues_only(monkeypatch):
    rows, groups = rows_and_groups()
    seen = []
    real = model.threshold
    monkeypatch.setattr(model, "threshold", lambda scores, unchanged, share=model.SHARE: seen.append(
        (len(scores), int(np.sum(unchanged)))) or real(scores, unchanged, share))
    scores = model.held_out_scores(rows, groups, folds=4, inner=3, makers=quick())
    sizes = scores["fold"].value_counts().to_dict()
    assert sorted(seen) == sorted((len(rows) - n, (len(rows) - n) // 3) for n in sizes.values())   # the training rows
    assert scores.groupby("fold")["threshold_logistic"].nunique().eq(1).all()


def test_scores_are_the_same_for_the_same_seed():
    rows, groups = rows_and_groups()
    first = model.held_out_scores(rows, groups, folds=4, inner=3, makers=quick())
    again = model.held_out_scores(rows, groups, folds=4, inner=3, makers=quick())
    assert first.to_csv() == again.to_csv()


def test_wilson_interval_matches_known_values():
    low, high = model.wilson(8, 10)
    assert (round(low, 4), round(high, 4)) == (0.4902, 0.9433)
    assert round(model.wilson(0, 10)[1], 4) == 0.2775 and model.wilson(0, 10)[0] == 0.0
    assert round(model.wilson(10, 10)[0], 4) == 0.7225 and model.wilson(10, 10)[1] == 1.0
    assert model.wilson(0, 0) == (None, None)


def some_scores():
    """Twenty unchanged listings and ten copies of each of three kinds, with flags set by hand."""
    kinds = ["unchanged"] * 20 + ["day"] * 10 + ["hour"] * 10 + ["title"] * 10
    frame = pd.DataFrame({"listing_id": [str(n) for n in range(50)], "kind": kinds,
                          "label": [0] * 20 + [1] * 30, "fold": [n % 5 for n in range(50)]})
    frame["rule_failed"] = [n < 2 for n in range(20)] + [n < 5 for n in range(10)] + [False] * 20
    frame["flag_logistic"] = [n in (1, 2, 3) for n in range(20)] + [n >= 3 for n in range(10)] + [n < 6 for n in range(10)] + [True] * 10
    frame["flag_trees"] = [False] * 20 + [n < 5 for n in range(10)] + [n < 7 for n in range(10)] + [False] * 10
    return frame


def test_t1_rows_add_up():
    t1 = model.t1_rows(some_scores())
    assert list(t1["checks"]) == ["rules alone", "rules with the logistic model", "rules with the trees"]
    alone, logistic, trees = t1["checks"].values()
    assert alone["caught"]["all"][:2] == [5, 30] and alone["caught"]["day"][:2] == [5, 10] and alone["caught"]["hour"][:2] == [0, 10]
    assert alone["unchanged flagged"][:2] == [2, 20] and alone["sent on in every hundred"] == 10.0
    assert logistic["caught"]["day"][:2] == [10, 10]                 # five by a rule, seven by the model, two by both
    assert logistic["caught"]["all"][:2] == [26, 30] and logistic["unchanged flagged"][:2] == [4, 20]
    assert trees["caught"]["all"][:2] == [12, 30] and trees["unchanged flagged"][:2] == [2, 20]
    together = [check["caught"]["day, hour and venue"][:2] for check in (alone, logistic, trees)]
    assert together == [[5, 20], [16, 20], [12, 20]]                 # the kinds the choice of model goes by
    for check in t1["checks"].values():
        assert check["caught"]["all"][0] == sum(check["caught"][k][0] for k in ("day", "hour", "title"))
        k, n, share, low, high = check["caught"]["all"]
        assert share == round(k / n, 4) and low <= share <= high
    assert t1["rows"] == {"unchanged": 20, "planted": 30, "by kind": {"day": 10, "hour": 10, "title": 10}}


def test_the_kept_model_follows_the_rule_set_in_advance():
    def t1(logistic, trees):
        def check(caught):
            return {"caught": {kind: [caught[kind], 100, caught[kind] / 100, 0, 1] for kind in caught}}
        return {"checks": {"rules alone": check({"day": 0, "hour": 0, "venue": 0}),
                           "rules with the logistic model": check(logistic), "rules with the trees": check(trees)}}
    same = {"day": 90, "hour": 80, "venue": 70}
    assert model.kept_model(t1(same, same)) == "logistic"
    assert model.kept_model(t1(same, {"day": 92, "hour": 82, "venue": 71})) == "logistic"      # within two points
    assert model.kept_model(t1(same, {"day": 95, "hour": 85, "venue": 72})) == "trees"         # four points more
    assert model.kept_model(t1({"day": 99, "hour": 99, "venue": 99}, same)) == "logistic"
    title_only = {"day": 90, "hour": 80, "venue": 70, "title": 100}
    assert model.kept_model(t1(same, title_only)) == "logistic"                                # titles do not count here


def test_a_planted_error_is_told_from_an_unchanged_listing():
    rows, groups = rows_and_groups()
    scores = model.held_out_scores(rows, groups, folds=4, inner=3)
    t1 = model.t1_rows(scores)
    for name in ("rules with the logistic model", "rules with the trees"):
        caught, flagged = t1["checks"][name]["caught"]["all"], t1["checks"][name]["unchanged flagged"]
        assert caught[2] > 0.7 and flagged[2] < 0.4, (name, caught, flagged)
    assert t1["checks"]["rules alone"]["caught"]["all"][:2] == [24, 96]


def test_the_command_writes_the_scores_the_table_and_the_report(tmp_path, monkeypatch, capsys):
    table, copies, rules, copy_rules, frame = some_tables()
    late = [{**page_row(i, np.random.default_rng(1)), "ended": True, "day_text": None, "days_coming": 0,
             "ended_elsewhere": i != "9103"} for i in ("9101", "9102", "9103")]
    table = ev.as_table([*table.to_dict("records"), *late])                      # three listings that were over
    rules = pd.concat([rules, pd.DataFrame({"listing_id": ["9101", "9102", "9103"], "failed": [True, True, False]})],
                      ignore_index=True).astype(object)
    frame = pd.concat([frame, pd.DataFrame({"id": ["9101", "9102", "9103"], "venue_id": ["v1", "v2", "v3"]})],
                      ignore_index=True)
    no_time = (copies["listing_id"] == "9000") & (copies["kind"] == "hour")      # one listing without a start time
    copies, copy_rules = copies[~no_time.values], copy_rules[~no_time.values]
    folder = tmp_path / "evidence"
    ev.write_evidence(table, folder, day="2026-12-16")
    for name, t in (("planted", copies), ("rules", rules), ("planted_rules", copy_rules)):
        ev.write_csv(t, folder / f"{name}.csv")
    monkeypatch.setattr(model, "load_listings", lambda: frame)
    monkeypatch.setattr(model, "FOLDS", 4)
    monkeypatch.setattr(model, "INNER_FOLDS", 3)
    out, report = tmp_path / "model", tmp_path / "reports" / "t1_part2.md"
    assert model.main(["--evidence", str(folder), "--out", str(out), "--report", str(report)]) == 0
    printed = capsys.readouterr().out
    assert '"kept"' in printed and "9001" not in printed
    t1 = json.loads((out / "t1_part2.json").read_text(encoding="utf-8"))
    assert t1["rows"]["unchanged"] == 48 and t1["kept"] in ("logistic", "trees") and t1["share"] == 0.10
    assert t1["pages"]["over"] == {"listings": 3, "ended at another address": 2} and t1["pages"]["still on"] == 48
    scores = pd.read_csv(out / "scores.csv", dtype=str, encoding="utf-8-sig")
    assert len(scores) == 143 and {"score_logistic", "flag_trees", "fold", "kind"} <= set(scores.columns)
    assert t1["copies a listing"] == [1, 2]
    text = report.read_text(encoding="utf-8")
    assert "rules alone" in text and "Wilson" in text and "| day |" in text and "weights" in text.lower()
    assert "3 listings were over" in text and "for 2 of them the link then led to another address" in text
    assert "[To confirm" in text and "a day to look for" in text and "| words |" in text
    assert "and that were still on" in text and "Planted day, hour and venue errors together" in text
    assert "[To confirm: the bars." in text and "A listing has 1 to 2 copies" in text and "(2 in 3)" in text
