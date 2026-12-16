"""The tag definitions: every tag and field is there, and each example is a real build listing kept out of the draw."""
import json
import re

import pytest

pytest.importorskip("pandas", reason="needs the pinned packages (Python 3.12 or later)")

from intake import DATA, ROOT, guard  # noqa: E402
from intake.snapshot import load_listings  # noqa: E402

GUIDE = ROOT / "docs" / "tag-definitions.md"
EXAMPLES = DATA / "tag_set" / "guide_examples.json"
QUOTED = re.compile(r'"([^"\n]+)" \(listing (\d+)\)')


def guide_examples() -> dict[str, str]:
    return {listing: title for title, listing in QUOTED.findall(GUIDE.read_text(encoding="utf-8"))}


def test_the_definitions_name_every_tag_and_field():
    text = GUIDE.read_text(encoding="utf-8")
    for heading in ("### Kid friendly", "### Date night", "### On your own", "### Groups", "### Teens",
                    "### Watch, take part, or both", "### Learn", "### Can't tell"):
        assert heading in text, heading
    for field in ("`kids`", "`suits`", "`part`", "`learn`", "`date`", "`solo`", "`groups`", "`teens`", "`watch`",
                  "`join`", "`both`"):
        assert field in text, field
    assert text.count("**Counts:**") == 7 and text.count("**Does not count:**") == 7


def test_every_tag_has_two_examples():
    text = GUIDE.read_text(encoding="utf-8")
    sections = re.split(r"^### ", text, flags=re.M)[1:]
    assert len(sections) == 8
    for section in sections:
        assert len(QUOTED.findall(section)) >= 2, section.splitlines()[0]


def test_every_example_is_a_build_listing_with_that_title():
    examples = guide_examples()
    titles = load_listings().set_index("id")["title"].to_dict()        # the build set only: the guard has run
    guard.refuse_final(examples, "tag definitions")
    for listing, title in examples.items():
        assert titles.get(listing) == title, listing


def test_the_examples_file_lists_the_guides_examples():
    kept_out = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    assert sorted(kept_out["listing_ids"], key=int) == sorted(guide_examples(), key=int)
    assert len(kept_out["listing_ids"]) == len(set(kept_out["listing_ids"])) >= 14


def test_the_draft_says_it_is_not_approved_until_it_is():
    text = GUIDE.read_text(encoding="utf-8")
    approved = re.search(r"^\*\*Status: approved by Travis on \d{4}-\d{2}-\d{2}", text, flags=re.M)
    assert approved or ("Not approved" in text and "[To confirm:" in text)
