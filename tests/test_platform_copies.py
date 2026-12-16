"""The rule for the same event from two sources is the SMAPS platform's own, copied unchanged under a header."""
import hashlib

from intake import ROOT, match, merge, place

MARKER = "# --- the platform's file ---\n"
MERGE_SHA256 = "d979745008132481067836d5473857025a5d30dc166608718dd9956f60bb9428"     # merge.py at 7340e7e
DIST_SHA256 = "f65a918e97a4caf5a64afed8e813b881ebdc233e61bf77a73f5af346d542f3f3"      # dist() in place.py at 7340e7e


def _below_the_marker(name: str) -> tuple[str, str]:
    header, marker, body = (ROOT / "intake" / name).read_bytes().decode("utf-8").partition(MARKER)
    assert marker, name
    return header, body


def test_merge_copy_matches_the_platform():
    header, body = _below_the_marker("merge.py")
    assert "smaps-platform at 7340e7e" in header and "smaps_gatherer/merge.py" in header
    assert hashlib.sha256(body.encode("utf-8")).hexdigest() == MERGE_SHA256
    assert (merge.SAME_EVENT_M, merge.SIMILAR) == (250, 0.75)


def test_the_distance_is_the_platforms():
    header, body = _below_the_marker("place.py")
    assert "smaps-platform at 7340e7e" in header and "smaps_gatherer/place.py" in header
    assert hashlib.sha256(body.encode("utf-8")).hexdigest() == DIST_SHA256


def test_dist_matches_the_platforms_examples():
    spui = (52.0777, 4.3142)
    assert place.dist(*spui, *spui) == 0.0
    assert round(place.dist(*spui, 52.0790, 4.3170), 3) == 239.812          # the platform's own answers at 7340e7e
    assert round(place.dist(52.0705, 4.3007, 52.1100, 4.2800), 3) == 4614.268


def test_the_finders_plain_form_is_the_platforms():
    for text in ("  Café  Müller—Live! ", "Ça va? 100%", "Kerstconcert: 'Messiah' (Händel)", "", None,
                 "ÅRHUS/2026 – dag 1"):
        assert match.norm(text) == merge.norm(text), text


def test_the_platforms_rule_for_similar_titles():
    assert merge.similar("Kerstconcert in de Grote Kerk", "Kerstconcert")         # one title inside the other
    assert merge.similar("Kerstconcert Residentie Orkest", "Kerstconcert Residentieorkest")
    assert not merge.similar("Kerstconcert", "Nieuwjaarsconcert") and not merge.similar("", "Kerstconcert")
    assert merge.overlap("2026-12-19", "2026-12-21", "2026-12-21", "2026-12-21")
    assert not merge.overlap("2026-12-19", "2026-12-20", "2026-12-21", "2026-12-21")
