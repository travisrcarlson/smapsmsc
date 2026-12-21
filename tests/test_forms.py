"""The two answer forms: what they show, what they hide, and how the saved answers are read back."""
import csv
import json
import re
import shutil
import subprocess

import pytest

pd = pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import ROOT, forms, guard  # noqa: E402
from intake.forms import (CHECK_QUESTIONS, LABEL_QUESTIONS, answers_shape, make_check_form,  # noqa: E402
                          make_label_form, read_answers)
from intake.store import PageStore  # noqa: E402

DEFINITIONS = "# Tag definitions\n\n### Kid friendly\n\n- **Counts:** the page says so <b>plainly</b>.\n"
NASTY = '</script><script>alert("x")</script><!-- <img src=x onerror=alert(1)> \u2028 einde'
TEMPLATE = (ROOT / "intake" / "form_template.html").read_text(encoding="utf-8")


def payload_of(path) -> dict:
    """The data a form carries, read back out of its file."""
    html = path.read_text(encoding="utf-8")
    block = re.search(r'<script id="form-data" type="application/json">(.*?)</script>', html, flags=re.S)
    return json.loads(block.group(1))


def some_listings():
    return pd.DataFrame({
        "id": ["9001", "9002", "9003"], "title": ["Kerstconcert", "Pubquiz " + NASTY, "Tegels schilderen"],
        "venue_id": ["v1", "v2", "v1"], "type": ["TYPEMARK"] * 3, "source_category": ["CATMARK"] * 3,
        "type_from": ["FROMMARK"] * 3, "part": ["PARTMARK"] * 3, "learn": [True, False, True],
        "kids": [True, False, False], "suits": [["SUITMARK"], ["SUITMARK", "date"], []],
        "price_text": ["€ 12,50", None, "gratis"], "price_note": ["NOTEMARK"] * 3, "size_rule": ["SIZEMARK"] * 3,
        "starts_on": pd.to_datetime(["2026-12-20", "2026-12-18", "2026-12-10"]),
        "ends_on": pd.to_datetime([None, "2026-12-18", "2027-01-31"]),
        "start_time": ["20:00", "20:30", None], "end_time": ["22:00", None, None]})


def some_venues():
    return pd.DataFrame({"id": ["v1", "v2"], "name": ["Zaal X", "Café Y"], "address": ["Straat 1", "Laan 2"],
                         "town": ["Den Haag", "Delft"], "size_class": ["SIZEMARK", "SIZEMARK"]})


def some_links():
    return pd.DataFrame({"listing_id": ["9001", "9002", "9003"], "source_id": ["s1", "s2", "s1"],
                         "url": ["https://zaal.nl/agenda/kerstconcert", "javascript:alert(1)",
                                 "https://zaal.nl/agenda/tegels"]})


def a_tag_set():
    return pd.DataFrame({"listing_id": ["9003", "9001", "9002"], "drawn_as": ["random", "top-up:kid", "random"],
                         "form_order": [1, 2, 3]})


def a_store(root):
    store = PageStore(root)
    store.save("https://zaal.nl/agenda/kerstconcert",
               "<html><body><h1>Kerstconcert</h1><p>Voor het hele gezin. PAGEWORDS " + NASTY.replace("<", "&lt;")
               + "</p></body></html>", "https://zaal.nl/agenda/kerstconcert", "direct", 200)
    return store


def a_label_form(tmp_path, **changes):
    parts = dict(tag_set=a_tag_set(), listings=some_listings(), venues=some_venues(), links=some_links(),
                 store=a_store(tmp_path / "pages"), definitions=DEFINITIONS, out=tmp_path / "forms" / "tag_labels.html")
    parts.update(changes)
    return make_label_form(**parts)


# ---- the label form

def test_label_form_refuses_final_ids(tmp_path):
    tag_set = a_tag_set()
    tag_set.loc[0, "listing_id"] = next(iter(guard.FINAL_IDS))
    with pytest.raises(guard.FinalTestLocked, match="make_label_form"):
        a_label_form(tmp_path, tag_set=tag_set)
    assert not (tmp_path / "forms" / "tag_labels.html").exists()


def test_label_form_refuses_the_sealed_store(tmp_path):
    with pytest.raises(guard.FinalTestLocked, match="sealed"):
        a_label_form(tmp_path, store=PageStore(tmp_path / "final", sealed=True))


def test_label_form_hides_the_maps_guesses(tmp_path):
    html = a_label_form(tmp_path).read_text(encoding="utf-8")
    for mark in ("TYPEMARK", "CATMARK", "FROMMARK", "PARTMARK", "SUITMARK", "NOTEMARK", "SIZEMARK", "top-up", "random"):
        assert mark not in html, mark
    for card in payload_of(tmp_path / "forms" / "tag_labels.html")["cards"]:
        assert set(card) == {"id", "n", "title", "rows", "links", "text"}


def test_label_form_shows_what_a_labeller_needs(tmp_path):
    data = payload_of(a_label_form(tmp_path, tag_set=a_tag_set().iloc[::-1]))      # the rows come in another order
    assert data["form"] == "tag_labels" and [c["id"] for c in data["cards"]] == ["9003", "9001", "9002"]   # form order
    assert [c["n"] for c in data["cards"]] == [1, 2, 3]
    concert = data["cards"][1]
    assert concert["title"] == "Kerstconcert"
    assert concert["rows"] == [["Venue", "Zaal X, Den Haag"], ["Day", "2026-12-20"], ["Starts", "20:00"],
                               ["Price", "€ 12,50"]]
    assert concert["links"] == [["The listing's page", "https://zaal.nl/agenda/kerstconcert"]]
    assert "PAGEWORDS" in concert["text"] and "Voor het hele gezin" in concert["text"]
    tiles = data["cards"][0]
    assert tiles["rows"] == [["Venue", "Zaal X, Den Haag"], ["Days", "2026-12-10 to 2027-01-31"],
                             ["Starts", "not given"], ["Price", "gratis"]]
    assert tiles["text"] is None                                              # its page was not saved


def test_label_form_asks_seven_questions_and_a_tick(tmp_path):
    data = payload_of(a_label_form(tmp_path))
    assert [q["key"] for q in data["questions"]] == ["kid", "date", "solo", "groups", "teens", "learn", "part"]
    assert [q["key"] for q in data["questions"]] == [key for key, _, _ in LABEL_QUESTIONS]
    for question in data["questions"][:6]:
        assert [o[0] for o in question["options"]] == ["yes", "no", "cant_tell"]
    assert [o[0] for o in data["questions"][6]["options"]] == ["watch", "join", "both", "cant_tell"]
    assert data["tick"] == ["page_gone", "The page is gone: I answered from the saved text"]
    assert data["ask_page_used"] is False


def test_form_shows_the_definitions(tmp_path):
    data = payload_of(a_label_form(tmp_path))
    assert data["definitions"] == DEFINITIONS


def test_a_link_that_is_not_a_web_address_is_not_a_link(tmp_path):
    quiz = payload_of(a_label_form(tmp_path))["cards"][2]
    assert quiz["links"] == [] and "javascript:" not in json.dumps(quiz)


def test_embedded_data_cannot_close_the_script_tag(tmp_path):
    path = a_label_form(tmp_path)
    html = path.read_text(encoding="utf-8")
    assert html.count("</script>") == TEMPLATE.count("</script>") == 2          # the data block and the form's own code
    assert "<script>alert" not in html and "<img src=x" not in html and "\u2028" not in html
    data = payload_of(path)
    assert data["cards"][2]["title"] == "Pubquiz " + NASTY                      # and nothing was lost on the way
    assert '</script><script>alert("x")</script><!-- <img src=x onerror=alert(1)>' in data["cards"][1]["text"]


def test_the_form_file_stands_alone(tmp_path):
    """No outside script, style, picture or frame, and nothing that sends or fetches."""
    html = a_label_form(tmp_path).read_text(encoding="utf-8")
    for needle in ("<script src", "<link", "<img", "<iframe", "@import", "url(", "fetch(", "XMLHttpRequest",
                   "sendBeacon", "WebSocket", "EventSource", "import(", "//cdn", "http-equiv=\"refresh\""):
        assert needle not in TEMPLATE, needle
    assert 'http-equiv="Content-Security-Policy"' in html and "default-src 'none'" in html


def test_page_text_is_never_markup():
    for needle in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                   "DOMParser", "srcdoc", "setAttribute(\"on", "setAttribute('on"):
        assert needle not in TEMPLATE, needle
    assert "textContent" in TEMPLATE


def test_a_form_can_be_made_without_saved_pages(tmp_path):
    data = payload_of(a_label_form(tmp_path, store=None))
    assert all(card["text"] is None for card in data["cards"]) and len(data["cards"]) == 3


def test_two_forms_of_the_same_cards_share_an_id(tmp_path):
    first = payload_of(a_label_form(tmp_path))
    again = payload_of(a_label_form(tmp_path, out=tmp_path / "forms" / "again.html"))
    other = payload_of(a_label_form(tmp_path, tag_set=a_tag_set().iloc[:2], out=tmp_path / "forms" / "other.html"))
    assert first["form_id"] == again["form_id"] != other["form_id"] and re.fullmatch(r"[0-9a-f]{16}", first["form_id"])


# ---- the form for the forty

def _head(name):
    with open(ROOT / "data" / "snapshot" / "2026-12-16" / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        return csv.DictReader(f).fieldnames


HEADS = {name: _head(name) for name in ("listings", "occurrences", "links", "venues")}


def _write(path, head, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, head, restval="")
        writer.writeheader()
        writer.writerows(rows)


def a_final_test(root, n=40):
    """A made-up final test: n listings, the odd ones linked to the city calendar."""
    ids = [str(9100 + i) for i in range(n)]
    _write(root / "final_test" / "listings.csv", HEADS["listings"], [
        {"id": i, "title": f"SECRETTITLE {i}", "venue_id": "v1" if int(i) % 2 else "v2", "type": "TYPEMARK",
         "starts_on": "2026-12-20", "ends_on": "2026-12-22" if int(i) % 4 == 0 else "", "start_time": "20:00",
         "price_text": "€ 10", "price_min": "10", "price_max": "10", "rule": "list" if int(i) % 4 == 0 else "daily",
         "suits": '["SUITMARK"]', "part": "PARTMARK"} for i in ids])
    _write(root / "final_test" / "occurrences.csv", HEADS["occurrences"], [
        {"listing_id": i, "day": day, "start_time": "20:00"} for i in ids if int(i) % 4 == 0
        for day in ("2026-12-20", "2026-12-22")])
    _write(root / "final_test" / "links.csv", HEADS["links"], [
        {"listing_id": i, "source_id": "s", "url": (f"https://denhaag.com/nl/agenda/{i}" if int(i) % 2
                                                    else f"https://zaal.nl/agenda/{i}")} for i in ids])
    _write(root / "snapshot" / "2026-12-16" / "venues.csv", HEADS["venues"], [
        {"id": "v1", "name": "Zaal X & Co", "address": "Straat 1", "town": "Den Haag"},
        {"id": "v2", "name": "Café Y", "address": "Laan 2", "town": "Delft"}])
    order = ids[::-1]
    (root / "final_test" / "ids.json").write_text(json.dumps({"n": n, "ids": ids, "draw_order": order}), encoding="utf-8")
    return order


def test_check_form_has_forty_cards_and_prints_no_row(tmp_path, capsys):
    order = a_final_test(tmp_path / "data")
    out = make_check_form(tmp_path / "forms" / "forty_check.html", data=tmp_path / "data")
    printed = capsys.readouterr()
    assert printed.out == "40 cards\n" and printed.err == ""                   # a count, and no row
    data = payload_of(out)
    assert data["form"] == "forty_check" and [c["id"] for c in data["cards"]] == order      # the draw's order
    assert "TYPEMARK" not in out.read_text(encoding="utf-8") and "SUITMARK" not in out.read_text(encoding="utf-8")


def test_check_form_shows_each_listing_as_the_map_has_it(tmp_path, capsys):
    a_final_test(tmp_path / "data")
    cards = {c["id"]: c for c in payload_of(make_check_form(tmp_path / "f.html", data=tmp_path / "data"))["cards"]}
    capsys.readouterr()
    listed, daily = cards["9100"], cards["9101"]
    assert listed["title"] == "SECRETTITLE 9100"
    assert listed["rows"] == [["Place", "Café Y, Laan 2, Delft"], ["Days", "2026-12-20 and 2026-12-22"],
                              ["Starts", "20:00"], ["Price", "€ 10"]]
    assert daily["rows"][0] == ["Place", "Zaal X & Co, Straat 1, Den Haag"] and daily["rows"][1] == ["Day", "2026-12-20"]
    assert listed["links"] == [["The listing's page", "https://zaal.nl/agenda/9100"]]
    assert daily["links"][0] == ["The listing's page (the city calendar)", "https://denhaag.com/nl/agenda/9101"]
    label, search = daily["links"][1]
    assert label == "Search for the venue's own page"
    assert search == "https://duckduckgo.com/?q=Zaal+X+%26+Co+SECRETTITLE+9101"
    assert all(card["text"] is None for card in cards.values())


def test_check_form_asks_for_the_page_used_and_five_things(tmp_path, capsys):
    a_final_test(tmp_path / "data", n=3)
    data = payload_of(make_check_form(tmp_path / "f.html", data=tmp_path / "data"))
    assert capsys.readouterr().out == "3 cards\n"
    assert [q["key"] for q in data["questions"]] == ["day", "time", "place", "title", "price"]
    assert [q["key"] for q in data["questions"]] == [key for key, _ in CHECK_QUESTIONS]
    for question in data["questions"]:
        assert [o[0] for o in question["options"]] == ["right", "wrong", "not_said"] and question["says_when"] == "wrong"
    assert data["ask_page_used"] is True and data["tick"][0] == "page_gone" and data["definitions"] is None


def test_check_form_refuses_rows_that_are_not_the_recorded_ids(tmp_path, capsys):
    def with_ids(change):
        root = tmp_path / change.__name__
        a_final_test(root, n=4)
        path = root / "final_test" / "ids.json"
        ids = json.loads(path.read_text(encoding="utf-8"))
        change(ids)
        path.write_text(json.dumps(ids), encoding="utf-8")
        return root

    def order_too_short(ids):
        ids["draw_order"] = ids["draw_order"][:3]

    def order_names_one_twice(ids):
        ids["draw_order"] = ids["draw_order"] + ids["draw_order"][:1]

    def a_row_too_many(ids):
        ids["ids"], ids["draw_order"] = ids["ids"][:3], [i for i in ids["draw_order"] if i in ids["ids"][:3]]

    for change in (order_too_short, order_names_one_twice, a_row_too_many):
        with pytest.raises(ValueError, match="do not match") as caught:
            make_check_form(tmp_path / "f.html", data=with_ids(change))
        assert "SECRETTITLE" not in str(caught.value), change.__name__
    assert capsys.readouterr().out == "" and not (tmp_path / "f.html").exists()


def a_second_final_test(root, n=40):
    """The made-up final test as a second set: the id file names the set, keeps a first set as retired, and a
    draw record gives the draw day."""
    order = a_final_test(root, n)
    path = root / "final_test" / "ids.json"
    ids = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(ids, set=2, retired=["9001", "9002"])), encoding="utf-8")
    (root / "final_test" / "draw_record.json").write_text(
        json.dumps({"set": 2, "draw_day": "2026-12-21", "seed": 20261221}), encoding="utf-8")
    return order


def test_check_form_takes_a_new_venue_from_the_final_files(tmp_path, capsys):
    a_final_test(tmp_path / "data", n=4)                                    # v1 and v2 are in the build snapshot
    _write(tmp_path / "data" / "final_test" / "venues.csv", HEADS["venues"], [
        {"id": "v1", "name": "Nieuwe Zaal", "address": "Plein 9", "town": "Delft"}])
    cards = {c["id"]: c for c in payload_of(make_check_form(tmp_path / "f.html", data=tmp_path / "data"))["cards"]}
    capsys.readouterr()
    assert cards["9101"]["rows"][0] == ["Place", "Nieuwe Zaal, Plein 9, Delft"]       # the final set's own file
    assert cards["9100"]["rows"][0] == ["Place", "Café Y, Laan 2, Delft"]             # not in it: the build's


def test_check_form_has_forty_cards_from_the_second_set_and_prints_no_row(tmp_path, capsys):
    order = a_second_final_test(tmp_path / "data")
    out = make_check_form(tmp_path / "forms" / "final_check_2.html", data=tmp_path / "data")
    printed = capsys.readouterr()
    assert printed.out == "40 cards\n" and printed.err == ""                  # a count, and no row
    data = payload_of(out)
    assert data["form"] == "forty_check" and [c["id"] for c in data["cards"]] == order
    assert data["heading"] == "SMAPS check of the second forty"
    assert data["intro"][0] == ("These are the second forty, drawn on 2026-12-21. Check them by 2026-12-28: "
                                "until then each still has a day ahead.")
    a_final_test(tmp_path / "one")
    first = payload_of(make_check_form(tmp_path / "forms" / "forty_check.html", data=tmp_path / "one"))
    capsys.readouterr()
    assert first["heading"] == "SMAPS check of the forty" and len(first["intro"]) == len(data["intro"]) - 1
    assert first["form_id"] != data["form_id"]              # two forms: answers on one are not the other's


def test_check_form_takes_an_out_file(tmp_path, capsys, monkeypatch):
    import intake
    a_second_final_test(tmp_path / "data")
    monkeypatch.setattr(intake, "DATA", tmp_path / "data")
    out = tmp_path / "elsewhere" / "final_check_2.html"
    assert forms.main(["check", "--out", str(out)]) == 0
    assert capsys.readouterr().out == f"40 cards\n{out}\n" and len(payload_of(out)["cards"]) == 40
    assert forms.main(["check"]) == 0                                         # without it: the form's old place
    assert (tmp_path / "data" / "forms" / "forty_check.html").exists()
    capsys.readouterr()
    assert forms.main(["check", "--out"]) == 2 and not capsys.readouterr().err


# ---- the saved answers

def stamp(second):
    return f"2026-12-18T19:00:{second:02d}.000Z"


def some_label_answers(path, form_id="0123456789abcdef"):
    full = {key: {"value": value, "at": stamp(i)} for i, (key, value) in enumerate(
        [("kid", "yes"), ("date", "no"), ("solo", "cant_tell"), ("groups", "no"), ("teens", "yes"), ("learn", "no"),
         ("part", "watch")])}
    full["note"] = {"value": "SECRETNOTE over de zaal", "at": stamp(8)}
    full["page_gone"] = {"value": True, "at": stamp(9)}
    half = {"kid": {"value": "no", "at": stamp(20)}, "part": {"value": "join", "at": stamp(21)}}
    saved = {"form": "tag_labels", "form_id": form_id, "made_at": "2026-12-18T18:00:00Z", "saved_at": stamp(30),
             "tz_offset_minutes": -60, "cards": ["9003", "9001", "9002"],
             "answers": {"9003": full, "9001": half},
             "events": [{"id": "9003", "q": "kid", "value": "no", "at": stamp(0)},
                        {"id": "9003", "q": "kid", "value": "yes", "at": stamp(1)}]}
    path.write_text(json.dumps(saved), encoding="utf-8")
    return path


def some_check_answers(path):
    done = {key: {"value": "right", "at": stamp(i)} for i, key in enumerate(("day", "time", "place", "title"))}
    done["price"] = {"value": "wrong", "at": stamp(5)}
    done["price_says"] = {"value": "SECRETPRICE € 15", "at": stamp(6)}
    done["page_used"] = {"value": "https://zaal.nl/SECRETPAGE", "at": stamp(7)}
    gone = {"page_gone": {"value": True, "at": stamp(10)}}
    missing_says = {key: {"value": "wrong", "at": stamp(12)} for key in ("day", "time", "place", "title", "price")}
    missing_says["page_used"] = {"value": "https://zaal.nl/x", "at": stamp(13)}
    saved = {"form": "forty_check", "form_id": "fedcba9876543210", "made_at": "2026-12-18T18:00:00Z",
             "saved_at": stamp(40), "tz_offset_minutes": -60, "cards": ["9100", "9101", "9102", "9103"],
             "answers": {"9100": done, "9101": gone, "9102": missing_says}, "events": []}
    path.write_text(json.dumps(saved), encoding="utf-8")
    return path


def test_read_answers_round_trip(tmp_path):
    table = read_answers(some_label_answers(tmp_path / "a.json"), "tag_labels").set_index("listing_id")
    assert list(table.index) == ["9003", "9001", "9002"]                        # one row a card, in form order
    assert table.loc["9003", ["kid", "date", "solo", "groups", "teens", "learn", "part"]].tolist() == [
        "yes", "no", "cant_tell", "no", "yes", "no", "watch"]
    assert table.loc["9003", "note"] == "SECRETNOTE over de zaal" and bool(table.loc["9003", "page_gone"])
    assert table.loc["9003", "first_at"] == stamp(0) and table.loc["9003", "last_at"] == stamp(9)
    assert bool(table.loc["9003", "complete"]) and not bool(table.loc["9001", "complete"])
    assert table.loc["9001", "kid"] == "no" and pd.isna(table.loc["9001", "date"])
    assert pd.isna(table.loc["9002", "kid"]) and not bool(table.loc["9002", "complete"])
    assert table.attrs["form_id"] == "0123456789abcdef"


def test_read_answers_refuses_what_it_does_not_know(tmp_path):
    path = some_label_answers(tmp_path / "a.json")
    with pytest.raises(ValueError, match="tag_labels"):
        read_answers(path, "forty_check_sample")
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["answers"]["9001"]["kid"]["value"] = "SECRETVALUE"
    path.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="kid") as caught:
        read_answers(path, "tag_labels")
    assert "SECRETVALUE" not in str(caught.value)
    saved["answers"]["9001"]["kid"]["value"] = "no"
    saved["answers"]["9999"] = {"kid": {"value": "no", "at": stamp(1)}}
    path.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="not on the form"):
        read_answers(path, "tag_labels")


def test_the_fortys_answers_stay_sealed(tmp_path, monkeypatch):
    path = some_check_answers(tmp_path / "check.json")
    with pytest.raises(guard.FinalTestLocked, match="sealed"):
        read_answers(path, "forty_check")
    monkeypatch.setattr(forms, "final_test_open", lambda: True)
    table = read_answers(path, "forty_check").set_index("listing_id")
    assert table.loc["9100", "price"] == "wrong" and table.loc["9100", "price_says"] == "SECRETPRICE € 15"
    assert table["complete"].to_dict() == {"9100": True, "9101": True, "9102": False, "9103": False}


def test_answers_shape_has_no_row_content(tmp_path):
    shape = answers_shape(some_check_answers(tmp_path / "check.json"))           # works on the sealed file too
    assert shape == {"form": "forty_check", "form_id": "fedcba9876543210", "cards": 4, "complete": 2, "started": 1,
                     "untouched": 1, "events": 0, "first_at": stamp(0), "last_at": stamp(13), "saved_at": stamp(40)}
    labels = answers_shape(some_label_answers(tmp_path / "a.json"))
    assert labels["cards"] == 3 and labels["complete"] == 1 and labels["started"] == 1 and labels["untouched"] == 1
    assert labels["events"] == 2 and labels["first_at"] == stamp(0) and labels["last_at"] == stamp(21)
    assert "SECRET" not in json.dumps(shape) + json.dumps(labels)


def test_the_sample_form_has_five_build_listings_and_no_page_text(tmp_path, capsys):
    out = forms.make_sample_form(tmp_path / "sample.html")
    assert capsys.readouterr().out == "5 cards\n"
    data = payload_of(out)
    assert data["form"] == "tag_labels" and len(data["cards"]) == 5 and all(c["text"] is None for c in data["cards"])
    guard.refuse_final([c["id"] for c in data["cards"]], "the sample form")
    examples = json.loads((ROOT / "data" / "tag_set" / "guide_examples.json").read_text(encoding="utf-8"))
    assert {c["id"] for c in data["cards"]} <= set(examples["listing_ids"])     # listings the guide already names
    assert "Tag definitions" in data["definitions"]


# ---- the form's own logic, where Node is installed

NODE = shutil.which("node")


def run_logic(calls: str) -> list:
    """Runs the part of the form's script marked as pure logic in Node and returns what the calls print."""
    logic = re.search(r"// --- logic: start(.*?)// --- logic: end", TEMPLATE, flags=re.S).group(1)
    done = subprocess.run([NODE, "-e", logic + "\n" + calls], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-800:]
    return json.loads(done.stdout)


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_form_and_python_agree_on_what_is_complete(tmp_path):
    labels = json.loads(some_label_answers(tmp_path / "a.json").read_text(encoding="utf-8"))
    checks = json.loads(some_check_answers(tmp_path / "c.json").read_text(encoding="utf-8"))
    said = run_logic(
        f"const L = {json.dumps(labels)}, C = {json.dumps(checks)};"
        f"const lq = {json.dumps([key for key, _, _ in LABEL_QUESTIONS])}, cq = {json.dumps([key for key, _ in CHECK_QUESTIONS])};"
        "console.log(JSON.stringify([L.cards.map(id => isComplete('tag_labels', lq, L.answers[id])),"
        " C.cards.map(id => isComplete('forty_check', cq, C.answers[id]))]));")
    assert said[0] == [forms.is_complete("tag_labels", labels["answers"].get(i)) for i in labels["cards"]]
    assert said[1] == [forms.is_complete("forty_check", checks["answers"].get(i)) for i in checks["cards"]]
    assert said == [[True, False, False], [True, True, False, False]]


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_what_the_form_saves_is_what_python_reads(tmp_path):
    saved = run_logic(
        "const state = newState();"
        "record(state, '9003', 'kid', 'no', '2026-12-18T19:00:00.000Z');"
        "record(state, '9003', 'kid', 'yes', '2026-12-18T19:00:01.000Z');"
        "record(state, '9003', 'note', 'een zaal', '2026-12-18T19:00:02.000Z');"
        "record(state, '9001', 'page_gone', true, '2026-12-18T19:00:03.000Z');"
        "record(state, '9001', 'page_gone', false, '2026-12-18T19:00:04.000Z');"
        "record(state, '9001', 'note', '', '2026-12-18T19:00:05.000Z');"
        "console.log(JSON.stringify(buildSave({form: 'tag_labels', form_id: 'abc', made_at: 'm',"
        " cards: [{id: '9003'}, {id: '9001'}]}, state, '2026-12-18T19:10:00.000Z', -60)));")
    assert saved["cards"] == ["9003", "9001"] and saved["form"] == "tag_labels" and saved["tz_offset_minutes"] == -60
    assert saved["answers"]["9003"]["kid"] == {"value": "yes", "at": "2026-12-18T19:00:01.000Z"}
    assert "page_gone" not in saved["answers"].get("9001", {}) and "note" not in saved["answers"].get("9001", {})
    assert len(saved["events"]) == 6                                              # every click is kept, also the undone
    path = tmp_path / "saved.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    table = read_answers(path, "tag_labels").set_index("listing_id")
    assert table.loc["9003", "kid"] == "yes" and table.loc["9003", "note"] == "een zaal"
    assert answers_shape(path)["started"] == 1 and answers_shape(path)["untouched"] == 1


# ---- the form for judging the desk's holds and fixes (T2)

def desk_runs(holds=4, fixes=2, passes=1):
    """Made-up rows of the batch `real`, as text."""
    rows, answers = [], ["hold"] * holds + ["fix"] * fixes + ["pass"] * passes
    for n, verdict in enumerate(answers):
        fix = verdict == "fix"
        rows.append({"listing_id": str(7000 + n), "kind": "unchanged", "verdict": verdict, "field": "time" if fix else "",
                     "value": "20:00" if fix else "", "reason": "page_disagrees" if verdict == "hold" else "",
                     "fallback": "False", "error": ""})
    return pd.DataFrame(rows)


def a_flag_form(tmp_path, monkeypatch, note="De pagina noemt een andere zaal. " + NASTY, **changes):
    monkeypatch.setattr(forms.intake, "DATA", tmp_path)
    flags = pd.DataFrame([{"listing_id": "9001", "verdict": "fix", "field": "time", "value": "19:30", "reason": "", "fallback": "False"},
                          {"listing_id": "9002", "verdict": "hold", "field": "", "value": "", "reason": "page_disagrees", "fallback": "False"},
                          {"listing_id": "9003", "verdict": "hold", "field": "", "value": "", "reason": "", "fallback": "True"}])
    register = pd.DataFrame([{"listing_id": "9001", "field": "time", "value": "19:30", "quote": "Aanvang 19:30 uur", "agrees": "False"},
                             {"listing_id": "9001", "field": "time", "value": "20:00", "quote": "einde rond 20:00", "agrees": "True"},
                             {"listing_id": "9001", "field": "time", "value": "19:00", "quote": "zaal open 19:00", "agrees": "False"},
                             {"listing_id": "9001", "field": "day", "value": "2026-12-20", "quote": "zondag 20 december", "agrees": "True"}])
    occurrences = pd.DataFrame({"listing_id": ["9001"], "day": pd.to_datetime(["2026-12-20"])})
    parts = dict(flags=flags, register=register, notes={"9001": "Begint eerder.", "9002": note}, listings=some_listings(),
                 occurrences=occurrences, venues=some_venues(), links=some_links(), store=a_store(tmp_path / "pages"),
                 out=tmp_path / "forms" / "flag_check.html")
    parts.update(changes)
    return forms.make_flag_form(**parts)


def test_flags_are_every_fix_and_then_holds_up_to_thirty():
    runs = desk_runs(holds=40, fixes=5, passes=9)
    flags = forms.pick_flags(runs)
    assert forms.FLAGS_MAX == 30 == len(flags) and list(flags["verdict"]) == ["fix"] * 5 + ["hold"] * 25
    assert forms.pick_flags(runs.sample(frac=1, random_state=3)).equals(flags)                  # the same draw from any order
    assert not forms.pick_flags(runs, seed=1).equals(flags)
    assert len(forms.pick_flags(desk_runs(holds=4, fixes=2))) == 6                              # all there are
    assert list(forms.pick_flags(desk_runs(holds=5, fixes=40))["verdict"]) == ["fix"] * 30
    cut = desk_runs()
    cut.loc[0, "error"] = "APIConnectionError"
    assert "7000" not in set(forms.pick_flags(cut)["listing_id"])                                # a failed call is no answer


def test_flag_form_shows_the_desks_answer_and_asks_by_verdict(tmp_path, monkeypatch):
    data = payload_of(a_flag_form(tmp_path, monkeypatch))
    fix, hold, fell_back = data["cards"]
    assert data["form"] == "flag_check" and [c["n"] for c in data["cards"]] == [1, 2, 3]
    assert ["Starts", "20:00"] in fix["rows"] and ["Day", "2026-12-20"] in fix["rows"]           # the map's own value
    assert fix["desk"] == [["Answer", "Change the start time"], ["The map has", "20:00"], ["New value", "19:30"],
                           ["Words on the page", '"Aanvang 19:30 uur"'], ["Its note", "Begint eerder."]]
    assert hold["desk"][:2] == [["Answer", "Hold: a person should look"],
                                ["Reason", "the page shows another place or title for this event"]]
    assert hold["desk"][2][0] == "Its note" and hold["desk"][2][1].startswith("De pagina noemt")
    assert fell_back["desk"] == [["Answer", "Hold: a person should look"], ["Reason", "the check ended without an answer"]]
    assert fix["asks"] == ["fix_right"] and hold["asks"] == ["hold_right", "what"] == fell_back["asks"]
    questions = {q["key"]: q for q in data["questions"]}
    assert questions["hold_right"]["label"] == "Is the listing right as the map has it?"
    assert questions["fix_right"]["label"] == "Is the new value right?"
    assert [o[0] for o in questions["hold_right"]["options"]] == ["yes", "no", "not_settled"]
    assert [o[0] for o in questions["fix_right"]["options"]] == ["yes", "map_right", "neither", "not_settled"]
    assert [o[0] for o in questions["what"]["options"]] == ["day", "time", "place", "title", "price", "not_this_event"]
    assert questions["what"]["only_when"] == ["hold_right", "no"]
    assert data["tick"] == ["page_gone", "Page gone, answered from the saved text"]
    assert "PAGEWORDS" in fix["text"] and fix["links"] == [["The listing's page", "https://zaal.nl/agenda/kerstconcert"]]


def test_flag_form_refuses_final_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset({"9002"}))
    with pytest.raises(guard.FinalTestLocked, match="make_flag_form"):
        a_flag_form(tmp_path, monkeypatch)
    assert not (tmp_path / "forms" / "flag_check.html").exists()
    monkeypatch.setattr(guard, "FINAL_IDS", frozenset())
    with pytest.raises(guard.FinalTestLocked, match="sealed"):
        a_flag_form(tmp_path, monkeypatch, store=PageStore(tmp_path / "final", sealed=True))


def test_flag_form_is_written_under_data_forms_only(tmp_path, monkeypatch):
    for out in (tmp_path / "flag_check.html", tmp_path / "forms" / ".." / "reports" / "flag_check.html"):
        with pytest.raises(ValueError, match="data/forms"):
            a_flag_form(tmp_path, monkeypatch, out=out)
        assert not out.exists()
    ignored = subprocess.run(["git", "check-ignore", "-q", "data/forms/flag_check.html"], cwd=ROOT)
    inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=ROOT, capture_output=True)
    assert inside.returncode != 0 or ignored.returncode == 0


def test_a_note_cannot_close_the_script_tag(tmp_path, monkeypatch):
    path = a_flag_form(tmp_path, monkeypatch)
    html = path.read_text(encoding="utf-8")
    assert html.count("</script>") == TEMPLATE.count("</script>") and "<img src=x" not in html
    assert NASTY.split("\u2028")[0].strip() in payload_of(path)["cards"][1]["desk"][2][1]


def some_flag_answers(path):
    answers = {"9001": {"fix_right": {"value": "yes", "at": stamp(1)}, "note": {"value": "klopt", "at": stamp(2)}},
               "9002": {"hold_right": {"value": "no", "at": stamp(3)}, "what": {"value": "place", "at": stamp(4)}},
               "9003": {"hold_right": {"value": "no", "at": stamp(5)}},
               "9004": {"hold_right": {"value": "yes", "at": stamp(6)}, "page_gone": {"value": True, "at": stamp(7)}},
               "9005": {"hold_right": {"value": "not_settled", "at": stamp(8)}}, "9006": {"fix_right": {"value": "neither", "at": stamp(9)}}}
    saved = {"form": "flag_check", "form_id": "0123456789abcdef", "made_at": stamp(0), "saved_at": stamp(30),
             "tz_offset_minutes": -60, "cards": [*answers, "9007"], "answers": answers, "events": []}
    path.write_text(json.dumps(saved), encoding="utf-8")
    return path


def test_flag_answers_round_trip(tmp_path):
    path = some_flag_answers(tmp_path / "flags.json")
    table = read_answers(path, "flag_check").set_index("listing_id")
    assert table.loc["9001", ["fix_right", "note"]].tolist() == ["yes", "klopt"] and table.loc["9002", "what"] == "place"
    assert table["complete"].tolist() == [True, True, False, True, True, True, False]            # a "no" needs what is wrong
    assert bool(table.loc["9004", "page_gone"]) and answers_shape(path)["complete"] == 5
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["answers"]["9001"]["fix_right"]["value"] = "SECRETVALUE"
    path.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="fix_right"):
        read_answers(path, "flag_check")


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_flag_answers_hold_no_page_text(tmp_path, monkeypatch):
    data = payload_of(a_flag_form(tmp_path, monkeypatch))
    saved = run_logic(f"const data = {json.dumps(data)}, state = newState();"
                      "record(state, '9001', 'fix_right', 'yes', '2026-12-22T10:00:00.000Z');"
                      "record(state, '9002', 'hold_right', 'no', '2026-12-22T10:01:00.000Z');"
                      "console.log(JSON.stringify([buildSave(data, state, 's', -60), data.cards.map(c =>"
                      " isComplete('flag_check', c.asks, state.answers[c.id])), data.cards.map(c =>"
                      " leftToAnswer('flag_check', c.asks, state.answers[c.id]))]));")
    text = json.dumps(saved[0])
    for word in ("PAGEWORDS", "Kerstconcert", "zaal", "Aanvang", "Begint", "De pagina"):
        assert word not in text, word
    assert saved[1] == [True, False, False] and saved[2] == [0, 1, 1]


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_form_and_python_agree_on_a_judged_card(tmp_path):
    saved = json.loads(some_flag_answers(tmp_path / "f.json").read_text(encoding="utf-8"))
    asks = {i: ["fix_right"] if "fix_right" in saved["answers"].get(i, {}) else ["hold_right", "what"] for i in saved["cards"]}
    said = run_logic(f"const S = {json.dumps(saved)}, A = {json.dumps(asks)};"
                     "console.log(JSON.stringify(S.cards.map(id => isComplete('flag_check', A[id], S.answers[id]))));")
    assert said == [forms.is_complete("flag_check", saved["answers"].get(i)) for i in saved["cards"]]


def test_t2_rows_add_up(tmp_path):
    answers = read_answers(some_flag_answers(tmp_path / "flags.json"), "flag_check")
    flags = pd.DataFrame([{"listing_id": i, "verdict": "fix" if i in ("9001", "9006") else "hold"} for i in answers["listing_id"]])
    made = forms.t2_rows(answers, flags)
    assert made["holds"]["judged"] == 3 and made["fixes"]["judged"] == 2 and made["not judged"] == 2
    assert [made["holds"][k][:2] for k in ("the listing was wrong", "the listing was right", "the page does not settle it")] == [[1, 3]] * 3
    assert made["holds"]["what was wrong"] == {"place": 1}
    assert made["fixes"]["the new value is right"][:2] == [1, 2] and made["fixes"]["neither is right"][:2] == [1, 2]
    assert made["fixes"]["the map's value was right"][:2] == [0, 2]
    with pytest.raises(ValueError, match="not the ones"):
        forms.t2_rows(answers, flags.iloc[:3])


def test_the_flags_command_prints_counts_and_the_path_only(tmp_path, monkeypatch, capsys):
    from intake import samples
    monkeypatch.setattr(forms.intake, "DATA", tmp_path)
    for name, made in (("load_listings", some_listings), ("load_venues", some_venues), ("load_links", some_links),
                       ("load_occurrences", lambda: pd.DataFrame({"listing_id": ["9001"], "day": pd.to_datetime(["2026-12-20"])}))):
        monkeypatch.setattr(forms, name, made)
    a_store(tmp_path / "pages")
    monkeypatch.setattr(samples, "load_samples", lambda: {"real": [["9001", "unchanged"], ["9002", "unchanged"]]})
    runs = tmp_path / "local" / "agent" / "real"
    assert forms.main(["flags"]) == 1 and "--real" in capsys.readouterr().out                    # nothing was run yet
    runs.mkdir(parents=True)
    rows = desk_runs(holds=2, fixes=0, passes=0).assign(listing_id=["9001", "9002"])
    rows.to_csv(runs / "results.csv", index=False)
    pd.DataFrame(columns=["listing_id", "field", "value", "quote", "agrees"]).to_csv(runs / "register.csv", index=False)
    (runs / "run_info.json").write_text(json.dumps({"samples_sha256": samples.SAMPLES_SHA256}), encoding="utf-8")
    for i in ("9001", "9002"):
        (runs / f"{i}_unchanged_result.json").write_text(json.dumps({"note": f"SECRETNOTE {i}"}), encoding="utf-8")
    assert forms.main(["flags"]) == 0
    printed = capsys.readouterr().out
    assert "2 cards" in printed and "flag_check.html" in printed and "SECRET" not in printed and "Kerstconcert" not in printed
    assert "SECRETNOTE 9001" in (tmp_path / "forms" / "flag_check.html").read_text(encoding="utf-8")
    rows.iloc[:1].to_csv(runs / "results.csv", index=False)
    assert forms.main(["flags"]) == 1 and "1 of 2" in capsys.readouterr().out                    # a batch that was cut off
