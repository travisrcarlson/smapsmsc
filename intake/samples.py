"""The samples of part 4a: the rows that each batch of the agent runs, drawn once, by seed, before any run.

    python -m intake.samples            # makes the one draw (data/samples/part4a.json) and prints counts only

- `real`: every doubtful listing as it is.
- `t1`: planted copies that the gate of rules and model sends on, by kind (T1_COPIES).
- `wayb`: rows that the gate passes, unchanged listings and planted copies (WAY_B). They show what the agent would
  do on the listings that it does not see today.
- `again` has no draw of its own: it is `real` once more.

The four listings of the two trials are in neither `t1` nor `wayb`, since the agent was mended with them in view.
The file is committed before any run, and its checksum stands in this module: a file with another checksum is
refused, so a sample cannot be drawn again once results are seen.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import intake
from intake.guard import _head_commit, refuse_final

SEED = 20261222
MENDED_ON = ("0", "6", "37", "65")          # the listings of the trials of 2026-12-21
T1_COPIES = {"day": 50, "hour": 50, "venue": 50, "title": 25, "price": 25}
WAY_B = {"unchanged": 60, "day": 10, "hour": 10, "venue": 20}
SAMPLES_FILE = intake.DATA / "samples" / "part4a.json"
SAMPLES_SHA256 = "dbaf4505c7c1a34a9a0db5655f7d207eb19bb2448d9a1b42126630ff8d4d2b8d"   # of SAMPLES_FILE


def _number(listing_id: str) -> tuple:
    return len(listing_id), listing_id


def draw_samples(scores: pd.DataFrame, doubtful: pd.DataFrame, seed: int = SEED) -> dict:
    """The rows of each batch as [listing_id, kind], with the seed, the number each group was drawn from and the
    commit. Takes the held-out scores (every row of the test) and the rows that the gate sends on."""
    refuse_final(scores["listing_id"], "draw_samples")
    refuse_final(doubtful["listing_id"], "draw_samples")
    sent_on = {(str(i), kind) for i, kind in zip(doubtful["listing_id"], doubtful["kind"])}
    every = {(str(i), kind) for i, kind in zip(scores["listing_id"], scores["kind"])}
    rng = np.random.default_rng(seed)
    drawn = {"seed": seed, "commit": _head_commit(), "drawn_from": {"t1": {}, "wayb": {}},
             "real": [[i, "unchanged"] for i in sorted((i for i, kind in sent_on if kind == "unchanged"), key=_number)],
             "t1": [], "wayb": []}
    for batch, sizes, rows in (("t1", T1_COPIES, sent_on), ("wayb", WAY_B, every - sent_on)):
        for kind, size in sizes.items():
            ids = sorted((i for i, k in rows if k == kind and i not in MENDED_ON), key=_number)
            picked = rng.choice(len(ids), size=min(size, len(ids)), replace=False) if ids else []
            drawn["drawn_from"][batch][kind] = len(ids)
            drawn[batch] += [[ids[n], kind] for n in sorted(int(n) for n in picked)]
    return drawn


def write_samples(samples: dict, path: Path) -> str:
    """Writes the draw and returns the file's sha256. A file that is there already is never written over."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(samples, indent=1) + "\n").encode("utf-8")
    with open(path, "xb") as file:
        file.write(data)
    return hashlib.sha256(data).hexdigest()


def load_samples(path: Path | None = None) -> dict:
    """The committed draw. A file whose checksum is not the one in this module is refused."""
    data = Path(path or SAMPLES_FILE).read_bytes()
    if hashlib.sha256(data).hexdigest() != SAMPLES_SHA256:
        raise ValueError("the samples file does not have the checksum in intake/samples.py")
    return json.loads(data)


def rows_of(samples: dict, batch: str, doubtful: pd.DataFrame) -> pd.DataFrame:
    """A batch's rows (listing_id, kind, why). `again` gives the rows of `real`; a row of `wayb` has no reason."""
    why_of = {(str(r["listing_id"]), r["kind"]): r["why"] for r in doubtful.to_dict("records")}
    rows = []
    for listing_id, kind in samples["real" if batch == "again" else batch]:
        why = why_of.get((str(listing_id), kind))
        if (why is None) != (batch == "wayb"):
            raise ValueError(f"rows_of: a row of {batch} is {'not ' if why is None else ''}doubtful by the tables in use")
        rows.append({"listing_id": str(listing_id), "kind": kind, "why": why or ""})
    return pd.DataFrame(rows, columns=["listing_id", "kind", "why"])


def main(argv=None) -> int:
    from intake.agent_run import tables
    from intake.cases import doubtful
    ap = argparse.ArgumentParser(description="Make the one draw of part 4a's samples.")
    ap.add_argument("--out", type=Path, default=SAMPLES_FILE)
    a = ap.parse_args(argv)
    if a.out.exists():
        print("The samples are drawn already, and a second draw is refused.")
        return 1
    scores, rules, planted_rules, kept, _ = tables()
    drawn = draw_samples(scores, doubtful(scores, rules, planted_rules, kept))
    digest = write_samples(drawn, a.out)
    print(json.dumps({"rows": {name: len(drawn[name]) for name in ("real", "t1", "wayb")},
                      "drawn_from": drawn["drawn_from"], "seed": drawn["seed"], "sha256": digest}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
