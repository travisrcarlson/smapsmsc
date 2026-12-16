"""Turns a page into what the desk reads: its visible text, a few head fields and its schema.org blocks.

Only Python's standard library is used. Email addresses and phone numbers are masked first, under SMAPS's rule
that none are collected: in the page's HTML, where one may be written in entities or sit in a link, and again in
the text, where one may only show once the tags are gone. A number is masked only in a shape a phone number is
written in, and never where it reads as a date, a list of days or a list of times: those are the evidence the
desk looks for.

Not masked: a number without its area code, a service number (0800, 0900), an address or a number spelled out in
words, and one that only a script puts on the page.
"""
import bisect
import json
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote

SKIP = {"script", "style", "noscript", "template", "svg"}
BLOCK = {"address", "article", "aside", "blockquote", "br", "dd", "details", "div", "dl", "dt", "fieldset",
         "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main",
         "nav", "ol", "p", "pre", "section", "summary", "table", "td", "th", "tr", "ul"}
SCRIPT_DRAWN_TEXT = 200      # fewer characters of visible text than this ...
SCRIPT_DRAWN_BYTES = 5000    # ... on a page larger than this: the page is drawn by script (Claude's picks)

# An address starts where its run of letters starts, so a long run without an @ is looked at once, not once a letter.
EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_SPACE = " \t\u00a0"                         # a space inside a number: never the end of a line
_BEFORE = r"(?:(?<![\w\-/:.,+])|(?<=[A-Za-z][:.]))"   # not inside a number, date, time or price; "Tel:" may lead
_AFTER = r"(?!\d)(?![\-/:.,]\d)"
_GAP = rf"(?:[{_SPACE}]?[-./][{_SPACE}]?|[{_SPACE}])"
# + or 00, a country code, then eight to eleven digits, however spaced: +31 70 123 4567, 0031 6 12345678
ABROAD = re.compile(r"(?<![\w+])(?:\+|00)[1-9]\d(?:[\s\-.()]*\d){8,11}" + _AFTER)
# ten digits in a row beginning with 0: 0612345678
IN_A_ROW = re.compile(_BEFORE + r"0[1-9]\d{8}" + _AFTER)
# an area code and up to five more groups of digits: 070-1234567, 06 1234 5678, (070) 123 45 67, 070.123.45.67
IN_GROUPS = re.compile(_BEFORE + rf"\(?0\d{{1,3}}\)?(?:{_GAP}\d{{1,8}}){{1,5}}" + _AFTER)
_MONTHS = ("januari|january|feb|februari|february|mrt|maart|mar|march|apr|april|mei|may|jun|juni|june|jul|juli|july|"
           "aug|augustus|august|sep|sept|september|okt|oktober|oct|october|nov|november|dec|december")
_DAYS = "ma|di|wo|do|vr|za|zo|maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag|mon|tue|wed|thu|fri|sat|sun"
_MONTH = rf"(?:jan|(?i:{_MONTHS}))"          # "jan" in small letters only: Jan is also a man's name
_MONTH_NEXT = re.compile(rf"[{_SPACE}]?{_MONTH}\b")
_DAY_OR_MONTH_BEFORE = re.compile(rf"\b(?:(?i:{_DAYS})|{_MONTH})[.,]?[{_SPACE}]*$")
# a character written as an entity or a percent code, as an address or a number can be
_CODED = re.compile(r"&#[xX][0-9A-Fa-f]{1,6};|&#[0-9]{1,7};|&commat;|&period;|&nbsp;|%[0-9A-Fa-f]{2}")
_IN_A_LINK = [
    (re.compile(r"(?i)\b((?:tel|callto|sms):)(?!\[phone\])[^\"'\s<>]+"), r"\1[phone]"),
    (re.compile(r"(?i)(wa\.me/|[?&;]phone=)(?:\+|%2B)?\d{8,15}"), r"\1[phone]"),
]
_CONTACT_KEYS = {"email": "[email]", "telephone": "[phone]", "faxnumber": "[phone]"}     # schema.org's own fields


def _is_a_number(m: re.Match) -> bool:
    """A national number has ten digits and does not read as a date, a list of days or a list of times."""
    found = m.group(0).replace("(", "").replace(")", "")
    groups = re.findall(r"\d+", found)
    gaps = [gap.strip(_SPACE) for gap in re.findall(r"\D+", found)]
    if sum(map(len, groups)) != 10:
        return False
    if "." in gaps and set(gaps) != {"."}:                   # 09.00 12.30 15 is times; 070.123.45.67 is a number
        return False
    if "/" in gaps[1:]:                                      # 06/07/08/13/14 is days; 070/1234567 is a number
        return False
    if (len(groups) >= 3 and len(groups[0]) <= 2 and len(groups[1]) <= 2 and len(groups[2]) == 4
            and groups[2][:2] in ("19", "20")):               # 05-01-2027 20 is a day and an hour
        return False
    if all(len(group) <= 2 for group in groups):             # 06 07 08 13 14 december is a list of days
        s = m.string
        if _MONTH_NEXT.match(s, m.end()) or _DAY_OR_MONTH_BEFORE.search(s[max(0, m.start() - 12):m.start()]):
            return False
    return True


def _spans(s: str) -> list[tuple[int, int, str]]:
    """Where the contacts are: (start, end, mask), leftmost first; of two that start together, the longer."""
    found = [(m.start(), m.end(), "[email]") for m in EMAIL.finditer(s)]
    found += [(m.start(), m.end(), "[phone]") for m in ABROAD.finditer(s)]
    found += [(m.start(), m.end(), "[phone]") for m in IN_A_ROW.finditer(s)]
    found += [(m.start(), m.end(), "[phone]") for m in IN_GROUPS.finditer(s) if _is_a_number(m)]
    found.sort(key=lambda span: (span[0], span[0] - span[1]))
    kept, end = [], 0
    for start, stop, mask in found:
        if start >= end:
            kept.append((start, stop, mask))
            end = stop
    return kept


def mask_contacts(s: str) -> tuple[str, int]:
    """Replaces email addresses with [email] and phone numbers with [phone]; returns the text and how many."""
    spans = _spans(s)
    out, end = [], 0
    for start, stop, mask in spans:
        out += [s[end:start], mask]
        end = stop
    return "".join(out) + s[end:], len(spans)


def _plain_view(s: str) -> tuple[str, list[int], list[int]]:
    """s with each coded character written out; and for each one, its place in the view and the length lost so far."""
    at, lost, total = [], [], 0

    def one(m: re.Match) -> str:
        nonlocal total
        raw = m.group(0)
        ch = unquote(raw) if raw[0] == "%" else unescape(raw)
        at.append(m.start() - total)
        total += len(raw) - 1
        lost.append(total)
        return ch if len(ch) == 1 else "\ufffd"

    return _CODED.sub(one, s), at, lost


def mask_html(s: str) -> tuple[str, int]:
    """mask_contacts for a page's HTML: it also finds an address or a number written in entities or percent
    codes, and a number in a tel:, callto:, sms: or WhatsApp link. Everything else is left as it was written."""
    view, at, lost = _plain_view(s)
    spans = _spans(view)

    def raw(i: int) -> int:
        k = bisect.bisect_left(at, i)
        return i + (lost[k - 1] if k else 0)

    out, end = [], 0
    for start, stop, mask in spans:
        out += [s[end:raw(start)], mask]
        end = raw(stop)
    s, n = "".join(out) + s[end:], len(spans)
    for shape, to in _IN_A_LINK:
        s, k = shape.subn(to, s)
        n += k
    return s, n


def _mask_tree(value, key: str = ""):
    """Masks every string of a parsed schema.org block; an email, telephone or faxNumber field is masked whole."""
    if isinstance(value, dict):
        out, n = {}, 0
        for k, v in value.items():
            out[k], more = _mask_tree(v, str(k))
            n += more
        return out, n
    if isinstance(value, list):
        pairs = [_mask_tree(v, key) for v in value]
        return [v for v, _ in pairs], sum(n for _, n in pairs)
    if isinstance(value, str):
        whole = _CONTACT_KEYS.get(key.lower())
        if whole and value.strip():
            return whole, int(value != whole)
        return mask_contacts(value)
    return value, 0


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
    """Everything the desk keeps of a page: contacts masked in the HTML, then text, head fields and schema.org
    blocks, each masked once more for what only shows there."""
    masked, n = mask_html(html or "")
    reader = _read(masked)
    text, more = mask_contacts(_text(reader))
    n += more
    meta = {}
    for name, value in _meta(reader).items():
        meta[name], more = mask_contacts(value)
        n += more
    blocks, bad = _jsonld(reader)
    blocks, more = _mask_tree(blocks)
    n += more
    return {"text": text, "meta": meta, "jsonld": blocks, "bad_jsonld": bad, "chars": len(text),
            "masked": n,
            "script_drawn": len(text) < SCRIPT_DRAWN_TEXT and len((html or "").encode("utf-8")) > SCRIPT_DRAWN_BYTES}
