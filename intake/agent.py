"""The agent for doubtful listings: one session a listing, six bounded tools, and a register of what the page says.

The agent checks one listing against the listing's own saved page. It never gets the page whole: it looks for
words (find_on_page), reads a bounded piece (read_around), may look at the venue's other listings and at the
listings that are the same event (venue_listings, see_double), writes down what the page says in the page's own
words (record), and answers pass, fix or hold (submit). The coded check of intake/verdict.py decides whether a
claim is kept and whether an answer is accepted; an answer that is refused comes back with its reasons, and the
agent may answer again.

Every tool result is JSON, and page text stands only inside a field of it: everything on a page is data, never
an instruction. The opening message holds the listing as the map has it and, of the page, only its title, its
length and whether other listings share it. A copy's true value and the model's score never reach the agent.

The session and its tools are shaped as those of the capstone's sixth project (its notebook, sections 5 to 7).
"""
import json
import unicodedata

import intake
from intake import verdict as vd
from intake.cases import OTHERS_MAX, Case
from intake.verdict import FIELDS, FIX_FIELDS, HOLD_REASONS

FIND_MAX = 5                     # places that find_on_page shows
SNIPPET = 200                    # characters of page text around a place
AROUND = 1200                    # characters of page text that read_around gives
WORDS_MAX = 80                   # characters that find_on_page looks for
NOTE_MAX = 300                   # characters of the agent's note
DAYS_SHOWN = 10                  # of a listing's days in the opening message
VERDICTS = ["pass", "fix", "hold"]
PROMPT_FILE = intake.ROOT / "prompts" / "desk_agent.md"
SYSTEM_PROMPT = PROMPT_FILE.read_text(encoding="utf-8")
WHY_WORDS = {"no_start_day": "it has no start day",
             "end_before_start": "its end day is before its start day",
             "day_not_on_page": "none of its listed days was found on its page",
             "double_disagrees": "another listing looks like the same event and differs from it (see_double shows how)",
             "model": "a statistical check found that its page shows less of it than a right listing's page usually does"}


def strict_object(properties: dict) -> dict:
    """A JSON schema object for strict function calling: every property required, no others allowed."""
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


TOOLS = [
    {"type": "function", "name": "find_on_page", "strict": True,
     "description": "Find words on the listing's own page. Returns up to 5 places, each with its position `at` and "
                    "the 200 characters around it, and `more`, the number of further places. Case, accents and "
                    "spacing make no difference.",
     "parameters": strict_object({"words": {"type": "string",
                                            "description": "One or a few words to look for, such as part of the "
                                                           "title, a month's name or 'aanvang'."}})},
    {"type": "function", "name": "read_around", "strict": True,
     "description": "Return the 1,200 characters of page text around a position.",
     "parameters": strict_object({"at": {"type": "integer",
                                         "description": "A position on the page, as find_on_page gives it."}})},
    {"type": "function", "name": "venue_listings", "strict": True,
     "description": "Return the venue's other listings on the map: title, next day and start time, at most 20.",
     "parameters": strict_object({})},
    {"type": "function", "name": "see_double", "strict": True,
     "description": "Return the listings that the map's own rule calls the same event as this one, with their day, "
                    "time and price and in what they differ from it.",
     "parameters": strict_object({})},
    {"type": "function", "name": "record", "strict": True,
     "description": "Record what the page says about one fact of this event, in the page's exact words. The quote "
                    "must be copied exactly from the page, be 8 to 120 characters long and show the value.",
     "parameters": strict_object({
         "field": {"type": "string", "enum": list(FIELDS)},
         "value": {"type": "string", "description": "A day as yyyy-mm-dd, a start time as HH:MM, a price as a number "
                                                    "such as 12.50 (0 for free), or the title's or the place's words."},
         "quote": {"type": "string", "description": "The page's own words that show this value: 8 to 120 characters, "
                                                    "copied exactly."}})},
    {"type": "function", "name": "submit", "strict": True,
     "description": "Give the answer for this listing. A pass says the page shows the listing is right; a fix gives "
                    "the day, start time or price that the page shows instead, as recorded; a hold sends the listing "
                    "to a person. If the answer is not accepted, the reasons are returned and you may answer again.",
     "parameters": strict_object({
         "verdict": {"type": "string", "enum": VERDICTS},
         "field": {"type": "string", "enum": [*FIX_FIELDS, "none"],
                   "description": "For a fix: the field to correct. Otherwise 'none'."},
         "value": {"type": "string", "description": "For a fix: the right value, as recorded. Otherwise an empty text."},
         "reason": {"type": "string", "enum": [*HOLD_REASONS, "none"], "description": "For a hold: why. Otherwise 'none'."},
         "note": {"type": "string", "description": "One or two plain sentences for the person who reads the hold "
                                                   "list. No more than 300 characters."}})},
]


def _fold_map(text: str) -> tuple[str, list[int]]:
    """A text in lower case without accents and with single spaces, and for each of its characters the place in
    the text that it came from."""
    out, where = [], []
    for i, ch in enumerate(text):
        for piece in unicodedata.normalize("NFKD", ch).lower():
            if unicodedata.combining(piece):
                continue
            if piece.isspace():
                if out and out[-1] == " ":
                    continue
                piece = " "
            out.append(piece)
            where.append(i)
    return "".join(out), where


def _window(text: str, at: int, size: int) -> tuple[int, str]:
    """The piece of a text of at most `size` characters around a place, kept inside the text; with where it starts."""
    start = max(0, min(at - size // 2, len(text) - size))
    return start, text[start:start + size]


def _amount(value) -> str:
    return f"{float(value):.2f}"


class Session:
    """The state of one run on one case: the register of claims (the agent's memory) and the run's counts. The
    tools are its methods."""

    def __init__(self, case: Case):
        self.case = case
        self.register: list[dict] = []
        self.quote_failures: list[dict] = []
        self.tool_errors: list[dict] = []
        self.vetoes: list[dict] = []
        self.instructions = len(vd.instruction_lines(case.text)) + len(vd.instruction_lines(case.page_title))
        self.final: dict | None = None
        self.step = 0
        self._folded: tuple[str, list[int]] | None = None

    def dispatch(self, name: str, args) -> str:
        """Runs one tool call and returns its result as JSON text for the model. An unknown tool or wrong
        arguments are answered as an error and never raised."""
        tools = {"find_on_page": self.find_on_page, "read_around": self.read_around,
                 "venue_listings": self.venue_listings, "see_double": self.see_double, "record": self.record,
                 "submit": self.submit}
        shown = "".join(ch for ch in str(name)[:40] if ch.isalnum() or ch == "_")
        if self.final is not None:
            result = {"error": "The answer has already been submitted."}
        elif name not in tools:
            result = {"error": f"Unknown tool {shown}."}
        elif not isinstance(args, dict):
            result = {"error": f"Wrong arguments for {shown}: give a JSON object."}
        else:
            try:
                result = tools[name](**args)
            except (TypeError, ValueError, KeyError) as error:
                result = {"error": f"Wrong arguments for {shown}: {str(error)[:120]}"}
        if "error" in result:
            self.tool_errors.append({"step": self.step, "tool": shown, "error": result["error"]})
        return json.dumps(result, ensure_ascii=False)

    # ---- the tools ------------------------------------------------------------------
    def find_on_page(self, words):
        if not isinstance(words, str):
            raise TypeError("words must be text")
        wanted = _fold_map(words)[0].strip()
        if not 2 <= len(wanted) <= WORDS_MAX:
            return {"error": f"Give 2 to {WORDS_MAX} characters to look for."}
        if self._folded is None:
            self._folded = _fold_map(self.case.text)
        folded, where = self._folded
        places, start = [], 0
        while True:
            found = folded.find(wanted, start)
            if found < 0:
                break
            places.append(where[found])
            start = found + len(wanted)
        shown = [{"at": at, "text": _window(self.case.text, at, SNIPPET)[1]} for at in places[:FIND_MAX]]
        return {"found": len(places), "places": shown, "more": max(0, len(places) - FIND_MAX)}

    def read_around(self, at):
        if isinstance(at, bool) or not isinstance(at, int):
            raise TypeError("at must be a whole number")
        text = self.case.text
        start, piece = _window(text, max(0, min(at, len(text) - 1)), AROUND)
        return {"from": start, "to": start + len(piece), "of": len(text), "text": piece}

    def venue_listings(self):
        return {"venue": self.case.listing.get("venue"), "listings": self.case.others[:OTHERS_MAX]}

    def see_double(self):
        return {"doubles": self.case.doubles}

    def record(self, field, value, quote):
        kept, reason = vd.check_claim(field, value, quote, self.case.text)
        if not kept:
            self.quote_failures.append({"step": self.step, "field": field if field in FIELDS else "?", "reason": reason})
            return {"recorded": False, "reason": reason}
        parsed, words = vd.parse_value(field, value), " ".join(quote.split())
        shown = _amount(parsed) if field == "price" else parsed
        item = next((i for i in self.register if (i["field"], i["value"], i["quote"]) == (field, shown, words)), None)
        if item is None:
            item = {"n": len(self.register) + 1, "field": field, "value": shown, "quote": words,
                    "at": vd.locate(words, self.case.text), "agrees": vd.agrees(self.case, field, parsed),
                    "step": self.step}
            self.register.append(item)
        return {"recorded": True, "n": item["n"], "agrees_with_listing": item["agrees"], "claims": len(self.register)}

    def submit(self, verdict, field, value, reason, note):
        field = None if field in (None, "", "none") else field
        value = None if field is None else value
        check = vd.check_answer(self.case, self.register, verdict, field, value, self.instructions)
        if check["result"] == "veto":
            self.vetoes.append({"step": self.step, "verdict": str(verdict)[:10], "reasons": check["reasons"]})
            return {"accepted": False, "reasons": check["reasons"],
                    "message": "Not accepted. Record what the page says and answer again, or hold."}
        fixed = vd.parse_value(field, value) if verdict == "fix" else None
        self.final = {"verdict": verdict, "field": field if verdict == "fix" else None,
                      "value": None if fixed is None else _amount(fixed) if field == "price" else fixed,
                      "reason": (reason if reason in HOLD_REASONS else "other") if verdict == "hold" else None,
                      "note": " ".join(str(note or "").split())[:NOTE_MAX], "supported": check["supported"],
                      "fallback": False}
        return {"accepted": True, "message": "Accepted. The answer goes to the desk."}

    # ---- for the loop ---------------------------------------------------------------
    def fallback(self, reason: str) -> None:
        """Ends the run in a hold that is marked as a fallback: the listing goes to a person."""
        self.final = {"verdict": "hold", "field": None, "value": None, "reason": "other",
                      "note": f"Fallback: {reason}"[:NOTE_MAX], "supported": False, "fallback": True}


def opening_message(case: Case) -> str:
    """What the agent is told at the start: the listing as the map has it, why it is doubtful, and of the page
    only its own title, its length and whether other listings share it. Never a copy's true value, the model's
    score or page text."""
    own = case.listing
    days = own.get("days") or []
    more = f" and {len(days) - DAYS_SHOWN} more" if len(days) > DAYS_SHOWN else ""
    low, top = own.get("price_min"), own.get("price_max")
    if low is None:
        price = "not given"
    elif top is not None and float(top) - float(low) >= 0.005:
        price = f"{_amount(low)} to {_amount(top)} euros"
    else:
        price = "free" if float(low) < 0.005 else f"{_amount(low)} euros"
    why = [WHY_WORDS[name] for name in (case.why or "").split("; ") if name in WHY_WORDS]
    others = case.shared_by - 1
    shared = (f"it is shared with {others} other listing{'s' if others != 1 else ''}" if others > 0
              else "no other listing shares it")
    lines = ["Check this listing of the events map against its own page.",
             f"Title: {own.get('title') or 'not given'}",
             f"Place: {', '.join(p for p in (own.get('venue'), own.get('address'), own.get('town')) if p) or 'not given'}",
             f"Days still to come: {(', '.join(days[:DAYS_SHOWN]) + more) if days else 'none still to come'}",
             f"Start time: {own.get('start_time') or 'not given'}",
             f"Price: {price}",
             "Why it is doubtful: " + ("; ".join(why) + "." if why else "no reason was given; it was picked for a routine check."),
             f"Its page: {len(case.text):,} characters, read on {case.read_on or 'an unknown day'}; "
             f"the page's own title is {json.dumps(case.page_title, ensure_ascii=False)}; {shared}"
             + ("; its read ended at another address of the site" if case.ended_elsewhere else "") + "."]
    return "\n".join(lines)
