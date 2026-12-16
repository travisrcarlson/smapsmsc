"""The page store: write-once files on Travis's computer, contacts masked, the final test's pages sealed."""
import gzip
import json
import re

import pytest

from intake import guard, store
from intake.store import PageStore, page_key, same_site

URL = "https://zaalx.nl/agenda/kerstconcert"
HTML = ("<html><head><title>Kerstconcert</title></head><body><h1>Kerstconcert</h1><p>Zondag 20-12-2026, 20:00. "
        "Kaarten: kassa@zaalx.nl of 070-1234567.</p></body></html>")


def test_page_key_is_safe_on_windows():
    key = page_key("https://zaal.nl/agenda/een:avond?x=1&y=<2>|*")
    assert re.fullmatch(r"[0-9a-f]{16}", key)
    assert key == page_key("https://zaal.nl/agenda/een:avond?x=1&y=<2>|*") != page_key(URL)


def test_same_site():
    assert same_site("http://zaal.nl/a", "https://www.zaal.nl/b")
    assert same_site("https://WWW.Zaal.nl/a", "https://zaal.nl/a")
    assert not same_site("https://zaal.nl/a", "https://tickets.example/a")
    assert not same_site("https://zaal.nl/a", "https://agenda.zaal.nl/a")


def test_save_writes_a_record_without_contacts(tmp_path):
    s = PageStore(tmp_path)
    flags = s.save(URL, HTML, URL, "direct", 200)
    assert "text" not in flags and flags["chars"] > 20 and flags["masked"] == 2 and flags["script_drawn"] is False
    record = s.open(URL)
    assert record["url"] == URL and record["via"] == "direct" and record["meta"]["title"] == "Kerstconcert"
    assert "20-12-2026, 20:00" in record["text"] and "[email]" in record["text"] and "[phone]" in record["text"]
    assert s.has(URL) and not s.has(URL + "/x")


def test_store_masks_contacts_before_writing(tmp_path):
    PageStore(tmp_path, keep_html=True).save(URL, HTML, URL, "direct", 200)
    written = [p for p in tmp_path.iterdir()]
    assert {p.suffix for p in written} == {".json", ".gz"}
    for p in written:
        data = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()
        assert b"kassa@zaalx.nl" not in data and b"1234567" not in data


def test_store_keeps_html_only_when_told(tmp_path):
    assert store.KEEP_HTML is False                          # Travis approved text; his word on the HTML is open
    PageStore(tmp_path / "a").save(URL, HTML, URL, "direct", 200)
    assert [p.name for p in (tmp_path / "a").iterdir()] == [page_key(URL) + ".json"]
    PageStore(tmp_path / "b", keep_html=True).save(URL, HTML, URL, "direct", 200)
    gz = tmp_path / "b" / (page_key(URL) + ".html.gz")
    assert "[email]" in gzip.decompress(gz.read_bytes()).decode("utf-8")


def test_store_never_overwrites(tmp_path):
    s = PageStore(tmp_path)
    s.save(URL, HTML, URL, "direct", 200)
    first = (tmp_path / (page_key(URL) + ".json")).read_bytes()
    s.save(URL, HTML.replace("Kerstconcert", "Nieuwjaarsconcert"), URL, "direct", 200)
    assert (tmp_path / (page_key(URL) + ".json")).read_bytes() == first
    assert (tmp_path / (page_key(URL) + ".r2.json")).exists()
    assert s.open(URL)["meta"]["title"] == "Nieuwjaarsconcert"       # the latest read is the one opened


def test_a_half_written_record_does_not_count(tmp_path):
    s = PageStore(tmp_path)
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / (page_key(URL) + ".json")).write_text('{"url": "https://zaalx.nl/agenda/kerstc', encoding="utf-8")
    assert not s.has(URL)
    s.save(URL, HTML, URL, "direct", 200)
    assert s.has(URL) and (tmp_path / (page_key(URL) + ".r2.json")).exists()


def test_log_is_appended_and_folded(tmp_path):
    s = PageStore(tmp_path)
    s.log({"url": "u1", "outcome": "error"})
    s.log({"url": "u1", "outcome": "read"})
    s.log({"url": "u2", "outcome": "budget"})
    s.log({"url": "u3", "outcome": "error"})
    s.log({"url": "https://x/robots.txt", "outcome": "robots_file", "page": False})
    assert s.done() == {"u1": "read"}
    s.log({"url": "u3", "outcome": "error"})
    s.log({"url": "u3", "outcome": "error"})
    assert s.done() == {"u1": "read", "u3": "error"}                  # three errors: not tried again
    assert len(s.entries()) == 7
    assert (tmp_path / "read_log.jsonl").read_text(encoding="utf-8").count("\n") == 7


def test_sealed_store_refuses_open_before_unlock(tmp_path, monkeypatch):
    s = PageStore(tmp_path, sealed=True)
    flags = s.save(URL, HTML, URL, "direct", 200)
    assert s.has(URL) and "text" not in flags and "text" not in s.flags(URL)
    with pytest.raises(guard.FinalTestLocked, match="sealed"):
        s.open(URL)
    monkeypatch.setattr(store, "final_test_open", lambda: True)
    assert "Kerstconcert" in s.open(URL)["text"]


def test_records_are_plain_json(tmp_path):
    PageStore(tmp_path).save(URL, HTML, URL + "?utm=1", "firecrawl", 200, truncated=True)
    record = json.loads((tmp_path / (page_key(URL) + ".json")).read_text(encoding="utf-8"))
    assert record["final_url"] == URL + "?utm=1" and record["truncated"] is True and record["via"] == "firecrawl"
    assert record["read_at"].endswith("Z") and record["key"] == page_key(URL) and record["html_file"] is None
