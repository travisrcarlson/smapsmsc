"""Finds one of a listing's facts on its saved page.

The desk checks a listing against the page it was gathered from. Each finder here takes one value the listing
holds (a day, a start time, a price, a title) and says whether the page shows it, in the forms such a value is
written in on Dutch and English event pages. The finders look for the listing's own value; they do not read
dates or times out of the page as the gatherer does, so a check built on them does not share the gatherer's
reading mistakes. A value that is not found is evidence and not proof: the page may write it in a form that is
not known here.

A page's schema.org data and its <time> marks are read by two more functions, which turn a time written with an
offset into the time in the region (Europe/Amsterdam). Only the standard library is used.
"""
import difflib
import re
import unicodedata
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

REGION = ZoneInfo("Europe/Amsterdam")
MARK = re.compile(r"\s*\[datetime ([^\]]*)\]")
MONTHS = [                                    # every name a month goes by, Dutch and English, long and short
    ("januari", "january", "jan"), ("februari", "february", "feb"), ("maart", "march", "mrt", "mar", "maa"),
    ("april", "apr"), ("mei", "may"), ("juni", "june", "jun"), ("juli", "july", "jul"),
    ("augustus", "august", "aug"), ("september", "sept", "sep"), ("oktober", "october", "okt", "oct"),
    ("november", "nov"), ("december", "dec")]
FREE = r"\b(?:gratis|free|vrij entree|vrije toegang)\b"
DASHES = "\u2010\u2011\u2012\u2013\u2014\u2212"
ORDINAL = r"(?:e|ste|de|st|nd|rd|th)?"
WEEKDAY = (r"(?:maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag|monday|tuesday|wednesday|thursday|friday"
           r"|saturday|sunday|ma|di|wo|do|vr|za|zo|mon|tues?|wed|thu(?:rs?)?|fri|sat|sun)")
# further days of a run before the month: "20 en 21 december", "19, 20 & zo 21 dec", "20 t/m 24 december"
MORE_DAYS = (r"(?:\s*(?:,|&|\+|-|\ben\b|\band\b|t/m|\btot en met\b|\btot\b|\bto\b|\buntil\b|\bthrough\b)\s*"
             rf"(?:{WEEKDAY}\.?\s+)?\d{{1,2}}{ORDINAL}(?![\d:])){{0,6}}")
STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:[.,]\d+)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?)?$")


def visible(text: str | None) -> str:
    """The page's text without the ' [datetime X]' marks that the page text keeps for each <time> element.

    Takes the saved page text (or nothing); gives the text a reader of the page sees."""
    return MARK.sub("", text or "").strip()


def norm(s: str | None) -> str:
    """A text as the SMAPS platform compares titles: plain letters and digits in lower case, single spaces.

    Takes any text (or nothing); gives the plain form. A sign with no plain letter is dropped first, so
    'Müller—Live' becomes 'mullerlive', exactly as in the platform's merge.py."""
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def _plain(text: str | None) -> str:
    """Lower case without accents, keeping the signs that dates, times and prices are written with: the euro sign
    stays, a dash of any length becomes a hyphen, and any other sign with no plain form becomes a space."""
    out = []
    for ch in unicodedata.normalize("NFKD", text or ""):
        if ord(ch) < 128 or ch == "\u20ac":
            out.append(ch)
        elif ch in DASHES:
            out.append("-")
        elif not unicodedata.combining(ch):
            out.append(" ")
    return "".join(out).lower()


def find_day(text: str, day: date) -> str | None:
    """Whether the page shows a day, and in which form.

    Takes the page's visible text and a day. Gives 'words' (the day's number beside the month's Dutch or English
    name, long or short, in either order, with or without a leading zero or an ordinal ending; the number may
    also stand in a run of days before the month, as in '20 en 21 december' or '20 t/m 24 december'), 'digits'
    (dd-mm, dd/mm or dd.mm, with or without the year), 'iso' (yyyy-mm-dd), or None when the day is not there or
    stands with another year. Words are looked for first, then digits, then the ISO form."""
    low, n, m, y = _plain(text), day.day, day.month, day.year
    names = "|".join(sorted(MONTHS[m - 1], key=len, reverse=True))
    year = r"(?:,?\s+(\d{4})(?!\d))?"
    day_first = rf"(?<![\d:])0?{n}{ORDINAL}{MORE_DAYS}(?:\.?\s+(?:of\s+)?|-)(?:{names})\b\.?{year}"
    month_first = rf"\b(?:{names})\.?\s+(?:the\s+)?0?{n}{ORDINAL}(?![\d:]){year}"
    for pattern in (day_first, month_first):
        for found in re.finditer(pattern, low):
            if found.group(1) is None or int(found.group(1)) == y:
                return "words"
    digits = rf"(?<![\d.,:/-])0?{n}([-/.])0?{m}(?:\1(\d{{4}}|\d{{2}}))?(?!\d)(?![-/.]\d)"
    for found in re.finditer(digits, low):
        written = found.group(2)
        if written is None or int(written) == (y if len(written) == 4 else y % 100):
            return "digits"
    if re.search(rf"(?<!\d){y:04d}-{m:02d}-{n:02d}(?!\d)", low):
        return "iso"
    return None


def find_time(text: str, hhmm: str) -> bool:
    """Whether the page shows a time of day.

    Takes the page's visible text and a time as HH:MM. Gives True for 20:00, 20.00, 20u, 20 uur, 20u00, 20h and
    8 pm (and their forms with minutes), False otherwise. A number that is a price (beside a euro sign or the word
    euro) or part of a date (20.12.2026) is not a time, and neither is 8:00 before 'pm' when 08:00 is asked for."""
    low, h, mi = _plain(text), int(hhmm[:2]), hhmm[3:5]
    for found in re.finditer(rf"(?<![\d:.,])0?{h}([:.]){mi}(?!\d)", low):
        before, after = low[max(0, found.start() - 8):found.start()], low[found.end():found.end() + 8]
        a_price = re.search(r"(?:€|\beuro?\.?)\s*$", before) or re.match(r"\s*(?:€|euro?\b)", after)
        a_date = found.group(1) == "." and re.match(r"[./-]\d", after)
        other_half = re.match(r"\s?p\.?m\b", after) if h < 12 else re.match(r"\s?a\.?m\b", after) if h == 12 else None
        if not (a_price or a_date or other_half):
            return True
    words = [rf"(?<![\d:.,])0?{h}\s?(?:uur|u|h)\s?{mi}(?!\d)"]
    if mi == "00":
        words.append(rf"(?<![\d:.,])0?{h}\s?(?:uur|u|h)\b(?!\s?\d)")
    h12, half = (h - 12 if h > 12 else 12 if h in (0, 12) else h), ("p" if h >= 12 else "a")
    minutes = rf"(?:[:.]{mi})" + ("?" if mi == "00" else "")
    words.append(rf"(?<![\d:.,])0?{h12}{minutes}\s?{half}\.?m\b")
    return any(re.search(pattern, low) for pattern in words)


def find_price(text: str, amount: float) -> bool:
    """Whether the page shows a price.

    Takes the page's visible text and an amount in euros. Gives True for the amount beside a euro sign or the word
    euro (€ 12, 12 euro, € 12,50, EUR 12.00), for 12,- and for a bare 12,50 or 12.50; for nothing to pay also for
    gratis, free, vrij entree and vrije toegang. A bare 12.00 is not a price (it is more often a time), and
    neither is 12.50 before 'uur'."""
    low = _plain(text)
    cents = int(round(float(amount) * 100))
    whole, part = divmod(cents, 100)
    if cents == 0 and re.search(FREE, low):
        return True
    if part == 0:
        number = rf"{whole}(?:[.,](?:00|-))?"
        bare = [rf"(?<![\d.,]){whole},-"]
    else:
        number = rf"{whole}[.,]{part:02d}"
        bare = [rf"(?<![\d.,]){whole},{part:02d}(?!\d)",
                rf"(?<![\d.,:]){whole}\.{part:02d}(?!\d)(?!\s?(?:uur|u|h)\b)"]
    with_euro = [rf"(?:€|\beuro?\.?)\s?{number}(?!\d)(?![.,]\d)", rf"(?<![\d.,]){number}\s?(?:€|euro?\b)"]
    return any(re.search(pattern, low) for pattern in with_euro + bare)


def title_evidence(title: str | None, text: str | None, heads: Iterable[str | None]) -> dict:
    """How much of a listing's title the page shows.

    Takes the title, the page's visible text and the page's own title fields. Gives 'whole' (the title is in the
    text), 'words' (the share of its words of four letters or more that are in the text, or of all its words when
    it has none that long) and 'head' (the best likeness, from 0 to 1, between the title and one of the page's
    title fields). Each is None where it cannot be judged."""
    want = norm(title)
    if not want:
        return {"whole": None, "words": None, "head": None}
    page = norm(text)
    on_page = set(page.split())
    words = [w for w in want.split() if len(w) >= 4] or want.split()
    ratios = [difflib.SequenceMatcher(None, want, norm(h)).ratio() for h in heads if norm(h)]
    return {"whole": want in page, "words": sum(w in on_page for w in words) / len(words),
            "head": max(ratios) if ratios else None}


def _when(value) -> tuple[str | None, str | None]:
    """A date or a date and time as written in a page's data: the day and the time of day in the region.

    A time with an offset (Z, +00:00, +0100) is turned into Europe/Amsterdam time; one without is taken as local.
    Anything that is not such a stamp gives (None, None)."""
    if isinstance(value, list):
        value = value[0] if value else None
    found = STAMP.match(value.strip()) if isinstance(value, str) else None
    if not found:
        return None, None
    y, mo, d, h, mi, offset = found.groups()
    try:
        if h is None:
            return date(int(y), int(mo), int(d)).isoformat(), None
        at = datetime(int(y), int(mo), int(d), int(h), int(mi))
    except ValueError:
        return None, None
    if offset:
        sign = -1 if offset.startswith("-") else 1
        digits = re.sub(r"\D", "", offset) if offset != "Z" else "0000"
        ahead = timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0))
        at = at.replace(tzinfo=timezone(sign * ahead)).astimezone(REGION)
    return at.date().isoformat(), f"{at.hour:02d}:{at.minute:02d}"


def _number(value) -> float | None:
    try:
        return float(str(value).replace(",", ".")) if not isinstance(value, bool) else None
    except (TypeError, ValueError):
        return None


def _place(location) -> str | None:
    if isinstance(location, list):
        location = location[0] if location else None
    if isinstance(location, str):
        return location.strip() or None
    if isinstance(location, dict) and isinstance(location.get("name"), str):
        return location["name"].strip() or None
    return None


def _prices(offers) -> list[float]:
    found = []
    for offer in offers if isinstance(offers, list) else [offers]:
        if isinstance(offer, dict):
            found += [_number(offer.get(key)) for key in ("price", "lowPrice", "highPrice") if key in offer]
    return sorted({p for p in found if p is not None})


def schema_events(jsonld) -> list[dict]:
    """The events a page declares in its schema.org data.

    Takes the page's JSON-LD blocks as saved. Gives one dictionary for every block whose @type ends in 'Event',
    at any depth: name, start_day (yyyy-mm-dd), start_time (HH:MM in the region), end_day, place (the location's
    name) and prices (every price, lowest first). A value that cannot be read is None, or an empty list."""
    out = []

    def walk(node) -> None:
        if isinstance(node, dict):
            kinds = node.get("@type")
            if any(isinstance(k, str) and k.endswith("Event") for k in (kinds if isinstance(kinds, list) else [kinds])):
                start_day, start_time = _when(node.get("startDate"))
                name = node.get("name")
                out.append({"name": name.strip() if isinstance(name, str) and name.strip() else None,
                            "start_day": start_day, "start_time": start_time, "end_day": _when(node.get("endDate"))[0],
                            "place": _place(node.get("location")), "prices": _prices(node.get("offers"))})
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(jsonld)
    return out


def time_marks(text: str | None) -> list[tuple[str, str | None]]:
    """The days and times a page gives in its <time> elements.

    Takes the saved page text, which keeps each element's value as ' [datetime X]'. Gives a (day, time) pair for
    every mark that holds a date, in page order, the time in the region or None; other marks are left out."""
    pairs = (_when(value) for value in MARK.findall(text or ""))
    return [(day, time) for day, time in pairs if day]
