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
                                    "0031 6 12345678", "+32 2 123 45 67", "070 365 88 57", "010 - 217 17 17"])
def test_mask_catches_emails_and_dutch_phone_formats(number):
    masked, n = pt.mask_contacts(f"Bel {number} of mail naar info@zaal-x.nl voor kaarten.")
    assert masked == "Bel [phone] of mail naar [email] voor kaarten." and n == 2


@pytest.mark.parametrize("kept", ["05-01-2027 20:00", "2026-12-20T19:30", "za 20 dec 20.00 uur", "€ 12,50",
                                  "6 t/m 12 jaar", "010 2026", "20-12-2026 t/m 03-01-2027", "09:00 - 17:30",
                                  "2511 AB Den Haag", "vanaf € 7,50 tot € 22,00", "01 02 2027", "deur open 19.30",
                                  "ISBN 978-90-123-4567-8", "20261220", "1e en 2e kerstdag: 12.00-17.00",
                                  "02-01-2027 10:00 - 17:00", "Datum: 05 12 2026 20 00", "KvK 01234567",
                                  "Zaal open: 19:00 Aanvang: 20:00 Einde: 22:30", "+31 dec"])
def test_mask_leaves_dates_times_prices_alone(kept):
    assert pt.mask_contacts(kept) == (kept, 0)


def test_page_record_masks_and_counts():
    html = ('<html><body><h1>Avond</h1><p>Kaarten: <a href="mailto:kassa@zaalx.nl">kassa@zaalx.nl</a>, '
            '<a href="tel:+31701234567">070 - 123 45 67</a>. Zaterdag 20-12-2026, 20:00.</p></body></html>')
    record = pt.page_record(html)
    dumped = json.dumps(record)
    assert "kassa@zaalx.nl" not in dumped and "123 45 67" not in dumped and "31701234567" not in dumped
    assert "[email]" in record["text"] and "[phone]" in record["text"] and "20-12-2026, 20:00" in record["text"]
    assert record["masked"] >= 2
