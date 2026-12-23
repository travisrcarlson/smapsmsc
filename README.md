# smapsmsc: an intake desk for SMAPS listings

Project 7s of Travis Carlson's capstone for the Master of Science in Artificial Intelligence (Udacity Institute of AI & Technology; degree awarded by Woolf).

SMAPS is his map of social events. Every listing SMAPS gathers is meant to pass one desk before it goes on the map. The desk checks the listing against its own source page and says pass, fix, or hold for a person. Then it sets the tags the map's filters use, or says "can't tell". The design is in `docs/P7s Design.md`.

## Status

Parts 1 and 2 of 6, the second forty of the final test (part 2b), the first half of part 3, the agent (part 3a), and the code of part 4a, the tests of the check. Part 1 is the ground the desk stands on:

- a dated snapshot of the Hague region's listings (`data/snapshot/`), with loaders (`intake/snapshot.py`);
- a guard that shuts the final-test listings out of every build step: the forty in place and, since 21 December 2026, the first forty, retired (`intake/guard.py`);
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

Part 2b is the second forty (built and drawn on 21 December 2026 on the branch `final-set-2`, and brought into `main` that evening on Travis's word). The final test is run once, on forty listings that the build never saw. The first forty were drawn on 15 December. By 20 December 15 of them were over, and the fresh check that the test needs had not been made. Amendment 2 of the design retired them and had a second forty drawn from the listings that a new gathering brought in on 21 December:

- the read-only queries that carry the map of the draw day out of the SMAPS database, the check of their saved results, the one draw and the files it puts in place (`intake/final_set.py`). The seed, 20261221, and the rules were fixed the day before; a second draw is refused;
- the forty's ids and rows, the record of the draw, the whole region as the map held it that day, sealed, and the first forty's files (`data/final_test/`, with `draw_record.json`, `snapshot/2026-12-21/` and `first/`). They are written by code. No build step reads them, and the builder sees ids and totals only until the checker is frozen;
- a sealed folder of their own for the second forty's pages, read on the day of the draw: 38 of the 40 were read and 2 were refused (`reports/read_summary.md` has the totals of both forties);
- the form for Travis's check of the second forty. He made the check on the day of the draw, from 16:13 to 18:56 CET, before any output of the desk on these listings existed. His answers stay on his computer, unread by the builder, until the checker is frozen; Amendment 2 of the design has the checksum of his saved file.

592 listings at 128 venues could be drawn, and forty were drawn at 30 venues, at most two a venue. `python -m intake.final_set status` makes the draw again from the sealed map and says whether the record still holds.

Part 3a is the agent for doubtful listings (built on 21 December 2026 on the branch `part-3a`, and in `main` since that evening). Of the 823 build listings, 64 have no page that was read and 204 were over when their page was read. Of the 555 that were still on, 501 pass the coded rules and the kept model, and 54 are doubtful. For a doubtful listing one agent looks at the listing's own saved page, writes down what the page says in the page's own words, and answers pass, fix or hold:

- the cases: which listings go to the agent, and each of them put together with its saved page, the venue's other listings and its doubles (`intake/cases.py`). A planted copy's true value is kept apart for scoring and never reaches the agent;
- the coded check, which has the last word (`intake/verdict.py`). A claim is kept only when its quote has 8 to 120 characters, stands on the saved page and shows its value. A fix is only for the day, the start time or the price, needs such a claim, and is refused on a page that other listings share. A pass on a listing that failed a rule needs a quote as well. A hold is always accepted;
- the session with its six bounded tools and the register of claims, the loop on the Responses call of OpenAI's library, and a scripted stand-in model (`intake/agent.py`, `prompts/desk_agent.md`). The model never gets a page whole: it looks for words and reads pieces of at most 1,200 characters, each inside a field of a tool's JSON result. A run ends in a hold after twelve calls to the model, or when it has cost USD 0.025;
- the runner (`intake/agent_run.py`). It keeps finished runs, stops a batch before the run that could pass its cap, and stops when the API refuses the request.

Part 3a was built and tested with the scripted stand-in, without a key. The first runs with the model, `gpt-6-luna` at medium reasoning effort as in the capstone's sixth project, were a trial of six listings that Travis ran in his own terminal with his own key on 21 December 2026. After that trial the agent was changed in one fix pass: it is told how many turns it has, a fact whose quote is refused a second time comes back with the advice to leave it out, a refused price says which forms of a price count, and the prompt says what a pass needs. He then ran the trial once more. Both trials are in `data/agent/2026-12-21/`: `trial/` is the first, made with the code at `aa2ec93`, and `trial-2/` the second, made after the fix pass, at `701e766`. Each folder holds the rows (`results.csv`), the kept quotes of at most 120 characters (`register.csv`) and the run's summary (`run_info.json`). The agent's notes and the traces, which hold page text, stay on the computer that ran them. The two trials are the same six cases, three of them copies of one listing with one planted error each, and the agent was changed between them with these cases in view: they show how the agent behaves, and no rate is taken from them. In both, the planted day and hour errors were fixed back to the true values and the planted venue error was held; in the first one run ended at the limit of twelve calls, and in the second none did.

Part 4a is the tests of the check (built on 21 December 2026 on the branch `part-4a`; Travis ran its batches on 21 and 22 December and judged the desk's answers on 23 December). What is measured, on which rows and against which bars was fixed before any run:

- the samples (`intake/samples.py`, `data/samples/part4a.json`): drawn once, by seed, with their checksum in the code. No listing that the agent was mended on is among the sampled copies;
- four batches of the agent, 408 runs in all: every doubtful listing as it is (`real`), 200 planted copies that the gate of rules and model sends on (`t1`), 100 rows that the gate passes (`wayb`), and the doubtful listings once more (`again`);
- T1 with the agent, and the agent on every listing beside it (`intake/t1.py`);
- the form in which Travis judges up to 30 of the desk's holds and fixes (`intake/forms.py`, `flags`);
- who is sent to a person, by the venue's size and by the kind of source (`intake/held_back.py`).

The results are in `reports/t1_part4.md`, `reports/t2.md` and `reports/t6_check.md`, made from the runs in `data/agent/2026-12-21/` and from his answers in `data/labels/flag_check.json`. The desk catches 71% of the planted day, hour and venue errors, so the bar of 90% is not met; it sends 5.1% of the unchanged listings to a person, so the bar of 10% is met.

There is no tagger yet, and nothing here changes the live map.

## Who did what

- **Travis Carlson** had the idea, chose the approach and approved the design and its amendment. He makes the domain calls: the tag definitions, the labels, the bars and the check of the forty. He runs the final version on his own computer and reviews before each push.
- **Claude, an AI model made by Anthropic,** wrote the code, the tests and the first drafts of the documents in this repository, at his direction.
- `intake/fetch.py`, `intake/merge.py` and the one function in `intake/place.py` are copied from the SMAPS platform's gatherer and say so in their headers.
- Nobody chose the second forty: the code drew them from a seed and rules that were written down the day before.
- The agent's session, its loop, its stand-in model and its quote check are shaped as those of the capstone's sixth project (`travisrcarlson/agentic-ai-systems-project`), and say so in their headers.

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

`--final-test` on the two readers saves the pages of the forty in place into a sealed folder that no build step can open: `data/pages_final/` for the first forty, `data/pages_final/second/` for the second. `--pages DIR` on the direct reader and on the read summary names another folder that holds `pages/` and `pages_final/`, so the pages can stay in one copy of the repository while the code runs from another.

The second forty, on the day of the draw. Each step prints totals only, and the draw is made once.

```powershell
python -m intake.final_set sql                            # the control totals and the column marks, as queries
python -m intake.final_set sql --control FILE --day DAY   # every page of the map, and the database's own count
python -m intake.final_set check --results DIR            # the saved results against each other
python -m intake.final_set count --results DIR --day DAY  # who can be drawn, counted by the code
python -m intake.final_set draw --results DIR --day DAY   # the one draw; a second is refused
python -m intake.final_set apply --results DIR            # the files in place, and the switch of sets
python -m intake.final_set status                         # which set is in place; the draw made again
python -m intake.read_direct --final-test                 # the forty's pages, into their sealed folder
python -m intake.forms check --out data/forms/final_check_2.html
```

Part 2, after the reads. The first and the third step need the saved pages; the other two run from the tables alone.

```powershell
python -m intake.evidence                    # data/evidence/<day>/evidence.csv: one row a listing, no page text
python -m intake.checks                      # rules.csv: each listing against the four coded rules
python -m intake.planted                     # planted.csv and planted_rules.csv: the copies with one error each
python -m intake.model                       # data/model/<day>/ and reports/t1_part2.md: T1's first rows
```

Part 3a, the agent. The first two steps need no key and send nothing; the third is the trial.

```powershell
python -m intake.agent_run --real --standin   # the tools tried on the doubtful listings' saved pages; counts only
python -m intake.agent_run --trial --standin  # the same for the trial's six cases
python -m intake.agent_run --trial            # six runs with the model; needs OPENAI_API_KEY; stops at USD 0.50
python -m intake.agent_run --show ID          # a saved run's shape: tools, sizes and reasons, never page text
```

Part 4a, the tests of the check. The four batches need the key, and each stops at its own limit; a batch that was cut off goes on where it stopped when its line is run again. With `--standin` a batch needs no key and sends nothing.

```powershell
python -m intake.agent_run --real             # 54 runs, stops at USD 0.50
python -m intake.agent_run --t1               # 200 runs, stops at USD 1.50
python -m intake.agent_run --wayb             # 100 runs, stops at USD 0.75
python -m intake.agent_run --again            # 54 runs, stops at USD 0.50
python -m intake.t1                           # T1's rows, in data/local/; counts only
python -m intake.held_back                    # T6's rows for the check, in data/local/; counts only
python -m intake.forms flags                  # the judging form, data/forms/flag_check.html
```

## What is not in this repository

- **Saved pages.** The readers keep each page's text, and its HTML beside it, on Travis's computer, in `data/pages/` and `data/pages_final/`, until the degree is graded. They are other people's pages and are never committed or republished. Email addresses and phone numbers are masked before a page is written, in the text and in the HTML. The mask is narrow on purpose, so that a date or a time is never taken for a number: a number without its area code, or an address spelled out in words, stays.
- **The answer forms.** They hold saved page text, so they stay in `data/forms/` on his computer.
- **The agent's runs.** A run's trace holds what the tools returned, which is page text, so runs are saved in `data/local/agent/`, which git ignores. Three files of a batch may be committed, and are written beside the runs: `results.csv` (one row a run), `register.csv` (one row a kept claim, its quote at most 120 characters) and `run_info.json`.
- **Keys.** The calendar reader takes its key from the environment variable `FIRECRAWL_API_KEY`, set in his own terminal. A run of the agent with the model needs `OPENAI_API_KEY` there; OpenAI's library reads it, the code never does, and a key-like text in an error message is cut out before it is shown or saved.
