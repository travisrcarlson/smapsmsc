"""Planted errors: copies of build listings with one thing changed, drawn the same way every time."""
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import evidence as ev  # noqa: E402
from intake import guard, planted  # noqa: E402
from intake.merge import similar  # noqa: E402
from intake.store import PageStore  # noqa: E402

FILL = "<p>" + "Welkom in ons theater aan het plein. " * 20 + "</p>"


def url(listing_id):
    return f"https://zaal.nl/agenda/{listing_id}"


def page(title, when="Zondag 20 december 2026, aanvang 20:00 uur", place="Theater aan het Spui, Spui 187, Den Haag",
         price="Kaarten € 12,50"):
    return (f"<html><head><title>{title}</title></head><body><h1>{title}</h1><p>{when}.</p><p>{place}</p>"
            f"<p>{price}</p>{FILL}</body></html>")


def listing(id, title, venue="v1", start="2026-12-20", end=None, time="20:00", end_time=None, price=12.5, top=None):
    return {"id": id, "title": title, "venue_id": venue, "starts_on": pd.Timestamp(start) if start else pd.NaT,
            "ends_on": pd.Timestamp(end) if end else pd.NaT, "start_time": time, "end_time": end_time,
            "price_min": float("nan") if price is None else price,
            "price_max": float("nan") if price is None else (top if top is not None else price)}


def some_listings():
    return pd.DataFrame([
        listing("101", "Kerstconcert in de Grote Zaal", top=20.0),
        listing("102", "Lezing over licht", venue="v2", time="23:30", end_time="00:30"),
        listing("103", "Open dag", venue="v2", time=None, price=None),
        listing("104", "Gratis rondleiding", venue="v3", time="00:30", price=0.0),
        listing("105", "Winterexpositie", venue="v4", start="2026-12-19", end="2026-12-21"),
        listing("106", "Niet gelezen", venue="v1"),
        listing("107", "Kerstconcert in de Grote Zaal (extra)", venue="v5")])


def some_days():
    rows = [("101", "2026-12-20"), ("102", "2026-12-20"), ("103", "2026-12-20"), ("104", "2026-12-20"),
            ("105", "2026-12-19"), ("105", "2026-12-20"), ("105", "2026-12-21"), ("106", "2026-12-20"),
            ("107", "2026-12-20")]
    return pd.DataFrame({"listing_id": [r[0] for r in rows], "day": pd.to_datetime([r[1] for r in rows])})


def some_venues():
    return pd.DataFrame([{"id": "v1", "name": "Theater aan het Spui", "address": "Spui 187", "town": "Den Haag",
                          "lat": 52.0777, "lon": 4.3142},
                         {"id": "v2", "name": "Paard", "address": "Prinsegracht 12", "town": "Den Haag",
                          "lat": 52.0766, "lon": 4.3060},
                         {"id": "v3", "name": "Museum aan Zee", "address": "Harteveltstraat 1", "town": "Den Haag",
                          "lat": 52.1100, "lon": 4.2800},
                         {"id": "v4", "name": "Galerie Noord", "address": "Noordeinde 5", "town": "Den Haag",
                          "lat": 52.0820, "lon": 4.3060},
                         {"id": "v5", "name": "Theater aan het Spui", "address": "Spui 187", "town": "Den Haag",
                          "lat": 52.0777, "lon": 4.3142}])                       # the same hall under a second id


def some_links():
    rows = [("101", "s1"), ("102", "s1"), ("103", "s1"), ("104", "s2"), ("105", "s3"), ("106", "s1"), ("107", "s1")]
    return pd.DataFrame([(i, s, url(i)) for i, s in rows], columns=["listing_id", "source_id", "url"])


READ = {"101", "102", "103", "104", "105", "107"}


def a_store(root):
    store = PageStore(root)
    titles = dict(zip(some_listings()["id"], some_listings()["title"]))
    for listing_id in sorted(READ):
        flags = store.save(url(listing_id), page(titles[listing_id]), url(listing_id), "direct", 200,
                           read_at="2026-12-16T18:00:00Z")
        store.log({"at": "2026-12-16T18:00:00Z", "url": url(listing_id), "host": "zaal.nl", "via": "direct",
                   "outcome": "read", "req": True, "status": 200, "key": flags["key"], "chars": flags["chars"]})
    return store


def plant(seed=planted.SEED, read=READ, listings=None, read_day=None):
    return planted.plant(some_listings() if listings is None else listings, some_days(), some_venues(), some_links(),
                         read, seed=seed, read_day=read_day)


def test_one_copy_for_each_kind_that_applies():
    copies, _ = plant()
    kinds = copies.groupby("listing_id")["kind"].apply(list).to_dict()
    assert kinds["101"] == ["day", "hour", "venue", "title", "price"] == planted.KINDS
    assert kinds["103"] == ["day", "venue", "title"]                       # no start time and no price: no such copy
    assert list(copies.columns) == planted.COPY_COLUMNS
    no_day = some_listings()
    no_day.loc[no_day["id"] == "101", "starts_on"] = pd.NaT
    assert "day" not in plant(listings=no_day)[0].groupby("listing_id")["kind"].apply(list).to_dict()["101"]


def test_a_copy_differs_in_one_thing():
    copies, _ = plant()
    was = some_listings().set_index("id").to_dict("index")
    moved = {"day": {"starts_on", "ends_on", "days"}, "hour": {"start_time", "end_time"}, "venue": {"venue_id"},
             "title": {"title"}, "price": {"price_min", "price_max"}}
    days = some_days().assign(day=lambda f: f["day"].dt.strftime("%Y-%m-%d")).groupby("listing_id")["day"].apply("|".join)
    for copy in copies.to_dict("records"):
        before = {**was[copy["listing_id"]], "days": days[copy["listing_id"]]}
        changed = {c for c in planted.COPY_COLUMNS[3:]
                   if not (ev.is_missing(copy[c]) and ev.is_missing(before[c])) and str(copy[c]) != str(before[c])}
        assert changed and changed <= moved[copy["kind"]], (copy["listing_id"], copy["kind"], changed)


def test_days_move_with_the_start():
    copies, _ = plant()
    copy = copies[(copies["listing_id"] == "105") & (copies["kind"] == "day")].iloc[0]
    step = int(copy["size"])
    assert step in planted.DAY_SIZES
    want = [(pd.Timestamp(d) + pd.Timedelta(days=step)).strftime("%Y-%m-%d") for d in ("2026-12-19", "2026-12-20", "2026-12-21")]
    assert copy["days"].split("|") == want
    assert (ev.iso_day(copy["starts_on"]), ev.iso_day(copy["ends_on"])) == (want[0], want[-1])


def test_a_moved_hour_stays_in_its_day():
    for seed in range(40):
        copies, _ = plant(seed=seed)
        hours = copies[copies["kind"] == "hour"].set_index("listing_id")
        assert int(hours.loc["102", "size"]) in (-120, -60) and hours.loc["102", "start_time"] in ("21:30", "22:30")
        assert int(hours.loc["104", "size"]) in (30, 60) and hours.loc["104", "start_time"] in ("01:00", "01:30")
        assert int(hours.loc["101", "size"]) in planted.HOUR_SIZES
    late = plant(seed=3)[0]
    late = late[(late["listing_id"] == "102") & (late["kind"] == "hour")].iloc[0]
    assert late["end_time"] == {"21:30": "22:30", "22:30": "23:30"}[late["start_time"]]     # the end moves with it


def test_a_swapped_venue_or_title_is_another_one():
    names = some_venues().set_index("id")["name"].to_dict()
    titles = some_listings().set_index("id")["title"].to_dict()
    for seed in range(40):
        copies, _ = plant(seed=seed)
        for copy in copies[copies["kind"] == "venue"].to_dict("records"):
            was = some_listings().set_index("id").loc[copy["listing_id"], "venue_id"]
            assert copy["venue_id"] != was and names[copy["venue_id"]] != names[was], copy["listing_id"]
        for copy in copies[copies["kind"] == "title"].to_dict("records"):
            assert not similar(copy["title"], titles[copy["listing_id"]]), copy["listing_id"]
        venue = copies[copies["kind"] == "venue"].set_index("listing_id")
        assert (venue.loc["101", "venue_id"], venue.loc["101", "size"]) == ("v2", "same_source")   # v5 has v1's name
        assert venue.loc["104", "size"] == "random" and venue.loc["105", "size"] == "random"       # one venue a source
        title = copies[copies["kind"] == "title"].set_index("listing_id")
        assert title.loc["101", "size"] == "same_source" and title.loc["101", "title"] in (
            "Lezing over licht", "Open dag", "Niet gelezen")                    # not its own 'extra' night
        assert title.loc["104", "size"] == "random"


def test_price_sizes():
    seen = set()
    for seed in range(40):
        copies, _ = plant(seed=seed)
        price = copies[copies["kind"] == "price"].set_index("listing_id")
        assert (price.loc["104", "size"], price.loc["104", "price_min"], price.loc["104", "price_max"]) == ("free_to_10", 10.0, 10.0)
        size, low, top = price.loc["101", "size"], price.loc["101", "price_min"], price.loc["101", "price_max"]
        assert (size, low, top) in (("+5", 17.5, 25.0), ("x2", 25.0, 40.0), ("to_free", 0.0, 0.0))
        seen.add(size)
    assert seen == {"+5", "x2", "to_free"}


def test_sizes_are_the_same_for_the_same_seed():
    first, record = plant()
    again, record_again = plant()
    assert first.to_csv() == again.to_csv() and record == record_again and record["seed"] == 20261217
    assert any(plant(seed=s)[0].to_csv() != first.to_csv() for s in (1, 2, 3))


def test_only_read_pages_are_copied():
    copies, record = plant()
    assert "106" not in set(copies["listing_id"]) and set(copies["listing_id"]) == READ
    assert plant(read=set())[0].empty and record["listings"] == len(READ)


def last_day_of(copy):
    days = [d for d in str(copy["days"]).split("|") if d]
    ends = [] if ev.is_missing(copy["ends_on"]) else [pd.Timestamp(copy["ends_on"]).strftime("%Y-%m-%d")]
    return max([*(days or [pd.Timestamp(copy["starts_on"]).strftime("%Y-%m-%d")]), *ends])


def test_a_listing_that_was_over_when_its_page_was_read_gets_no_copy():
    """The desk checks a listing when it is gathered. One whose last day had passed by the read is not a test."""
    read_day = {i: "2026-12-16" for i in READ}
    copies, record = plant(read_day={**read_day, "105": "2026-12-22"})            # 105 ran until 21 December
    assert "105" not in set(copies["listing_id"]) and set(copies["listing_id"]) == READ - {"105"}
    assert record["over"] == 1 and record["listings"] == 5
    on_its_last_day, _ = plant(read_day={**read_day, "105": "2026-12-21"})        # read on its last day: still on
    assert "105" in set(on_its_last_day["listing_id"])
    assert plant()[1]["over"] == 0 and "105" in set(plant()[0]["listing_id"])     # no read days given: as before


def test_a_day_error_never_moves_a_listing_wholly_before_its_read_day():
    """Moved a week back, a listing read on its own day would be over, and the desk does not check what is over."""
    read_day = {i: "2026-12-20" for i in READ}                                    # each read on its day (105: mid-run)
    sizes = set()
    for seed in range(40):
        copies, _ = plant(seed=seed, read_day=read_day)
        for copy in copies[copies["kind"] == "day"].to_dict("records"):
            assert last_day_of(copy) >= read_day[copy["listing_id"]], (seed, copy["listing_id"], copy["size"])
            sizes.add((copy["listing_id"] == "105", copy["size"]))
    assert {size for long_run, size in sizes if not long_run} == {"1", "7"}       # one-day listings: only forward
    assert {size for long_run, size in sizes if long_run} == {"-1", "1", "7"}     # 105 still ends on the 20th at -1
    free = {c["size"] for seed in range(40) for c in plant(seed=seed)[0].to_dict("records") if c["kind"] == "day"}
    assert free == {"-7", "-1", "1", "7"}                                        # no read days given: all four sizes


def test_planted_never_holds_final_ids(monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"103"}))
    with pytest.raises(guard.FinalTestLocked):
        plant()


def test_record_counts_add_up():
    copies, record = plant()
    assert record["copies"] == len(copies) == sum(sum(sizes.values()) for sizes in record["by_kind"].values())
    assert set(record["by_kind"]) == set(planted.KINDS)
    assert record["by_kind"]["day"] and set(record["by_kind"]["day"]) <= {str(s) for s in planted.DAY_SIZES}
    assert json.loads(json.dumps(record)) == record                              # plain values only


def test_planted_evidence_reads_the_same_page(tmp_path):
    copies, _ = plant()
    table = planted.planted_evidence(copies, some_links(), some_venues(), a_store(tmp_path))
    assert list(table.columns) == [*ev.COLUMNS, "kind", "size"] and len(table) == len(copies)
    assert table[["listing_id", "kind"]].values.tolist() == copies[["listing_id", "kind"]].values.tolist()
    by = table.set_index(["listing_id", "kind"])
    assert by.loc[("101", "day"), "day_text"] is False and by.loc[("101", "day"), "title_whole"] is True
    assert by.loc[("101", "hour"), "time_text"] is False and by.loc[("101", "hour"), "day_text"] is True
    assert by.loc[("101", "venue"), "venue_name"] is False and by.loc[("101", "title"), "title_whole"] is False
    assert by.loc[("101", "price"), "price_text"] is False and by.loc[("101", "price"), "time_text"] is True
    assert by.loc[("105", "title"), "days_listed"] == 3 and by.loc[("105", "title"), "days_found"] == 1   # its own days
    assert set(by["outcome"]) == {"read"} and "Kerstconcert" not in table.to_csv() and "zaal.nl" not in table.to_csv()


def test_the_command_writes_three_tables_and_prints_counts(tmp_path, monkeypatch, capsys):
    a_store(tmp_path / "elsewhere" / "pages")
    for name, made in (("load_listings", some_listings), ("load_occurrences", some_days), ("load_links", some_links),
                       ("load_venues", some_venues)):
        monkeypatch.setattr(planted, name, made)
    monkeypatch.setattr(planted, "snapshot_meta", lambda: {"day": "2026-12-16"})
    out = tmp_path / "local"
    assert planted.main(["--pages", str(tmp_path / "elsewhere" / "pages"), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert '"listings": 6' in printed and '"copies": ' in printed and "Kerstconcert" not in printed
    record = json.loads((out / "planted_record.json").read_text(encoding="utf-8"))
    table = ev.read_evidence(out / "planted.csv")
    rules = pd.read_csv(out / "planted_rules.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert len(table) == len(rules) == record["copies"] and record["seed"] == planted.SEED
    assert rules[["listing_id", "kind"]].values.tolist() == table[["listing_id", "kind"]].values.tolist()
    assert set(rules["failed"]) <= {"True", "False"} and "True" in set(rules["failed"])       # a moved day is caught
