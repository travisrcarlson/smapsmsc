"""The coded rules: what a listing fails without any model, and the platform's own rule for doubles."""
import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import checks, guard  # noqa: E402

SPUI, NEAR, FAR = (52.0777, 4.3142), (52.0790, 4.3170), (52.1100, 4.2800)      # NEAR is 240 metres from SPUI


def venues():
    return pd.DataFrame([{"id": "v1", "name": "Theater aan het Spui", "lat": SPUI[0], "lon": SPUI[1]},
                         {"id": "v2", "name": "Zaal om de hoek", "lat": NEAR[0], "lon": NEAR[1]},
                         {"id": "v3", "name": "Ver weg", "lat": FAR[0], "lon": FAR[1]},
                         {"id": "v4", "name": "Zonder plek", "lat": float("nan"), "lon": float("nan")}])


def listing(id, title="Kerstconcert in de Grote Zaal", venue="v1", start="2026-12-20", end=None, time="20:00",
            end_time=None, price=12.5):
    return {"id": id, "title": title, "venue_id": venue, "starts_on": pd.Timestamp(start) if start else pd.NaT,
            "ends_on": pd.Timestamp(end) if end else pd.NaT, "start_time": time, "end_time": end_time,
            "price_min": price if price is not None else float("nan")}


def evidence(*rows):
    """Evidence rows as (listing_id, outcome, thin, days_coming, days_any)."""
    return pd.DataFrame([dict(zip(("listing_id", "outcome", "thin", "days_coming", "days_any"), r)) for r in rows]
                        ).astype(object)


def table(listings, ev_rows=()):
    frame = pd.DataFrame(listings)
    rows = list(ev_rows) or [(row["id"], "read", False, 1, 1) for row in listings]
    return checks.rules_table(frame, evidence(*rows), venues()).set_index("listing_id")


def test_no_start_day():
    t = table([listing("1"), listing("2", title="Zonder dag", start=None)])
    assert t["no_start_day"].tolist() == [False, True] and t["failed"].tolist() == [False, True]
    assert t.loc["2", "why"] == "no_start_day" and t.loc["1", "why"] is None


def test_end_before_start():
    t = table([listing("1", end="2026-12-19"), listing("2", title="Twee dagen", end="2026-12-21"),
               listing("3", title="Een dag", end="2026-12-20")])
    assert t["end_before_start"].tolist() == [True, False, False]


def test_a_show_that_ends_after_midnight_passes():
    t = table([listing("1", time="23:00", end_time="01:30"),
               listing("2", title="Nachtfeest", time="23:00", end_time="04:00", end="2026-12-21")])
    assert t["end_before_start"].tolist() == [False, False] and not t["failed"].any()


def test_day_not_on_page_needs_every_way_to_miss():
    rows = [listing(str(n), title=f"Avond {n}") for n in range(1, 5)]
    t = table(rows, [("1", "read", False, 3, 0), ("2", "read", False, 3, 1), ("3", "read", False, 1, 1),
                     ("4", "read", False, 1, 0)])
    assert t["day_not_on_page"].tolist() == [True, False, False, True]
    assert t.loc["1", "why"] == "day_not_on_page"


def test_page_rules_need_a_read_page():
    outcomes = ("gone", "blocked", "robots", "moved", "not_html", "error", "unreadable", "not_read", "none")
    rows = [listing(str(n), title=f"Avond {n}") for n in range(len(outcomes) + 3)]
    ev_rows = [(str(n), outcome, None, 1, 0) for n, outcome in enumerate(outcomes)]       # even with a stale count
    ev_rows += [(str(len(outcomes)), "read", True, 1, 0),              # a page of under 500 characters
                (str(len(outcomes) + 1), "read", False, 0, 0)]         # a listing with no listed day
    t = table(rows, ev_rows)                                           # the last listing has no evidence row at all
    assert not t["day_not_on_page"].any() and len(t) == len(rows)


def test_doubles_follow_the_platforms_rule():
    rows = [listing("1"), listing("2", title="Kerstconcert", venue="v2"),                 # near, same day, similar
            listing("3", title="Kerstconcert", venue="v3"),                                # too far
            listing("4", title="Kerstconcert in de Grote Zaal", start="2026-12-21"),       # another day
            listing("5", title="Nieuwjaarsduik"),                                          # another title
            listing("6", title="Kerstconcert in de Grote Zaal", venue="v4"),               # no place on the map
            listing("7", title="Kerstconcert in de Grote Zaal", start=None)]               # no day
    pairs = checks.doubles(pd.DataFrame(rows), venues())
    assert pairs[["a", "b"]].values.tolist() == [["1", "2"]]
    assert round(pairs.loc[0, "metres"]) == 240 and pairs.loc[0, "differs"] == ""
    run = [listing("1", start="2026-12-19", end="2026-12-21"), listing("2", start="2026-12-21")]
    assert checks.doubles(pd.DataFrame(run), venues())["differs"].tolist() == ["day"]      # days overlap, starts differ


def test_a_double_that_agrees_passes():
    t = table([listing("1"), listing("2", title="Kerstconcert", venue="v2"), listing("3", title="Lezing")])
    assert t["double_of"].tolist() == ["2", "1", None] and not t["double_disagrees"].any() and not t["failed"].any()


def test_a_double_that_disagrees_fails_both():
    t = table([listing("1"), listing("2", title="Kerstconcert", time="19:00", price=15.0),
               listing("3", title="Kerstconcert in de zaal", time=None, price=None)])
    assert t["double_disagrees"].tolist() == [True, True, False]       # nothing to compare with the third
    assert t.loc["1", "double_of"] == "2; 3" and t.loc["1", "why"] == "double_disagrees"
    pairs = checks.doubles(pd.DataFrame([listing("1"), listing("2", title="Kerstconcert", time="19:00", price=15.0)]),
                           venues())
    assert pairs["differs"].tolist() == ["time; price"]


def test_why_names_each_failed_rule():
    t = table([listing("1", end="2026-12-19"), listing("2", title="Lezing over licht"),
               listing("3", title="Lezing over licht", time="19:00")],
              [("1", "read", False, 1, 0), ("2", "read", False, 1, 0), ("3", "read", False, 1, 1)])
    assert t.loc["1", "why"] == "end_before_start; day_not_on_page"
    assert t.loc["2", "why"] == "day_not_on_page; double_disagrees" and t.loc["3", "why"] == "double_disagrees"
    assert t.loc["1", "failed"] is True and list(t.columns) == [*checks.RULES, "failed", "why", "double_of"]


def test_the_rules_refuse_the_forty(monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"2"}))
    with pytest.raises(guard.FinalTestLocked):
        table([listing("1"), listing("2", title="Lezing")])
    with pytest.raises(guard.FinalTestLocked):
        checks.doubles(pd.DataFrame([listing("1"), listing("2", title="Lezing")]), venues())


def copy(listing_id, kind, **changed):
    row = listing(listing_id, **changed)
    row.update(listing_id=row.pop("id"), kind=kind)
    return row


def test_a_copy_is_checked_against_the_other_listings():
    build = pd.DataFrame([listing("1"), listing("2", title="Kerstconcert", venue="v2"), listing("3", title="Lezing")])
    copies = pd.DataFrame([copy("1", "hour", time="19:00"),              # its double says 20:00
                           copy("1", "day", start="2026-12-27"),         # no longer the same event as its double
                           copy("3", "hour", title="Lezing", time="21:00"),   # no double; its own listing does not count
                           copy("2", "price", title="Kerstconcert", venue="v2", price=25.0)])
    ev_rows = evidence(("1", "read", False, 1, 1), ("1", "read", False, 1, 0), ("3", "read", False, 1, 1),
                       ("2", "read", True, 1, 0))
    ev_rows["kind"] = ["hour", "day", "hour", "price"]
    t = checks.copy_rules(copies, build, venues(), ev_rows)
    assert t[["listing_id", "kind"]].values.tolist() == [["1", "hour"], ["1", "day"], ["3", "hour"], ["2", "price"]]
    assert t["double_disagrees"].tolist() == [True, False, False, True]
    assert t["day_not_on_page"].tolist() == [False, True, False, False]              # the last page is a thin one
    assert t["failed"].tolist() == [True, True, False, True]
    assert t["why"].tolist() == ["double_disagrees", "day_not_on_page", None, "double_disagrees"]


def test_the_command_writes_the_rules_and_prints_counts(tmp_path, monkeypatch, capsys):
    from intake import evidence as ev
    rows = [listing("1"), listing("2", title="Zonder dag", start=None), listing("3", title="Niet op de pagina")]
    monkeypatch.setattr(checks, "load_listings", lambda: pd.DataFrame(rows))
    monkeypatch.setattr(checks, "load_venues", venues)
    page_rows = [{"listing_id": "1", "outcome": "read", "thin": False, "days_listed": 1, "days_coming": 1, "days_any": 1},
                 {"listing_id": "2", "outcome": "read", "thin": False, "days_listed": 0, "days_coming": 0},
                 {"listing_id": "3", "outcome": "read", "thin": False, "days_listed": 2, "days_coming": 2, "days_any": 0}]
    ev.write_evidence(ev.as_table(page_rows), tmp_path / "ev", day="2026-12-16")
    assert checks.main(["--evidence", str(tmp_path / "ev" / "evidence.csv"), "--out", str(tmp_path / "out")]) == 0
    printed = capsys.readouterr().out
    assert '"listings": 3' in printed and '"no_start_day": 1' in printed and '"day_not_on_page": 1' in printed
    assert '"failed": 2' in printed and "Zonder dag" not in printed
    raw = (tmp_path / "out" / "rules.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    back = pd.read_csv(tmp_path / "out" / "rules.csv", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    assert back["listing_id"].tolist() == ["1", "2", "3"] and back["failed"].tolist() == ["False", "True", "True"]
    assert back["why"].tolist() == ["", "no_start_day", "day_not_on_page"]


def test_days_that_have_passed_do_not_fail_the_day_rule():
    """Only a day still to come when the page was read can be missed on it."""
    rows = [listing("1"), listing("2"), listing("3")]
    by = table(rows, [("1", "read", False, 0, None), ("2", "read", False, 2, 0), ("3", "read", False, 2, 1)])
    assert by["day_not_on_page"].to_dict() == {"1": False, "2": True, "3": False}
