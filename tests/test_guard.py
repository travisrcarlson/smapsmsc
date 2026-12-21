"""The final-test listings, the forty in place and the forty retired, are shut out of every build step."""
import hashlib
import json

import pytest

from intake import DATA, guard


def _with_pandas():
    """The loaders and their made-up tables; the two tests that use them are skipped where pandas is missing."""
    pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")
    from intake import snapshot
    from tests.test_snapshot import _tables, ex
    return snapshot, _tables, ex


def test_ids_file_has_forty_and_matches_its_hash():
    data = json.loads((DATA / "final_test" / "ids.json").read_text(encoding="utf-8"))
    ids, retired = data["ids"], data.get("retired", [])
    assert len(ids) == 40 == len(set(ids)) and all(isinstance(i, str) for i in ids)
    assert hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest() == data["sha256_of_sorted_ids"]
    assert len(retired) == (40 if data.get("set") == 2 else 0) and not set(ids) & set(retired)
    assert guard.FINAL_IDS == frozenset(ids) | frozenset(retired)


def test_guard_refuses_both_sets(tmp_path, monkeypatch):
    """Once a second forty is in place, the first stay shut out with them."""
    (tmp_path / "final_test").mkdir()
    (tmp_path / "final_test" / "ids.json").write_text(
        json.dumps({"set": 2, "ids": ["900", "901"], "retired": ["3", "7"]}), encoding="utf-8")
    both = guard._load_ids(root=tmp_path)
    assert both == frozenset({"900", "901", "3", "7"})
    monkeypatch.setattr(guard, "FINAL_IDS", both)
    for one in (900, "3"):
        with pytest.raises(guard.FinalTestLocked, match="tag draw: 1 of the final-test listings"):
            guard.refuse_final([1, 2, one], "tag draw")
    guard.refuse_final([1, 2, 899], "tag draw")


def test_refuse_final_raises_and_names_the_step(monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"3", "7"}))
    guard.refuse_final(["1", "2"], "tag draw")
    with pytest.raises(guard.FinalTestLocked, match="tag draw") as err:
        guard.refuse_final([1, 3, 7], "tag draw")       # ids arrive as numbers too
    assert "2 of the final-test listings" in str(err.value)


def test_guard_refuses_final_id_from_every_loader(tmp_path, monkeypatch):
    snapshot, _tables, ex = _with_pandas()
    ex.write_snapshot(_tables(), frozenset(), tmp_path, "2026-12-16")    # nothing split off: a leak
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"3"}))
    for loader in (snapshot.load_listings, snapshot.load_occurrences, snapshot.load_links):
        with pytest.raises(guard.FinalTestLocked, match=loader.__name__):
            loader(root=tmp_path)
    snapshot.load_venues(root=tmp_path)
    snapshot.load_sources(root=tmp_path)


def test_final_files_are_not_read_by_build_loaders(tmp_path, monkeypatch):
    snapshot, _tables, ex = _with_pandas()
    ex.write_snapshot(_tables(), frozenset({"3", "7"}), tmp_path, "2026-12-16")
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"3", "7"}))
    for name in ("listings.csv", "occurrences.csv", "links.csv"):
        (tmp_path / "final_test" / name).write_text("not a table", encoding="utf-8")
    assert len(snapshot.load_listings(root=tmp_path)) == 8
    assert len(snapshot.load_occurrences(root=tmp_path)) == 8 and len(snapshot.load_links(root=tmp_path)) == 8


def test_final_test_is_open_only_with_an_unlock_for_this_commit(tmp_path):
    assert guard.final_test_open(root=tmp_path, commit="abc123") is False
    (tmp_path / "final_test").mkdir()
    (tmp_path / "final_test" / "unlock.json").write_text(json.dumps({"commit": "abc123"}), encoding="utf-8")
    assert guard.final_test_open(root=tmp_path, commit="abc123") is True
    assert guard.final_test_open(root=tmp_path, commit="def456") is False
    assert guard.final_test_open(root=tmp_path, commit=None) is False
