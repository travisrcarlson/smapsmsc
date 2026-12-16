"""Finding one of a listing's facts on a page: each finder says what it found, and nothing it did not."""
from datetime import date

from intake import match

D = date(2026, 12, 20)


def test_norm_matches_the_platforms():
    # the platform drops a sign that has no plain letter before it turns the other signs into spaces
    assert match.norm("  Café  Müller—Live! ") == "cafe mullerlive"
    assert match.norm("Ça va? 100%") == "ca va 100" and match.norm(None) == "" and match.norm("") == ""


def test_day_in_dutch_and_english_words():
    for text in ("za 20 dec", "Zondag 20 december 2026, 20:00", "December 20th, 2026", "20e december",
                 "on the 20th of December", "20 dec. 2026", "Dec 20", "19-20 december", "20-dec"):
        assert match.find_day(text, D) == "words", text
    assert match.find_day("5 mrt", date(2027, 3, 5)) == "words" and match.find_day("March 5", date(2027, 3, 5)) == "words"
    assert match.find_day("1 mei", date(2027, 5, 1)) == "words" and match.find_day("3 sept", date(2027, 9, 3)) == "words"


def test_day_number_is_not_found_inside_another():
    one = date(2026, 12, 1)
    assert match.find_day("11 dec en 21 dec", one) is None
    assert match.find_day("december 11, december 12", one) is None
    assert match.find_day("1 dec", one) == "words" and match.find_day("op 01 december", one) == "words"
    assert match.find_day("in december 2026", D) is None            # the year is not a day
    assert match.find_day("december 20:00 uur", D) is None          # nor is the hour


def test_day_in_another_year_is_not_found():
    assert match.find_day("20 december 2025", D) is None
    assert match.find_day("December 20, 2027", D) is None
    assert match.find_day("20-12-2025", D) is None and match.find_day("20.12.25", D) is None
    assert match.find_day("2025-12-20", D) is None
    assert match.find_day("20 december 2025 en 20 december 2026", D) == "words"     # the second one counts


def test_day_in_digits_and_iso():
    for text in ("20-12-2026", "20/12", "20.12.26", "zo 20-12"):
        assert match.find_day(text, D) == "digits", text
    assert match.find_day("2026-12-20T20:00", D) == "iso"
    assert match.find_day("120-12", D) is None and match.find_day("20-121", D) is None
    assert match.find_day("2026-12-26", date(2026, 12, 12)) is None                 # not 12 December, and not '26-12'
    five = date(2027, 1, 5)
    assert match.find_day("5-1-2027", five) == "digits" and match.find_day("05-01-2027", five) == "digits"
    assert match.find_day("20 december, of 20-12", D) == "words"                    # words are looked for first


def test_time_forms():
    for text in ("Aanvang 20:00 uur", "20.00 uur", "start 20u", "om 20 uur", "20u00", "20h", "doors 8 pm", "8pm",
                 "8:00 PM", "8 p.m.", "20:00:00"):
        assert match.find_time(text, "20:00"), text
    for text in ("20:30", "20.30 uur", "20u30", "20 u 30", "8:30 pm", "8.30pm"):
        assert match.find_time(text, "20:30"), text
    assert match.find_time("10 am", "10:00") and match.find_time("10:30 a.m.", "10:30")
    assert match.find_time("09:05", "09:05") and match.find_time("9.05 uur", "09:05")
    assert match.find_time("12 pm", "12:00") and match.find_time("12 am", "00:00")
    for text in ("21:00", "20:15", "120:00", "20:001", "8:00", "8 am", "20 december", "20u30", "20 uur 30", "18 pm"):
        assert not match.find_time(text, "20:00"), text
    assert not match.find_time("8:00 pm", "08:00") and not match.find_time("12:00 am", "12:00")


def test_time_is_not_found_in_a_price_or_a_date():
    assert not match.find_time("Entree € 20.00", "20:00") and not match.find_time("20.00 euro", "20:00")
    assert not match.find_time("20-12", "20:12") and not match.find_time("20.12.2026", "20:12")
    assert match.find_time("€ 20.00, aanvang 20.00 uur", "20:00")                   # the second one counts


def test_price_forms_and_free():
    for text in ("€ 12,50", "12,50", "EUR 12.50", "12.50 euro", "€12,50 p.p.", "kaarten 12.50"):
        assert match.find_price(text, 12.5), text
    for text in ("€ 12", "€12,-", "12 euro", "12,-", "€ 12,00", "EUR 12.00", "12,00 euro"):
        assert match.find_price(text, 12.0), text
    for text in ("€ 125", "€ 12,50", "112 euro", "12 uur", "12.00 uur", "12:00", "€ 1.200", "€ 12.000"):
        assert not match.find_price(text, 12.0), text
    assert not match.find_price("om 12.50 uur", 12.5)
    for text in ("Gratis toegang", "free entry", "Vrij entree", "vrije toegang", "€ 0", "0,-"):
        assert match.find_price(text, 0.0), text
    assert not match.find_price("freestyle", 0.0) and not match.find_price("€ 10", 0.0)
    assert not match.find_price("€ 0,50", 0.0)
    assert not match.find_price("Gratis parkeren", 12.0)                          # free is only the price of nothing


def test_title_evidence():
    e = match.title_evidence("Kerstconcert in de Grote Zaal", "Welkom. Kerstconcert in de grote zaal! Kaarten",
                             ["Kerstconcert | Zaal", None])
    assert e["whole"] is True and e["words"] == 1.0 and 0 < e["head"] < 1
    e = match.title_evidence("Kerstconcert met koor", "Op zondag een concert van het koor", [])
    assert e == {"whole": False, "words": 0.5, "head": None}
    assert match.title_evidence("Kerstconcert", "x", ["Kerstconcert"])["head"] == 1.0
    assert match.title_evidence(None, "tekst", ["kop"]) == {"whole": None, "words": None, "head": None}
    assert match.title_evidence("Op = op", "wat op is, is op", [])["words"] == 1.0   # no long word: every word counts


def test_schema_event_at_any_depth():
    blocks = [{"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "name": "Agenda"},
        {"@type": ["MusicEvent", "Thing"], "name": "Kerstconcert", "startDate": "2026-12-20T20:00",
         "endDate": "2026-12-20T22:00",
         "location": {"@type": "Place", "name": "Grote Zaal", "address": {"streetAddress": "Plein 1"}},
         "offers": [{"@type": "Offer", "price": "12.50"}, {"price": 20}, {"lowPrice": "12,50", "highPrice": 35}],
         "subEvent": {"@type": "Event", "name": "Nazit", "startDate": "2026-12-20T22:30"}}]}]
    first, second = match.schema_events(blocks)
    assert first == {"name": "Kerstconcert", "start_day": "2026-12-20", "start_time": "20:00",
                     "end_day": "2026-12-20", "place": "Grote Zaal", "prices": [12.5, 20.0, 35.0]}
    assert (second["name"], second["start_time"], second["place"], second["prices"]) == ("Nazit", "22:30", None, [])
    assert match.schema_events([{"@type": "https://schema.org/Event", "name": "Open dag"}])[0]["name"] == "Open dag"
    assert match.schema_events([{"@type": "Organization", "name": "Eventbureau"}]) == []


def test_schema_time_is_read_in_local_time():
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-12-19T19:00:00+00:00"}])
    assert (e["start_day"], e["start_time"]) == ("2026-12-19", "20:00")
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-12-31T23:30:00Z"}])
    assert (e["start_day"], e["start_time"]) == ("2027-01-01", "00:30")
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-07-04T18:00:00.000+0000"}])
    assert (e["start_day"], e["start_time"]) == ("2026-07-04", "20:00")              # summer time
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-12-19T20:00:00+01:00"}])
    assert (e["start_day"], e["start_time"]) == ("2026-12-19", "20:00")


def test_schema_time_without_an_offset_is_local():
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-12-19T19:00:00"}])
    assert (e["start_day"], e["start_time"]) == ("2026-12-19", "19:00")
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-12-19 19:30"}])
    assert (e["start_day"], e["start_time"]) == ("2026-12-19", "19:30")
    (e,) = match.schema_events([{"@type": "Event", "startDate": "2026-12-19"}])
    assert (e["start_day"], e["start_time"]) == ("2026-12-19", None)


def test_bad_schema_values_give_none():
    events = match.schema_events([
        {"@type": "Event", "startDate": "volgende week", "name": 7, "offers": {"price": "gratis"},
         "location": "Den Haag", "endDate": "2026-13-45"},
        "not a block", None, 3,
        {"@type": "Event", "startDate": ["2026-12-19T20:00"], "location": [{"name": "Zaal 2"}], "offers": "geen"}])
    assert events == [
        {"name": None, "start_day": None, "start_time": None, "end_day": None, "place": "Den Haag", "prices": []},
        {"name": None, "start_day": "2026-12-19", "start_time": "20:00", "end_day": None, "place": "Zaal 2",
         "prices": []}]
    assert match.schema_events(None) == [] and match.schema_events([]) == []


def test_time_marks_are_read():
    text = ("Zondag [datetime 2026-12-20T19:00:00+00:00] en maandag [datetime 2026-12-21] [datetime morgen]"
            " [datetime 20:00] [datetime PT2H]")
    assert match.time_marks(text) == [("2026-12-20", "20:00"), ("2026-12-21", None)]
    assert match.visible(text) == "Zondag en maandag"
    assert match.time_marks("geen") == [] and match.visible("geen") == "geen" and match.visible(None) == ""


def test_a_mark_is_not_text():
    text = "Kerstconcert [datetime 2026-12-20T20:00]"
    assert match.find_day(match.visible(text), D) is None and not match.find_time(match.visible(text), "20:00")


def test_a_long_dash_or_an_accent_does_not_hide_a_value():
    assert match.find_day("19\u201320 december", D) == "words"                      # an en dash between two days
    assert match.find_time("20:00\u201322:00 uur", "20:00") and match.find_time("19:00 \u2014 20:00", "20:00")
    assert match.find_day("20 d\u00e9cembre", D) is None and match.find_day("20 D\u00e9c", D) == "words"
    assert match.find_price("\u20ac\u00a012,50", 12.5)                              # a no-break space after the sign


def test_a_day_in_a_run_of_days_before_the_month():
    for text in ("20 en 21 december", "za 20 & zo 21 december", "19, 20 en 21 december", "20 t/m 24 december",
                 "20 - 22 dec", "20 tot en met 23 december 2026", "20th and 21st of December"):
        assert match.find_day(text, D) == "words", text
    assert match.find_day("20 en 21 december 2025", D) is None                      # the run's year counts for each day
    assert match.find_day("20 kaarten voor 21 december", D) is None                 # other words between: not a run
    assert match.find_day("20:00 - 21 december", D) is None                         # an hour is not a day
