"""The cases: each doubtful listing put together with its own saved page, for the agent to check."""
import json
from collections import Counter

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

import intake  # noqa: E402
from intake import cases, guard, planted  # noqa: E402
from intake import evidence as ev  # noqa: E402
from intake.store import PageStore  # noqa: E402

EURO = chr(0x20AC)
FILL = "<p>" + "Welkom in ons theater aan het plein. " * 20 + "</p>"
READ_AT = "2026-12-16T18:00:00Z"


def url(listing_id):
    return f"https://zaal.nl/agenda/{listing_id}"


def page(title, when='Zondag <time datetime="2026-12-20T20:00">20 december 2026</time>, aanvang 20:00 uur',
         place="Theater aan het Spui, Spui 187, Den Haag", price=f"Kaarten {EURO} 12,50"):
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
        listing("102", "Lezing over licht", venue="v2", time="19:30"),
        listing("103", "Open dag", venue="v2", start="2026-12-18", time=None, price=None),
        listing("105", "Winterexpositie", venue="v4", start="2026-12-14", end="2026-12-21"),
        listing("106", "Niet gelezen", venue="v1"),
        listing("107", "Kerstconcert in de Grote Zaal (extra)", venue="v5"),
        listing("108", "Oud en nieuw in de foyer", venue="v1", start="2026-12-31", time="22:00", price=0.0)])


def some_days():
    rows = [("101", "2026-12-20"), ("102", "2026-12-20"), ("103", "2026-12-18"), ("105", "2026-12-14"),
            ("105", "2026-12-15"), ("105", "2026-12-19"), ("105", "2026-12-20"), ("105", "2026-12-21"),
            ("106", "2026-12-20"), ("107", "2026-12-20"), ("108", "2026-12-31")]
    return pd.DataFrame({"listing_id": [r[0] for r in rows], "day": pd.to_datetime([r[1] for r in rows])})


def some_venues():
    return pd.DataFrame([{"id": "v1", "name": "Theater aan het Spui", "address": "Spui 187", "town": "Den Haag",
                          "lat": 52.0777, "lon": 4.3142},
                         {"id": "v2", "name": "Paard", "address": "Prinsegracht 12", "town": "Den Haag",
                          "lat": 52.0766, "lon": 4.3060},
                         {"id": "v4", "name": "Galerie Noord", "address": "Noordeinde 5", "town": "Den Haag",
                          "lat": 52.0820, "lon": 4.3060},
                         {"id": "v5", "name": "Theater aan het Spui", "address": "Spui 187", "town": "Den Haag",
                          "lat": 52.0777, "lon": 4.3142}])                       # the same hall under a second id


def some_links():
    rows = [("101", "s1"), ("102", "s1"), ("103", "s1"), ("105", "s3"), ("106", "s1"), ("107", "s1"), ("108", "s1")]
    return pd.DataFrame([(i, s, url(i)) for i, s in rows], columns=["listing_id", "source_id", "url"])


READ = {"101", "102", "103", "105", "107", "108"}


def a_store(root, sealed=False):
    store = PageStore(root)
    titles = dict(zip(some_listings()["id"], some_listings()["title"]))
    for listing_id in sorted(READ):
        flags = store.save(url(listing_id), page(titles[listing_id]), url(listing_id), "direct", 200, read_at=READ_AT)
        store.log({"at": READ_AT, "url": url(listing_id), "host": "zaal.nl", "via": "direct", "outcome": "read",
                   "req": True, "status": 200, "key": flags["key"], "chars": flags["chars"]})
    return PageStore(root, sealed=True) if sealed else store


def which(*rows):
    return pd.DataFrame([{"listing_id": i, "kind": k, "why": w} for i, k, w in rows], columns=["listing_id", "kind", "why"])


def some_copies():
    copies, _ = planted.plant(some_listings(), some_days(), some_venues(), some_links(), READ,
                              read_day={i: READ_AT[:10] for i in READ})
    return copies


def build(tmp_path, rows, copies=None, listings=None, days=None, links=None, store=None):
    return cases.build_cases(which(*rows), some_listings() if listings is None else listings,
                             some_days() if days is None else days, some_venues(),
                             some_links() if links is None else links, store or a_store(tmp_path), copies=copies)


# ---- which listings go to the agent

def test_route_takes_over_first_then_no_page_then_agent():
    read = {"outcome": "read", "ended": False}
    assert cases.route({"outcome": "read", "ended": True}, True, True) == "over"
    assert cases.route({"outcome": "gone", "ended": True}, True, True) == "over"         # over comes first
    assert cases.route({"outcome": "gone", "ended": None}, True, True) == "no_page"
    assert cases.route({"outcome": "none", "ended": None}, False, False) == "no_page"
    assert cases.route(None, True, True) == "no_page"
    assert cases.route(read, True, False) == "agent" and cases.route(read, False, True) == "agent"
    assert cases.route(read, False, False) == "pass"
    assert cases.route({"outcome": "read", "ended": None}, False, True) == "agent"      # a run with no day listed


def committed_tables():
    day = "2026-12-16"
    evidence_dir, model_dir = intake.DATA / "evidence" / day, intake.DATA / "model" / day

    def read(path):
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")

    kept = json.loads((model_dir / "t1_part2.json").read_text(encoding="utf-8"))["kept"]
    return (read(model_dir / "scores.csv"), read(evidence_dir / "rules.csv"), read(evidence_dir / "planted_rules.csv"),
            kept, ev.read_evidence(evidence_dir / "evidence.csv"))


def test_doubtful_matches_part_2s_counts():
    scores, rules, planted_rules, kept, evidence = committed_tables()
    doubtful = cases.doubtful(scores, rules, planted_rules, kept)
    assert list(doubtful.columns) == ["listing_id", "kind", "why"]
    assert doubtful["kind"].value_counts().to_dict() == {"unchanged": 54, "day": 453, "hour": 432, "venue": 362,
                                                         "title": 519, "price": 185}
    assert int((doubtful["kind"] != "unchanged").sum()) == 1951
    whys = [w.split("; ") for w in doubtful.loc[doubtful["kind"] == "unchanged", "why"]]
    assert sum("model" in w for w in whys) == 39 and sum(w != ["model"] for w in whys) == 23
    assert sum("model" in w and len(w) > 1 for w in whys) == 8
    assert Counter(name for w in whys for name in w if name != "model") == {"day_not_on_page": 11, "double_disagrees": 11,
                                                                           "no_start_day": 1}
    failed = {r["listing_id"]: r["failed"] == "True" for r in rules.to_dict("records")}
    flagged = {r["listing_id"]: r[f"flag_{kept}"] == "True" for r in scores.to_dict("records") if r["kind"] == "unchanged"}
    routes = Counter(cases.route(e, failed.get(e["listing_id"], False), flagged.get(e["listing_id"], False))
                     for e in evidence.to_dict("records"))
    assert routes == {"no_page": 64, "over": 204, "agent": 54, "pass": 501}


def test_why_names_the_rules_and_then_the_model():
    scores = pd.DataFrame([{"listing_id": "101", "kind": "unchanged", "rule_failed": "True", "flag_trees": "True"},
                           {"listing_id": "102", "kind": "unchanged", "rule_failed": "False", "flag_trees": "True"},
                           {"listing_id": "103", "kind": "unchanged", "rule_failed": "False", "flag_trees": "False"},
                           {"listing_id": "101", "kind": "day", "rule_failed": True, "flag_trees": False}])
    rules = pd.DataFrame([{"listing_id": "101", "why": "day_not_on_page; double_disagrees"},
                          {"listing_id": "102", "why": ""}, {"listing_id": "103", "why": ""}])
    planted_rules = pd.DataFrame([{"listing_id": "101", "kind": "day", "why": "day_not_on_page"}])
    doubtful = cases.doubtful(scores, rules, planted_rules, "trees")
    assert doubtful.values.tolist() == [["101", "unchanged", "day_not_on_page; double_disagrees; model"],
                                        ["102", "unchanged", "model"], ["101", "day", "day_not_on_page"]]


# ---- a case

def test_a_case_holds_the_listing_as_the_map_has_it(tmp_path):
    [case] = build(tmp_path, [("101", "unchanged", "model")])
    assert (case.listing_id, case.kind, case.why, case.truth) == ("101", "unchanged", "model", None)
    assert case.listing == {"title": "Kerstconcert in de Grote Zaal", "venue": "Theater aan het Spui",
                            "address": "Spui 187", "town": "Den Haag", "days": ["2026-12-20"], "start_time": "20:00",
                            "end_time": None, "price_min": 12.5, "price_max": 20.0}
    assert "Zondag 20 december 2026, aanvang 20:00 uur" in case.text and "[datetime" not in case.text
    assert (case.page_title, case.read_on, case.shared_by, case.ended_elsewhere) == \
        ("Kerstconcert in de Grote Zaal", "2026-12-16", 1, False)
    [no_price] = build(tmp_path / "2", [("103", "unchanged", "")])
    assert no_price.why == "" and no_price.listing["price_min"] is None and no_price.listing["start_time"] is None


def test_only_days_still_to_come_are_in_a_case(tmp_path):
    [case] = build(tmp_path, [("105", "unchanged", "model")])
    assert case.listing["days"] == ["2026-12-19", "2026-12-20", "2026-12-21"]            # read on 16 December


def test_a_copys_case_keeps_its_truth_apart(tmp_path):
    moved = pd.DataFrame([{"listing_id": "101", "kind": "day", "size": "7", "title": "Kerstconcert in de Grote Zaal",
                           "venue_id": "v1", "starts_on": pd.Timestamp("2026-12-27"), "ends_on": pd.NaT,
                           "start_time": "20:00", "end_time": None, "price_min": 12.5, "price_max": 20.0,
                           "days": "2026-12-27"}], columns=planted.COPY_COLUMNS)
    [case] = build(tmp_path, [("101", "day", "day_not_on_page")], copies=moved)
    assert case.listing["days"] == ["2026-12-27"] and case.truth == {"field": "day", "value": "2026-12-20"}
    assert "2026-12-20" not in json.dumps(case.listing)

    copies = some_copies()
    kinds = sorted(set(copies.loc[copies["listing_id"] == "101", "kind"]))
    assert kinds == ["day", "hour", "price", "title", "venue"]
    made = {c.kind: c for c in build(tmp_path / "2", [("101", k, "model") for k in kinds], copies=copies)}
    assert {k: c.truth["field"] for k, c in made.items()} == {"day": "day", "hour": "time", "price": "price",
                                                               "venue": "place", "title": "title"}
    assert made["hour"].truth["value"] == "20:00" and made["hour"].listing["start_time"] != "20:00"
    assert made["price"].truth["value"] == 12.5 and made["price"].listing["price_min"] != 12.5
    assert made["venue"].truth["value"] == "Theater aan het Spui" and made["venue"].listing["venue"] != "Theater aan het Spui"
    assert made["title"].truth["value"] == "Kerstconcert in de Grote Zaal"
    assert made["title"].listing["title"] != "Kerstconcert in de Grote Zaal"
    assert made["day"].truth["value"] == "2026-12-20" and made["day"].listing["days"] != ["2026-12-20"]
    with pytest.raises(ValueError):
        build(tmp_path / "3", [("101", "day", "model")])                                 # a copy's case needs the copies


def test_others_are_bounded_and_in_order(tmp_path):
    more = [listing(str(200 + n), f"Voorstelling nummer {n}", start=f"2026-12-{31 - n:02d}" if n < 14 else "2027-01-05",
                    time=f"{10 + n % 10}:00") for n in range(25)]
    past = listing("300", "Al voorbij", start="2026-12-10")
    listings = pd.concat([some_listings(), pd.DataFrame(more + [past])], ignore_index=True)
    rows = [(r["id"], r["starts_on"].strftime("%Y-%m-%d")) for r in more + [past]]
    days = pd.concat([some_days(), pd.DataFrame({"listing_id": [r[0] for r in rows],
                                                 "day": pd.to_datetime([r[1] for r in rows])})], ignore_index=True)
    [case] = build(tmp_path, [("101", "unchanged", "model")], listings=listings, days=days)
    assert len(case.others) == cases.OTHERS_MAX == 20
    assert all(set(o) == {"title", "day", "time"} for o in case.others)
    assert [o["day"] for o in case.others] == sorted(o["day"] for o in case.others)
    assert case.others[0]["day"] == "2026-12-18" and "Al voorbij" not in {o["title"] for o in case.others}
    assert "Kerstconcert in de Grote Zaal" not in {o["title"] for o in case.others}      # not the listing itself
    [few] = build(tmp_path / "2", [("101", "unchanged", "model")])
    assert few.others == [{"title": "Niet gelezen", "day": "2026-12-20", "time": "20:00"},
                          {"title": "Oud en nieuw in de foyer", "day": "2026-12-31", "time": "22:00"}]


def test_a_copys_doubles_are_found_as_if_it_stood_in_its_listings_place(tmp_path):
    [same] = build(tmp_path, [("101", "unchanged", "model")])
    assert same.doubles == [{"title": "Kerstconcert in de Grote Zaal (extra)", "day": "2026-12-20", "time": "20:00",
                             "price": 12.5, "differs": []}]
    base = {"listing_id": "101", "size": "x", "title": "Kerstconcert in de Grote Zaal", "venue_id": "v1",
            "starts_on": pd.Timestamp("2026-12-20"), "ends_on": pd.NaT, "start_time": "20:00", "end_time": None,
            "price_min": 12.5, "price_max": 20.0, "days": "2026-12-20"}
    copies = pd.DataFrame([{**base, "kind": "hour", "start_time": "19:00"},
                           {**base, "kind": "day", "starts_on": pd.Timestamp("2026-12-27"), "days": "2026-12-27"}],
                          columns=planted.COPY_COLUMNS)
    hour, day = build(tmp_path / "2", [("101", "hour", "double_disagrees"), ("101", "day", "model")], copies=copies)
    assert [d["differs"] for d in hour.doubles] == [["time"]] and hour.doubles[0]["time"] == "20:00"
    assert day.doubles == []                                # a week later it is no longer the same event


def test_no_case_without_a_read_page(tmp_path):
    made = build(tmp_path, [("106", "unchanged", "model"), ("101", "unchanged", "model"), ("999", "unchanged", "model")])
    assert [c.listing_id for c in made] == ["101"]


def test_cases_refuse_final_ids(tmp_path, monkeypatch):
    store = a_store(tmp_path)
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"102"}))
    links = some_links()
    with pytest.raises(guard.FinalTestLocked) as caught:             # by its own guard: the links hold no such id
        cases.build_cases(which(("101", "unchanged", "model")), some_listings(), some_days(), some_venues(),
                          links[links["listing_id"] != "102"], store)
    assert str(caught.value).startswith("build_cases")
    with pytest.raises(guard.FinalTestLocked) as caught:
        cases.build_cases(which(("102", "unchanged", "model")), some_listings().iloc[:1], some_days(), some_venues(),
                          links[links["listing_id"] != "102"], store)
    assert str(caught.value).startswith("build_cases")
    with pytest.raises(guard.FinalTestLocked):
        cases.doubtful(pd.DataFrame([{"listing_id": "102", "kind": "unchanged", "rule_failed": "True", "flag_trees": "False"}]),
                       pd.DataFrame([{"listing_id": "102", "why": "no_start_day"}]),
                       pd.DataFrame(columns=["listing_id", "kind", "why"]), "trees")


def test_cases_refuse_the_sealed_store(tmp_path):
    with pytest.raises(guard.FinalTestLocked):
        build(tmp_path, [("101", "unchanged", "model")], store=a_store(tmp_path, sealed=True))
