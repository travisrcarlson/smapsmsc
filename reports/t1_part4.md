# T1, part 4: the whole check, and the agent on every listing

Runs: `real` 54 of 54, `t1` 200 of 200, `wayb` 100 of 100, `again` 54 of 54. A row that was not run is in no share. In brackets: the 95% interval.

## The bars

Set before the runs. The first was known then to be out of reach: the gate sends on 1247 of 1642 (76%; 74 to 78) of the planted day, hour and venue errors, and the agent sees no others.

| Bar | Asked | Measured | |
|---|---|---|---|
| Planted day, hour and venue errors caught | at least 90% | 70.8% | **not met** |
| Unchanged listings sent to a person | at most 10% | 5.1% | **met** |

## Way A: the desk as built

| Planted error | The gate sends on | The agent catches of those sampled | The whole desk catches | The agent passes | Changed wrongly |
|---|---|---|---|---|---|
| day | 453 of 554 (82%; 78 to 85) | 43 of 50 (86%; 74 to 93) | 70% (60 to 76) | 2 of 50 (4%; 1 to 13) | 5 of 50 (10%; 4 to 21) |
| hour | 432 of 533 (81%; 78 to 84) | 50 of 50 (100%; 93 to 100) | 81% (75 to 81) | 0 of 50 (0%; 0 to 7) | 0 of 50 (0%; 0 to 7) |
| venue | 362 of 555 (65%; 61 to 69) | 47 of 50 (94%; 84 to 98) | 61% (55 to 64) | 3 of 50 (6%; 2 to 16) | 0 of 50 (0%; 0 to 7) |
| title | 519 of 555 (94%; 91 to 95) | 25 of 25 (100%; 87 to 100) | 94% (81 to 94) | 0 of 25 (0%; 0 to 13) | 0 of 25 (0%; 0 to 13) |
| price | 185 of 237 (78%; 72 to 83) | 19 of 25 (76%; 57 to 88) | 59% (44 to 69) | 1 of 25 (4%; 1 to 20) | 5 of 25 (20%; 9 to 39) |
| day, hour and venue | 1247 of 1642 (76%; 74 to 78) | 93% (89 to 98) | 71% (67 to 74) | | |

Caught is held or mended. The gate's stage was counted on every copy, so the whole desk's interval is the agent's alone. Day, hour and venue together are weighted by the number of copies of each kind that the gate sends on.

Of the agent's fixes on copies, 81 of 91 (89%; 81 to 94) restore the true value.

| Sampled copies | held | mended | passed by the agent | changed wrongly | not run |
|---|---|---|---|---|---|
| day | 17 | 26 | 2 | 5 | 0 |
| hour | 8 | 42 | 0 | 0 | 0 |
| venue | 47 | 0 | 3 | 0 | 0 |
| title | 25 | 0 | 0 | 0 | 0 |
| price | 6 | 13 | 1 | 5 | 0 |

| Listings as they are | passed at the gate | held | passed by the agent | changed | not run |
|---|---|---|---|---|---|
| 555 whose page was read and that were still on | 501 | 28 | 15 | 11 | 0 |

Sent to a person in every hundred listings: 9.7 before the agent, 5.1 after it. An unchanged listing is taken as right, so a hold on a listing with a real mistake counts here as one that was not needed.

## Way B: the agent on every listing

| | Way A | Way B |
|---|---|---|
| Day errors caught | 70% (60 to 76) | 87% (78 to 96) |
| Hour errors caught | 81% (75 to 81) | 96% (90 to 100) |
| Venue errors caught | 61% (55 to 64) | 96% (90 to 100) |
| Day, hour and venue errors caught | 71% (67 to 74) | 93% (89 to 97) |
| Unchanged listings held | 5.1% | 29% (19 to 39) |
| Unchanged listings changed | 2.0% | 34% (23 to 44) |
| Agent runs in every hundred listings | 9.7 | 100.0 |
| Counted cost of every hundred listings | USD 0.0204 | USD 0.2434 |

In every hundred listings the gate saves 90.3 runs, USD 0.2230 as counted. Way B is put together by weights from two samples, and title and price errors that the gate missed were not sampled for it.

A change to an unchanged listing is not always a wrong one. Of the changes to listings as they are, 2 of 11 in `real` and 18 of 21 in `wayb` gave a price where the map has none.

## The same listings twice

54 doubtful listings were run twice with nothing changed in between. Same verdict: 47 of 54 (87%; 76 to 94). Same verdict, field and value: 46 of 54 (85%; 73 to 92).

## Counted apart

| | real | t1 | wayb | again |
|---|---|---|---|---|
| Runs at the limit of model calls | 0 of 54 | 1 of 200 | 2 of 100 | 0 of 54 |
| Fallbacks | 0 of 54 | 1 of 200 | 0 of 100 | 0 of 54 |
| Passes not supported by quotes | 0 of 15 | 0 of 6 | 0 of 24 | 0 of 15 |

- Copies of listings whose own day is not on the page: held 4.
- Copies on a page where no fix is accepted: held 4.
- Price copies, the listing's own price found on its page: held 5, mended 13, passed by the agent 1, changed wrongly 5.
- Price copies, the listing's own price not found: held 1.
- The trials' three listings: 6 held, 37 held, 65 held.

Rows of one venue are not independent of each other, so the intervals are somewhat too narrow. The agent was mended after a first trial with four listings in view; they are in no sample of copies, and three of them are among the doubtful listings as they are.
