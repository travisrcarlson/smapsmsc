# smapsmsc: an intake desk for SMAPS listings

Project 7s of Travis Carlson's capstone for the Master of Science in Artificial Intelligence (Udacity Institute of AI & Technology; degree awarded by Woolf).

SMAPS is his map of social events. Every listing SMAPS gathers is meant to pass one desk before it goes on the map. The desk checks the listing against its own source page and says pass, fix, or hold for a person. Then it sets the tags the map's filters use, or says "can't tell". The design is in `docs/P7s Design.md`.

## Status

Parts 1 and 2 of 6. Part 1 is the ground the desk stands on:

- a dated snapshot of the Hague region's listings (`data/snapshot/`), with loaders (`intake/snapshot.py`);
- a guard that shuts the forty final-test listings out of every build step (`intake/guard.py`);
- two readers that save each listing's page once, politely (`intake/read_direct.py`, `intake/read_calendar.py`), and a summary of what they got (`intake/read_summary.py`);
- a draft of the tag definitions (`docs/tag-definitions.md`), not yet approved;
- a seeded draw of the listings Travis tags by hand (`intake/tagset.py`);
- two answer forms, one for his tags and one for his check of the forty (`intake/forms.py`).

Part 2 is the check without a key (built on 16 December 2026 on the branch `part-2`, and brought into `main` that evening on Travis's word):

- finders for one of a listing's facts on a page: a day, a start time, a price, a title (`intake/match.py`);
- the evidence table: for every build listing, what its own saved page shows of it, with no page text in any column (`intake/evidence.py`). A page drops the days that have passed, so only a day still to come when the page was read is looked for;
- four coded rules, with the SMAPS platform's own rule for the same event from two sources (`intake/checks.py`, `intake/merge.py`, `intake/place.py`);
- planted errors: copies of listings with one thing changed, drawn from one seed (`intake/planted.py`). A listing that was over when its page was read is not copied;
- two models compared on venues they never saw, and the first rows of test T1, on the listings that were still on when their page was read (`intake/model.py`).

Its first run on the saved pages is in two reports: `reports/read_summary.md` says how each link's read ended, and `reports/t1_part2.md` gives the first rows of test T1, with the points that are still open for Travis flagged in place.

There is no agent and no language model yet, and nothing here changes the live map.

## Who did what

- **Travis Carlson** had the idea, chose the approach and approved the design. He makes the domain calls: the tag definitions, the labels, the bars and the check of the forty. He runs the final version on his own computer and reviews before each push.
- **Claude, an AI model made by Anthropic,** wrote the code, the tests and the first drafts of the documents in this repository, at his direction.
- `intake/fetch.py`, `intake/merge.py` and the one function in `intake/place.py` are copied from the SMAPS platform's gatherer and say so in their headers.

## Run the tests

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

The pinned packages need Python 3.12 or later. The readers and the page store use only the standard library and run on Python 3.10 or later; there, the tests that need pandas are skipped. The tests use made-up pages, and a test that opens a connection fails.

## The order of a run

Each step prints counts only.

```powershell
python -m intake.read_direct                 # each venue page once; run it again until nothing waits
python -m intake.read_calendar --limit 3     # a trial of three city-calendar pages through Firecrawl
python -m intake.read_calendar               # the rest of the calendar
python -m intake.read_summary                # data/reads.csv and reports/read_summary.md
python -m intake.tagset                      # the one draw, after the tag definitions are approved
python -m intake.forms labels                # the form for the tag labels
python -m intake.forms check                 # the form for the check of the forty
```

`--final-test` on the two readers saves the forty's pages into a sealed folder that no build step can open.

Part 2, after the reads. The first and the third step need the saved pages; the other two run from the tables alone.

```powershell
python -m intake.evidence                    # data/evidence/<day>/evidence.csv: one row a listing, no page text
python -m intake.checks                      # rules.csv: each listing against the four coded rules
python -m intake.planted                     # planted.csv and planted_rules.csv: the copies with one error each
python -m intake.model                       # data/model/<day>/ and reports/t1_part2.md: T1's first rows
```

## What is not in this repository

- **Saved pages.** The readers keep each page's text, and its HTML beside it, on Travis's computer, in `data/pages/` and `data/pages_final/`, until the degree is graded. They are other people's pages and are never committed or republished. Email addresses and phone numbers are masked before a page is written, in the text and in the HTML. The mask is narrow on purpose, so that a date or a time is never taken for a number: a number without its area code, or an address spelled out in words, stays.
- **The answer forms.** They hold saved page text, so they stay in `data/forms/` on his computer.
- **Keys.** The calendar reader takes its key from the environment variable `FIRECRAWL_API_KEY`, set in his own terminal.
