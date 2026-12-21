"""The samples of part 4a: which rows each batch runs, drawn once and by seed."""
import hashlib
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import agent_run as ar  # noqa: E402
from intake import cases, guard, samples  # noqa: E402


@pytest.fixture(scope="module")
def committed():
    scores, rules, planted_rules, kept, _ = ar.tables()
    return scores, cases.doubtful(scores, rules, planted_rules, kept)


def pairs(rows):
    return {(str(i), kind) for i, kind in rows}


def test_samples_are_the_same_for_the_same_seed(committed):
    first, again = samples.draw_samples(*committed), samples.draw_samples(*committed)
    assert first == again and first["seed"] == samples.SEED == 20261222


def test_a_shuffled_table_gives_the_same_draw(committed):
    scores, doubtful = committed
    mixed = samples.draw_samples(scores.sample(frac=1, random_state=1), doubtful.sample(frac=1, random_state=2))
    assert mixed == samples.draw_samples(scores, doubtful)


def test_samples_change_with_the_seed(committed):
    first, other = samples.draw_samples(*committed), samples.draw_samples(*committed, seed=1)
    assert first["t1"] != other["t1"] and first["wayb"] != other["wayb"] and first["real"] == other["real"]


def test_t1_rows_are_doubtful_copies_and_way_b_rows_are_not_doubtful(committed):
    scores, doubtful = committed
    drawn, sent_on = samples.draw_samples(scores, doubtful), pairs(doubtful[["listing_id", "kind"]].values)
    assert pairs(drawn["t1"]) <= sent_on and all(kind != "unchanged" for _, kind in drawn["t1"])
    assert not pairs(drawn["wayb"]) & sent_on
    assert pairs(drawn["wayb"]) <= pairs(scores[["listing_id", "kind"]].values)
    for name in ("t1", "wayb", "real"):
        assert len(pairs(drawn[name])) == len(drawn[name])                       # without replacement


def test_no_row_of_a_listing_the_agent_was_mended_on(committed):
    drawn = samples.draw_samples(*committed)
    assert samples.MENDED_ON == ("0", "6", "37", "65")
    assert not {i for name in ("t1", "wayb") for i, _ in drawn[name]} & set(samples.MENDED_ON)


def test_real_is_every_doubtful_listing_as_it_is(committed):
    _, doubtful = committed
    real = samples.draw_samples(*committed)["real"]
    assert pairs(real) == pairs(doubtful.loc[doubtful["kind"] == "unchanged", ["listing_id", "kind"]].values)
    assert [int(i) for i, _ in real] == sorted(int(i) for i, _ in real)
    assert {"6", "37", "65"} <= {i for i, _ in real}


def test_samples_never_hold_final_ids(committed, monkeypatch):
    drawn = samples.draw_samples(*committed)
    guard.refuse_final({i for name in ("real", "t1", "wayb") for i, _ in drawn[name]}, "the samples")
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({str(committed[0].iloc[0]["listing_id"])}))
    with pytest.raises(guard.FinalTestLocked):
        samples.draw_samples(*committed)


def test_sizes_on_the_committed_tables(committed):
    drawn = samples.draw_samples(*committed)
    count = lambda name: {k: sum(kind == k for _, kind in drawn[name]) for k in dict.fromkeys(kind for _, kind in drawn[name])}
    assert len(drawn["real"]) == 54
    assert count("t1") == {"day": 50, "hour": 50, "venue": 50, "title": 25, "price": 25} == samples.T1_COPIES
    assert count("wayb") == {"unchanged": 60, "day": 10, "hour": 10, "venue": 20} == samples.WAY_B
    assert drawn["drawn_from"] == {"t1": {"day": 449, "hour": 429, "venue": 358, "title": 515, "price": 182},
                                   "wayb": {"unchanged": 500, "day": 101, "hour": 100, "venue": 193}}


def test_a_small_group_gives_all_it_has():
    scores = pd.DataFrame([{"listing_id": str(i), "kind": k} for i in (101, 102, 103) for k in ("unchanged", "day")])
    doubtful = pd.DataFrame([{"listing_id": "101", "kind": "day", "why": "model"}])
    drawn = samples.draw_samples(scores, doubtful)
    assert drawn["t1"] == [["101", "day"]] and drawn["drawn_from"]["t1"]["day"] == 1
    assert pairs(drawn["wayb"]) == {("101", "unchanged"), ("102", "unchanged"), ("103", "unchanged"), ("102", "day"), ("103", "day")}


def test_way_b_rows_carry_no_reason(committed):
    _, doubtful = committed
    drawn = samples.draw_samples(*committed)
    way_b = samples.rows_of(drawn, "wayb", doubtful)
    assert list(way_b.columns) == ["listing_id", "kind", "why"] and set(way_b["why"]) == {""} and len(way_b) == 100
    t1 = samples.rows_of(drawn, "t1", doubtful)
    assert all(t1["why"]) and [[i, k] for i, k in t1[["listing_id", "kind"]].values] == drawn["t1"]
    assert samples.rows_of(drawn, "again", doubtful).equals(samples.rows_of(drawn, "real", doubtful))
    with pytest.raises(ValueError, match="not doubtful"):
        samples.rows_of({"t1": [["1", "day"]]}, "t1", doubtful.iloc[:0])


def test_a_second_draw_is_refused(tmp_path, capsys):
    path = tmp_path / "part4a.json"
    digest = samples.write_samples({"seed": 1}, path)
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        samples.write_samples({"seed": 2}, path)
    assert json.loads(path.read_text(encoding="utf-8")) == {"seed": 1}
    assert samples.main(["--out", str(path)]) == 1
    assert "drawn already" in capsys.readouterr().out


def test_the_command_prints_counts_only(tmp_path, capsys):
    assert samples.main(["--out", str(tmp_path / "x.json")]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["rows"] == {"real": 54, "t1": 200, "wayb": 100} and set(said) == {"rows", "drawn_from", "seed", "sha256"}


def test_a_changed_samples_file_is_refused(tmp_path, monkeypatch):
    path = tmp_path / "part4a.json"
    monkeypatch.setattr(samples, "SAMPLES_SHA256", samples.write_samples({"seed": 1}, path))
    assert samples.load_samples(path) == {"seed": 1}
    path.write_text(path.read_text(encoding="utf-8").replace("1", "2"), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        samples.load_samples(path)
    with pytest.raises(FileNotFoundError):
        samples.load_samples(tmp_path / "none.json")


@pytest.mark.skipif(not samples.SAMPLES_FILE.exists(), reason="the draw is not made yet")
def test_the_committed_samples_are_the_draw(committed):
    kept, made = samples.load_samples(), samples.draw_samples(*committed)
    assert {k: v for k, v in kept.items() if k != "commit"} == {k: v for k, v in made.items() if k != "commit"}
