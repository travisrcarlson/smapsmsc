"""The evidence table: what a listing's own saved page shows of it, with no page text in any column."""
import json

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import evidence as ev  # noqa: E402
from intake import guard  # noqa: E402
from intake.store import PageStore  # noqa: E402

A, B, C, D, E = (f"https://zaal.nl/agenda/{x}" for x in "abcde")
FILL = "<p>" + "Welkom in ons theater aan het plein. " * 20 + "</p>"
EVENT = ('<script type="application/ld+json">{"@type":"MusicEvent","name":"Kerstconcert in de Grote Zaal",'
         '"startDate":"%s","location":{"name":"Theater aan het Spui"},"offers":{"price":"12.50"}}</script>')


def page(title="Kerstconcert in de Grote Zaal", when="Zondag 20 december 2026, aanvang 20:00 uur",
         place="Theater aan het Spui, Spui 187, Den Haag", price="Kaarten € 12,50", head="", fill=FILL):
    return (f"<html><head><title>{title} | Theater</title>{head}</head><body><h1>{title}</h1><p>{when}.</p>"
            f"<p>{place}</p><p>{price}</p>{fill}</body></html>")


def listing(**changes):
    row = {"id": "9001", "title": "Kerstconcert in de Grote Zaal", "venue_id": "v1",
           "starts_on": pd.Timestamp("2026-12-20"), "ends_on": pd.NaT, "start_time": "20:00", "end_time": None,
           "price_min": 12.5, "price_max": 12.5, "last_listed_day": pd.NaT}
    row.update(changes)
    return row


VENUE = {"id": "v1", "name": "Theater aan het Spui", "address": "Spui 187", "town": "Den Haag"}
READ = {"outcome": "read", "via": "direct"}


def record(html, url=A, final_url=None, read_at="2026-12-16T18:00:00Z", tmp=None):
    """The record the store keeps for a page, made by the store itself."""
    store = PageStore(tmp)
    store.save(url, html, final_url or url, "direct", 200, read_at=read_at)
    return store.open(url)


def row_for(tmp_path, html=None, days=("2026-12-20",), venue=VENUE, read=READ, shared_by=1, **changes):
    rec = record(html if html is not None else page(), tmp=tmp_path) if read and read["outcome"] == "read" else None
    return ev.evidence_row(listing(**changes), list(days), venue, rec, read, shared_by)


def test_a_right_listing_finds_its_facts(tmp_path):
    head = EVENT % "2026-12-20T20:00:00+01:00"
    html = page(head=head, when='Zondag <time datetime="2026-12-20T20:00">20 december 2026</time>, aanvang 20:00 uur')
    row = row_for(tmp_path, html)
    assert list(row) == ev.COLUMNS
    assert (row["listing_id"], row["outcome"], row["via"], row["shared_by"]) == ("9001", "read", "direct", 1)
    assert row["thin"] is False and row["chars"] > 500 and row["ended"] is False and row["ended_elsewhere"] is False
    assert (row["days_listed"], row["days_found"], row["days_any"]) == (1, 1, 1)
    assert row["title_whole"] is True and row["title_words"] == 1.0 and 0.5 < row["title_head"] <= 1.0
    assert (row["day_text"], row["day_form"], row["day_schema"], row["day_mark"], row["day_any"]) == \
        (True, "words", True, True, True)
    assert (row["time_text"], row["time_schema"], row["time_mark"], row["time_any"]) == (True, True, True, True)
    assert row["schema_hour_off"] is False and row["end_day_text"] is None
    assert (row["venue_name"], row["venue_street"], row["venue_town"]) == (True, True, True)
    assert (row["price_text"], row["price_schema"]) == (True, True)
    assert row["schema_event"] is True and row["schema_name"] == 1.0


def test_each_wrong_field_shows_in_its_own_columns(tmp_path):
    right = row_for(tmp_path / "0")
    day = row_for(tmp_path / "1", days=("2026-12-21",), starts_on=pd.Timestamp("2026-12-21"))
    assert (day["day_text"], day["day_any"], day["days_found"], day["days_any"]) == (False, False, 0, 0)
    assert day["title_whole"] and day["time_text"] and day["price_text"]
    hour = row_for(tmp_path / "2", start_time="19:00")
    assert (hour["time_text"], hour["time_any"]) == (False, False) and hour["day_text"] and hour["title_whole"]
    place = row_for(tmp_path / "3", venue={"id": "v2", "name": "Paard", "address": "Prinsegracht 12", "town": "Delft"})
    assert (place["venue_name"], place["venue_street"], place["venue_town"]) == (False, False, False)
    assert place["day_text"] and place["time_text"]
    title = row_for(tmp_path / "4", title="Nieuwjaarsduik Scheveningen")
    assert title["title_whole"] is False and title["title_words"] == 0.0 and title["title_head"] < right["title_head"]
    price = row_for(tmp_path / "5", price_min=17.5)
    assert price["price_text"] is False and price["day_text"] and price["title_whole"]


def test_unread_page_gives_missing_not_false(tmp_path):
    for outcome in ("gone", "blocked", "robots", "moved", "not_html", "error", "unreadable", "not_read"):
        row = row_for(tmp_path, read={"outcome": outcome, "via": "direct"})
        assert row["outcome"] == outcome and row["days_listed"] == 1
        for column in ev.PAGE_FACTS:
            assert row[column] is None, (outcome, column)
    drawn_by_script = ev.evidence_row(listing(), ["2026-12-20"], VENUE, record(page(), tmp=tmp_path / "kept"),
                                      {"outcome": "unreadable", "via": "direct"}, 1)
    assert all(drawn_by_script[column] is None for column in ev.PAGE_FACTS)     # kept, but not a page to judge by
    none = ev.evidence_row(listing(), ["2026-12-20"], VENUE, None, None, 0)
    assert (none["outcome"], none["via"], none["shared_by"]) == ("none", None, 0)
    assert all(none[column] is None for column in ev.PAGE_FACTS)


def test_a_thin_page_counts_what_it_finds_and_leaves_the_rest_missing(tmp_path):
    row = row_for(tmp_path, page(when="Zondag 20 december", price="", fill=""))
    assert row["thin"] is True and row["chars"] < 500
    assert row["title_whole"] is True and row["day_text"] is True and row["day_any"] is True
    assert row["time_text"] is None and row["time_any"] is None and row["price_text"] is None   # not found: missing
    assert not any(row[column] is False for column in ev.FOUND)
    assert row["ended"] is False and row["schema_event"] is False            # these are not findings


def test_a_listing_without_a_price_or_a_time_has_those_columns_missing(tmp_path):
    row = row_for(tmp_path, price_min=float("nan"), start_time=None)
    assert row["price_text"] is None and row["price_schema"] is None
    assert row["time_text"] is None and row["time_any"] is None and row["schema_hour_off"] is None
    assert row["day_text"] is True
    no_day = row_for(tmp_path / "2", days=(), starts_on=pd.NaT)
    assert (no_day["days_listed"], no_day["day_text"], no_day["day_any"], no_day["ended"]) == (0, None, None, None)
    no_venue = row_for(tmp_path / "3", venue=None)
    assert (no_venue["venue_name"], no_venue["venue_street"], no_venue["venue_town"]) == (None, None, None)


def test_a_page_without_schema_data_or_marks_leaves_those_columns_missing(tmp_path):
    row = row_for(tmp_path)
    assert (row["schema_event"], row["day_schema"], row["day_mark"], row["time_schema"], row["time_mark"]) == \
        (False, None, None, None, None)
    assert row["schema_name"] is None and row["price_schema"] is None and row["schema_hour_off"] is None


def test_schema_hour_off(tmp_path):
    utc = row_for(tmp_path / "1", page(head=EVENT % "2026-12-20T20:00:00Z"))       # 21:00 here: an hour after
    assert (utc["schema_hour_off"], utc["time_schema"], utc["time_text"], utc["day_schema"]) == (True, False, True, True)
    same = row_for(tmp_path / "2", page(head=EVENT % "2026-12-20T19:00:00Z"))      # 20:00 here
    assert (same["schema_hour_off"], same["time_schema"]) == (False, True)
    two = row_for(tmp_path / "3", page(head=EVENT % "2026-12-20T18:00:00"))        # two hours before: not "an hour"
    assert (two["schema_hour_off"], two["time_schema"]) == (False, False)
    other_day = row_for(tmp_path / "4", page(head=EVENT % "2026-12-27T21:00:00"))  # no event on the listing's day
    assert other_day["schema_hour_off"] is None and other_day["day_schema"] is False


def test_a_mark_counts_as_a_mark_and_not_as_text(tmp_path):
    row = row_for(tmp_path, page(when='Aanstaande <time datetime="2026-12-20T19:00:00Z">zondagavond</time>'))
    assert (row["day_text"], row["day_form"], row["day_mark"], row["day_any"]) == (False, None, True, True)
    assert (row["time_text"], row["time_mark"], row["time_any"]) == (False, True, True)
    assert (row["days_found"], row["days_any"]) == (0, 1)


def test_the_event_on_the_listings_day_decides_the_time(tmp_path):
    two = (EVENT % "2026-12-20T21:00:00") + (EVENT % "2026-12-27T20:00:00")       # 20:00, but a week later
    row = row_for(tmp_path, page(head=two, when="Zondag 20 december 2026"))
    assert (row["time_schema"], row["schema_hour_off"], row["time_text"], row["time_any"]) == (False, True, False, False)


def test_a_street_is_found_without_its_number(tmp_path):
    venue = {"id": "v1", "name": "Zaal Drie", "address": "Lange Voorhout 74, 2514 EH", "town": "Den Haag"}
    row = row_for(tmp_path, page(place="Je vindt ons aan het Lange Voorhout, Den Haag"), venue=venue)
    assert (row["venue_name"], row["venue_street"], row["venue_town"]) == (False, True, True)
    no_street = row_for(tmp_path / "2", venue={"id": "v1", "name": "Zaal Drie", "address": None, "town": None})
    assert (no_street["venue_street"], no_street["venue_town"]) == (None, None)


def test_days_of_a_run(tmp_path):
    html = page(when="Van 19 t/m 21 december 2026, dagelijks 20:00 uur",
                head=EVENT.replace('"startDate":"%s"', '"startDate":"2026-12-19","endDate":"2026-12-23"'))
    days = ("2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22", "2026-12-24")
    row = row_for(tmp_path, html, days=days, starts_on=pd.Timestamp("2026-12-19"), ends_on=pd.Timestamp("2026-12-24"))
    assert (row["days_listed"], row["days_found"], row["days_any"]) == (5, 2, 4)     # 22 lies in the declared run
    assert row["day_text"] is True and row["end_day_text"] is False and row["day_schema"] is True
    ended = row_for(tmp_path / "2", days=("2026-12-14",), starts_on=pd.Timestamp("2026-12-14"))
    assert ended["ended"] is True and ended["day_text"] is None and ended["days_coming"] == 0


def test_where_the_read_ended(tmp_path):
    rec = record(page(), final_url=A + "/kerstconcert", tmp=tmp_path)
    row = ev.evidence_row(listing(), ["2026-12-20"], VENUE, rec, {"outcome": "read", "via": "firecrawl"}, 3)
    assert (row["ended_elsewhere"], row["via"], row["shared_by"]) == (True, "firecrawl", 3)


def some_listings():
    rows = [listing(id="9001"), listing(id="9002", title="Nieuwjaarsconcert", starts_on=pd.Timestamp("2027-01-01")),
            listing(id="9003", title="Open dag", venue_id="v2", start_time=None, price_min=float("nan")),
            listing(id="9004", title="Lezing", venue_id="v2"), listing(id="9005", title="Zonder link")]
    return pd.DataFrame(rows)


def some_links():
    return pd.DataFrame([("9001", "s1", A), ("9002", "s1", A), ("9003", "s2", B), ("9003", "s2", C),
                         ("9004", "s2", D)], columns=["listing_id", "source_id", "url"])


def some_days():
    return pd.DataFrame({"listing_id": ["9001", "9002", "9003", "9003", "9004"],
                         "day": pd.to_datetime(["2026-12-20", "2027-01-01", "2026-12-20", "2026-12-21", "2026-12-20"])})


def some_venues():
    return pd.DataFrame([VENUE, {"id": "v2", "name": "Paard", "address": "Prinsegracht 12", "town": "Den Haag"}])


def a_store(root):
    store = PageStore(root)
    for url in (A, C):
        flags = store.save(url, page(), url, "direct", 200, read_at="2026-12-16T18:00:00Z")
        store.log({"at": "2026-12-16T18:00:00Z", "url": url, "host": "zaal.nl", "via": "direct", "outcome": "read",
                   "req": True, "status": 200, "key": flags["key"], "chars": flags["chars"]})
    store.log({"at": "2026-12-16T18:00:00Z", "url": B, "host": "zaal.nl", "via": "direct", "outcome": "gone",
               "req": True, "status": 404})
    return store                                                     # D was never asked for


def test_one_row_a_listing_from_the_first_page_that_was_read(tmp_path):
    table = ev.build_evidence(some_listings(), some_days(), some_links(), some_venues(), a_store(tmp_path))
    assert list(table.columns) == ev.COLUMNS and table["listing_id"].tolist() == ["9001", "9002", "9003", "9004", "9005"]
    by_id = table.set_index("listing_id")
    assert by_id["outcome"].tolist() == ["read", "read", "read", "not_read", "none"]     # 9003: its second link
    assert by_id["shared_by"].tolist() == [2, 2, 1, 1, 0]                                # test_shared_page_is_counted
    assert by_id.loc["9001", "title_whole"] is True and by_id.loc["9002", "title_whole"] is False
    assert by_id.loc["9002", "day_text"] is False and by_id.loc["9003", "days_listed"] == 2


def test_evidence_has_no_text_columns(tmp_path):
    table = ev.build_evidence(some_listings(), some_days(), some_links(), some_venues(), a_store(tmp_path))
    for column in table.columns:
        values = [v for v in table[column].tolist() if v is not None and not (isinstance(v, float) and pd.isna(v))]
        if column == "listing_id":
            continue
        if column in ev.TEXT_VALUES:
            assert set(values) <= set(ev.TEXT_VALUES[column]), column
        else:
            assert all(isinstance(v, (bool, int, float)) for v in values), column
    assert "Kerstconcert" not in table.to_csv() and "zaal.nl" not in table.to_csv() and "Spui" not in table.to_csv()


def test_evidence_refuses_final_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"9005"}))                # a listing with no link of its own
    with pytest.raises(guard.FinalTestLocked):
        ev.build_evidence(some_listings(), some_days(), some_links(), some_venues(), a_store(tmp_path))
    with pytest.raises(guard.FinalTestLocked):
        ev.build_evidence(some_listings().iloc[:3], some_days().iloc[:4], some_links().iloc[:4], some_venues(),
                          PageStore(tmp_path, sealed=True))


def test_evidence_is_the_same_twice(tmp_path):
    store = a_store(tmp_path / "pages")
    args = (some_listings(), some_days(), some_links(), some_venues(), store)
    first = ev.write_evidence(ev.build_evidence(*args), tmp_path / "one", day="2026-12-16")
    second = ev.write_evidence(ev.build_evidence(*args), tmp_path / "two", day="2026-12-16")
    assert (tmp_path / "one" / "evidence.csv").read_bytes() == (tmp_path / "two" / "evidence.csv").read_bytes()
    assert first == second and first["rows"] == 5 and first["read"] == 3 and first["snapshot"] == "2026-12-16"
    assert json.loads((tmp_path / "one" / "meta.json").read_text(encoding="utf-8")) == first
    assert (tmp_path / "one" / "evidence.csv").read_bytes().startswith(b"\xef\xbb\xbf")       # a byte-order mark


def test_written_and_read_back(tmp_path):
    table = ev.build_evidence(some_listings(), some_days(), some_links(), some_venues(), a_store(tmp_path / "pages"))
    ev.write_evidence(table, tmp_path / "out", day="2026-12-16")
    back = ev.read_evidence(tmp_path / "out" / "evidence.csv")
    assert list(back.columns) == ev.COLUMNS and back["listing_id"].tolist() == table["listing_id"].tolist()
    for column in ev.COLUMNS:
        for was, now in zip(table[column].tolist(), back[column].tolist()):
            missing = was is None or (isinstance(was, float) and pd.isna(was))
            assert (now is None or pd.isna(now)) if missing else now == was, column


def test_the_command_prints_counts_only(tmp_path, monkeypatch, capsys):
    a_store(tmp_path / "elsewhere" / "pages")
    for name, made in (("load_listings", some_listings), ("load_occurrences", some_days), ("load_links", some_links),
                       ("load_venues", some_venues)):
        monkeypatch.setattr(ev, name, made)
    monkeypatch.setattr(ev, "snapshot_meta", lambda: {"day": "2026-12-16"})
    out = tmp_path / "local" / "evidence"
    assert ev.main(["--pages", str(tmp_path / "elsewhere" / "pages"), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert '"rows": 5' in printed and '"read": 3' in printed
    assert "Kerstconcert" not in printed and "zaal.nl" not in printed
    assert (out / "evidence.csv").exists() and (out / "meta.json").exists()


def test_a_listings_last_day():
    """The last of its listed days, its start day where none is listed, or its end day when that is later."""
    one = {"starts_on": pd.Timestamp("2026-12-20"), "ends_on": pd.NaT}
    assert ev.last_day(one, []) == "2026-12-20"
    assert ev.last_day(one, ["2026-12-19", "2026-12-27", "2026-12-21"]) == "2026-12-27"
    run = {"starts_on": pd.Timestamp("2026-11-01"), "ends_on": pd.Timestamp("2027-01-31")}
    assert ev.last_day(run, ["2026-12-19"]) == "2027-01-31"
    assert ev.last_day({"starts_on": pd.NaT, "ends_on": pd.NaT}, []) is None


def test_only_days_still_to_come_are_looked_for(tmp_path):
    """A page drops the days that have passed, so a day before the read is not expected on it."""
    days = ("2026-12-14", "2026-12-18", "2026-12-20")                            # the page was read on the 16th
    row = row_for(tmp_path, page(when="Vrijdag 18 en zondag 20 december 2026, aanvang 20:00 uur"), days=days,
                  starts_on=pd.Timestamp("2026-12-14"))
    assert (row["days_listed"], row["days_coming"], row["days_found"], row["days_any"]) == (3, 2, 2, 2)
    assert (row["day_text"], row["day_form"], row["day_any"], row["ended"]) == (True, "words", True, False)
    late = row_for(tmp_path / "2", page(when="Zondag 20 december 2026"), days=days, starts_on=pd.Timestamp("2026-12-14"))
    assert (late["days_found"], late["day_text"]) == (1, False)                  # the 18th, its next day, is not there
    moved = row_for(tmp_path / "3", page(when="Zondag 27 december 2026"), days=days, starts_on=pd.Timestamp("2026-12-14"))
    assert (moved["days_coming"], moved["days_found"], moved["days_any"], moved["day_text"]) == (2, 0, 0, False)
    today = row_for(tmp_path / "4", page(when="Woensdag 16 december 2026"), days=("2026-12-16",),
                    starts_on=pd.Timestamp("2026-12-16"))
    assert (today["days_coming"], today["day_text"], today["ended"]) == (1, True, False)      # the read's own day counts
    unread = row_for(tmp_path / "5", days=days, read={"outcome": "gone", "via": "direct"})
    assert (unread["days_listed"], unread["days_coming"]) == (3, None)
    data = row_for(tmp_path / "6", page(head=EVENT % "2026-12-18T20:00:00", when="Binnenkort"), days=days,
                   starts_on=pd.Timestamp("2026-12-14"))
    assert (data["day_text"], data["day_schema"], data["day_any"]) == (False, True, True)     # declared for the 18th
    mark = row_for(tmp_path / "7", page(when='Aanstaande <time datetime="2026-12-18T20:00">vrijdag</time>'), days=days,
                   starts_on=pd.Timestamp("2026-12-14"))
    assert (mark["day_text"], mark["day_mark"], mark["day_any"]) == (False, True, True)       # marked for the 18th


def test_the_event_on_the_next_day_decides_the_time(tmp_path):
    two = (EVENT % "2026-12-18T21:00:00") + (EVENT % "2026-12-14T20:00:00")       # 20:00 was the day that has passed
    row = row_for(tmp_path, page(head=two, when="Vrijdag 18 december 2026"), days=("2026-12-14", "2026-12-18"),
                  starts_on=pd.Timestamp("2026-12-14"))
    assert (row["day_schema"], row["time_schema"], row["schema_hour_off"]) == (True, False, True)
    marks = ('Vrijdag <time datetime="2026-12-18T21:00">18 december</time>, eerder op '
             '<time datetime="2026-12-14T20:00">maandag</time>')
    marked = row_for(tmp_path / "2", page(when=marks), days=("2026-12-14", "2026-12-18"),
                     starts_on=pd.Timestamp("2026-12-14"))
    assert (marked["day_mark"], marked["time_mark"]) == (True, False)             # the mark on the 18th says 21:00


def test_a_run_that_began_before_the_read_has_no_day_to_look_for(tmp_path):
    """Its start day has passed and no day is listed, so nothing says which day the page should show."""
    row = row_for(tmp_path, page(when="Nog te zien t/m 31 januari 2027"), days=(), starts_on=pd.Timestamp("2026-11-01"),
                  ends_on=pd.Timestamp("2027-01-31"))
    assert (row["days_listed"], row["days_coming"], row["ended"]) == (1, 0, False)
    assert (row["days_found"], row["days_any"], row["day_text"], row["day_form"], row["day_any"]) == (None,) * 5
    assert row["end_day_text"] is True                                           # its end day is still to come
    over = row_for(tmp_path / "2", days=("2026-12-14",), starts_on=pd.Timestamp("2026-12-14"))
    assert (over["ended"], over["days_coming"], over["day_text"], over["days_found"]) == (True, 0, None, None)
    past = row_for(tmp_path / "3", page(when="Was te zien t/m 30 november 2026"), days=(),
                   starts_on=pd.Timestamp("2026-11-01"), ends_on=pd.Timestamp("2026-11-30"))
    assert (past["ended"], past["end_day_text"]) == (True, None)                 # an end day that has passed


def test_the_day_counts_for_the_report():
    def row(listing_id, coming=1, found=0, form=None, day_any=False, **more):
        return {**dict.fromkeys(ev.COLUMNS), "listing_id": listing_id, "outcome": "read", "via": "direct", "shared_by": 1,
                "ended": False, "ended_elsewhere": False, "thin": False, "days_listed": max(coming, 1),
                "days_coming": coming, "days_any": found, "day_form": form, "day_any": day_any, **more}

    frame = ev.as_table([
        row("1", found=1, form="words", day_any=True), row("2", coming=2, found=1, day_any=True),
        row("3", ended_elsewhere=True), row("4", thin=True, day_any=None),
        row("5", coming=0, found=None, day_any=None), row("6", coming=0, found=None, day_any=None, ended=True,
                                                          ended_elsewhere=True),
        row("7", coming=0, found=None, day_any=None, ended=True),
        {**dict.fromkeys(ev.COLUMNS), "listing_id": "8", "outcome": "gone", "shared_by": 1, "days_listed": 1},
        row("9", coming=3, shared_by=4), row("10"), row("11", found=1, form="digits", day_any=True),
        row("12", coming=0, found=None, day_any=None, ended=None)])              # no day at all: not known to be over
    assert ev.day_counts(frame) == {
        "read": 11,
        "over": {"listings": 2, "ended at another address": 1},
        "still on": 9, "no day to look for": 2, "a day to look for": 7,
        "its next day": {"words": 1, "digits": 1, "iso": 0, "in the page's data only": 1, "not found": 3,
                         "page too short to say": 1},
        "none of its days to come found": {"listings": 4, "page too short to say": 1, "shared with other listings": 1,
                                           "ended at another address": 1, "none of these": 1}}
