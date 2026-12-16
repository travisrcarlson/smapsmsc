# Tag definitions

**Status: Claude's draft of 2026-12-16. Not approved.** Travis changes and approves each definition in a short interview, one tag at a time, before the tag set is drawn. After that, the text changes only with a dated note at the foot of this file.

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

- **Counts:** the page says the event is for children or families, or gives a children's age ("4+", "6 t/m 12 jaar").
- **Does not count:** a daytime start, a museum or a free event, where the page says nothing about children.
- **Examples:** counts: "Kooman's Poppentheater - Het Bakbeest (5+)" (listing 173), which gives a children's age. Does not count: "MUSIC! Move. Feel. Connect." (listing 131), a daytime exhibition whose title names no children.

[To confirm: whether a page that says "all ages welcome", and no more, counts.]

### Date night

- **Counts:** an evening out for two adults. It starts at 18:00 or later, with music, stage, film, or food and drink at its centre.
- **Does not count:** an event for children, a course of several weeks, or a class or training session, whatever its hour.
- **Examples:** counts: "City of the Sun" (listing 424), a concert that starts at 19:30. Does not count: "Circuittraining dames" (listing 826), which starts at 18:30 but is a training session.

[To confirm: Travis's word was "couples". Whether 18:00 is the right hour, and whether a daytime event for two, such as a high tea or a matinee, counts.]

### On your own

- **Counts:** easy to go to alone: an exhibition, a talk, a workshop, a tour, a film.
- **Does not count:** an event played in teams or made for a party of friends.
- **Examples:** counts: "Kunstlezing: Paul Signac" (listing 628), a talk. Does not count: "H&H Pubquiz" (listing 539), a quiz played in teams.

[To confirm: whether a concert or a stage show counts.]

### Groups

- **Counts:** made for coming with friends: a quiz, a party, a festival, a market, a team sport.
- **Does not count:** an event that each visitor follows alone, such as a talk, a guided tour or an exhibition, even where friends can go together.
- **Examples:** counts: "TOP 2000 QUIZ" (listing 692), a quiz. Does not count: "Rondleiding Eerste Kamer" (listing 394), a guided tour.

[To confirm: whether a concert counts.]

### Teens

- **Counts:** suits ages 13 to 17. The page says so, or the event is open to all ages and nothing bars under-18s.
- **Does not count:** an event with an 18+ line or a late-night start.
- **Examples:** counts: "Skate by the sea" (listing 57), a daytime skating event. Does not count: "Paardcafé: Peach Club" (listing 480), a club night that starts at 23:30.

[To confirm: the ages, and the hour from which a start is late-night. The map's rule today uses 22:00.]

### Watch, take part, or both

- **Counts:** watch, when the visitor is the audience. Take part, when the visitor does the thing. Both, when the page offers both.
- **Does not count:** as taking part: clapping, or asking a question after a talk.
- **Examples:** watch: "Het Nationale Theater - Mefisto" (listing 493), a play. Take part: "Traditionele tegel schilderworkshop" (listing 99), a workshop where the visitor paints. Both: "Winterprogramma in de glazen kas van Den Haag Centraal" (listing 447), a programme with things to see and things to do.

[To confirm: where a sing-along and a guided tour fall. The map's rule today counts a tour as taking part.]

### Learn

- **Counts:** it teaches something: a workshop, a course, a class, a lecture or a talk.
- **Does not count:** an event a visitor can learn from in passing, such as an exhibition, a film or a show.
- **Examples:** counts: "Workshop Delpher" (listing 634), a workshop. Does not count: "Rondleiding Tweede Kamer met ProDemos" (listing 115), a guided tour.

[To confirm: whether a guided tour counts as learning.]

### Can't tell

The page does not say enough to choose. It is always allowed, for any tag.

- **Examples:** "Firmament" (listing 793) and "Wonderdagen" (listing 530) have titles that say little by themselves. The page decides, and where it says no more, the answer is can't tell.

## Changes after approval

None. The text is not approved yet.
