# smapsmsc: an intake desk for SMAPS listings

Project 7s of Travis Carlson's capstone for the Master of Science in Artificial Intelligence (Udacity Institute of AI & Technology; degree awarded by Woolf).

SMAPS is his map of social events. Every listing SMAPS gathers is meant to pass one desk before it goes on the map. The desk checks the listing against its own source page and says pass, fix, or hold for a person. Then it sets the tags the map's filters use, or says "can't tell". The design is in `docs/P7s Design.md`.

## Status

Part 1 of 6, in progress. This part is the ground the desk stands on:

- a dated snapshot of the Hague region's listings (`data/snapshot/`), with loaders;
- a guard that shuts the forty final-test listings out of every build step;
- two readers that save each listing's page once, politely;
- a seeded draw of the listings Travis tags by hand;
- two answer forms, one for his tags and one for his check of the forty.

There is no model and no agent yet, and nothing here changes the live map.

## Who did what

- **Travis Carlson** had the idea, chose the approach and approved the design. He makes the domain calls (the tag definitions, the labels, the bars, the check of the forty), runs the reads and the final runs on his own computer, and reviews before each push.
- **Claude, an AI model made by Anthropic,** wrote the code, the tests and the first drafts of the documents in this repository, at his direction.
- `intake/fetch.py` is copied from the SMAPS platform's gatherer and says so in its header.

## Run the tests

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q
```

The tests use made-up pages and never go online.

## What is not in this repository

- **Saved pages.** The readers keep each page on Travis's computer, in `data/pages/` and `data/pages_final/`, until the degree is graded. They are other people's pages and are never committed or republished. Email addresses and phone numbers are masked before a page is written.
- **Keys.** The calendar reader takes its key from the environment variable `FIRECRAWL_API_KEY`, set in his own terminal.
