"""Turning a page into text the desk can read, with contact details masked."""
import json

import pytest

from intake import pagetext as pt

HTML = """<!doctype html><html><head><title>Kerstconcert | Zaal X</title>
<meta property="og:title" content="Kerstconcert">
<meta name="description" content="Een avond vol muziek">
<style>.a{color:red}</style>
<script>var x = "hidden words";</script>
<script type="application/ld+json">{"@type": "MusicEvent", "name": "Kerstconcert", "startDate": "2026-12-20T20:00"}</script>
<script type="application/ld+json">{broken</script>
</head><body><nav>Menu</nav><h1>Kerstconcert</h1>
<p>Op <time datetime="2026-12-20T20:00">zondag 20 december, 20.00 uur</time> in   Zaal X.</p>
<div>Entree &euro; 12,50</div><noscript>no script words</noscript><ul><li>Een</li><li>Twee</li></ul>
<svg><text>svg words</text></svg><template>template words</template></body></html>"""


def test_text_skips_script_and_style():
    text = pt.html_to_text(HTML)
    assert "Kerstconcert" in text and "in Zaal X." in text
    for hidden in ("hidden words", "color:red", "no script words", "svg words", "template words", "MusicEvent"):
        assert hidden not in text


def test_block_tags_end_lines():
    lines = pt.html_to_text(HTML).split("\n")
    assert "Kerstconcert" in lines and "Entree € 12,50" in lines
    assert lines.index("Twee") == lines.index("Een") + 1
    assert "" not in lines


def test_text_keeps_time_datetime():
    assert "zondag 20 december, 20.00 uur [datetime 2026-12-20T20:00]" in pt.html_to_text(HTML)


def test_meta_title_and_og_title():
    assert pt.page_meta(HTML) == {"title": "Kerstconcert | Zaal X", "og:title": "Kerstconcert",
                                  "description": "Een avond vol muziek"}


def test_jsonld_event_is_parsed():
    blocks, bad = pt.jsonld_blocks(HTML)
    assert blocks == [{"@type": "MusicEvent", "name": "Kerstconcert", "startDate": "2026-12-20T20:00"}]
    assert bad == 1


def test_bad_jsonld_is_counted_not_raised():
    record = pt.page_record(HTML)
    assert record["bad_jsonld"] == 1 and len(record["jsonld"]) == 1
    assert record["chars"] == len(record["text"]) and record["script_drawn"] is False


def test_script_drawn_page_is_flagged():
    drawn = "<html><body><div id='app'></div><script>" + "x" * 6000 + "</script></body></html>"
    assert pt.page_record(drawn)["script_drawn"] is True
    assert pt.page_record("<html><body><p>Kort.</p></body></html>")["script_drawn"] is False   # short, but small


def test_malformed_html_does_not_raise():
    assert "bold" in pt.html_to_text("<p>unclosed <b>bold <i>text")
    assert pt.html_to_text("") == "" and pt.page_record("")["chars"] == 0


@pytest.mark.parametrize("number", ["070-1234567", "06 12 34 56 78", "+31 70 123 4567", "(070) 123 45 67",
                                    "06-12345678", "0182 123456", "0612345678", "+31 (0)70 123 45 67",
                                    "0031 6 12345678", "+32 2 123 45 67", "070 365 88 57", "010 - 217 17 17",
                                    "070 123 4567", "(070) 123 4567", "070-123 4567", "06 1234 5678",
                                    "06-1234 5678", "085 - 123 4567", "070.123.45.67", "06.12.34.56.78",
                                    "070/1234567", "070 3 12 34 56", "0174 123 456", "06 - 12 34 56 78",
                                    "06\u00a012\u00a034\u00a056\u00a078", "+31 6 1234 5678", "+31(0)612345678"])
def test_mask_catches_emails_and_dutch_phone_formats(number):
    masked, n = pt.mask_contacts(f"Bel {number} of mail naar info@zaal-x.nl voor kaarten.")
    assert masked == "Bel [phone] of mail naar [email] voor kaarten." and n == 2


@pytest.mark.parametrize("written", ["Tel:070-1234567", "T.070-1234567", "tel.070 123 45 67", "T:0701234567",
                                     "Mob:06 1234 5678"])
def test_mask_catches_a_number_straight_after_its_label(written):
    label = written[:written.index("0")]
    assert pt.mask_contacts(f"Kaarten? {written}. Tot 20:00.") == (f"Kaarten? {label}[phone]. Tot 20:00.", 1)


@pytest.mark.parametrize("kept", ["05-01-2027 20:00", "2026-12-20T19:30", "za 20 dec 20.00 uur", "€ 12,50",
                                  "6 t/m 12 jaar", "010 2026", "20-12-2026 t/m 03-01-2027", "09:00 - 17:30",
                                  "2511 AB Den Haag", "vanaf € 7,50 tot € 22,00", "01 02 2027", "deur open 19.30",
                                  "ISBN 978-90-123-4567-8", "20261220", "1e en 2e kerstdag: 12.00-17.00",
                                  "02-01-2027 10:00 - 17:00", "Datum: 05 12 2026 20 00", "KvK 01234567",
                                  "Zaal open: 19:00 Aanvang: 20:00 Einde: 22:30", "+31 dec",
                                  "05-01-2027 20 uur", "01 02 2027 20 uur", "09.00 12.30 15 uur",
                                  "06 07 08 13 14 december", "Speeldata: za 01 08 15 22 29", "06-12 13-12 20-12",
                                  "za 06-12 20.00-22.30 uur", "01-01 12.00 17", "06/07/08/13/14 dec",
                                  "07 14 21 28 dec en 04 11 jan", "06 12 34 56 78 januari", "0800 1234",
                                  "Kassa open: 09.30 11.00 13.30", "t/m 05-01\n2027 20 30", "rij 06\n12 34 56 78",
                                  "Data: 06/07/08/13/14"])
def test_mask_leaves_dates_times_prices_alone(kept):
    assert pt.mask_contacts(kept) == (kept, 0)


def test_mask_tells_a_name_from_a_month():
    """A number in pairs followed by a month is a list of days; followed by the name Jan it is a number."""
    assert pt.mask_contacts("06 12 34 56 78 Jan de Vries") == ("[phone] Jan de Vries", 1)
    assert pt.mask_contacts("06 13 20 27 28 jan") == ("06 13 20 27 28 jan", 0)
    assert pt.mask_contacts("070 123 45 67 dec") == ("[phone] dec", 1)          # not in pairs: never a list of days


def test_mask_takes_an_address_that_starts_like_a_number_as_one_address():
    assert pt.mask_contacts("Mail 0612345678@voorbeeld.example of bel.") == ("Mail [email] of bel.", 1)


ENCODED = ["kassa&#64;voorbeeld.example", "kassa&#x40;voorbeeld.example", "kassa&commat;voorbeeld&period;example",
           "&#107;a&#115;&#115;a&#64;&#118;oorbeeld&#46;e&#120;ample", "k&#97;ssa@voorbeeld.example",
           '<a href="mailto:kassa%40voorbeeld.example">mail ons</a>',
           '<a href="mailto:%6b%61%73%73%61@voorbeeld.example">mail ons</a>']


@pytest.mark.parametrize("written", ENCODED)
def test_mask_html_catches_an_address_written_in_entities(written):
    masked, n = pt.mask_html(f"<p>Kaarten: {written} voor 20:00.</p>")
    assert n == 1 and masked.count("[email]") == 1
    for left in ("voorbeeld", "kassa", "&#107;", "&#64;", "%6b", "%40", "&commat;"):
        assert left not in masked
    assert masked.startswith("<p>Kaarten: ") and masked.endswith(" voor 20:00.</p>")       # the words around it stay


def test_mask_html_is_exact_about_the_place():
    html = "<p>Bel&nbsp;ons:&nbsp;070&nbsp;123&nbsp;45&nbsp;67&nbsp;of&nbsp;kassa&#64;voorbeeld.example&nbsp;v&oacute;&oacute;r&nbsp;20:00</p>"
    assert pt.mask_html(html) == ("<p>Bel&nbsp;ons:&nbsp;[phone]&nbsp;of&nbsp;[email]&nbsp;v&oacute;&oacute;r&nbsp;20:00</p>", 2)
    # an entity that stands for no character at all still takes one place, or everything after it would shift
    assert pt.mask_html("&#1;&#1;%C3%A9 mail kassa@voorbeeld.example nu") == ("&#1;&#1;%C3%A9 mail [email] nu", 1)


@pytest.mark.parametrize("written", ["070&nbsp;123&nbsp;45&nbsp;67", "06&#160;12&#160;34&#160;56&#160;78",
                                     "06&#45;12345678", "&#48;&#54;&#49;&#50;&#51;&#52;&#53;&#54;&#55;&#56;",
                                     "+31&nbsp;6&nbsp;1234&nbsp;5678"])
def test_mask_html_catches_a_number_written_in_entities(written):
    assert pt.mask_html(f"<p>Bel {written} voor kaarten.</p>") == ("<p>Bel [phone] voor kaarten.</p>", 1)


LINKS = ['<a href="tel:0701234567">bel ons</a>', '<a href="tel:+31701234567">bel ons</a>',
         '<a href="tel:070%20123%2045%2067">bel ons</a>', '<a href="TEL:070-1234567">bel ons</a>',
         '<a href="tel:1234567">bel ons</a>', '<a href="callto:0701234567">bel ons</a>',
         '<a href="sms:0612345678">sms ons</a>', '<a href="https://wa.me/31612345678">app ons</a>',
         '<a href="https://api.whatsapp.com/send?phone=31612345678&amp;text=hoi">app ons</a>',
         '<a href="https://api.whatsapp.com/send?text=hoi&amp;phone=%2B31612345678">app ons</a>']


@pytest.mark.parametrize("link", LINKS)
def test_mask_html_catches_a_number_in_a_link(link):
    masked, n = pt.mask_html(link)
    assert n == 1 and masked.count("[phone]") == 1 and not any(ch.isdigit() for ch in masked.replace("%20", ""))
    assert masked.endswith("ons</a>")


@pytest.mark.parametrize("kept", ["Zondag 20&#45;12&#45;2026, 20&#58;00 uur", "Entree &#8364;&nbsp;12,50",
                                  "Caf&#233; De Zwarte Ruiter", "https://zaalx.nl/agenda%2F2026%2F12%2F20",
                                  "06&nbsp;07&nbsp;08&nbsp;13&nbsp;14 december", "05&#45;01&#45;2027&nbsp;20&nbsp;uur",
                                  "za&nbsp;01&nbsp;08&nbsp;15&nbsp;22&nbsp;29", "100% korting", "&#xZZ; %zz &#; &amp; %",
                                  '<a href="/agenda?dag=2026-12-20&amp;tijd=2000">20 dec</a>'])
def test_mask_html_leaves_coded_dates_times_prices_alone(kept):
    assert pt.mask_html(kept) == (kept, 0)


def test_mask_html_twice_changes_nothing():
    once, n = pt.mask_html('<p>kassa&#64;voorbeeld.example, <a href="tel:0701234567">070&nbsp;123&nbsp;45&nbsp;67</a></p>')
    assert n == 3 and pt.mask_html(once) == (once, 0)
    assert once == '<p>[email], <a href="tel:[phone]">[phone]</a></p>'


def test_mask_html_takes_odd_entities_without_raising():
    for odd in ("&#0;", "&#99999999;", "&#x110000;", "%ff%fe", "&#64;", "%40", "@", "&#64;&#64;&#64;", "a@b", "0"):
        masked, n = pt.mask_html(odd)
        assert masked == odd and n == 0


def test_mask_stays_quick_on_long_runs():
    """A page can hold a hundred thousand letters or coded characters in a row; the mask must not slow to a crawl."""
    import time
    long_page = "a" * 300_000 + " " + "%7B%22" * 50_000 + " " + "0" * 300_000 + " " + "&#97;" * 50_000 + " 9" * 100_000
    start = time.monotonic()
    masked, n = pt.mask_html(long_page)
    assert (masked, n) == (long_page, 0) and time.monotonic() - start < 20


def test_page_record_masks_and_counts():
    html = ('<html><body><h1>Avond</h1><p>Kaarten: <a href="mailto:kassa@zaalx.nl">kassa@zaalx.nl</a>, '
            '<a href="tel:+31701234567">070 - 123 45 67</a>. Zaterdag 20-12-2026, 20:00.</p></body></html>')
    record = pt.page_record(html)
    dumped = json.dumps(record)
    assert "kassa@zaalx.nl" not in dumped and "123 45 67" not in dumped and "31701234567" not in dumped
    assert "[email]" in record["text"] and "[phone]" in record["text"] and "20-12-2026, 20:00" in record["text"]
    assert record["masked"] == 4


def test_page_record_masks_what_only_shows_once_the_page_is_text():
    html = ('<html><head><title>Avond | bel 070\n   123 4567</title>'
            '<meta name="description" content="Mail kassa&#64;voorbeeld.example"></head><body>'
            '<p>Mail <b>kassa</b>@<i>voorbeeld.example</i> of bel <span>06</span> <span>1234 5678</span>.</p>'
            '<p>Zaterdag 20-12-2026, 20:00.</p></body></html>')
    record = pt.page_record(html)
    assert record["text"] == "Mail [email] of bel [phone].\nZaterdag 20-12-2026, 20:00."
    assert record["meta"] == {"title": "Avond | bel [phone]", "description": "Mail [email]"}
    assert record["masked"] == 4


def test_page_record_masks_contacts_in_schema_blocks():
    block = ('{"@type": "Event", "name": "Kerstconcert", "startDate": "2026-12-20T20:00", '
             '"organizer": {"name": "Zaal X", "email": "kassa\\u0040voorbeeld.example", '
             '"telephone": "0031 (0) 70 - 123 45 67", "faxNumber": ["070 1"]}, '
             '"description": "Bel 06 1234 5678 of mail kassa\\u0040voorbeeld.example", "offers": {"price": "12.50"}, '
             '"disambiguatingDescription": "Mail kassa&#64;voorbeeld.example"}')
    record = pt.page_record(f'<script type="application/ld+json">{block}</script>')
    assert record["jsonld"] == [{"@type": "Event", "name": "Kerstconcert", "startDate": "2026-12-20T20:00",
                                 "organizer": {"name": "Zaal X", "email": "[email]", "telephone": "[phone]",
                                               "faxNumber": ["[phone]"]},
                                 "description": "Bel [phone] of mail [email]", "offers": {"price": "12.50"},
                                 "disambiguatingDescription": "Mail [email]"}]
    assert record["masked"] == 6 and "voorbeeld" not in json.dumps(record)
