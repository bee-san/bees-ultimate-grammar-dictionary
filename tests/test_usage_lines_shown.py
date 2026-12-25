"""The DeepSeek usage line: where it renders, and what happens without one.

The line is the first thing a reader sees in a Yomitan popup and at the top of
the matching article, in both editions. These tests pin its position, its
credit, and the absence of any box for an entry the model skipped.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import build_site  # noqa: E402

from bugd import usage_notes as notes  # noqa: E402
from bugd.banks import build_term_entry  # noqa: E402
from bugd.english import MODEL, PROMPT_VERSION, collect_requests, english_corpus  # noqa: E402
from bugd.merge import MergedEntry  # noqa: E402
from bugd.model import GrammarPoint  # noqa: E402
from bugd.pipeline import entry_from_json, entry_to_json  # noqa: E402
from bugd.site_links import grammar_path  # noqa: E402
from bugd.styles import STYLES_CSS  # noqa: E402
from bugd.website import build_site as build_website, point_page  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "website/data"
LINE = "Marks the topic; が marks the subject, so は sets up what the sentence is about."


def point(**fields: object) -> GrammarPoint:
    base = {"source": "hjgp", "source_id": "1", "row_uid": "hjgp:1", "expression": "は",
            "meaning": "topic marker", "provenance": {"sourceLabel": "日本語文型辞典"}}
    base.update(fields)
    return GrammarPoint(**base)


def entry(line: str | None = LINE) -> MergedEntry:
    return MergedEntry("は", contributions=[point()], usage_line=line)


def children(row: list) -> list:
    return row[5][0]["content"]["content"]


# --------------------------------------------------------------------------- the card

def test_the_usage_line_is_the_first_thing_in_the_card():
    """Above the compact block, which is what "at the very top" means."""
    row = build_term_entry(entry(), 1)
    kids = children(row)
    assert kids[0]["data"] == {"usageLine": ""}
    assert kids[1]["data"] == {"compact": ""}
    text = json.dumps(kids[0], ensure_ascii=False)
    assert LINE in text
    assert notes.CREDIT in text
    # The line is English, and says so, inside a card root that is tagged ja.
    assert kids[0]["lang"] == "en"
    assert row[5][0]["content"]["lang"] == "ja"


def test_the_usage_line_is_visible_without_opening_anything():
    """It is a plain div, not inside a `details`, and carries no open/closed state."""
    kids = children(build_term_entry(entry(), 1))
    assert kids[0]["tag"] == "div"
    assert "open" not in kids[0]
    assert all(child["tag"] != "details" for child in kids[0]["content"] if isinstance(child, dict))


def test_an_entry_without_a_line_renders_no_box_at_all():
    """Skipped entries show nothing: no empty div, no placeholder, no credit."""
    for value in (None, "", "   "):
        row = build_term_entry(entry(value), 1)
        kids = children(row)
        assert kids[0]["data"] == {"compact": ""}, f"usage block rendered for {value!r}"
        assert "usageLine" not in json.dumps(row, ensure_ascii=False)
        assert notes.CREDIT not in json.dumps(row, ensure_ascii=False)


def test_the_line_survives_the_corpus_round_trip():
    payload = entry_to_json(entry())
    assert payload["usageLine"] == LINE
    assert entry_from_json(payload).usage_line == LINE
    assert "usageLine" not in entry_to_json(entry(None))


# --------------------------------------------------------------------------- the English edition

def test_the_english_edition_carries_the_same_line():
    """The line is already English, so it is not translated and not re-written."""
    corpus = {"sourceLabels": {"hjgp": "日本語文型辞典"}, "entries": [entry_to_json(entry())]}
    requests = collect_requests([p for e in corpus["entries"] for p in e["contributions"]])
    cache = {"model": MODEL, "promptVersion": PROMPT_VERSION,
             "translations": {key: "Topic marker." for key in requests}}
    translated = english_corpus(corpus, cache)
    assert translated["entries"][0]["usageLine"] == LINE
    row = build_term_entry(entry_from_json(translated["entries"][0]), 1)
    assert children(row)[0]["data"] == {"usageLine": ""}
    assert LINE in json.dumps(row, ensure_ascii=False)


# --------------------------------------------------------------------------- the article

def test_the_article_shows_the_line_above_the_meaning():
    data = {"sourceLabels": {"hjgp": "日本語文型辞典"}, "entries": [entry_to_json(entry())]}
    page = point_page(data["entries"][0], data["sourceLabels"], data["entries"][0], english=False)
    assert 'class="usage-line"' in page
    assert page.index('class="usage-line"') < page.index('class="entry-meaning"')
    assert page.index("<h1") < page.index('class="usage-line"')
    assert LINE in page and notes.CREDIT in page


def test_an_article_without_a_line_shows_no_box():
    data = {"sourceLabels": {"hjgp": "日本語文型辞典"}, "entries": [entry_to_json(entry(None))]}
    page = point_page(data["entries"][0], data["sourceLabels"], data["entries"][0], english=False)
    assert "usage-line" not in page
    assert notes.CREDIT not in page


def test_both_editions_of_the_site_show_the_line(tmp_path):
    data = {"sourceLabels": {"hjgp": "日本語文型辞典"}, "entries": [entry_to_json(entry())]}
    requests = collect_requests([p for e in data["entries"] for p in e["contributions"]])
    translations = {"model": MODEL, "promptVersion": PROMPT_VERSION,
                    "translations": {key: "Topic marker." for key in requests}}
    build_website(data, tmp_path, translations=translations)
    for english in (False, True):
        page = (tmp_path / grammar_path("は", english=english) / "index.html").read_text()
        assert 'class="usage-line"' in page, f"missing usage line in the {'English' if english else 'original'} edition"
        assert LINE in page


# --------------------------------------------------------------------------- the snapshot

def test_manifest_pins_the_usage_notes_file():
    manifest = json.loads((SNAPSHOT / "manifest.json").read_text())
    pinned = manifest["files"][notes.FILE_NAME]
    raw = (SNAPSHOT / notes.FILE_NAME).read_bytes()
    assert pinned["sha256"] == hashlib.sha256(raw).hexdigest()
    assert pinned["byteCount"] == len(raw)


def test_a_notes_file_that_does_not_match_its_digest_fails_the_build(tmp_path):
    raw = gzip.compress(b'{"entries":{}}', mtime=0)
    (tmp_path / notes.FILE_NAME).write_bytes(raw)
    manifest = {"files": {notes.FILE_NAME: {"sha256": hashlib.sha256(raw).hexdigest(), "byteCount": len(raw)}}}
    build_site.verify_files(tmp_path, manifest)
    (tmp_path / notes.FILE_NAME).write_bytes(raw + b" ")
    with pytest.raises(ValueError, match=f"digest mismatch: {notes.FILE_NAME}"):
        build_site.verify_files(tmp_path, manifest)
    (tmp_path / notes.FILE_NAME).unlink()
    with pytest.raises(ValueError, match=f"missing {notes.FILE_NAME}"):
        build_site.verify_files(tmp_path, manifest)


def test_the_snapshot_answers_every_entry():
    """Every entry in the published corpus has a line or a recorded skip."""
    editions = build_site.snapshot_editions(SNAPSHOT)
    identities = {notes.entry_identity(item) for item in editions["corpus"]["entries"]}
    assert identities == set(editions["usageNotes"]["entries"])
    notes.attach_lines(editions["corpus"], editions["usageNotes"])
    with_line = [item for item in editions["corpus"]["entries"] if item.get("usageLine")]
    assert len(with_line) == 7066
    assert all(notes.validate_line(item["usageLine"])[0] for item in with_line)


def test_the_published_notes_re_emit_the_same_bytes():
    """A fresh clone has no local cache: the committed file must reproduce itself."""
    raw = (SNAPSHOT / notes.FILE_NAME).read_bytes()
    cache = notes.read_published(json.loads(gzip.decompress(raw)), str(SNAPSHOT / notes.FILE_NAME))
    assert notes.published_bytes(cache) == raw


def test_the_published_notes_pin_the_gzip_os_byte(monkeypatch):
    """A zlib that writes OS byte 3, as the release runner's does, gives the same bytes."""
    raw = (SNAPSHOT / notes.FILE_NAME).read_bytes()
    cache = notes.read_published(json.loads(gzip.decompress(raw)), str(SNAPSHOT / notes.FILE_NAME))
    real = gzip.compress

    def unix_os_byte(data, *args, **kwargs):
        out = bytearray(real(data, *args, **kwargs))
        out[9] = 0x03
        return bytes(out)

    monkeypatch.setattr(gzip, "compress", unix_os_byte)
    assert notes.published_bytes(cache) == raw
    assert raw[9] == 0xFF


# --------------------------------------------------------------------------- the stylesheet

def test_the_stylesheet_styles_the_usage_line_from_theme_tokens():
    for role in ("[data-sc-usage-line]", "[data-sc-usage-credit]"):
        block = re.search(re.escape(role) + r"\s*\{([^}]*)\}", STYLES_CSS)
        assert block, f"styles.css has no rule for {role}"
        body = block.group(1)
        assert "var(--" in body, f"{role} uses no theme token"
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b", body), f"{role} hard-codes a colour"
    assert "var(--bugd-quiet)" in STYLES_CSS.split("[data-sc-usage-credit]")[1].split("}")[0]
