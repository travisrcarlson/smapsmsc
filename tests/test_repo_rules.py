"""The repository's own rules: saved pages and generated forms are never committed."""
import subprocess

import pytest

from intake import ROOT


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


@pytest.fixture(autouse=True)
def _needs_a_git_checkout():
    if _git("rev-parse", "--is-inside-work-tree").returncode != 0:
        pytest.skip("not a git checkout (a zip copy has no .git folder)")


def test_gitignore_covers_pages_and_forms():
    for path in ("data/pages/x.json", "data/pages_final/x.json", "data/forms/x.html", ".env"):
        assert _git("check-ignore", "-q", path).returncode == 0, path


def test_no_tracked_file_in_ignored_folders():
    assert _git("ls-files", "data/pages", "data/pages_final", "data/forms").stdout.strip() == ""


def test_line_endings_are_the_same_on_every_computer():
    """Checksums of fetch.py and of the snapshot's files are recorded, so git may not rewrite their line ends."""
    for path, attribute, want in (("intake/fetch.py", "eol", "lf"), ("intake/form_template.html", "eol", "lf"),
                                  ("docs/tag-definitions.md", "eol", "lf"),
                                  ("data/snapshot/2026-12-16/listings.csv", "text", "unset"),
                                  ("data/final_test/links.csv", "text", "unset")):
        answer = _git("check-attr", attribute, "--", path).stdout.strip()
        assert answer.endswith(f"{attribute}: {want}"), answer


def test_gitignore_covers_local_outputs():
    """Tables made on Travis's computer wait in data/local/ until they are brought into the repository."""
    assert _git("check-ignore", "-q", "data/local/evidence/2026-12-16/evidence.csv").returncode == 0
    assert _git("check-ignore", "-q", "data/evidence/2026-12-16/evidence.csv").returncode != 0
