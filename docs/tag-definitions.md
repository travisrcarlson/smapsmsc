# Tag definitions

**Status: approved by Travis on 2026-12-23, before the tag set was drawn.** He settled the seven open points in a short interview on 16 December 2026, one tag at a time, and each answer is noted under its tag. Claude read the seven definitions back to him that evening. On 23 December he approved them all, with one addition to Learn. From here on the text changes only with a dated note at the foot of this file.

These definitions tell the person who labels a listing, and the model that tags one, what each of the map's filter tags means. They start from Travis's words of 11 December 2026. He asked for a filter on who an event suits, "whether it's couples, teens, solo, groups, whatever, um, or kid friendly is particularly important", and for a search by "whether you're observing or interacting" ([the design](P7s%20Design.md), Intent). The wording below is Claude's.

## How a tag is answered

- Read the listing's own page. Answer from what the page says, not from what such events are usually like.
- Each tag is answered by itself: **yes**, **no** or **can't tell**. A listing can carry several tags, or none.
- **Can't tell** is always allowed. A wrong tag is worse than no tag: a wrong "kid friendly" can send a family to an adults' night.

## Where each tag is written

Each tag goes into the SMAPS platform's own field.

| Tag | Field | Value |
|---|---|---|
| Kid friendly | `kids`, and `suits` | true, and `kids` |
| Date night | `suits` | `date` |
| On your own | `suits` | `solo` |
| Groups | `suits` | `groups` |
| Teens | `suits` | `teens` |
| Watch, take part, or both | `part` | `watch`, `join` or `both` |
| Learn | `learn` | true |

## The examples

Each example is a listing of the build set, named by its title and its number. Claude picked them from their titles alone, before any page was read: each is checked against its page once the pages are read, and Travis can replace any of them. The listings named here are kept out of the tag set, so that the guide gives away none of the answers (`data/tag_set/guide_examples.json`).

## The tags

### Kid friendly

- **Counts:** the page says the event is for children or families, or gives a children's age ("4+", "6 t/m 12 jaar"). A page that says only that all ages are welcome counts when the event starts before 20:00.
- **Does not count:** a daytime start, a museum or a free event, where the page says nothing about children. A page that says only that all ages are welcome does not count when the event starts at 20:00 or later.
- **Examples:** counts: "Kooman's Poppentheater - Het Bakbeest (5+)" (listing 173), which gives a children's age. Does not count: "MUSIC! Move. Feel. Connect." (listing 131), a daytime exhibition whose title names no children.

Settled by Travis on 2026-12-16: a page that says "all ages welcome", and no more, counts only when the event starts before 20:00.

### Date night

- **Counts:** a couple-friendly event aimed at adults, at any hour: an evening, a matinee or an afternoon. Music, stage, film, or food and drink is at its centre.
- **Does not count:** an event for children, a course of several weeks, or a class or training session, whatever its hour.
- **Examples:** counts: "City of the Sun" (listing 424), a concert. Does not count: "Circuittraining dames" (listing 826), a training session.

Settled by Travis on 2026-12-16: a daytime event counts too, such as a matinee, a high tea or a tasting, and no hour is set. "Aimed at adults" does not mean that the page has to say 18+.

### On your own

- **Counts:** easy to go to alone: an exhibition, a talk, a workshop, a tour, a film, a concert or a stage show.
- **Does not count:** an event played in teams or made for a party of friends.
- **Examples:** counts: "Kunstlezing: Paul Signac" (listing 628), a talk. Does not count: "H&H Pubquiz" (listing 539), a quiz played in teams.

Settled by Travis on 2026-12-16: a concert and a stage show count.

### Groups

- **Counts:** made for coming with friends: a quiz, a party, a festival, a market, a team sport or a concert.
- **Does not count:** an event that each visitor follows alone, such as a talk, a guided tour or an exhibition, even where friends can go together.
- **Examples:** counts: "TOP 2000 QUIZ" (listing 692), a quiz. Does not count: "Rondleiding Eerste Kamer" (listing 394), a guided tour.

Settled by Travis on 2026-12-16: a concert counts. A concert can so carry both tags, on your own and groups.

### Teens

- **Counts:** suits ages 13 to 17. The page says so, or the event is open to all ages and nothing bars under-18s.
- **Does not count:** an event with an 18+ line, or one that starts at 22:00 or later.
- **Examples:** counts: "Skate by the sea" (listing 57), a daytime skating event. Does not count: "Paardcafé: Peach Club" (listing 480), a club night that starts at 23:30.

Settled by Travis on 2026-12-16: ages 13 to 17, and a start counts as late from 22:00, as in the map's rule today.

### Watch, take part, or both

- **Counts:** watch, when the visitor is the audience. Take part, when the visitor does the thing. Both, when the page offers both. A sing-along and a guided tour are each tagged both.
- **Does not count:** as taking part: clapping, or asking a question after a talk.
- **Examples:** watch: "Het Nationale Theater - Mefisto" (listing 493), a play. Take part: "Traditionele tegel schilderworkshop" (listing 99), a workshop where the visitor paints. Both: "Winterprogramma in de glazen kas van Den Haag Centraal" (listing 447), a programme with things to see and things to do.

Settled by Travis on 2026-12-16: a sing-along and a guided tour are each tagged both. The map's rule today counts a tour as taking part, so the two will differ there.

### Learn

- **Counts:** it teaches something: a workshop, a course, a class, a lecture, a talk or a guided tour. An expo or exhibition with displays on a subject counts too, such as a museum, science, history or art exhibition.
- **Does not count:** an event a visitor can learn from in passing, such as a film, a concert or a show, or a market or fair where the stalls are there to sell.
- **Examples:** counts: "Workshop Delpher" (listing 634), a workshop, and "Rondleiding Tweede Kamer met ProDemos" (listing 115), a guided tour. Does not count: "Het Nationale Theater - Mefisto" (listing 493), a play.

Settled by Travis on 2026-12-16: a guided tour counts as learning. Claude's draft had left it out. Added by Travis on 2026-12-23: "in Learn, you can also put expos where there are displays on different things too". Claude reads that as any expo or exhibition with displays, art included.

### Can't tell

The page does not say enough to choose. It is always allowed, for any tag.

- **Examples:** "Firmament" (listing 793) and "Wonderdagen" (listing 530) have titles that say little by themselves. The page decides, and where it says no more, the answer is can't tell.

## Changes after approval

None.
