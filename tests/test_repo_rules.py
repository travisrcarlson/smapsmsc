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
