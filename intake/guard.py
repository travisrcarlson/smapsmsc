"""Shuts the final-test listings out of every build step.

The final test is run once, on forty listings, after the code is frozen. Until then no build step may load one of
their rows, pages or answers: every loader, the tag draw and the label form pass their ids through refuse_final.
Two collectors may handle the forty before the freeze, and only to write: the readers with --final-test (pages
into the sealed folder under data/pages_final/) and forms.make_check_form (rows into Travis's check form).
Neither returns a row to its caller or prints one.

The first forty were the listings of the accuracy draw of 15 December 2026. Amendment 2 of the design retired
them and had a second forty drawn from a new gathering (intake/final_set.py). data/final_test/ids.json names the
forty in place under "ids" and the forty retired under "retired", and both stay shut out.
"""
import json
import subprocess
from collections.abc import Iterable
from pathlib import Path

import intake

IDS_FILE = Path("final_test") / "ids.json"
UNLOCK_FILE = Path("final_test") / "unlock.json"


class FinalTestLocked(RuntimeError):
    """A build step was handed a final-test listing, or the sealed store was opened before the freeze."""


def _load_ids(root: Path | None = None) -> frozenset[str]:
    """The ids no build step may load: the forty in place and, once a second forty is drawn, the forty retired."""
    path = Path(root or intake.DATA) / IDS_FILE
    if not path.exists():
        return frozenset()
    data = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(str(i) for i in (*data["ids"], *data.get("retired", ())))


FINAL_IDS: frozenset[str] = _load_ids()


def refuse_final(ids: Iterable, step: str) -> None:
    """Raises if any of the ids is a final-test listing; the message names the step and the number, never a row."""
    hit = FINAL_IDS.intersection(str(i) for i in ids)
    if hit:
        raise FinalTestLocked(f"{step}: {len(hit)} of the final-test listings reached a build step")


def build_only(frame, id_col: str, step: str):
    """Returns the frame unchanged once none of its ids is a final-test listing."""
    refuse_final(frame[id_col], step)
    return frame


def _head_commit() -> str | None:
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=intake.ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def final_test_open(root: Path | None = None, commit: str | None = "HEAD") -> bool:
    """True only when the unlock file names the commit the code is at. Part 5 writes that file at the freeze."""
    path = Path(root or intake.DATA) / UNLOCK_FILE
    if not path.exists():
        return False
    now = _head_commit() if commit == "HEAD" else commit
    return bool(now) and json.loads(path.read_text(encoding="utf-8")).get("commit") == now
