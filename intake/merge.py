# Copied from the SMAPS platform's gatherer: travisrcarlson/smaps-platform at 7340e7e,
# services/api/gatherer/smaps_gatherer/merge.py. Below the marker line the file is the platform's, unchanged.
# The desk uses its rule for the same event from two sources (norm, similar, overlap, SAME_EVENT_M, SIMILAR);
# match_held is the gatherer's and is not called here.
# --- the platform's file ---
"""The same event from two sources, or met again (design sections 5.1 and 5.4).

A listing already held is recognised by its source link first; then by version 13's rule: the same venue (within
250 metres), overlapping days, and similar titles (a ratio of 0.75, or one title inside the other at 8 letters or
more). An address that several listings share (an events page whose entries have no pages of their own) does not
decide alone: there the held listing must also have a similar title.
"""
import difflib
import re
import unicodedata

from .place import dist

SAME_EVENT_M = 250               # version 13's distance for the same event from two sources
SIMILAR = 0.75                   # version 13's title ratio


def norm(s: str | None) -> str:
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', s)).strip()


def similar(a: str, b: str) -> bool:
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if len(a) >= 8 and len(b) >= 8 and (a in b or b in a):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= SIMILAR


def overlap(a0: str, a1: str, b0: str, b1: str) -> bool:
    return a0 <= b1 and b0 <= a1


def _url(u: str) -> str:
    return u.rstrip('/')


def match_held(listing: dict, lat_lon: tuple[float, float] | None, held: list[dict],
               venue_at: dict[int, tuple[float, float]], shared_urls: set[str] | frozenset = frozenset()) -> int | None:
    """The held listing this one is (a PlanListing id), or None. `shared_urls`: addresses more than one listing of
    the same batch carries."""
    url = _url(listing['url'])
    by_url = [h for h in held if url in {_url(u) for u in h['urls']}]
    if len(by_url) == 1 and url not in {_url(u) for u in shared_urls}:
        return by_url[0]['id']
    same = [h for h in by_url if similar(listing['title'], h['title'])]
    if same:
        return same[0]['id']
    if lat_lon is None:
        return None
    best = None
    for h in held:
        at = venue_at.get(h['venue'])
        if at is None:
            continue
        d = dist(lat_lon[0], lat_lon[1], at[0], at[1])
        if d > SAME_EVENT_M or not overlap(listing['start'], listing['end'], h['start'], h['end']):
            continue
        if similar(listing['title'], h['title']) and (best is None or d < best[0]):
            best = (d, h['id'])
    return best[1] if best else None
