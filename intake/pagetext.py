"""Turns a page into what the desk reads: its visible text, a few head fields and its schema.org blocks.

Only Python's standard library is used. Email addresses and phone numbers are masked first, under SMAPS's rule
that none are collected. The mask takes narrow shapes only, so that a date, a time or a price is never touched:
those are the evidence the desk looks for.
"""
import json
import re
from html.parser import HTMLParser

SKIP = {"script", "style", "noscript", "template", "svg"}
BLOCK = {"address", "article", "aside", "blockquote", "br", "dd", "details", "div", "dl", "dt", "fieldset",
         "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main",
         "nav", "ol", "p", "pre", "section", "summary", "table", "td", "th", "tr", "ul"}
SCRIPT_DRAWN_TEXT = 200      # fewer characters of visible text than this ...
SCRIPT_DRAWN_BYTES = 5000    # ... on a page larger than this: the page is drawn by script (Claude's picks)

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_BEFORE = r"(?<![\w\-/:.,+])"                # not inside a number, a date, a time or a price
_AFTER = r"(?!\d)(?![\-/:.,]\d)"
PHONES = [
    # + or 00, a country code, then eight to eleven digits, however spaced: +31 70 123 4567, 0031 6 12345678
    re.compile(r"(?<![\w+])(?:\+|00)[1-9]\d(?:[\s\-.()]*\d){8,11}" + _AFTER),
    # an area code, one separator, six to eight digits in a row: 070-1234567, 06-12345678, 0182 123456
    re.compile(_BEFORE + r"\(?0\d{1,3}\)?[\s\-]{1,3}\d{6,8}" + _AFTER),
    # an area code and groups of digits set apart by single spaces: 06 12 34 56 78, (070) 123 45 67
    re.compile(_BEFORE + r"\(?0\d{1,3}\)?(?:\s?-\s?|\s)\d{2,4}(?: \d{2,3}){1,3}" + _AFTER),
    # ten digits in a row beginning with 0: 0612345678
    re.compile(_BEFORE + r"0[1-9]\d{8}" + _AFTER),
]


def mask_contacts(s: str) -> tuple[str, int]:
    """Replaces email addresses with [email] and phone numbers with [phone]; returns the text and how many."""
    s, n = EMAIL.subn("[email]", s)
    for shape in PHONES:
        s, k = shape.subn("[phone]", s)
        n += k
    return s, n


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.in_title = False
        self.title: list[str] = []
        self.meta: dict[str, str] = {}
        self.in_ld = False
        self.ld_now: list[str] = []
        self.ld: list[str] = []
        self.times: list[str | None] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "script" and a.get("type", "").strip().lower() == "application/ld+json":
            self.in_ld, self.ld_now = True, []
        if tag in SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            name = (a.get("property") or a.get("name") or "").strip().lower()
            if name in ("og:title", "description") and name not in self.meta and a.get("content", "").strip():
                self.meta[name] = re.sub(r"\s+", " ", a["content"]).strip()
        elif tag == "time":
            self.times.append(a.get("datetime", "").strip() or None)
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "script" and self.in_ld:
            self.ld.append("".join(self.ld_now))
            self.in_ld = False
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag == "title":
            self.in_title = False
        elif tag == "time" and self.times:
            stamp = self.times.pop()
            if stamp:
                self.parts.append(f" [datetime {stamp}]")
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_ld:
            self.ld_now.append(data)
        elif self.skip:
            return
        elif self.in_title:
            self.title.append(data)
        else:
            self.parts.append(re.sub(r"\s+", " ", data))


def _read(html: str) -> _Reader:
    reader = _Reader()
    reader.feed(html or "")
    reader.close()
    return reader


def _text(reader: _Reader) -> str:
    lines = (re.sub(r" +", " ", line).strip() for line in "".join(reader.parts).split("\n"))
    return "\n".join(line for line in lines if line)


def _meta(reader: _Reader) -> dict:
    out = {}
    title = re.sub(r"\s+", " ", "".join(reader.title)).strip()
    if title:
        out["title"] = title
    out.update(reader.meta)
    return out


def _jsonld(reader: _Reader) -> tuple[list, int]:
    blocks, bad = [], 0
    for raw in reader.ld:
        try:
            blocks.append(json.loads(raw))
        except json.JSONDecodeError:
            bad += 1
    return blocks, bad


def html_to_text(html: str) -> str:
    """The page's visible text, one line a block; a <time datetime="X"> keeps its X as ' [datetime X]'."""
    return _text(_read(html))


def page_meta(html: str) -> dict:
    """The page's title, og:title and description, where it has them."""
    return _meta(_read(html))


def jsonld_blocks(html: str) -> tuple[list, int]:
    """Each application/ld+json block, parsed, and the number of blocks that did not parse."""
    return _jsonld(_read(html))


def page_record(html: str) -> dict:
    """Everything the desk keeps of a page: contacts masked, then text, head fields and schema.org blocks."""
    masked, n = mask_contacts(html or "")
    reader = _read(masked)
    text = _text(reader)
    blocks, bad = _jsonld(reader)
    return {"text": text, "meta": _meta(reader), "jsonld": blocks, "bad_jsonld": bad, "chars": len(text),
            "masked": n,
            "script_drawn": len(text) < SCRIPT_DRAWN_TEXT and len((html or "").encode("utf-8")) > SCRIPT_DRAWN_BYTES}
