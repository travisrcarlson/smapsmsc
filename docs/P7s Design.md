---
type: synthesis
synthesis_type: decision
project:
  - p7
created: 2026-12-16
updated: 2026-12-21
sources:
  - "[[Source - P7 Project Brief]]"
  - "[[Source - P7 Rubric]]"
  - "[[Source - P7 Environment Setup]]"
tags:
  - msc
---

# P7s Design

Amendment 2 of 2026-12-20, the final set from a new gathering, was approved by Travis on 2026-12-21: "yes approved" (`P7s interview.md`, question 28). It is at the end of the Answer and changes the set of the final test; the rest of the design stands as he approved it on 2026-12-16. Amendment 1, above it, was not approved as written (questions 26 and 27). On his go-ahead of the same morning (question 29) the second forty were drawn that day, their pages were read, and the form for his check was made; he made the check that evening (question 30), and his answers are sealed until the freeze (Amendment 2, "The draw of 21 December 2026").

> [!note] Project 7s
> This is the design of Project 7s, an option for P7, defended by Project 8s ([[P7 Industry-Integrated AI Systems Synthesis#Options]]). Travis approved it on 2026-12-16 (`P7s interview.md`, question 9). Its drafts are in `03-outputs/p7-ai-systems-synthesis/drafts/project-7s/`, with his answers in `P7s interview.md`; the text he read and approved is `P7s design draft.md` there, left as it was (sha256 `f2df36a48c558675bb6a2ccc1b4c43d90d1412eadff51d2748582cba4771d5cb`). The build order and the state of the build are on [[P7s Implementation Plan]].

## Question or decision

How is Project 7s built? On 2026-12-16 Travis chose way A with option D: "A with D is a great Idea" (`P7s interview.md`, question 8). Way A is the second check built as rules and a model first, with an agent for the doubtful listings; option D is tags for the map's filters (questions 5 and 7).

Travis approved the design on 2026-12-16: "looks good" (`P7s interview.md`, question 9). Claude's question had named two things, and his answer covers both: the desk keeps each page's text on his computer for the study, and the city calendar's 428 pages are read once through Firecrawl on his plan. A short yes approves the design as he read it; the values he has not answered are flagged below, each where it applies.

On 2026-12-16 at 16:12 CET Travis settled four open points in one message (`P7s interview.md`, question 11). The reader keeps each page's HTML beside its text: "yes please keep the html". Part 1 is pushed and the repository stays public: "yes push to public". Claude runs the reads: "you run the reads". The form of the two answer sheets is Claude's to pick: "you pick". His fifth answer, "yes", is taken as agreeing to settle the tag definitions one tag at a time, and not as approving Claude's draft of them.

## Answer

### Intent

Every listing SMAPS gathers passes one desk before it goes on the map. The desk checks the listing against its own source page and says pass, fix, or hold for a person. Then it sets the tags the map's filters use, or says "can't tell".

It measures two of Travis's own ideas for SMAPS:

- **The second check.** One AI gathers and a different AI checks; he accepted that two checkers can make the same mistake "As long as you can measure it" (10 December 2026; MBA Project doc "Project 7b - SMAPS - interview record (10 December 2026)").
- **The filters.** He asked for a filter on who an event suits, "whether it's couples, teens, solo, groups, whatever, um, or kid friendly is particularly important" (11 December 2026; "Project 7b - SMAPS - interview record, continued"). Who an event suits "will eventually come from host tagging their own events, but uh, you can also speculate on that", and a person should be able to search by "whether you're observing or interacting" (the same day; "Project 7b - SMAPS - interview record, part 3").

He also wants the project to "go in as a product for the website itself" (`P7s interview.md`, question 4).

### Goals, non-goals and anti-goals

**Goals**

1. Catch gathering mistakes before a listing is shown: first a wrong day, start time or place; then title and price.
2. Give the filters tags that have been measured against Travis's own labels, and write "can't tell" where a tag is not good enough.
3. Send a person only the listings that need one, and count how many that is in every hundred.
4. Test all of it in a way that can fail, and write up at least one failure.
5. Leave a file the platform can load.

**Non-goals.** Loading anything into the live map. Repairing the nightly run. Reading new cities. A planner for users. The MBA study. A second source for every listing.

**Anti-goals.** A checker tuned on the forty. A tag shown as fact when it is a guess. A "checked" mark that claims more than "matches its source page on that day". A library that P1 to P6 never used. A paper that is not in his words. Any change to the live site without his yes.

### Constraints

- **The brief and rubric.** At least three of P1 to P6, named, with what each gives; "No new technologies are introduced"; new work; an evaluation with at least one failure case; `module_summary.pdf` of 1,500 to 2,000 words in seven sections ([[P7 Industry-Integrated AI Systems Synthesis]]).
- **Libraries.** Only those of earlier capstone projects: NumPy, pandas, Matplotlib and seaborn (P1), SciPy (P2), scikit-learn (P3), the OpenAI Python library (P6), Jupyter ([[Source - P7 Environment Setup]]). Pages are fetched and turned into text with Python's standard library. The platform's gatherer uses BeautifulSoup, lxml, extruct, icalendar and Playwright (its `requirements.txt`); the desk uses none of them.
- **Work split.** As settled on 2026-10-24: Claude writes the code and drafts; Travis makes the domain calls, runs the final version on his own computer and reviews before each push ([[P7 Industry-Integrated AI Systems Synthesis#Decisions]]).
- **The key.** The language-model steps run in Travis's own terminal with his key. Claude tests with a stand-in model and never sees the key, as P6's design set out ([[P6 Design]]).
- **SMAPS's gathering rules.** Public pages with no login; robots files kept to; a refusal is never worked around; no descriptions or photos are republished; no email addresses or phone numbers are collected (MBA Project doc "Project 7b - SMAPS - protocol, locked (13 December 2026)"; SMAPS repository, `fetch.py`).
- **The forty.** Their answers are used once, at the final test, and only from logged checks (`P7s interview.md`, question 5).

### Approaches considered

- **A, B or C for the check** (question 5). A: rules and a model first, the agent for the doubtful listings. B: the agent on every listing; simplest, but a paid call for every listing on every run. C: a model taught on his own labels; truest to real mistakes, but about 150 labels would hold seven or eight wrong listings, too few to teach or test a model. **He chose A** (question 7).
- **D, E, F or G beside it** (question 7). D: tags for the filters. E: one event, one pin. F: plan my evening. G: a new city in a day. **He chose D** (question 8), with doubles (E) as one of A's rules.

### Problem and users

The industry is the creative industries: live events and the venues that host them. SMAPS's map for the Hague region showed 863 listings on 16 December 2026, at 260 venues (SMAPS database, read 2026-12-16).

- **A person looking for something to do** relies on the day, time and place, and on the filters. The tags behind the filters are guesses from the title, the type and the start time; no page text is read (SMAPS repository, `services/api/gatherer/smaps_gatherer/rules.py`; "Project 7b - SMAPS - pilot gather log, part 2").
- **The map's operator** cannot check every pin by hand. Mistakes do happen: on 12 December the build found that one venue's events list gives its times in UTC, which had put 106 pilot listings an hour early in the local copy ("Project 7b - SMAPS - plan 4, part 1, build record"), and on 16 December one shown listing had no start day (SMAPS database).
- **Hosts** come later: a host can be told when the map and their own page disagree.

### Data

- **Snapshot.** A dated export of the region from the SMAPS database: listings, venues, sources and links. On 16 December: 863 listings; 428 link to the city calendar, denhaag.com; 435 link elsewhere (406 to 71 venue sites, 20 through Eventbrite, 9 others gathered by hand). 587 were still on from 17 December; 276 had ended.
- **Pages.** One per link, 844 distinct links in all, read once and kept as text, with the page's HTML beside it and a read log, on Travis's computer until the MSc is graded or he says otherwise, and never in the repository (the text approved on 2026-12-16, question 9; the HTML on his word the same day, question 11). Email addresses and phone numbers are masked in both before a page is written. The gatherer itself keeps no pages (SMAPS gathering design, section 7.4, Claude's call of 12 December 2026).
- **Three sets.**
  - *Build set:* every listing but the forty, 823.
  - *Tag set:* about 150 listings from the build set, drawn by a script with a recorded seed: 100 at random, and about 50 more so that each rule-made tag has at least 25 flagged listings. A random 150 alone would hold about 7 listings the rules mark for kids and about 15 marked "learn".
  - *Final test:* the forty Hague listings drawn on 15 December.
- **Travis's own data.** His tags on the tag set, his fresh check of the forty, and his verdicts on up to 30 flagged listings.

### How it works

1. **Snapshot.** The export above. The forty's ids sit in one file, and every build step refuses them.
2. **Reader (P1).** Reads each listing's page once and keeps its text and its HTML. Venue sites and Eventbrite are read directly, with the gatherer's manners: robots files, a gap between requests, a request budget for each site, the reader's name. The city calendar is read through Firecrawl, once (approved on 2026-12-16): 428 of the 863 listings link to denhaag.com, which refuses the direct reader, and Travis chose Firecrawl for it on 12 December 2026 (gathering design, section 4.1). From the text and the listing it builds the evidence table with pandas, one row per listing: whether the title, each listed day, the start time, the venue's name and the price are found on the page, and how close the title match is. Each cleaning step is a documented function, as in P1.
3. **Rules.** Coded checks that need no model: no start day; an end before the start; a listed day that is not on the page; a double whose two listings disagree on day, time or price. A failed rule makes the listing doubtful and records why.
4. **Model (P3).** A scikit-learn classifier scores how likely a listing is wrong from its row of the evidence table. It learns from the build listings as they are, taken as right, and from copies with one planted error: the day moved, the hour moved, the venue swapped, the title swapped or the price changed. Logistic regression and gradient-boosted trees are compared, as in P3, and tested on venues held out of training, as P3 held out municipalities. A threshold decides which listings are doubtful.
5. **Agent (P6).** Only doubtful listings go to one agent on the OpenAI API. Its tools: find text on the saved page, read around a match, see the venue's other listings, see the double. It answers pass, fix (the field, the new value, and the words on the page that show it) or hold (with a reason). Every claim goes into an evidence register. A coded rule check has the last word: a fix counts only if its quoted words are on the saved page and the new value is a valid day, time or price; a pass on a listing that failed a rule needs a quote as well; anything else becomes a hold. A step limit ends in hold. Page text is data: nothing written on a page can instruct the agent, and the rule check is code.
6. **Tagger (D).** For each tag, three ways are compared: the map's rules as they are; the language model reading the page, with "can't tell" allowed and the supporting words quoted; and the two together, with a tag shown only where they agree. The desk keeps, for each tag, the way the test favours, and otherwise writes "can't tell". The tags: kid friendly, date night, on your own, groups, teens; watch, take part or both; learn.
7. **Output.** One decisions file: for each listing the verdict, any proposed fix with its evidence, the tags with how each was set, and the hold list for a person. The tag fields are the platform's own (`kids`, `suits`, `part`, `learn`).

> [!question] How many of his Firecrawl plan's credits the calendar read uses: about 430 if a page costs one credit (assumption). Firecrawl's API reference bills a read through its stronger proxies like a plain one ([scrape endpoint](https://docs.firecrawl.dev/api-reference/endpoint/scrape), read on 2026-12-16). The answer will come from a three-page trial that reads his remaining credits before and after ([[P7s Implementation Plan]], Task 5).

**What the desk does not decide.** It compares a listing with its own source page on the day of reading. It cannot tell whether the source is right, whether the event will take place, or what was never posted.

### Evaluation

Each test is fixed before its data is seen, as P2's test was.

- **T1, planted errors, on venues held out of training.** For rules alone, rules with the model, and both with the agent: the share of planted errors caught; the share of unchanged listings held or wrongly changed; the share of the agent's fixes that restore the true value; listings in every hundred sent to a person; cost for every hundred. Way B, the agent on every listing, is run on 100 held-out listings as the comparison.
- **T2, real flags.** Travis judges up to 30 of the desk's holds and fixes on real build listings against their pages.
- **T3, the forty, once.** After the code is frozen at a recorded commit, Travis runs the desk on the forty. The truth is his fresh check (see Calls made by Claude, 3).
- **T4, tags.** On the tag set, for each tag and each of the three ways: how often the tag is right when shown, and how often it is shown, each with a 95% interval; and an exact paired test between the rules and the language model (McNemar's, run as a binomial test in SciPy).
- **T5, his one percent of one percent.** How often the rules and the language model are wrong on the same listing, beside the product of their two error rates.
- **T6, who is held back.** Holds and "can't tell" by venue size (184 listings at small venues, 471 at medium, 4 at large, 204 with no size) and by kind of source.

**What the numbers can show.** With 150 listings, a share near 80% is known to about 6 points either way; with the 25 listings behind a rare tag, to about 15 points. Forty right of forty puts the true share of right listings above 91% at 95% confidence, and says nothing about catching wrong ones. (Wilson intervals, computed in code on 2026-12-16.)

**Bars** (Claude's proposals).

- The check catches at least 9 in 10 planted day, time and place errors on held-out venues, and sends no more than 1 unchanged listing in 10 to a person.
- On the forty, no right listing is changed, and at most 4 are held.
- A tag is shown where it is right at least 9 times in 10 for kid friendly, and 8 in 10 for the others.

> [!question] The three bars are Claude's proposals and Travis has not set them. The answer will come from him before the tests are run ([[P7s Implementation Plan]], part 4).

**Failure cases named in advance.** A source that is itself wrong, which the desk passes. A page that has gone or changed since gathering. A page drawn by script, which the desk cannot read. Labels by one person on a judgment such as "date night". Planted errors that are unlike the gatherer's real ones.

> [!question] Whether a second person tags 30 of the tag set, so that the paper can say how far two people agree. Optional. The answer will come from Travis when the label form is ready.

### Earlier projects

| Project | What it built | What the desk takes from it |
|---|---|---|
| P1 | A pandas workflow with documented cleaning functions | The reader's evidence table |
| P2 | A pre-specified Mann–Whitney U test with an effect size, in SciPy | Tests fixed in advance, intervals, and the exact paired test |
| P3 | Logistic regression and gradient-boosted trees, tested by holding out one municipality at a time | The error model, tested by holding out venues |
| P6 | One agent with tools, an evidence register and a coded rule check that can veto, on the OpenAI library, tested with a stand-in model | The agent for doubtful listings, and the quote check on tags |
| P4, P5 | An image classifier and a GAN, in PyTorch | Not used (see Calls made by Claude, 6) |

Sources: the hubs of P1 to P6 and [[P6 Design]].

### Artifact, repository and environment

- **Repository.** Its own, [travisrcarlson/smapsmsc](https://github.com/travisrcarlson/smapsmsc), created empty by Travis on 2026-12-16 (question 10), since this session may not create repositories ([[P7 Industry-Integrated AI Systems Synthesis]], Project 7x's decisions). It is public, on his word: "yes push to public" (question 11). Its commits hold the snapshot, so the facts of the 863 listings, which the pilot map already shows, can be downloaded by anyone. A local folder outside OneDrive, connected to the chat, under the vault rule.
- **Contents.** A small Python package, one notebook that runs from the saved evidence table and shows every test, the tests, a README with "Who did what", `requirements.txt` from `pip freeze`, the architecture diagram, and `module_summary.pdf`.
- **Taken from the SMAPS platform, and named as such:** the polite fetcher (`fetch.py`), the tag rules that are under test (`rules.py`), and the rule for the same event from two sources (`merge.py`).
- **Environment.** Python 3.13, as in P6.
- **Model.** `gpt-6-luna` at medium reasoning effort, the model P6 ran ([[P6 Design of Autonomous and Semi-Autonomous Agentic Workflows#Decisions]]).

Whether OpenAI still offers `gpt-6-luna` was looked up on 2026-12-21, the day part 3a was built: OpenAI's [model page](https://developers.openai.com/api/docs/models/gpt-6-luna) lists the model, marks it "Latest" and names no closing date (read through a fetch tool's account of the page). Whether Travis's key may use it shows in the first call of his trial ([[P7s Implementation Plan]], Task 22).

> [!question] A cap of USD 10 on his OpenAI key for 7s. Claude's estimate: about USD 1.70 for the tests and about USD 5 if every listing is tagged, at P6's recorded cost of at most USD 0.005 a run. The answer will come from Travis before part 3's runs.

### Work split and integrity

Claude writes the code and the drafts and tests them without a key. Claude also runs the direct read, from the shell on Travis's computer, on his word (question 11); the calendar read needs his Firecrawl key and runs in his own terminal. Travis writes the tag definitions with Claude and approves them, tags the tag set, sets the bars, judges the flagged listings, checks the forty, runs the final version with his key, and reviews before each push. The README says who did what and the paper carries an AI-use line, as Project 7x's do. The paper is written from an interview with him, in his words, and cites only sources he has read. The open question on one project serving two programmes stays on the hub.

> [!question] Travis's time, which he has not agreed: about two hours to tag about 150 listings (150 at 45 seconds each is 112 minutes; Claude's "about an hour" under question 7 was too low), 20 to 30 minutes to check the forty again on the venues' own pages, and about 20 minutes to judge up to 30 flagged listings. All three are Claude's estimates, and the plan corrects the second to 30 to 50 minutes ([[P7s Implementation Plan]], Task 9). The answer will come from Travis.

### Ethics and safety

- **A wrong "kid friendly" tag** can send a family to an adults' night. It gets the highest bar, needs quoted words from the page, and falls back to "can't tell".
- **"Who it suits" describes events, and carries assumptions about people.** One person's labels set the truth. The paper says so, and hosts' own tags replace the guesses later, as he intends.
- **Small venues with thin pages** may be held or left untagged more often, and so be seen less. T6 measures it. Whether a held listing is hidden or shown is a product call.
- **Other people's pages.** Read politely, kept on his computer as text and HTML, with email addresses and phone numbers masked, only until the MSc is graded or he says otherwise, and never republished.
- **Accountability.** Every fix and tag carries its evidence; a person decides the holds; nothing reaches the map without the operator's yes.
- **A page can try to steer the model.** Page text is treated as data, and the rule check is code.

> [!question] Whether a held listing is hidden or shown on the map. The answer will come from Travis before anything is loaded.

### What the app gets

A hold list for the operator. Tags that have been measured, in the platform's own fields. Error counts by source, for the trust weights he wants kept internal. Later, and only on his word: a line on a placard such as "matches its source page on 16 December", and the same field in the data feed.

> [!question] Whether the map shows a line such as "matches its source page on 16 December". The answer will come from Travis; it is built only on his word.

### Order of work

1. Snapshot; the pages saved (soon, because the pages of past events go); the tag definitions; the label form and the form for the forty, each a file he opens in his browser (see Calls made by Claude, 11). Travis tags and checks.
2. Evidence table, rules, planted errors, model. No key needed.
3. Agent and tagger, tested with a stand-in model. Travis runs them with his key.
4. Tests, notebook, decisions file. Travis judges the flagged listings.
5. Code frozen. Travis runs the forty.
6. The paper, by interview, if 7s is to be submitted.

> [!question] Whether 7s is still meant for submission. Project 7x was pushed on 2026-12-16 and is at the submit step, and one option is submitted ([[P7 Industry-Integrated AI Systems Synthesis#Options]], [[log]]). This design keeps to the MSc's rules so that 7s stays fit to submit; the paper comes last and is not written if 7x passes first. The answer will come from Travis.

### Calls made by Claude

Each with its reason and the cost if it is wrong.

1. **Its own repository.** Why: the MSc wants one artifact with the libraries of P1 to P6 only, and nothing in it can then break the live site. Cost if wrong: moving the desk into the gatherer later is a port.
2. **The forty are shut out of the build by code.** Why: Claude drew them and has read their rows. Cost if wrong: none to the build; forty fewer listings to learn from.
3. **The final test uses a fresh check by Travis.** He checks each of the forty against the venue's own page, with the day and time logged, before he sees any output of the desk. Why: only logged checks go into the test (question 5), and the sheet's event entries, seven phone calls and three messages among them, were all entered within eight minutes on 15 December, before his round, so they do not show when each check was made. Cost if wrong: 20 to 30 minutes of his time; a listing whose page has gone drops out of the test and is counted.
4. **Labels are made first and blind.** He tags the tag set before any tagger runs on it and without seeing the map's guesses. Why: the guesses would steer the labels. Cost if wrong: none.
5. **The desk flags doubles; the gatherer merges them.** The gatherer already has a rule for the same event from two sources (`merge.py`). The desk reports the pairs that rule left and where two listings disagree. Why: one merging rule, in one place. Cost if wrong: some doubles stay on the map until the gatherer's rule changes. This corrects option E as Claude put it under question 7.
6. **No deep-learning model and no GAN.** Why: P4 and P5 worked on images and the desk reads text; 150 labels are too few to train a deep text model, and a ready-trained one would be a library P1 to P6 never used. Cost if wrong: the rubric's cross-domain row rests on data analysis, machine learning and agentic systems, with the language model as the generative part.
7. **Pages drawn by script are not read.** Why: that needs a browser, which is outside the MSc's libraries. Cost if wrong: those listings are held as "page not readable" and counted.
8. **Nothing is loaded into the live map in the capstone.** Why: his rule that the live database changes only on his yes, and the nightly run is not yet repaired. Cost if wrong: the app's gain waits one step.
9. **Who pays first stays open.** Why: the build is the same whichever he answers (question 5). Cost if wrong: none to the build.
10. **The kept HTML is masked like the text.** Why: SMAPS collects no email addresses or phone numbers, and that holds for a page's markup as for its text. Cost if wrong: an address or a number that a later step needed is gone from the saved copy, and the page may no longer be there to read again.
11. **The answer forms are files opened in a browser, not sheets.** Travis left the pick to Claude: "you pick" (question 11). Why: the form stamps each answer with its time, which the final test needs (call 3), and shows the saved page text beside the listing. Cost if wrong: he finds the form awkward, and the answers given so far are moved to a sheet.

### Left to the plan

The evidence table's exact columns. The kinds and sizes of planted errors. The threshold. The prompts. How many pages a day are read from one site. How long a quote may be in a committed file. The notebook's layout. Whether a build step suits Antigravity on his computer. Project 8s. The plan's answers are on [[P7s Implementation Plan]].

### Amendment 1 (2026-12-20): the final set drawn again

> [!note] Not approved as written. On 2026-12-20 Travis wrote that the forty "need to be redone for future dates because some of them aren't working", and of the three ways Claude put to him he picked A (`P7s interview.md`, questions 24 and 25). This section is way A written down. On reading it he answered no at 20:10 CET: the set is to be started again from a later point, with its dates moved to the day of a new scrape (question 26). The section is kept as it was written and does not hold. Nothing of it is built, no draw is made, and its seed is not used. Amendment 2, below, replaces it: he answered the flag under question 26 at 20:45 CET (question 27).

**Why.** A fresh check needs pages that still show the event. By their listed days 15 of the forty were over on 20 December, and by those days 29 will be on 27 December (`P7s build record.md`, the section on 20 December).

**What changes.** T3 uses a second set of forty in place of the forty of 15 December. T3's bars stay as they are: no right listing changed, and at most 4 held.

- **The first forty** are retired from this project's final test. They stay shut out of the build, because Claude drew them and has read their rows. The MBA capstone's accuracy draw of 15 December is not drawn again: its forty and their sheet stand as that draw's record.
- **Who can be drawn.** A build listing whose page was read and that was still on when read; that has a day on or after 3 January 2027; that is not one of the tag guide's 17 examples; whose page no other listing shares; and that the platform's rule pairs with no other listing. On the tables of 16 December that is 202 listings at 72 venues (counted in code on 2026-12-20; totals only).
- **The draw.** Once, by code, with the seed 20261220, which is fixed here before any draw. The method is the first draw's: the ids in order, one random number to each, and the ids taken from the smallest number up. One thing is added: a listing is passed over when its venue already has two. The draw stops at forty, and a second call is refused. Claude does not print or open the rows drawn, their links, their pages or their answers; it sees totals only.
- **Out of the build.** The rows of the second forty leave the build's tables for the final test's own files. Their saved pages go from the build's store to the sealed store on Travis's computer. The guard refuses both sets in every build step. The build set is then 783 listings.
- **Part 2 again.** Every table of part 2 is made again on the 783, and the choice of model is made again by the same rule: the evidence, the rules, the planted copies, the model, T1's first rows and the read summary.
- **His check.** A new form, made by code and never opened by Claude. He checks the second forty against the venues' own pages within seven days of the draw, and before he sees any output of the desk on them. His saved answers stay sealed until the freeze.

**What it costs, and the limit it adds.** The build has 40 fewer listings to learn from. The second forty were in part 2's data until the draw: the rules were written, and the kind of model was chosen, while they were among the build listings. Making part 2 again without them takes them out of the tables and the model. What stays is that the rules' wording was fixed while they were in the totals Claude saw, and the paper says so. Against that, Claude does not know which listings are in the set, which was not so for the first forty.

**What a draw is likely to hold** (200 trial draws with other seeds, of which no id was kept; totals only). About 11 dated events and 29 listings that run daily; about 11 with the venue's own link and 29 with the city calendar's; about 34 venues. Without the limit of two a venue, one venue would hold about 18 of the forty, since it has 91 of the 202.

> [!note] Overtaken by Amendment 2, whose own flag on his time stands below. Under Amendment 1, Travis's time for the new check, which he has not agreed: about 40 to 65 minutes, since more of the listings have the city calendar's link than among the first forty (17 of 40), and for those he has to find the venue's own page. Claude's estimate.

**Approaches considered** (question 24). A, this one, his pick. B, the nightly gathering mended first and a set drawn from listings that are new: the cleanest set, but on 20 December the database held no listing first seen after 16 December, and its six nightly runs were recorded as lost. C, the first forty kept and those still on checked: at most 25 listings, and the set Claude drew and read.

**Calls made by Claude in this amendment.** Each with its reason and the cost if it is wrong. Travis may change any of them before the draw.

1. **A day on or after 3 January 2027**, two weeks after the draw. Why: room for his check over the holidays. Cost: fewer dated events can be drawn (33, against 54 with 27 December).
2. **At most two listings a venue.** Why: one venue has 91 of the 202. Cost: more listings with the city calendar's link, so his check takes longer.
3. **A listing in a pair cannot be drawn** (4 listings). Why: its double would stay in the build. Cost: T3 does not meet a real double; T1 and T2 do.
4. **A listing on a shared page cannot be drawn** (none among the 202 on these tables). Why: the page would be on both sides of the guard. Cost: none here.
5. **No groups in the draw.** Why: the set should look like the map's listings with events ahead, under the limit of two a venue. Cost: some draws hold few dated events (5 to 17 in the trials).
6. **Seven days for his check.** Why: the pages were saved on 16 and 17 December and age. Cost: if he needs longer, a listing whose page has gone drops out and is counted, as before.
7. **At T3 the desk runs on the pages saved on 16 and 17 December**, as it would have for the first forty. Why: each link is read once ([[P7s Implementation Plan]], Global Constraints). Cost: a page that changed between its save and his check shows as a disagreement that is not the desk's; part 5 says how such a case is told apart.

> [!note] Overtaken by Amendment 2. Under Amendment 1: The date, 3 January 2027, and the seven days are Claude's picks. If Travis will make the check before 27 December, that date gives 251 listings at 95 venues to draw from, with more dated events among them.

### Amendment 2 (2026-12-20): the final set from a new gathering

**Approved by Travis on 2026-12-21** at 10:50 CET: "yes approved" (`P7s interview.md`, question 28). It was written down on 2026-12-20 from his two messages of 20:10 CET and his answer of 20:45 CET (questions 26 and 27), and its rules and its seed were fixed that day, before the gathering run that brought the listings in. Its tasks are part 2b of [[P7s Implementation Plan]], written again from it on 2026-12-21. He gave his go-ahead on them that day at 11:25 CET: "go ahead" (question 29). They were built that morning, and the one draw was made at 12:07 CET ("The draw of 21 December 2026", below).

**Why.** Travis asked for a restart from a later point: nothing tied to 15 or 16 December, the dates moved to today's or later, and another scrape (question 26). Claude put a restart to him in three points, and he answered: "Yes the build of the site is great but you can keep updating the posts" (question 27). The SMAPS platform's nightly gathering had stopped within seconds on each of six nights; on his yes it was mended and deployed that evening (the MBA Project's note "Project 7b - SMAPS - nightly gathering mended and deployed (20 December 2026)").

**What changes.** T3 uses a second set of forty, drawn from the listings that the gathering brings in new. T3's bars stay as they are: no right listing changed, and at most 4 held. The build stays as it is: its 823 listings, its tables and its model are not touched, and part 2 is not made again.

- **The first forty** are retired from this project's final test. They stay shut out of the build, because Claude drew them and has read their rows. The answers Travis saved on 2026-12-20 (2 of the 40 cards) are not used and stay unopened. The MBA capstone's accuracy draw of 15 December is not drawn again: its forty and their sheet stand as that draw's record.
- **Who can be drawn.** A listing that the map did not hold on 16 December and that a gathering run first brought in on or after 21 December 2026; that is live and not hidden on the day of the draw; and whose last listed day is at least seven days after the day of the draw.
- **The draw.** Once, by code, with the seed 20261221, which is fixed here before any run or draw. The method is the first draw's: the ids in order, one random number to each, and the ids taken from the smallest number up, with a listing passed over when its venue already has two. It is made on the first day on which forty can be drawn, it stops at forty, and a second call is refused.
- **Blind.** Claude does not print or open the rows drawn, their links, their pages or his answers; it sees ids and totals only. The rows reach the final test's files by code. The guard refuses the new set in every build step, as it does the first forty.
- **Their pages** are saved on the day of the draw into the sealed store on Travis's computer, under the reader's rules: robots files kept to, a refusal never worked around, each link read once.
- **His check.** A new form, made by code and never opened by Claude. He checks each listing against the venue's own page within seven days of the draw, so that a day of the event is still ahead whenever he checks, and before he sees any output of the desk on it. His saved answers stay sealed until the freeze.

**What it gains, and the limits it adds.**

- The set was never in the build, and Claude does not know which listings are in it. Neither held for the first forty, and Amendment 1 would have met only the second.
- These are listings as the desk would meet them in use: fresh from the gatherer.
- The set holds no listing from the two sources that were read by hand in the pilot, the city calendar among them. Those held 437 of the map's 863 listings on 2026-12-20, and the nightly run has no reader for them. The paper says that T3 covers the gatherer's sources only.
- A drawn listing's page may also carry a build listing, and may have been read for the build on 16 or 17 December in an earlier state. The paper says so.

**Approaches considered** (questions 24 to 27). Way A of question 24, Amendment 1: not approved as written. Way B of question 24, this one: on 2026-12-20 it needed the gathering mended first, which is now done. Way C, the first forty kept: at most 25 listings, from the set Claude drew and read.

**Calls made by Claude in this amendment.** Each with its reason and the cost if it is wrong. Travis may change any of them before the draw.

1. **A last listed day at least seven days after the draw.** Why: his check then falls while the page still shows the event. Cost: fewer listings can be drawn.
2. **At most two listings a venue.** Why: one site with a long programme would otherwise fill the set. Cost: none found.
3. **Seven days for his check.** Why: after that the first of the events may have passed. Cost: a listing whose page has gone by his check is counted as gone, as before.
4. **No listing is left out for sharing its page or its venue with a build listing.** Why: the build never held these listings, so nothing crosses the guard. Cost: the limit named above.
5. **If fewer than forty can be drawn after the run of 21 December, the draw waits for the next nights' runs, up to the run of 24 December.** If there are still fewer, Claude brings Travis the numbers before anything is drawn. Why: the fill-up from the held listings that Claude put to him on 2026-12-20 needs Amendment 1's carve-out, and part 2 made again. Cost: days.
6. **At T3 the desk runs on the pages saved on the day of the draw.** Why: each link is read once ([[P7s Implementation Plan]], Global Constraints). Cost: a page that changed between its save and his check shows as a disagreement that is not the desk's; part 5 says how such a case is told apart.
7. **The seed 20261221.** Why: a date-like number chosen before the run, as for the earlier draws. Cost: none.

**The run of 21 December 2026** (added 2026-12-21). It reached its finish in 27 minutes with outcome `ok` and brought 653 new listings at 139 venues, all live and shown. For a draw on 21 December, 592 of them at 128 venues could be drawn; with at most two a venue, 193. Of the same listings, 585 at 127 venues could still be drawn on 22 December (192 with at most two a venue), before that night's run adds its own. So forty can be drawn, and the wait of call 5 is not needed. These are counts read from the platform's tables on 2026-12-21; no row of a new listing was shown to Claude (the MBA Project's note "Project 7b - SMAPS - first full nightly run (21 December 2026)").

**The draw of 21 December 2026** (added 2026-12-21, after the draw). It was made once, by code, at 12:07 CET, from seventeen read-only results taken from the platform's database between 12:04 and 12:06 CET, all of one data version (`20261221T0357Z`). The code and the database counted alike who could be drawn: 592 listings at 128 venues, and 193 with at most two a venue. Forty were drawn at 30 venues with the seed 20261221. A second call is refused, and the draw can be made again from the sealed map of that day by anyone (`python -m intake.final_set status` says yes or no three times). The forty's rows (40 listings, 58 listed days, 40 links, 30 venues) are in `data/final_test/` of [travisrcarlson/smapsmsc](https://github.com/travisrcarlson/smapsmsc), on the branch `final-set-2`, from commit `415c463`. The whole region of that day is beside them, sealed (1,516 listings, 4,722 listed days, 1,643 links, 813 venues, 571 sources), and the first forty's files are kept in `data/final_test/first/`. `main` stays as it was until Travis says. Claude saw ids and totals only: no row, link or page of a new listing was shown, and the draw's commit was looked at by its list of files alone (`P7s build record.md`, the sections on 21 December).

**Their pages** were read from Travis's computer that day, from 12:10 to 12:12 CET, into a sealed folder of their own (`data/pages_final/second/` in his clone). Of the 40 links, at 26 sites and none on the city calendar, 38 were read and 2 were refused: one site answered 403 to the first of its two links, and the second was then not asked. Two of the 38 pages hold under 500 characters of text, which the desk counts as too little to show that a value is absent; in the build set 9 of 748 read pages are that short. The run made 65 requests, at most 6 to one site.

**The form for his check**, `final_check_2.html`, was made at 12:13 CET and never opened by Claude: 40 cards in the draw's order (form id `998d1669bc6a6990`). It is in the chat and in `data/forms/` of his clone. Its heading and its first line, which names 2026-12-28 as the day to check by, are Claude's wording.

**His check** was made the same day, from 16:13 to 18:56 CET: "Those have all been reviewed on the final check 2" (`P7s interview.md`, question 30). By its shape, which is all that Claude reads of it before the freeze, the newest of his thirteen saved files has all 40 cards complete; it is `forty_check_998d1669bc6a6990_20261221-175602.json` in his Downloads folder, and its sha256 is `a88eea199ffcfdf312b1352bda297c7c5531411209a97458f07f773e8b792a5b`. The check was made within seven days of the draw, as this amendment asks, and before any output of the desk on these listings exists. His answers stay on his computer, sealed.

Travis's time for the new check is answered by the check itself. By his saves on 2026-12-21 he did 14 cards in the first 23 minutes, 6 more by 18:31 CET and the last 20 in 25 minutes, between 16:13 and 18:56 CET. Claude's estimate had been 30 to 45 minutes, at 45 to 70 seconds a listing (`P7s build record.md`, the section on his check).

> [!question] "Maybe youll define new factors as you update as well" (question 27). Claude reads it as leave to propose a new tag or a new check where the fresh listings call for one. Each would be put to Travis before it is used, and none would be fitted on the final set. The answer will come from him.

> [!question] What "at most 4 are held" means for a set fresh from the gatherer. The first forty were taken as right (assumption; `P7s interview.md`, question 5), so every hold among them would have been a wrong one. Some of the second forty may be wrong by his fresh check, and holding those is what the desk is for. Whether the bar then counts every held listing or only the right ones is his to say with the bars, before T3 is run. Two of the second forty have no page, because their site refused the reader, and two have a page of under 500 characters; how T3 counts a listing that the desk cannot check against a page, as held or as left out of the bar, belongs to the same answer. The answer will come from Travis.

## Evidence

- The brief, rubric and deliverables: [[P7 Industry-Integrated AI Systems Synthesis]], [[Source - P7 Project Brief]], [[Source - P7 Rubric]], [[Source - P7 Environment Setup]].
- His words: `P7s interview.md`, questions 1 to 11; the MBA Project's SMAPS interview records of 10 and 11 December 2026.
- The platform: the SMAPS repository at `7340e7e` (`rules.py`, `merge.py`, `fetch.py`, `listings.py`, the gathering design of 12 December 2026).
- The counts: the SMAPS database for the Hague region, read on 2026-12-16 at about 12:15 CET.
- The intervals, times and costs: computed in code on 2026-12-16 from those counts and from P6's recorded costs ([[P6 Design of Autonomous and Semi-Autonomous Agentic Workflows#Decisions]]).
- For Amendment 1: Travis's words in `P7s interview.md`, questions 24 and 25; the counts of who can be drawn and the trial draws, computed in code on 2026-12-20 from the committed tables of [travisrcarlson/smapsmsc](https://github.com/travisrcarlson/smapsmsc) at `4a74f4f`, totals only; the SMAPS database, read on 2026-12-20 by two queries that return counts and the runs' own records; the first draw's method and terms, from the MBA Project's note of 2026-12-15 on the accuracy draw.
- For Amendment 2: Travis's words in `P7s interview.md`, questions 26 and 27; the SMAPS database, read on 2026-12-20 by queries that return counts (863 listings, 437 of them at the two sources read by hand); the platform's repository at `ce0dcc4`, with its design note of 2026-12-20 on keeping the gatherer's container for a whole run, and Cloudflare's documentation as that note cites it; his approval of 2026-12-21 in question 28; the platform's tables after the run of 2026-12-21, read that day by queries that return counts.
- For the draw of 21 December: his go-ahead in `P7s interview.md`, question 29; `data/final_test/draw_record.json` in the repository from `415c463` (the seed, the day, the rules, the counts, and the checksums of the queries and of the files); the read log of the second sealed folder in his clone, counted by code; `P7s build record.md`, the sections on 21 December.
- For his check of 21 December: his words in `P7s interview.md`, question 30; the shape of his saved files, read that evening by `python -m intake.forms shape` (counts and times only); `P7s build record.md`, calls 184 to 188.
- For the model on 2026-12-21: OpenAI's [model page for gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna), read that day through a fetch tool's account of the page; `P7s build record.md`, call 203.

### The rubric's 14 rows, and where each is met

| Row | Where |
|---|---|
| Integrated system from at least three projects, new work | P1, P2, P3 and P6, each named with its part; the three platform files reused are named |
| Cross-domain integration | Data analysis, machine learning and agentic systems; the language model as the generative part |
| Execution, diagram, data flow, assumptions, boundaries | The notebook runs from saved inputs; the diagram; "What the desk does not decide" |
| Industry problem | Live events and their venues; other people's pages, small venues, families |
| Design rationale from prior work | The table of earlier projects |
| Tradeoffs and constraints | A against B, measured; holds against coverage; cost |
| Evaluation with a failure case | T1 to T6; five failure cases named in advance |
| Ethical considerations | The kid friendly tag; assumptions about people; small venues |
| Responsible deployment | Evidence on every decision; a person for holds; nothing loaded without a yes |
| Paper quality | `module_summary.pdf`, seven sections, 1,500 to 2,000 words |
| Evidence-based reflection | Claims tied to P1 to P6 and to the runs |
| Citations | At least three sources, one scholarly, each read by him |
| Portfolio value | The desk beside the live pilot map |
| Documentation and reproducibility | README, `requirements.txt`, seeds, saved runs. Limit: page text is not shipped, so others can rerun from the evidence table but not the reading |

> [!question] The paper's sources: at least three, one scholarly, each read by him. The answer will come at the paper step.

## Implications

- Approved on 2026-12-16. The build order is on [[P7s Implementation Plan]]. Part 1 was built that day and pushed on his word (question 11).
- First step after the plan: the snapshot and the saved pages, because 276 of the 863 listings had already ended on 16 December.
- If 7x passes first: the desk goes on as a feature of the app, and step 6, the paper, falls away.
- Amendment 2 was approved on 2026-12-21 and the second forty were drawn that day. He checked them that evening. T3 now waits for the desk to be built (parts 3 to 5), for the bars, and for the freeze.
