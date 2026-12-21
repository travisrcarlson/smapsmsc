"""The code's own text: nothing in it that cannot be seen."""
import unicodedata

from intake import ROOT

UNSEEN = {"Zs", "Zl", "Zp", "Cf", "Cc", "Co", "Cn", "Cs"}       # spaces other than the plain one, controls, unassigned
PLACES = ("intake", "tests", "tools", "docs", "prompts")
KINDS = {".py", ".html", ".md", ".toml", ".txt"}


def source_files():
    yield from (p for p in ROOT.iterdir() if p.is_file() and p.suffix in KINDS)
    for place in PLACES:
        yield from (p for p in (ROOT / place).rglob("*") if p.is_file() and p.suffix in KINDS)


def test_source_files_hold_no_unseen_characters():
    """A no-break space typed raw into code looks like a space, and an editor can tidy it away. A character that
    cannot be seen is written as an escape, so that a rule that depends on it can be read."""
    files = list(source_files())
    assert len(files) > 25
    found = []
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            for ch in line:
                if ch not in " \t" and (unicodedata.category(ch) in UNSEEN or ord(ch) == 0xFFFD):
                    found.append(f"{path.relative_to(ROOT).as_posix()}:{number} U+{ord(ch):04X}")
    assert found == []
