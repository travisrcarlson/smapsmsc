# T1, part 2: the rules alone and the rules with a model

Rows: 555 unchanged listings whose page was read and that were still on then, and 2434 planted copies of them. Every row was scored by models that never saw its venue (10 parts), with a threshold fixed on the training venues so that no more than 10% of their unchanged listings are flagged. Seed 20261217. In brackets: the share, and its Wilson 95% interval.

| Check | Planted errors caught | day | hour | venue | title | price | Unchanged listings flagged | Sent on in every hundred |
|---|---|---|---|---|---|---|---|---|
| rules alone | 418 of 2434 (17%; 16 to 19) | 323 of 554 (58%; 54 to 62) | 23 of 533 (4%; 3 to 6) | 13 of 555 (2%; 1 to 4) | 50 of 555 (9%; 7 to 12) | 9 of 237 (4%; 2 to 7) | 23 of 555 (4%; 3 to 6) | 4.1 |
| rules with the logistic model | 1806 of 2434 (74%; 72 to 76) | 407 of 554 (73%; 70 to 77) | 374 of 533 (70%; 66 to 74) | 359 of 555 (65%; 61 to 69) | 505 of 555 (91%; 88 to 93) | 161 of 237 (68%; 62 to 74) | 70 of 555 (13%; 10 to 16) | 12.6 |
| rules with the trees | 1951 of 2434 (80%; 79 to 82) | 453 of 554 (82%; 78 to 85) | 432 of 533 (81%; 78 to 84) | 362 of 555 (65%; 61 to 69) | 519 of 555 (94%; 91 to 95) | 185 of 237 (78%; 72 to 83) | 54 of 555 (10%; 8 to 12) | 9.7 |

| Kind | Copies |
|---|---|
| day | 554 |
| hour | 533 |
| venue | 555 |
| title | 555 |
| price | 237 |

The model kept is the **trees** model, by the rule fixed before any score was seen: the larger share of planted day, hour and venue errors caught, and the logistic model when the two are within two points.

Planted day, hour and venue errors together, the three that the choice of model goes by: rules alone, 359 of 1642 (22%; 20 to 24); rules with the logistic model, 1140 of 1642 (69%; 67 to 72); rules with the trees, 1247 of 1642 (76%; 74 to 78).

[To confirm: the bars. The design proposes that the whole desk catches at least 9 in 10 planted day, time and place errors on held-out venues and sends no more than 1 unchanged listing in 10 to a person. Travis has not set the bars. These rows are the check without a key, before the agent of part 3.]

A listing has 3 to 5 copies, one for each kind of mistake that applies to it. So a row of a listing with 5 is a little more likely to be a copy (5 in 6) than a row of a listing with 3 (3 in 4). A model can use that, though it is no evidence from the page. It is not corrected here.

An unchanged listing is taken as right. A real mistake among them counts as a false alarm when it is flagged, so the share of unchanged listings flagged overstates false alarms a little.

204 listings were over when their page was read (their last day was before the read's day); for 110 of them the link then led to another address of its site. They are not rows of this test, and no copy was made of them: the desk checks a listing when it is gathered, and the page of an event that is over is often gone or changed. A planted day error never moves a listing wholly before the day its page was read.

[To confirm: that listings which were over are left out of the test. Claude's call of 2026-12-16, made from the counts before any model was run. If the desk also has to judge listings that are over, this table understates how many unchanged listings it would send to a person.]

## What the pages show

Of the 759 build listings whose page was read, 555 were still on. A page drops the days that have passed, so only a day still to come when the page was read is looked for. 528 of them have a day to look for; the other 27 are runs that began before the read, with no day listed.

| The listing's next day on its page | Listings |
|---|---|
| words | 508 |
| digits | 2 |
| iso | 0 |
| in the page's data only | 1 |
| not found | 14 |
| page too short to say | 3 |

On 14 pages none of the days still to come was found: 3 too short to say, 4 shared with other listings, 5 that ended at another address of the site, and 6 none of these (a page can be of more than one kind).

## The logistic model's weights

Taught on every row, on scaled features. A weight above zero pushes a listing towards doubtful.

| Feature | Weight |
|---|---|
| schema_name | -2.67 |
| time_text | -1.64 |
| venue_name | -1.60 |
| price_schema | -1.27 |
| price_schema is missing | -1.19 |
| price_text is missing | -1.11 |
| time_schema is missing | -1.11 |
| end_day_text | -0.97 |
| venue_name is missing | -0.95 |
| title_words | -0.81 |
| price_text | -0.72 |
| ended_elsewhere | -0.68 |
| end_day_text is missing | -0.67 |
| time_mark is missing | +0.66 |
| schema_name is missing | -0.62 |
| schema_event | +0.62 |
| schema_hour_off is missing | +0.56 |
| day_schema is missing | -0.53 |
| by_calendar | +0.53 |
| thin | +0.46 |
| days_found_share | -0.41 |
| day_text | -0.36 |
| time_text is missing | -0.35 |
| time_any is missing | -0.35 |
| day_mark is missing | -0.30 |
| shared_by | +0.23 |
| days_any_share | -0.23 |
| day_text is missing | -0.21 |
| day_any is missing | -0.21 |
| days_coming | -0.19 |
| day_any | -0.19 |
| venue_town | -0.16 |
| title_head | -0.15 |
| day_mark | -0.14 |
| title_whole | -0.13 |
| chars | +0.12 |
| schema_hour_off | -0.11 |
| time_any | +0.09 |
| title_whole is missing | -0.08 |
| venue_street | +0.07 |
| day_schema | +0.05 |
| time_schema | -0.04 |
| time_mark | -0.04 |
| venue_street is missing | +0.04 |
| venue_town is missing | +0.03 |
| days_found_share is missing | -0.02 |
| days_any_share is missing | -0.02 |
