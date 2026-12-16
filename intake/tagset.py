"""Draws the tag set: the build listings that Travis labels, so that each way of tagging can be measured against him.

The rules (plan, Task 8). A listing is eligible when it is in the build set, its page was read, and it is not one
of the examples in the tag definitions. Ids are put in order before drawing. A hundred are drawn at random; then,
tag by tag from the rarest, listings the map's rules flag for that tag are added at random until the set holds 25
of them or there are no more. The form shows the set in a second shuffle. The record keeps, for each tag, how many
eligible listings the rules flagged, so that a later count can weight the top-ups.

The draw is made once, with a recorded seed, after the tag definitions are approved:

    python -m intake.tagset
"""
import hashlib
import json
import re
import sys

import numpy as np
import pandas as pd

import intake
from intake.guard import refuse_final
from intake.snapshot import load_listings
from intake.store import utc_stamp

TAGS = ["kid", "date", "solo", "groups", "teens", "learn", "both"]
IN_SUITS = {"kid": "kids", "date": "date", "solo": "solo", "groups": "groups", "teens": "teens"}
SEED = 20261216
APPROVED = re.compile(r"^\*\*Status: (approved by Travis on \d{4}-\d{2}-\d{2})", re.M)


def rule_flags(listings: pd.DataFrame) -> pd.DataFrame:
    """True or False for each rule-made tag, from the snapshot's own kids, suits, learn and part; one row an id."""
    suits = [set(s) if isinstance(s, (list, tuple, set)) else set() for s in listings["suits"]]
    ticked = lambda column: [v is True or v == 1 for v in listings[column]]
    flags = {tag: [word in s for s in suits] for tag, word in IN_SUITS.items()}
    flags["kid"] = [box or by_suits for box, by_suits in zip(ticked("kids"), flags["kid"])]
    flags["learn"] = ticked("learn")
    flags["both"] = [part == "both" for part in listings["part"]]
    return pd.DataFrame(flags, index=pd.Index(listings["id"].astype(str), name="id"), dtype=bool)[TAGS]


def in_order(ids) -> list[str]:
    """Ids as text in one fixed order: numbers by size, anything else after by length and letters."""
    return sorted({str(i) for i in ids}, key=lambda s: (len(s), s))


def draw_tag_set(listings: pd.DataFrame, reads: pd.DataFrame, seed: int = SEED, n_random: int = 100,
                 floor: int = 25, exclude=()) -> tuple[pd.DataFrame, dict]:
    """The tag set in form order (listing_id, drawn_as, form_order) and the record of the draw."""
    refuse_final(listings["id"], "draw_tag_set")
    flags = rule_flags(listings)
    read = set(reads.loc[reads["outcome"] == "read", "listing_id"].astype(str)) & set(flags.index)
    kept_out = {str(i) for i in exclude} & read
    eligible = in_order(read - kept_out)
    flagged = flags.loc[eligible].sum()

    rng = np.random.default_rng(seed)
    drawn = {str(i): "random" for i in rng.choice(eligible, size=min(n_random, len(eligible)), replace=False)}
    order = sorted(TAGS, key=lambda tag: (int(flagged[tag]), TAGS.index(tag)))          # the rarest first
    tags = {}
    for tag in order:
        have = int(flags.loc[list(drawn), tag].sum())
        pool = [i for i in eligible if flags.at[i, tag] and i not in drawn]
        take = min(max(floor - have, 0), len(pool))
        for i in rng.choice(pool, size=take, replace=False) if take else []:
            drawn[str(i)] = f"top-up:{tag}"
        tags[tag] = {"eligible_flagged": int(flagged[tag]), "topped_up": int(take)}

    ids = in_order(drawn)
    shuffled = [ids[i] for i in np.random.default_rng(seed).permutation(len(ids))]      # the second shuffle
    tag_set = pd.DataFrame({"listing_id": shuffled, "drawn_as": [drawn[i] for i in shuffled],
                            "form_order": range(1, len(shuffled) + 1)})
    in_set = flags.loc[ids].sum()
    for tag in TAGS:
        tags[tag]["in_set"] = int(in_set[tag])
    n_random_drawn = sum(kind == "random" for kind in drawn.values())
    record = {"seed": seed, "n_random": n_random, "floor": floor, "build": int(len(listings)), "read": len(read),
              "kept_out": len(kept_out), "eligible": len(eligible), "order": order, "tags": tags,
              "drawn": {"random": n_random_drawn, "top_up": len(drawn) - n_random_drawn, "all": len(drawn)},
              "ids_sha256": hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest(),
              "generator": "numpy.random.default_rng", "numpy": np.__version__}
    return tag_set, record


def main(argv=None) -> int:
    out = intake.DATA / "tag_set"
    if (out / "tag_set.csv").exists():
        print("The tag set is already drawn (data/tag_set/tag_set.csv). It is drawn once; nothing was changed.")
        return 2
    approved = APPROVED.search((intake.ROOT / "docs" / "tag-definitions.md").read_text(encoding="utf-8"))
    if not approved:
        print("The tag definitions are not approved yet (docs/tag-definitions.md). The tag set is drawn after that.")
        return 2
    if not (intake.DATA / "reads.csv").exists():
        print("There is no data/reads.csv yet: run python -m intake.read_summary after the reads.")
        return 2
    reads = pd.read_csv(intake.DATA / "reads.csv", dtype=str)
    examples = json.loads((out / "guide_examples.json").read_text(encoding="utf-8"))["listing_ids"]
    tag_set, record = draw_tag_set(load_listings(), reads, exclude=examples)
    record.update(drawn_at=utc_stamp(), definitions=approved.group(1))
    with open(out / "tag_set.csv", "x", encoding="utf-8", newline="") as f:
        tag_set.to_csv(f, index=False, lineterminator="\n")
    (out / "draw_record.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: record[key] for key in ("eligible", "kept_out", "drawn", "tags")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
