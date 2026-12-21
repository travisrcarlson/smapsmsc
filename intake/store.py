"""The page store: one saved page a link, on Travis's computer, never committed.

A page is written once, as a JSON record of its text, head fields and schema.org blocks, with its HTML gzipped in
a file beside the record. Email addresses and phone numbers are masked first, in both. Nothing is ever overwritten
or deleted: a second read of an address writes new files beside the first. Every attempt goes into an append-only
log, and reading resumes from that log.

The store of the forty final-test listings is sealed: pages can be written to it, but none can be opened before
the freeze (see intake/guard.py). The first forty's pages are in pages_final/ itself; the second forty's, read
on the day of their draw, are in pages_final/second/ (sealed_root).
"""
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import intake
from intake.guard import IDS_FILE, FinalTestLocked, final_test_open
from intake.pagetext import mask_html, page_record

KEEP_HTML = True      # Travis, 2026-12-16: "yes please keep the html". False keeps the text alone
FINAL = ("read", "unreadable", "gone", "blocked", "robots", "moved", "not_html")   # outcomes that end an address
MAX_ERRORS = 3        # an address that fails this often is not tried again
LOG_NAME = "read_log.jsonl"
TEXT_KEYS = ("text", "meta", "jsonld")
NEVER_SENT = ("error: InvalidURL", "error: UnicodeEncodeError")     # Python refused the address before sending it


def not_sent(status) -> bool:
    """True when the transport's answer says that Python refused the address, so that nothing went to the site."""
    return status in NEVER_SENT


def miscounted(entry: dict) -> bool:
    """True for a line of the first run's reader (16 December 2026), which logged a request for an address that
    Python had refused before sending: a link with a space in it. Nothing went to the site, and the reader now
    sends such a link, so the line counts neither as one of the address's three tries nor as a request."""
    return entry.get("outcome") == "error" and not_sent(entry.get("detail")) and bool(entry.get("req"))


def utc_stamp(moment: datetime | None = None) -> str:
    moment = moment or datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def page_key(url: str) -> str:
    """A file name for an address that is safe on Windows: the first 16 hex characters of its sha256."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def site_of(url: str) -> str:
    """The site an address is on: its host in lower case, without a leading 'www.'."""
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def same_site(a: str, b: str) -> bool:
    """True when two addresses are on one site; http and https, and a leading 'www.', make no difference."""
    return bool(site_of(a)) and site_of(a) == site_of(b)


def sealed_root(pages: Path, data: Path | None = None) -> Path:
    """The sealed folder of the final set in place, under the folder that holds the saved pages.

    While ids.json names the first forty it is pages_final/; once it names a second set, pages_final/second/. So
    a link that an earlier folder holds is read once more for the second set, on the day of its draw: the final
    test runs on the pages of that day. `pages` is the folder that holds pages/ and pages_final/; the id file is
    the code's own (data/final_test/ids.json) unless `data` names another data folder."""
    ids = Path(data or intake.DATA) / IDS_FILE
    second = ids.exists() and json.loads(ids.read_text(encoding="utf-8")).get("set") == 2
    return Path(pages) / "pages_final" / "second" if second else Path(pages) / "pages_final"


class PageStore:
    def __init__(self, root: Path, sealed: bool = False, keep_html: bool | None = None):
        self.root = Path(root)
        self.sealed = sealed
        self.keep_html = KEEP_HTML if keep_html is None else keep_html

    # ---- pages
    def _names(self, url: str):
        key = page_key(url)
        yield key
        n = 2
        while True:
            yield f"{key}.r{n}"
            n += 1

    def _latest(self, url: str) -> dict | None:
        """The newest whole record of an address; a half-written file does not count."""
        found = None
        for name in self._names(url):
            path = self.root / f"{name}.json"
            if not path.exists():
                if (self.root / f"{name}.html.gz").exists():
                    continue                    # a run was cut off between the two files; a later read may follow
                break
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(record, dict) and "text" in record:
                found = record
        return found

    def has(self, url: str) -> bool:
        return self._latest(url) is not None

    def flags(self, url: str) -> dict | None:
        """What is known about a saved page without its text: sizes, marks and where the read ended."""
        record = self._latest(url)
        return None if record is None else {k: v for k, v in record.items() if k not in TEXT_KEYS}

    def open(self, url: str) -> dict:
        """The saved record of an address, text included. Refused for the sealed store before the freeze."""
        if self.sealed and not final_test_open():
            raise FinalTestLocked("the sealed store of the final test was opened before the freeze")
        record = self._latest(url)
        if record is None:
            raise KeyError(url)
        return record

    def save(self, url: str, html: str, final_url: str, via: str, status: int, truncated: bool = False,
             read_at: str | None = None) -> dict:
        """Masks contacts, writes the record with exclusive create, and returns its flags (never its text)."""
        masked, n = mask_html(html)
        record = page_record(masked)
        record["masked"] += n
        record.update(url=url, key=page_key(url), final_url=final_url, via=via, status=status,
                      read_at=read_at or utc_stamp(), bytes=len(html.encode("utf-8")), truncated=bool(truncated),
                      sha256=hashlib.sha256(masked.encode("utf-8")).hexdigest(), html_file=None)
        self.root.mkdir(parents=True, exist_ok=True)
        for name in self._names(url):
            if (self.root / f"{name}.json").exists() or (self.root / f"{name}.html.gz").exists():
                continue
            if self.keep_html:
                record["html_file"] = f"{name}.html.gz"
                with open(self.root / record["html_file"], "xb") as f:
                    f.write(gzip.compress(masked.encode("utf-8")))
            with open(self.root / f"{name}.json", "x", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False)
            break
        return {k: v for k, v in record.items() if k not in TEXT_KEYS}

    # ---- the log
    def log(self, entry: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / LOG_NAME, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def entries(self) -> list[dict]:
        path = self.root / LOG_NAME
        if not path.exists():
            return []
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def done(self) -> dict[str, str]:
        """Each address whose reading is over, with its last final outcome ('error' after MAX_ERRORS failures)."""
        final, errors = {}, {}
        for e in self.entries():
            if e.get("page", True) is False:
                continue
            if e.get("outcome") in FINAL:
                final[e["url"]] = e["outcome"]
            elif e.get("outcome") == "error" and not miscounted(e):
                errors[e["url"]] = errors.get(e["url"], 0) + 1
        for url, n in errors.items():
            if n >= MAX_ERRORS and url not in final:
                final[url] = "error"
        return final
