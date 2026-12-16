"""The polite fetcher is the SMAPS platform's own file, copied unchanged under a header."""
import hashlib

from intake import ROOT

PLATFORM_SHA256 = "87a16b1fec801c1036c84b96ad755e2a170fb1d621ea0c131af7fde7e8079829"   # fetch.py at 7340e7e
MARKER = "# --- the platform's file ---\n"


def test_fetch_copy_matches_the_platform():
    text = (ROOT / "intake" / "fetch.py").read_bytes().decode("utf-8")
    header, marker, body = text.partition(MARKER)
    assert marker and "smaps-platform at 7340e7e" in header
    assert hashlib.sha256(body.encode("utf-8")).hexdigest() == PLATFORM_SHA256


def test_the_manners_are_the_platforms():
    from intake import fetch
    assert fetch.UA == "smaps-research-pilot/0.1 (+https://smaps-api.travisrcarlson.workers.dev/#pilot)"
    assert (fetch.GAP, fetch.MAX_REQ, fetch.SLOW_OVER, fetch.MAX_BYTES, fetch.TIMEOUT) == (1.5, 32, 20, 3_000_000, 30)
