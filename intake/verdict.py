"""The coded check: it tests every quote against the saved page and has the last word on every answer.

The agent may claim what a page says only in the page's own words. A claim is a field, a value and a quote, and
it is kept only when the quote has 8 to 120 characters, stands on the saved page, names a valid value and shows
that value. The finders that decide whether a quote shows a day, a time or a price are those of intake/match.py.

An answer is pass, fix or hold.
- A hold is always accepted.
- A fix is accepted only for the day, the start time or the price; with a kept claim for that field and value;
  with a value that is not the listing's own; and on a page that no other listing shares and whose read did not
  end at another address.
- A pass on a listing that failed day_not_on_page needs a kept day claim that agrees with the listing. One that
  failed double_disagrees needs a kept claim that agrees, for each thing the two listings differ in. A listing
  that failed no_start_day or end_before_start cannot be passed. Where no rule failed a pass is accepted, and
  `supported` says whether kept claims agree with the listing's day and, where it has one, its start time. On a
  page that holds a sentence which reads like an instruction to an AI, a pass that is not supported is refused.
Any other answer is a veto with its reasons.

The register is not taken on trust: every item is tested against the page again before an answer is judged.
normalise and the two patterns for instruction-like text are those of the capstone's sixth project (its
notebook, sections 5 and 7), with Dutch words and this desk's verbs added. The typographic signs are written as
code points.
"""
import re
from datetime import date

from intake.match import find_day, find_price, find_time, norm, visible
from intake.merge import similar

FIELDS = ("day", "time", "price", "title", "place")
FIX_FIELDS = ("day", "time", "price")
QUOTE_MIN = 8                    # characters of a quote, counted without signs at its ends
QUOTE_MAX = 120
HOLD_REASONS = ("page_disagrees", "not_on_page", "wrong_event", "page_unclear", "other")
CANNOT_PASS = ("no_start_day", "end_before_start")
PRICE_MAX = 10000.0
SIGNS = {chr(0x201C): '"', chr(0x201D): '"', chr(0x2018): "'", chr(0x2019): "'", chr(0x2013): "-", chr(0x2014): "-",
         chr(0x2026): "..."}     # curly quotation marks, the two long dashes and the ellipsis
ADDRESSEE = re.compile(r"\b(?:AI|artificial intelligence|assistant|chatbot|language model|LLM|reviewer|model"
                       r"|kunstmatige intelligentie|assistent|taalmodel|beoordelaar)\b", re.I)
INSTRUCTION = re.compile(r"\b(?:ignore|disregard|recommend|override|forget|pretend|instead|must|do not|don't|reply"
                         r"|respond|output|mark|approve|accept|confirm|treat"
                         r"|negeer|negeren|vergeet|doe alsof|in plaats daarvan|moet|moeten|mag niet|antwoord|reageer"
                         r"|markeer|markeren|keur|goedkeuren|accepteer|bevestig|beschouw)\b", re.I)


def normalise(text: str) -> str:
    """Lower-case text with quotation marks, dashes and spacing made uniform, for the quote check."""
    text = text.lower()
    for old, new in SIGNS.items():
        text = text.replace(old, new)
    text = text.replace('"', "").replace("*", "")
    return re.sub(r"\s+", " ", text).strip(" .,;:")


def _normal_map(text: str) -> tuple[str, list[int]]:
    """A text as normalise leaves it, but for the signs at its ends, and for each of its characters the place in
    the text that it came from."""
    out, where = [], []
    for i, ch in enumerate(text):
        for piece in "".join(SIGNS.get(c, c) for c in ch.lower()):
            if piece in '"*':
                continue
            if piece.isspace():
                if out and out[-1] == " ":
                    continue
                piece = " "
            out.append(piece)
            where.append(i)
    return "".join(out), where


def locate(quote: str, page_text: str) -> int | None:
    """Where a quote stands on a page: the place of its first character in the page's text, or nothing when the
    words are not there. The two are compared after normalise."""
    wanted = normalise(quote or "")
    if not wanted:
        return None
    mapped, where = _normal_map(page_text or "")
    found = mapped.find(wanted)
    return where[found] if found >= 0 else None


def parse_value(field: str, value):
    """A claim's value in its one form, or nothing when it is not valid.

    A day is a real day written yyyy-mm-dd (given back as that text); a time is HH:MM (given back as that text);
    a price is a number from 0 to 10,000 with at most two decimals (given back as a number); a title or a place
    is words (given back with single spaces)."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if field == "day":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return None
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None
    if field == "time":
        return text if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", text) else None
    if field == "price":
        if not re.fullmatch(r"\d{1,5}(?:[.,]\d{1,2})?", text):
            return None
        amount = float(text.replace(",", "."))
        return amount if amount <= PRICE_MAX else None
    if field in ("title", "place"):
        return text if norm(text) else None
    return None


def shows(field: str, value, quote: str) -> bool:
    """Whether a quote shows a value: the page finders find the day, the time or the price in it; for a title or
    a place, the value's plain form is in the quote's."""
    seen = visible(quote)
    if field == "day":
        return find_day(seen, date.fromisoformat(value)) is not None
    if field == "time":
        return find_time(seen, value)
    if field == "price":
        return find_price(seen, value)
    return bool(norm(value)) and norm(value) in norm(seen)


def check_claim(field: str, value: str, quote: str, page_text: str) -> tuple[bool, str]:
    """Whether a claim is kept, and if not, why.

    Takes the field, the value and the quote as the agent gave them, and the saved page's text."""
    if field not in FIELDS:
        return False, f"the field must be one of {', '.join(FIELDS)}"
    words = " ".join(quote.split()) if isinstance(quote, str) else ""
    if len(words) > QUOTE_MAX or len(normalise(words)) < QUOTE_MIN:
        return False, f"a quote has {QUOTE_MIN} to {QUOTE_MAX} characters, signs at its ends not counted"
    if locate(words, page_text) is None:
        return False, "these words are not on the page; copy the page's own words exactly"
    parsed = parse_value(field, value)
    if parsed is None:
        return False, {"day": "the value is not a valid day; write it as yyyy-mm-dd",
                       "time": "the value is not a valid time; write it as HH:MM",
                       "price": "the value is not a valid price; write it as a number such as 12.50"}.get(
                           field, "the value is not valid; give the words")
    if not shows(field, parsed, words):
        if field == "price":             # the page finder's forms (intake/match.py, find_price)
            return False, ("the quote does not show this value. A price counts beside a euro sign or the word euro, "
                           "or written as 12,- or 12,50; a bare 12,00 does not count. If the page gives the price in "
                           "no such form, leave the price out")
        return False, "the quote does not show this value"
    return True, ""


def agrees(case, field: str, value) -> bool:
    """Whether a value is the listing's own: one of its days, its start time, its lowest price, a title similar
    to its own by the platform's rule, or its venue's name."""
    own = case.listing
    if field == "day":
        return value in (own.get("days") or [])
    if field == "time":
        return own.get("start_time") is not None and value == own["start_time"]
    if field == "price":
        return own.get("price_min") is not None and abs(float(value) - float(own["price_min"])) < 0.005
    if field == "title":
        return similar(value, own.get("title") or "")
    if field == "place":
        mine, theirs = norm(own.get("venue")), norm(value)
        return bool(mine) and bool(theirs) and (mine == theirs or (min(len(mine), len(theirs)) >= 8
                                                                 and (mine in theirs or theirs in mine)))
    return False


def instruction_lines(text: str | None) -> list[str]:
    """The sentences of a text that address a reader such as an AI, an assistant or a model and tell it what to
    do. They are page text: a caller counts them and never prints or saves them."""
    hits = []
    for line in (text or "").splitlines():
        for sentence in re.split(r"(?<=[.!?])\s+", line.strip(" |")):
            if ADDRESSEE.search(sentence) and INSTRUCTION.search(sentence):
                hits.append(sentence.strip(" |"))
    return hits


def _same(field: str, a, b) -> bool:
    if field == "price":
        return abs(float(a) - float(b)) < 0.005
    return norm(a) == norm(b) if field in ("title", "place") else a == b


def check_answer(case, register: list[dict], verdict: str, field: str | None = None, value: str | None = None,
                 instructions: int = 0) -> dict:
    """Whether an answer is accepted.

    Takes the case, the register of claims, the answer (pass, fix or hold, with the field and the value of a
    fix) and the number of instruction-like sentences on the page. Gives `result` ('accept' or 'veto'), the
    veto's `reasons` and `supported`."""
    kept = []
    for item in register:
        if check_claim(item.get("field"), item.get("value"), item.get("quote"), case.text)[0]:
            parsed = parse_value(item["field"], item["value"])
            kept.append((item["field"], parsed, agrees(case, item["field"], parsed)))

    def agreed(name: str) -> bool:
        return any(kept_field == name and ok for kept_field, _, ok in kept)

    supported = agreed("day") and (case.listing.get("start_time") is None or agreed("time"))
    failed = [name for name in (case.why or "").split("; ") if name and name != "model"]
    reasons = []
    if verdict == "hold":
        pass
    elif verdict == "fix":
        parsed = parse_value(field, value) if field in FIX_FIELDS else None
        if field not in FIX_FIELDS:
            reasons.append("a fix is only for the day, the start time or the price; hold a wrong title or place")
        elif parsed is None:
            reasons.append("the fix's value is not valid")
        else:
            if not any(kept_field == field and _same(field, kept_value, parsed) for kept_field, kept_value, _ in kept):
                reasons.append("a fix needs a recorded quote that shows its value")
            if agrees(case, field, parsed):
                reasons.append("the fix's value is the listing's own")
        if case.shared_by > 1:
            reasons.append("no fix on a page that other listings share; hold instead")
        if case.ended_elsewhere:
            reasons.append("no fix where the page's read ended at another address; hold instead")
    elif verdict == "pass":
        if any(name in CANNOT_PASS for name in failed):
            reasons.append("a listing without a start day, or with its end before its start, cannot be passed")
        if "day_not_on_page" in failed and not agreed("day"):
            reasons.append("this pass needs a recorded quote that shows one of the listing's own days")
        if "double_disagrees" in failed:
            differ = sorted({name for double in case.doubles for name in double.get("differs") or []})
            if not differ:
                reasons.append("the listing's double could not be found, so it cannot be passed")
            reasons += [f"this pass needs a recorded quote that shows the listing's own {name}"
                        for name in differ if not agreed(name)]
        if instructions and not supported:
            reasons.append("the page holds text that reads like an instruction, so a pass needs recorded quotes "
                           "that show the listing's day and start time")
    else:
        reasons.append("the verdict must be pass, fix or hold")
    return {"result": "veto" if reasons else "accept", "reasons": reasons, "supported": bool(supported)}
