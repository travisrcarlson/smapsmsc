"""Loads the dated snapshot of the Hague region: listings, listed days, links, venues and sources.

The snapshot is a set of CSV files exported once from the SMAPS database (see tools/export_snapshot.py). The
loaders here return the build set only; the forty final-test listings sit in data/final_test/ and are never
returned. Each cleaning step is a small documented function, as in the capstone's first project.
"""
import json
import re
from pathlib import Path

import pandas as pd

from intake import DATA
from intake.guard import build_only

TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DAY_COLUMNS = {"listings": ["starts_on", "ends_on", "last_listed_day"], "occurrences": ["day"]}
TIME_COLUMNS = ["start_time", "end_time"]


def clean_text(value) -> str | None:
    """Collapses runs of spaces and line breaks to one space; an empty value becomes missing (None)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def parse_day(value) -> pd.Timestamp:
    """A day written as YYYY-MM-DD becomes a date; anything else, or nothing, becomes missing (NaT)."""
    text = clean_text(value)
    if text is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return pd.NaT
    return pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")


def parse_time(value) -> str | None:
    """A time of day written as HH:MM is kept as text; anything else becomes missing (None)."""
    text = clean_text(value)
    return text if text is not None and TIME.match(text) else None


def split_suits(value) -> list[str]:
    """The platform's 'who it suits' field, stored as a JSON list in text, becomes a list of tags."""
    text = clean_text(value)
    if text is None:
        return []
    try:
        tags = json.loads(text)
    except json.JSONDecodeError:
        return []
    return [str(t) for t in tags] if isinstance(tags, list) else []


def to_flag(value) -> bool:
    """The platform's 0 or 1 becomes False or True; missing counts as False."""
    return clean_text(value) in ("1", "1.0", "True", "true")


def to_number(value) -> float:
    """A number in text becomes a number; missing or unreadable becomes NaN."""
    text = clean_text(value)
    try:
        return float(text) if text is not None else float("nan")
    except ValueError:
        return float("nan")


def snapshot_dir(day: str | None = None, root: Path | None = None) -> Path:
    """The folder of one snapshot; without a day, the latest one."""
    base = Path(root or DATA) / "snapshot"
    if day is None:
        days = sorted(p.name for p in base.iterdir() if p.is_dir())
        if not days:
            raise FileNotFoundError(f"no snapshot under {base}")
        day = days[-1]
    return base / day


def _read(name: str, day: str | None, root: Path | None) -> pd.DataFrame:
    path = snapshot_dir(day, root) / name
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return frame.astype(object)


def _clean(frame: pd.DataFrame, days=(), times=(), flags=(), numbers=(), lists=(), ids=()) -> pd.DataFrame:
    special = set(days) | set(times) | set(flags) | set(numbers) | set(lists) | set(ids)
    out = {}
    for col in frame.columns:
        values = frame[col].tolist()
        if col in ids:
            out[col] = pd.Series([str(v) for v in values], dtype=object)
        elif col in days:
            out[col] = pd.Series([parse_day(v) for v in values], dtype="datetime64[ns]")
        elif col in times:
            out[col] = pd.Series([parse_time(v) for v in values], dtype=object)
        elif col in flags:
            out[col] = pd.Series([to_flag(v) for v in values], dtype=object)
        elif col in numbers:
            out[col] = pd.Series([to_number(v) for v in values], dtype=float)
        elif col in lists:
            out[col] = pd.Series([split_suits(v) for v in values], dtype=object)
        elif col not in special:
            out[col] = pd.Series([clean_text(v) for v in values], dtype=object)
    return pd.DataFrame(out, columns=list(frame.columns))


def load_listings(day: str | None = None, root: Path | None = None) -> pd.DataFrame:
    """The build set's listings, one row a listing, cleaned."""
    frame = _clean(_read("listings.csv", day, root), days=DAY_COLUMNS["listings"], times=TIME_COLUMNS,
                   flags=["learn", "kids"], numbers=["price_min", "price_max", "days_total"], lists=["suits"],
                   ids=["id", "venue_id"])
    return build_only(frame, "id", "load_listings")


def load_occurrences(day: str | None = None, root: Path | None = None) -> pd.DataFrame:
    """The build set's listed days, one row a listing and day."""
    frame = _clean(_read("occurrences.csv", day, root), days=DAY_COLUMNS["occurrences"], times=TIME_COLUMNS,
                   ids=["listing_id"])
    return build_only(frame, "listing_id", "load_occurrences")


def load_links(day: str | None = None, root: Path | None = None) -> pd.DataFrame:
    """The build set's links: which page each listing was gathered from."""
    frame = _clean(_read("links.csv", day, root), ids=["listing_id", "source_id", "url"])
    return build_only(frame, "listing_id", "load_links")


def load_venues(day: str | None = None, root: Path | None = None) -> pd.DataFrame:
    """Every venue of the region."""
    return _clean(_read("venues.csv", day, root), numbers=["lat", "lon", "capacity"], ids=["id"])


def load_sources(day: str | None = None, root: Path | None = None) -> pd.DataFrame:
    """Every source of the region: its name, address, kind and reader."""
    return _clean(_read("sources.csv", day, root), ids=["id"])


def snapshot_meta(day: str | None = None, root: Path | None = None) -> dict:
    """What the snapshot recorded about itself: day, time, counts, control totals and file checksums."""
    return json.loads((snapshot_dir(day, root) / "meta.json").read_text(encoding="utf-8"))
