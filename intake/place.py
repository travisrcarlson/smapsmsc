# Copied from the SMAPS platform's gatherer: travisrcarlson/smaps-platform at 7340e7e,
# services/api/gatherer/smaps_gatherer/place.py: the one function that merge.py needs, dist. Below the marker
# line the lines are the platform's, unchanged; the rest of the platform's place.py is not copied.
import math


# --- the platform's file ---
def dist(a: float, b: float, c: float, d: float) -> float:
    """Metres between (a, b) and (c, d), latitude first, as version 13 measured them."""
    p = math.radians
    x = (p(d) - p(b)) * math.cos(p((a + c) / 2))
    y = p(c) - p(a)
    return 6371000 * math.hypot(x, y)
