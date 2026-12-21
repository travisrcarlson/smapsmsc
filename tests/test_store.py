"""The page store: write-once files on Travis's computer, contacts masked, the final test's pages sealed."""
import gzip
import hashlib
import json
import re

import pytest

import intake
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


def test_store_masks_contacts_written_in_entities(tmp_path):
    html = HTML.replace("kassa@zaalx.nl", "&#107;assa&#64;voorbeeld&#46;example").replace(
        "070-1234567", '<a href="tel:0701234567">070&nbsp;123&nbsp;4567</a>')
    s = PageStore(tmp_path)
    flags = s.save(URL, html, URL, "direct", 200)
    kept = gzip.decompress((tmp_path / flags["html_file"]).read_bytes()).decode("utf-8")
    record = s.open(URL)
    read = json.dumps({k: record[k] for k in ("text", "meta", "jsonld")}, ensure_ascii=False)
    for where in (kept, read):
        assert "voorbeeld" not in where and "&#107;" not in where and "0701234567" not in where and "4567" not in where
    assert "[email]" in record["text"] and "[phone]" in record["text"] and flags["masked"] == 3
    assert record["sha256"] == hashlib.sha256(kept.encode("utf-8")).hexdigest()      # the checksum is the kept HTML's


def test_store_keeps_the_html_beside_the_text(tmp_path):
    assert store.KEEP_HTML is True                           # Travis, 2026-12-16: "yes please keep the html"
    key = page_key(URL)
    flags = PageStore(tmp_path / "a").save(URL, HTML, URL, "direct", 200)
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == [key + ".html.gz", key + ".json"]
    assert flags["html_file"] == key + ".html.gz"
    kept = gzip.decompress((tmp_path / "a" / flags["html_file"]).read_bytes()).decode("utf-8")
    assert "<h1>Kerstconcert</h1>" in kept and "[email]" in kept and "[phone]" in kept
    PageStore(tmp_path / "b", keep_html=False).save(URL, HTML, URL, "direct", 200)
    assert [p.name for p in (tmp_path / "b").iterdir()] == [key + ".json"]


def test_a_cut_off_html_file_does_not_hide_the_next_record(tmp_path):
    """A run stopped between the two files leaves HTML with no record; the next read of the address must count."""
    key = page_key(URL)
    s = PageStore(tmp_path)
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / (key + ".html.gz")).write_bytes(gzip.compress(b"<html><body>cut off"))
    assert not s.has(URL)
    flags = s.save(URL, HTML, URL, "direct", 200)
    assert flags["html_file"] == key + ".r2.html.gz" and (tmp_path / (key + ".r2.json")).exists()
    assert gzip.decompress((tmp_path / (key + ".html.gz")).read_bytes()) == b"<html><body>cut off"   # left as it was
    assert s.has(URL) and s.open(URL)["meta"]["title"] == "Kerstconcert"
    assert s.flags(URL)["html_file"] == key + ".r2.html.gz"


def test_store_never_overwrites(tmp_path):
    s = PageStore(tmp_path)
    s.save(URL, HTML, URL, "direct", 200)
    first = (tmp_path / (page_key(URL) + ".json")).read_bytes()
    first_html = (tmp_path / (page_key(URL) + ".html.gz")).read_bytes()
    s.save(URL, HTML.replace("Kerstconcert", "Nieuwjaarsconcert"), URL, "direct", 200)
    assert (tmp_path / (page_key(URL) + ".json")).read_bytes() == first
    assert (tmp_path / (page_key(URL) + ".html.gz")).read_bytes() == first_html
    assert (tmp_path / (page_key(URL) + ".r2.json")).exists() and (tmp_path / (page_key(URL) + ".r2.html.gz")).exists()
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
    assert record["read_at"].endswith("Z") and record["key"] == page_key(URL)
    assert record["html_file"] == page_key(URL) + ".html.gz"


def test_the_second_set_has_its_own_sealed_folder(tmp_path, monkeypatch):
    pages, data = tmp_path / "clone" / "data", tmp_path / "data"
    assert store.sealed_root(pages, data) == pages / "pages_final"                    # no id file at all
    (data / "final_test").mkdir(parents=True)
    ids = data / "final_test" / "ids.json"
    ids.write_text(json.dumps({"n": 2, "ids": ["3", "7"]}), encoding="utf-8")
    assert store.sealed_root(pages, data) == pages / "pages_final"                    # the first set
    ids.write_text(json.dumps({"set": 2, "n": 2, "ids": ["900", "901"], "retired": ["3", "7"]}), encoding="utf-8")
    assert store.sealed_root(pages, data) == pages / "pages_final" / "second"
    monkeypatch.setattr(intake, "DATA", data)
    assert store.sealed_root(data) == data / "pages_final" / "second"                 # the code's own data folder
