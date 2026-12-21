"""The three answer forms, and reading their saved answers.

Each form is one file that opens in a browser and stands alone: no outside script, nothing sent anywhere. It keeps
the answers in the browser as Travis goes, stamps every answer with the time, counts what is left, and saves a
.json file. What it collects is his: the tag labels of the tag set, the fresh check of the forty, and his judging of
the desk's holds and fixes (T2).

- The label form shows a listing's title, venue, days, start time, price text, link and saved page text. It does
  not show the map's own guesses (type, source category, kids, suits, part, learn), nor how a listing was drawn.
- The form for the forty shows each listing as the map has it and asks, against the venue's own page: day, start
  time, place, title and price. Its rows are never printed, and its saved answers stay sealed until the checker
  is frozen (intake/guard.py); only their shape can be read before that.

- The form for the desk's holds and fixes shows a listing, what the desk says of it and the saved page text. It holds
  page text and the agent's notes, so it is made on the computer that ran the batch, under data/forms/ only, and is
  never committed. The answers saved from it hold his choices and his own notes.

The second forty (intake/final_set.py) get the same form under their own heading, with the day to check them by.

    python -m intake.forms sample | labels | check [--out FILE] | flags | shape <answers.json>
"""
import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import numpy as np
import pandas as pd

import intake
from intake.evidence import chosen_pages
from intake.guard import FinalTestLocked, final_test_open, refuse_final
from intake.read_direct import csv_rows, is_calendar
from intake.match import visible
from intake.model import share_of
from intake.snapshot import load_links, load_listings, load_occurrences, load_venues
from intake.store import PageStore, utc_stamp
from intake.verdict import parse_value

YES_NO = [["yes", "Yes"], ["no", "No"], ["cant_tell", "Can't tell"]]
LABEL_QUESTIONS = [("kid", "Kid friendly", YES_NO), ("date", "Date night", YES_NO), ("solo", "On your own", YES_NO),
                   ("groups", "Groups", YES_NO), ("teens", "Teens", YES_NO), ("learn", "Learn", YES_NO),
                   ("part", "Watch, take part, or both",
                    [["watch", "Watch"], ["join", "Take part"], ["both", "Both"], ["cant_tell", "Can't tell"]])]
RIGHT_WRONG = [["right", "Right"], ["wrong", "Wrong"], ["not_said", "The page does not say"]]
CHECK_QUESTIONS = [("day", "Day"), ("time", "Start time"), ("place", "Place"), ("title", "Title"), ("price", "Price")]
SETTLED_NOT = ["not_settled", "The page does not settle it"]
HOLD_QUESTIONS = [{"key": "hold_right", "label": "Is the listing right as the map has it?", "says_when": None,
                   "options": [["yes", "Yes"], ["no", "No"], SETTLED_NOT]},
                  {"key": "what", "label": "What is wrong? The main thing; put anything else in the note.", "says_when": None,
                   "only_when": ["hold_right", "no"],
                   "options": [["day", "Day"], ["time", "Start time"], ["place", "Place"], ["title", "Title"], ["price", "Price"],
                               ["not_this_event", "The page is not about this event"]]}]
FIX_QUESTIONS = [{"key": "fix_right", "label": "Is the new value right?", "says_when": None,
                  "options": [["yes", "Yes"], ["map_right", "No, the map's value was right"],
                              ["neither", "No, neither is right"], SETTLED_NOT]}]
FLAGS_MAX = 30
FIELD_WORDS = {"day": "day", "time": "start time", "price": "price"}
REASON_WORDS = {"page_disagrees": "the page shows another place or title for this event",
                "not_on_page": "the event is not on the page", "wrong_event": "the page is about another event",
                "page_unclear": "the page does not settle whether the listing is right", "other": "another reason, in its note"}
KINDS = ("tag_labels", "forty_check", "flag_check")
TEMPLATE = Path(__file__).with_name("form_template.html")
MANY_DAYS = 8


# ---- what a card shows

def _text(value) -> str | None:
    """A cell as text, or None when it is empty."""
    if value is None or (not isinstance(value, (list, tuple, dict)) and pd.isna(value)):
        return None
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    return str(value).strip() or None


def _web_links(pairs: list[tuple[str, str | None]]) -> list[list[str]]:
    """Only http and https addresses become links."""
    return [[label, url] for label, url in pairs if url and urlparse(url).scheme in ("http", "https")]


def _one_or_range(first: str | None, last: str | None, words: str = "{a} to {b}") -> list[str]:
    if not first:
        return ["Day", "not given"]
    if not last or last == first:
        return ["Day", first]
    return ["Days", words.format(a=first, b=last)]


def _listed(days: list[str]) -> str:
    if len(days) > MANY_DAYS:
        return ", ".join(days[:MANY_DAYS]) + f" and {len(days) - MANY_DAYS} more, the last on {days[-1]}"
    return days[0] if len(days) == 1 else ", ".join(days[:-1]) + " and " + days[-1]


def _days_as_the_map_has_them(listing: dict, days: list[str]) -> list[str]:
    first, last, rule = _text(listing.get("starts_on")), _text(listing.get("ends_on")), _text(listing.get("rule"))
    if rule in ("list", "list_then_daily") and days:
        text = _listed(days)
        if rule == "list_then_daily" and last and last > days[-1]:
            text += f", then every day to {last}"
        return ["Day" if len(days) == 1 and "then" not in text else "Days", text]
    return _one_or_range(first, last, "every day from {a} to {b}")


def _price(listing: dict) -> str:
    text = _text(listing.get("price_text"))
    low, high = _text(listing.get("price_min")), _text(listing.get("price_max"))
    if text:
        return text
    if low and high and low != high:
        return f"{low} to {high}"
    return low or high or "not given"


def _joined(*parts) -> str:
    return ", ".join(p for p in (_text(part) for part in parts) if p) or "not given"


# ---- making a form

def _write_form(form: str, heading: str, intro: list[str], questions: list[dict], tick: list[str],
                ask_page_used: bool, definitions: str | None, cards: list[dict], out: Path) -> Path:
    body = {"form": form, "heading": heading, "intro": intro, "definitions": definitions, "questions": questions,
            "tick": tick, "ask_page_used": ask_page_used, "cards": cards}
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True)
    payload = {"form_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16], "made_at": utc_stamp(), **body}
    data = json.dumps(payload, ensure_ascii=False)
    for char, written in (("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e"), ("\u2028", "\\u2028"),
                          ("\u2029", "\\u2029")):
        data = data.replace(char, written)              # nothing in the data can end the script block or start a tag
    template = TEMPLATE.read_text(encoding="utf-8")
    assert template.count("__FORM_DATA__") == 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(template.replace("__FORM_DATA__", data), encoding="utf-8", newline="\n")
    return out


def make_label_form(tag_set: pd.DataFrame, listings: pd.DataFrame, venues: pd.DataFrame, links: pd.DataFrame,
                    store: PageStore | None, definitions: str, out: Path) -> Path:
    """The form for the tag labels: one card a listing of the tag set, in form order."""
    refuse_final(tag_set["listing_id"], "make_label_form")
    if store is not None and store.sealed:
        raise FinalTestLocked("make_label_form: the sealed store of the final test is not for the label form")
    by_id = listings.set_index("id").to_dict("index")
    venue_of = venues.set_index("id").to_dict("index")
    url_of = links.drop_duplicates("listing_id").set_index("listing_id")["url"].to_dict()
    cards = []
    for row in tag_set.sort_values("form_order").itertuples():
        listing = by_id[str(row.listing_id)]
        venue = venue_of.get(listing.get("venue_id"), {})
        url = _text(url_of.get(str(row.listing_id)))
        saved = store.open(url)["text"] if store is not None and url and store.has(url) else None
        cards.append({"id": str(row.listing_id), "n": int(row.form_order), "title": _text(listing.get("title")) or "",
                      "rows": [["Venue", _joined(venue.get("name"), venue.get("town"))],
                               _one_or_range(_text(listing.get("starts_on")), _text(listing.get("ends_on"))),
                               ["Starts", _text(listing.get("start_time")) or "not given"],
                               ["Price", _text(listing.get("price_text")) or "not given"]],
                      "links": _web_links([("The listing's page", url)]), "text": saved})
    return _write_form(
        "tag_labels", "SMAPS tag labels",
        ["Read each listing's page, then answer the seven questions from what the page says. "
         "Can't tell is always allowed.",
         "The map's own guesses are not shown, so the answers are yours alone."],
        [{"key": key, "label": label, "options": options, "says_when": None}
         for key, label, options in LABEL_QUESTIONS],
        ["page_gone", "The page is gone: I answered from the saved text"], False, definitions, cards, out)


CHECK_WITHIN_DAYS = 7     # the second forty are checked within this many days of their draw (Amendment 2)


def make_check_form(out: Path, data: Path | None = None) -> Path:
    """The form for the fresh check of the forty in place, in the draw's order. Prints the number of cards and
    no row. A venue is shown as the final set's own venues.csv has it, and as the build snapshot has it where
    that file does not hold it."""
    data = Path(data) if data is not None else intake.DATA
    final = data / "final_test"
    recorded = json.loads((final / "ids.json").read_text(encoding="utf-8"))
    order = [str(i) for i in recorded.get("draw_order") or recorded["ids"]]
    listings = {row["id"]: row for row in csv_rows(final / "listings.csv")}
    ids = {str(i) for i in recorded["ids"]}
    in_order_once, rows_are_the_ids = len(order) == len(set(order)) and set(order) == ids, set(listings) == ids
    if not (in_order_once and rows_are_the_ids):
        raise ValueError("the final-test rows do not match the recorded ids "
                         f"({len(listings)} rows, {len(order)} in order)")
    days: dict[str, list[str]] = {}
    for row in csv_rows(final / "occurrences.csv"):
        days.setdefault(row["listing_id"], []).append(row["day"])
    url_of = {row["listing_id"]: row["url"] for row in csv_rows(final / "links.csv")}
    snapshot = sorted(p for p in (data / "snapshot").iterdir() if p.is_dir())[-1]
    venue_of = {row["id"]: row for row in csv_rows(snapshot / "venues.csv")}
    if (final / "venues.csv").exists():
        venue_of.update({row["id"]: row for row in csv_rows(final / "venues.csv")})
    heading, second = "SMAPS check of the forty", []
    if recorded.get("set") == 2:
        drawn = json.loads((final / "draw_record.json").read_text(encoding="utf-8"))["draw_day"]
        by = (date.fromisoformat(drawn) + timedelta(days=CHECK_WITHIN_DAYS)).isoformat()
        heading = "SMAPS check of the second forty"
        second = [f"These are the second forty, drawn on {drawn}. Check them by {by}: until then each still has a "
                  "day ahead."]
    cards = []
    for n, listing_id in enumerate(order, 1):
        listing = listings[listing_id]
        venue = venue_of.get(listing.get("venue_id"), {})
        url, title = _text(url_of.get(listing_id)), _text(listing.get("title")) or ""
        on_calendar = bool(url) and is_calendar(url)
        search = "https://duckduckgo.com/?q=" + quote_plus(" ".join(p for p in (_text(venue.get("name")), title) if p))
        cards.append({"id": listing_id, "n": n, "title": title,
                      "rows": [["Place", _joined(venue.get("name"), venue.get("address"), venue.get("town"))],
                               _days_as_the_map_has_them(listing, sorted(days.get(listing_id, []))),
                               ["Starts", _text(listing.get("start_time")) or "not given"],
                               ["Price", _price(listing)]],
                      "links": _web_links([("The listing's page (the city calendar)" if on_calendar
                                            else "The listing's page", url)]
                                          + ([("Search for the venue's own page", search)] if on_calendar else [])),
                      "text": None})
    _write_form(
        "forty_check", heading,
        second +
        ["Check each listing against the venue's own page, as the page is now. Give the address of the page you used, "
         "then say for each of the five things whether the map has it right.",
         "Where the link is the city calendar's, use the search link to find the venue's own page.",
         "Check these before you see anything the desk says about them."],
        [{"key": key, "label": label, "options": RIGHT_WRONG, "says_when": "wrong"} for key, label in CHECK_QUESTIONS],
        ["page_gone", "The page is gone, or I could not find a page for this listing"], True, None, cards, out)
    print(f"{len(cards)} cards")
    return out


def make_sample_form(out: Path, n: int = 5) -> Path:
    """A try-out of the label form: the first few examples of the tag definitions, without page text."""
    examples = json.loads((intake.DATA / "tag_set" / "guide_examples.json").read_text(encoding="utf-8"))["listing_ids"]
    ids = sorted((str(i) for i in examples), key=lambda s: (len(s), s))[:n]
    tag_set = pd.DataFrame({"listing_id": ids, "form_order": range(1, len(ids) + 1)})
    definitions = (intake.ROOT / "docs" / "tag-definitions.md").read_text(encoding="utf-8")
    make_label_form(tag_set, load_listings(), load_venues(), load_links(), None, definitions, out)
    print(f"{len(ids)} cards")
    return out


def _yes(value) -> bool:
    return value is True or value == "True"


def pick_flags(results: pd.DataFrame, seed: int = 20261222, n: int = FLAGS_MAX) -> pd.DataFrame:
    """The desk's answers for Travis to judge: every fix, then holds at random until there are n. A fallback is a hold;
    a run that ended on an error of the API is no answer. Takes the rows of the batch `real`."""
    refuse_final(results["listing_id"], "pick_flags")
    rng, picked = np.random.default_rng(seed), []
    for verdict in ("fix", "hold"):
        rows = results[(results["verdict"] == verdict) & (results["error"].fillna("").astype(str) == "")]
        rows = rows.iloc[sorted(range(len(rows)), key=lambda i: (len(str(rows.iloc[i]["listing_id"])), str(rows.iloc[i]["listing_id"])))]
        room = n - sum(len(part) for part in picked)
        chosen = rng.choice(len(rows), size=min(room, len(rows)), replace=False) if len(rows) else []
        picked.append(rows.iloc[sorted(int(i) for i in chosen)] if len(rows) > room else rows)
    return pd.concat(picked, ignore_index=True)


def make_flag_form(flags: pd.DataFrame, register: pd.DataFrame, notes: dict, listings: pd.DataFrame, occurrences: pd.DataFrame,
                   venues: pd.DataFrame, links: pd.DataFrame, store: PageStore, out: Path) -> Path:
    """The form for judging the desk's holds and fixes: one card a flag, in the order of `flags`. It holds page text,
    so it is written under data/forms/ only."""
    refuse_final(flags["listing_id"], "make_flag_form")
    if store.sealed:
        raise FinalTestLocked("make_flag_form: the sealed store of the final test is not for the judging form")
    if not Path(out).resolve().is_relative_to((intake.DATA / "forms").resolve()):
        raise ValueError("make_flag_form: the form holds page text, so it is written under data/forms/ only")
    by_id = {str(r["id"]): r for r in listings.to_dict("records")}
    venue_of = {str(r["id"]): r for r in venues.to_dict("records")}
    days: dict[str, list[str]] = {}
    for r in occurrences.to_dict("records"):
        days.setdefault(str(r["listing_id"]), []).append(_text(r["day"]))
    page_of, cards = chosen_pages(links, store), []
    for n, flag in enumerate(flags.to_dict("records"), 1):
        listing_id = str(flag["listing_id"])
        listing, field = by_id[listing_id], _text(flag.get("field"))
        venue, url = venue_of.get(str(listing.get("venue_id")), {}), _text(page_of.get(listing_id, (None,))[0])
        as_mapped = {"day": _days_as_the_map_has_them(listing, sorted(days.get(listing_id, []))),
                     "time": ["Starts", _text(listing.get("start_time")) or "not given"], "price": ["Price", _price(listing)]}
        if flag["verdict"] == "fix":
            quotes = [f'"{r["quote"]}"' for r in register.to_dict("records") if str(r["listing_id"]) == listing_id
                      and r["field"] == field and parse_value(field, r["value"]) == parse_value(field, str(flag["value"]))]
            desk = [["Answer", f"Change the {FIELD_WORDS[field]}"], ["The map has", as_mapped[field][1]],
                    ["New value", str(flag["value"])], ["Words on the page", "; ".join(quotes) or "none kept"]]
        else:
            reason = ("the check ended without an answer" if _yes(flag.get("fallback"))
                      else REASON_WORDS.get(_text(flag.get("reason")), REASON_WORDS["other"]))
            desk = [["Answer", "Hold: a person should look"], ["Reason", reason]]
        if notes.get(listing_id):
            desk.append(["Its note", str(notes[listing_id])])
        cards.append({"id": listing_id, "n": n, "title": _text(listing.get("title")) or "",
                      "rows": [["Place", _joined(venue.get("name"), venue.get("address"), venue.get("town"))], *as_mapped.values()],
                      "desk": desk, "asks": [q["key"] for q in (FIX_QUESTIONS if flag["verdict"] == "fix" else HOLD_QUESTIONS)],
                      "links": _web_links([("The listing's page", url)]),
                      "text": visible(store.open(url)["text"]) if url and store.has(url) else None})
    return _write_form(
        "flag_check", "SMAPS check of the desk's holds and fixes",
        ["Each card shows a listing as the map has it, and what the desk says of it. Open the listing's page and judge for "
         "yourself; the desk can be wrong.",
         "If the page is gone or has changed, answer from the saved page text, which is the page that the desk read, and tick the box."],
        [*HOLD_QUESTIONS, *FIX_QUESTIONS], ["page_gone", "Page gone, answered from the saved text"], False, None, cards, Path(out))


def _flags_command() -> int:
    """Makes the judging form from the batch `real` on this computer. Prints the number of cards and the path."""
    from intake import samples
    runs = intake.DATA / "local" / "agent" / "real"
    if not (runs / "results.csv").exists():
        print("There are no runs to judge yet: run python -m intake.agent_run --real first.")
        return 1
    read = lambda name: pd.read_csv(runs / name, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    results, info = read("results.csv"), json.loads((runs / "run_info.json").read_text(encoding="utf-8"))
    drawn = {str(i) for i, _ in samples.load_samples()["real"]}
    finished = set(results.loc[results["error"] == "", "listing_id"])
    if info.get("samples_sha256") != samples.SAMPLES_SHA256 or finished != drawn:
        print(f"The batch is not finished ({len(finished & drawn)} of {len(drawn)} listings), so no form was made: run "
              "python -m intake.agent_run --real again.")
        return 1
    flags, notes = pick_flags(results), {}
    for listing_id in flags["listing_id"]:
        saved = runs / f"{listing_id}_unchanged_result.json"
        notes[str(listing_id)] = json.loads(saved.read_text(encoding="utf-8")).get("note") or ""
    out = make_flag_form(flags, read("register.csv"), notes, load_listings(), load_occurrences(), load_venues(), load_links(),
                         PageStore(intake.DATA / "pages"), intake.DATA / "forms" / "flag_check.html")
    print(f"{len(flags)} cards\n{out}")
    return 0


# ---- reading saved answers

def is_complete(kind: str, answer: dict | None) -> bool:
    """Whether a card's answers are all there. The form's own script holds the same rule."""
    value = lambda key: ((answer or {}).get(key) or {}).get("value")
    if kind == "tag_labels":
        return all(value(key) for key, _, _ in LABEL_QUESTIONS)
    if kind == "flag_check":             # a card asks about a fix or about a hold, never about both
        return bool(value("fix_right")) or value("hold_right") in ("yes", "not_settled") or (
            value("hold_right") == "no" and bool(value("what")))
    if value("page_gone") is True:
        return True
    return bool(value("page_used")) and all(
        value(key) and (value(key) != "wrong" or value(f"{key}_says")) for key, _ in CHECK_QUESTIONS)


def _saved(path: Path) -> dict:
    saved = json.loads(Path(path).read_text(encoding="utf-8"))
    if saved.get("form") not in KINDS or not isinstance(saved.get("answers"), dict):
        raise ValueError("this is not a file saved by one of the forms")
    if set(saved["answers"]) - {str(i) for i in saved.get("cards", [])}:
        raise ValueError("the file holds answers for listings that are not on the form")
    return saved


def _allowed(kind: str) -> dict[str, set]:
    if kind == "tag_labels":
        return {key: {value for value, _ in options} for key, _, options in LABEL_QUESTIONS}
    if kind == "flag_check":
        return {q["key"]: {value for value, _ in q["options"]} for q in (*HOLD_QUESTIONS, *FIX_QUESTIONS)}
    return {key: {value for value, _ in RIGHT_WRONG} for key, _ in CHECK_QUESTIONS}


def read_answers(path: Path, kind: str) -> pd.DataFrame:
    """One row a card with its answers, in form order. The forty's answers cannot be read before the freeze."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    saved = _saved(path)
    if saved["form"] != kind:
        raise ValueError(f"this file holds {saved['form']} answers, not {kind}")
    if kind == "forty_check" and not final_test_open():
        raise FinalTestLocked("read_answers: the answers on the forty are sealed until the checker is frozen")
    allowed = _allowed(kind)
    texts = ["note"] + (["page_used"] + [f"{key}_says" for key in allowed] if kind == "forty_check" else [])
    rows = []
    for card in saved["cards"]:
        answer = saved["answers"].get(str(card)) or {}
        row = {"listing_id": str(card)}
        for key, choices in allowed.items():
            row[key] = (answer.get(key) or {}).get("value")
            if row[key] is not None and row[key] not in choices:
                raise ValueError(f"an answer to '{key}' is not one of the form's choices")
        for key in texts:
            row[key] = (answer.get(key) or {}).get("value")
        row["page_gone"] = (answer.get("page_gone") or {}).get("value") is True
        stamps = sorted(a["at"] for a in answer.values() if isinstance(a, dict) and a.get("at"))
        row.update(first_at=stamps[0] if stamps else None, last_at=stamps[-1] if stamps else None,
                   complete=is_complete(kind, answer))
        rows.append(row)
    table = pd.DataFrame(rows)
    table.attrs.update(form_id=saved.get("form_id"), saved_at=saved.get("saved_at"))
    return table


def t2_rows(answers: pd.DataFrame, flags: pd.DataFrame) -> dict:
    """T2's rows, each as [count, of, share, the Wilson interval's two ends]. Takes his answers and the flags that were on
    the form. A card that is not finished is counted as not judged."""
    if sorted(answers["listing_id"].astype(str)) != sorted(flags["listing_id"].astype(str)):
        raise ValueError("t2_rows: the answers are not the ones of these flags")
    verdict_of = {str(i): v for i, v in zip(flags["listing_id"], flags["verdict"])}
    done = [r for r in answers.to_dict("records") if r["complete"]]
    holds, fixes = ([r for r in done if verdict_of[r["listing_id"]] == v] for v in ("hold", "fix"))
    part = lambda rows, key, value: share_of(sum(r[key] == value for r in rows), len(rows))
    wrong = [r["what"] for r in holds if r["hold_right"] == "no"]
    return {"holds": {"judged": len(holds), "the listing was wrong": part(holds, "hold_right", "no"),
                      "the listing was right": part(holds, "hold_right", "yes"),
                      "the page does not settle it": part(holds, "hold_right", "not_settled"),
                      "what was wrong": {what: wrong.count(what) for what in sorted(set(wrong))}},
            "fixes": {"judged": len(fixes), "the new value is right": part(fixes, "fix_right", "yes"),
                      "the map's value was right": part(fixes, "fix_right", "map_right"),
                      "neither is right": part(fixes, "fix_right", "neither"),
                      "the page does not settle it": part(fixes, "fix_right", "not_settled")},
            "not judged": len(answers) - len(done)}


def answers_shape(path: Path) -> dict:
    """How far a saved file is, in counts and times only: no answer, note or address is returned."""
    saved = _saved(path)
    cards = [str(card) for card in saved["cards"]]
    complete = sum(is_complete(saved["form"], saved["answers"].get(card)) for card in cards)
    untouched = sum(not saved["answers"].get(card) for card in cards)
    stamps = sorted(a["at"] for answer in saved["answers"].values() for a in answer.values()
                    if isinstance(a, dict) and a.get("at"))
    return {"form": saved["form"], "form_id": saved.get("form_id"), "cards": len(cards), "complete": complete,
            "started": len(cards) - complete - untouched, "untouched": untouched,
            "events": len(saved.get("events") or []), "first_at": stamps[0] if stamps else None,
            "last_at": stamps[-1] if stamps else None, "saved_at": saved.get("saved_at")}


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    forms_dir = intake.DATA / "forms"
    if args[:1] == ["sample"]:
        print(make_sample_form(forms_dir / "sample_labels.html"))
    elif args == ["check"] or (args[:2] == ["check", "--out"] and len(args) == 3):
        print(make_check_form(Path(args[2]) if len(args) == 3 else forms_dir / "forty_check.html"))
    elif args[:1] == ["labels"]:
        tag_set = pd.read_csv(intake.DATA / "tag_set" / "tag_set.csv", dtype={"listing_id": str})
        definitions = (intake.ROOT / "docs" / "tag-definitions.md").read_text(encoding="utf-8")
        out = make_label_form(tag_set, load_listings(), load_venues(), load_links(), PageStore(intake.DATA / "pages"),
                              definitions, forms_dir / "tag_labels.html")
        print(f"{len(tag_set)} cards\n{out}")
    elif args == ["flags"]:
        return _flags_command()
    elif args[:1] == ["shape"] and len(args) == 2:
        print(json.dumps(answers_shape(Path(args[1])), indent=1))
    else:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
