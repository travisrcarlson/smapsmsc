"""The tag-set draw: seeded, from read build listings only, each rule-made tag topped up to a floor."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy", reason="needs the pinned packages (Python 3.12 or later)")
pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import guard  # noqa: E402
from intake import tagset as ts  # noqa: E402
from intake.tagset import TAGS, draw_tag_set, in_order, rule_flags  # noqa: E402

SHARE = {"kid": 0.02, "learn": 0.10, "both": 0.13, "teens": 0.18, "groups": 0.22, "solo": 0.28, "date": 0.30}


def some_listings(n=400, seed=5):
    """Made-up build listings with the platform's own tag fields; ids 9000 and up are never among the forty."""
    rng = np.random.default_rng(seed)
    on = {tag: rng.random(n) < share for tag, share in SHARE.items()}
    suits = [[t for t, name in (("kids", "kid"), ("date", "date"), ("solo", "solo"), ("groups", "groups"),
                                ("teens", "teens")) if on[name][i]] for i in range(n)]
    return pd.DataFrame({"id": [str(9000 + i) for i in range(n)], "title": [f"Titel {i}" for i in range(n)],
                         "kids": on["kid"] & (rng.random(n) < 0.8), "suits": suits, "learn": on["learn"],
                         "part": np.where(on["both"], "both", np.where(rng.random(n) < 0.6, "watch", "join"))})


def all_read(listings, unread=()):
    return pd.DataFrame({"listing_id": listings["id"],
                         "outcome": ["not_read" if i in set(unread) else "read" for i in listings["id"]]})


def test_rule_flags_come_from_the_snapshots_own_fields():
    listings = pd.DataFrame({"id": ["9001", "9002", "9003", "9004"],
                             "kids": [True, False, False, False],
                             "suits": [[], ["kids", "groups"], ["date", "solo", "teens"], []],
                             "learn": [False, True, False, False], "part": ["watch", "join", "both", None]})
    flags = rule_flags(listings)
    assert list(flags.columns) == TAGS == ["kid", "date", "solo", "groups", "teens", "learn", "both"]
    assert flags.index.tolist() == ["9001", "9002", "9003", "9004"] and flags.dtypes.eq(bool).all()
    assert flags.loc["9001"].tolist() == [True, False, False, False, False, False, False]     # the kids box alone
    assert flags.loc["9002"].tolist() == [True, False, False, True, False, True, False]       # "kids" in suits
    assert flags.loc["9003"].tolist() == [False, True, True, False, True, False, True]
    assert not flags.loc["9004"].any()


def test_draw_is_the_same_for_the_same_seed():
    listings = some_listings()
    first, record = draw_tag_set(listings, all_read(listings))
    again, record_again = draw_tag_set(listings, all_read(listings))
    pd.testing.assert_frame_equal(first, again)
    assert record == record_again and record["seed"] == 20261216


def test_draw_does_not_depend_on_the_order_of_the_rows():
    listings = some_listings()
    first, _ = draw_tag_set(listings, all_read(listings))
    mixed = listings.sample(frac=1, random_state=1)
    again, _ = draw_tag_set(mixed, all_read(mixed).sample(frac=1, random_state=2))
    pd.testing.assert_frame_equal(first, again)


def test_draw_changes_with_the_seed():
    listings = some_listings()
    first, _ = draw_tag_set(listings, all_read(listings))
    other, _ = draw_tag_set(listings, all_read(listings), seed=20261217)
    assert set(first["listing_id"]) != set(other["listing_id"])


def test_a_hundred_at_random_then_the_top_ups():
    listings = some_listings()
    tag_set, record = draw_tag_set(listings, all_read(listings))
    assert (tag_set["drawn_as"] == "random").sum() == 100 == record["drawn"]["random"]
    assert tag_set["listing_id"].is_unique and len(tag_set) == record["drawn"]["all"]
    top_ups = tag_set.loc[tag_set["drawn_as"] != "random", "drawn_as"]
    assert len(top_ups) == record["drawn"]["top_up"] > 0
    assert set(top_ups) <= {f"top-up:{tag}" for tag in TAGS}
    flags = rule_flags(listings)
    for row in tag_set[tag_set["drawn_as"] != "random"].itertuples():
        assert flags.loc[row.listing_id, row.drawn_as.split(":")[1]]          # a top-up is flagged for its tag


def test_every_tag_reaches_the_floor_or_runs_out():
    listings = some_listings()
    tag_set, record = draw_tag_set(listings, all_read(listings))
    flags = rule_flags(listings)
    in_set = flags.loc[tag_set["listing_id"]].sum()
    eligible = flags.sum()
    assert eligible["kid"] < 25 <= eligible["learn"]                           # the made-up data has one tag that runs out
    for tag in TAGS:
        assert in_set[tag] >= min(25, eligible[tag]), tag
        assert record["tags"][tag] == {"eligible_flagged": int(eligible[tag]), "in_set": int(in_set[tag]),
                                       "topped_up": int((tag_set["drawn_as"] == f"top-up:{tag}").sum())}
    assert in_set["kid"] == eligible["kid"]                                    # all of the rare tag's listings are in


def test_tags_are_topped_up_from_the_rarest():
    listings = some_listings()
    _, record = draw_tag_set(listings, all_read(listings))
    counts = [record["tags"][tag]["eligible_flagged"] for tag in record["order"]]
    assert counts == sorted(counts) and sorted(record["order"]) == sorted(TAGS)


def test_only_read_pages_are_eligible():
    listings = some_listings()
    unread = listings["id"].iloc[::2].tolist()
    tag_set, record = draw_tag_set(listings, all_read(listings, unread))
    assert not set(tag_set["listing_id"]) & set(unread)
    assert record["build"] == 400 and record["read"] == 200 == record["eligible"]


def test_guide_examples_are_never_drawn():
    listings = some_listings()
    first, _ = draw_tag_set(listings, all_read(listings))
    kept_out = first["listing_id"].head(30).tolist()
    tag_set, record = draw_tag_set(listings, all_read(listings), exclude=kept_out + ["123456"])   # one is no listing
    assert not set(tag_set["listing_id"]) & set(kept_out)
    assert record["kept_out"] == 30 and record["eligible"] == 370


def test_tag_draw_never_holds_final_ids():
    listings = some_listings()
    listings.loc[3, "id"] = next(iter(guard.FINAL_IDS))
    with pytest.raises(guard.FinalTestLocked, match="draw_tag_set"):
        draw_tag_set(listings, all_read(listings))


def test_form_order_is_a_shuffle_of_the_whole_set():
    listings = some_listings()
    tag_set, _ = draw_tag_set(listings, all_read(listings))
    assert sorted(tag_set["form_order"]) == list(range(1, len(tag_set) + 1))
    assert tag_set["form_order"].tolist() == sorted(tag_set["form_order"])     # the file is in form order
    kinds = tag_set["drawn_as"].eq("random").tolist()
    assert not all(kinds[:100]) and any(kinds[100:])                           # top-ups are mixed in, not at the end
    assert tag_set["listing_id"].tolist() != in_order(tag_set["listing_id"])   # and the set is not in id order


def test_a_top_up_stops_at_the_floor():
    listings = some_listings()
    tag_set, record = draw_tag_set(listings, all_read(listings))
    flags = rule_flags(listings)
    so_far = set(tag_set.loc[tag_set["drawn_as"] == "random", "listing_id"])
    for tag in record["order"]:
        before = int(flags.loc[list(so_far), tag].sum())
        so_far |= set(tag_set.loc[tag_set["drawn_as"] == f"top-up:{tag}", "listing_id"])
        after = int(flags.loc[list(so_far), tag].sum())
        if record["tags"][tag]["topped_up"]:
            assert before < 25 and after == min(25, record["tags"][tag]["eligible_flagged"]), tag
        else:
            assert before >= min(25, record["tags"][tag]["eligible_flagged"]), tag


def test_the_draw_is_the_same_in_another_process():
    """Text hashes differ from one Python process to the next; the draw must not."""
    script = ("import sys; sys.path.insert(0, sys.argv[1]); import test_tagset as t; "
              "from intake.tagset import draw_tag_set; l = t.some_listings(); "
              "s, r = draw_tag_set(l, t.all_read(l)); print(r['ids_sha256'], '-'.join(s['listing_id']))")
    seen = set()
    for hash_seed in ("1", "2"):
        done = subprocess.run([sys.executable, "-c", script, str(Path(__file__).parent)], capture_output=True,
                              text=True, cwd=Path(__file__).parent.parent, env={**os.environ, "PYTHONHASHSEED": hash_seed})
        assert done.returncode == 0, done.stderr[-500:]
        seen.add(done.stdout.strip())
    listings = some_listings()
    tag_set, record = draw_tag_set(listings, all_read(listings))
    assert seen == {record["ids_sha256"] + " " + "-".join(tag_set["listing_id"])}


def test_record_holds_group_sizes():
    listings = some_listings()
    tag_set, record = draw_tag_set(listings, all_read(listings))
    assert set(record) >= {"seed", "n_random", "floor", "build", "read", "kept_out", "eligible", "tags", "order",
                           "drawn", "ids_sha256", "numpy"}
    assert record["n_random"] == 100 and record["floor"] == 25 and record["numpy"] == np.__version__
    assert record["drawn"]["random"] + record["drawn"]["top_up"] == record["drawn"]["all"] == len(tag_set)
    assert len(record["ids_sha256"]) == 64
    json.dumps(record)                                                         # plain numbers and text only
    assert not any("Titel" in str(value) for value in record.values())


def test_a_small_set_is_drawn_whole():
    listings = some_listings(60)
    tag_set, record = draw_tag_set(listings, all_read(listings))
    assert len(tag_set) == 60 and record["drawn"] == {"random": 60, "top_up": 0, "all": 60}


def _a_repo(tmp_path, monkeypatch, approved=True, n=400):
    import intake
    listings = some_listings(n)
    monkeypatch.setattr(intake, "DATA", tmp_path / "data")
    monkeypatch.setattr(intake, "ROOT", tmp_path)
    monkeypatch.setattr(ts, "load_listings", lambda: listings)
    (tmp_path / "data" / "tag_set").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    all_read(listings).to_csv(tmp_path / "data" / "reads.csv", index=False)
    (tmp_path / "data" / "tag_set" / "guide_examples.json").write_text(
        json.dumps({"listing_ids": listings["id"].head(5).tolist()}), encoding="utf-8")
    status = "**Status: approved by Travis on 2026-12-20.**" if approved else "**Status: Claude's draft. Not approved.**"
    (tmp_path / "docs" / "tag-definitions.md").write_text(f"# Tag definitions\n\n{status}\n", encoding="utf-8")
    return listings


def test_the_command_draws_once(tmp_path, monkeypatch, capsys):
    listings = _a_repo(tmp_path, monkeypatch)
    assert ts.main([]) == 0
    drawn = pd.read_csv(tmp_path / "data" / "tag_set" / "tag_set.csv", dtype=str)
    record = json.loads((tmp_path / "data" / "tag_set" / "draw_record.json").read_text(encoding="utf-8"))
    assert list(drawn.columns) == ["listing_id", "drawn_as", "form_order"] and len(drawn) == record["drawn"]["all"]
    assert not set(drawn["listing_id"]) & set(listings["id"].head(5)) and record["kept_out"] == 5
    assert record["drawn_at"].endswith("Z") and record["definitions"] == "approved by Travis on 2026-12-20"
    assert "Titel" not in capsys.readouterr().out
    before = (tmp_path / "data" / "tag_set" / "tag_set.csv").read_bytes()
    assert ts.main([]) == 2 and "already drawn" in capsys.readouterr().out
    assert (tmp_path / "data" / "tag_set" / "tag_set.csv").read_bytes() == before


def test_the_command_waits_for_approved_definitions(tmp_path, monkeypatch, capsys):
    _a_repo(tmp_path, monkeypatch, approved=False)
    assert ts.main([]) == 2 and "not approved" in capsys.readouterr().out
    assert not (tmp_path / "data" / "tag_set" / "tag_set.csv").exists()
