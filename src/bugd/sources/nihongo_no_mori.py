"""Nihongo no Mori — 日本語の森『JLPT N1/N2/N3 この一冊で合格する』, grammar chapters.

Source: a reviewed transcription handoff (exported 2026-11-17) of the grammar
chapters of the three 日本語の森 JLPT books, locked file by file: one JSONL file
per book (130 N1 + 135 N2 + 110 N3 = 375 printed entries, 1,125 examples), the
handoff's `source-notes.json`, its `manifest.json` (which pins the other files
by digest and is checked here) and its `README.txt`. The original books and
the PDF page excerpts are not part of the lock.

One grammar point is emitted per printed entry. `source_id` is the book level
and the printed entry number (`N3-01`), which is how the handoff says source
material is identified. Fields map as follows:

    title_as_printed      -> `expression`: whitespace collapsed, the printed
                             sense marker (`～もの ①`) moved to provenance, and the
                             leading placeholder tilde of each alternative dropped
                             (`〜ようが` -> `ようが`), as every point headword is
                             displayed. `お / ご～する` is written out as the two
                             forms its own index labels print (`お～する / ご～する`).
    meanings              -> `meaning`, one printed line per meaning; numbered
                             senses keep the book's ①② markers.
    connection_rules      -> `structure`, line by line as printed, followed by
      + formation_examples   the formation examples. A struck-out character is
                             not part of the formula (`ナAだ → な`), so it is
                             written `<s>だ</s>`, as `ninjal_bunkei` and
                             `kurabete` write theirs. The two spatial formulas
                             the handoff marks with a `linearization_status` stay
                             block transcripts; the status is kept in provenance.
    usage_notes/comparisons -> `notes`/`explanation`, except where the text is
                             already printed in the connection or meaning field
                             (all of them in this handoff): repeating it would
                             print one line of the book twice.
    source notes          -> `notes`, visibly, labelled as transcription notes:
                             they record inconsistencies in the books' indexes,
                             which the handoff preserves rather than repairs.
    examples              -> `examples`, Japanese only. Page-wrap line breaks
                             are removed; a break after `」` is a dialogue turn
                             and stays. The book's highlighted grammar becomes
                             `highlight`; its furigana become `japanese_html`.
    source_level          -> `jlpt`. It is the book's own JLPT label, not an
                             independently adjudicated level; provenance says so.
    source_listed_variants -> provenance `listedVariants`, every form as printed
                             with its relation, and not `variants`. The handoff
                             says they are evidence, not equivalence. An attach-only
                             row's `variants` serve one purpose downstream: they are
                             the declared targets of the redirect for its own
                             written form. As such they would send that redirect to
                             another point (`ことになる（～ことにはならない）` to
                             `ことにはならない`, `〜ようと → 〜ようが` the wrong way)
                             instead of the entry holding this text, which the
                             redirect otherwise folds into.

Furigana and emphasis are positioned by geometry in the handoff: a reading
lists every character its box touches, which usually includes a neighbouring
kana or punctuation mark (げんいん over `が原因で`). A reading is attached only
to a kanji run that `bugd.readings.is_exact_reading` accepts for it, or to a
whole kanji word (a run with no kanji on either side) when it is the only one
the box touches, which covers jukujikun such as 今日/きょう. Anything else is
left without furigana rather than guessed; the surface text is unaffected.
The book's furigana over neighbouring words can merge into one box (ゆかいきわ
over `愉快極`, きょうべんきょう over `今日勉強`), so a reading over several kanji
is divided whenever exactly one division fits: each piece is one kanji with a
reading the same gate accepts, or a word the books print as a whole-word reading
on its own elsewhere (今日/きょう), which no smaller pieces divide
(愉/ゆ 快/かい 極/きわ; 今日/きょう 勉/べん 強/きょう). Otherwise it stays over
the whole run. The whole-word rule is not applied when the box also covers a
digit or Latin letter beside the run (とおかかん over `10日間`, ケーだいがく over
`K大学`): its reading then includes them.
Prose fields keep no furigana: the cards and pages render them as plain text.

Everything else is validated: unknown keys, field statuses, emphasis kinds,
relations or note kinds, a text that does not equal its layout blocks, or a
span that does not quote its block all fail extraction.
"""

from __future__ import annotations

import hashlib
import html
import json
import re

from ..jsonio import MalformedPayload, load_json
from ..model import Example, GrammarPoint
from ..normalize import SENSE_MARKS, lookup_key, lookup_keys
from ..readings import is_exact_reading
from .base import Extractor, ExtractResult, assign_row_uids, load_source_lock, write_points_jsonl
from .registry import register_extractor

SOURCE_LABEL = "日本語の森 JLPT この一冊で合格する"
#: The books, by level, as their running heads print them (the N2 book writes 1冊).
BOOKS = {
    "N1": "JLPT N1 この一冊で合格する",
    "N2": "JLPT N2 この1冊で合格する",
    "N3": "JLPT N3 この一冊で合格する",
}
LEVEL_FILES = {level: f"{level}-reviewed-grammar.jsonl" for level in BOOKS}
NOTES_FILE = "source-notes.json"
MANIFEST_FILE = "manifest.json"
README_FILE = "README.txt"
EXPECTED_COUNTS = {"N1": 130, "N2": 135, "N3": 110}
EXPECTED_EXAMPLES = 1125
HANDOFF_SOURCE = "Nihongo no Mori grammar excerpt"
#: The one field note the handoff writes on every entry. A handoff with another
#: note must be reviewed (and this pin moved) before it can be extracted.
SEMANTIC_FIELD_NOTE = (
    "Connection field retains printed formulas and their formation examples together. "
    "Variants/comparisons/references are not inferred from memory; unparsed content "
    "remains in usage_notes and blocks."
)
LEVEL_NOTE = "The book's own JLPT label, not an independently adjudicated JLPT level."

_ENTRY_KEYS = frozenset({
    "source_level", "printed_number", "title_as_printed", "explicit_sense_markers",
    "source_listed_variants", "meanings", "connection_rules", "usage_notes", "examples",
    "comparisons", "cross_references", "title_markup", "semantic_field_notes",
    "formation_examples", "index_references", "senses", "field_status", "source", "pages",
    "source_notes",
})
_OPTIONAL_ENTRY_KEYS = frozenset({"index_references"})
_ITEM_KEYS = frozenset({"text", "layout", "markup", "printed_sense_marker", "linearization_status"})
_EXAMPLE_KEYS = frozenset({"text", "layout", "markup", "printed_number"})
_MARKUP_KEYS = frozenset({"block_text", "emphasis", "page", "ruby"})
_RUBY_KEYS = frozenset({"association", "base_text_spans", "bbox", "reading"})
_TITLE_RUBY_KEYS = _RUBY_KEYS | {"span_resolution"}
_EMPHASIS_KEYS = frozenset({"association", "bbox", "kind", "text_spans"})
_SENSE_KEYS = frozenset({"connection_rules", "example_assignment", "meanings", "printed_marker"})
_PAGE_KEYS = frozenset({"source_level", "excerpt_physical_page", "full_book_physical_page", "printed_page_label"})
_NOTE_KEYS = frozenset({"location", "kind", "note", "uncertainty_retained"})
_STATUS_FIELDS = ("meanings", "connection_rules", "formation_examples", "usage_notes", "comparisons",
                  "source_listed_variants")
_STATUSES = frozenset({"present", "not_identified_in_printed_entry"})
_RELATIONS = frozenset({"printed_index_arrow", "printed_index_label_for_same_number"})
_NOTE_KINDS = frozenset({"entry_number_not_found_in_index", "index_title_number_conflict",
                         "index_page_reference_conflict", "printed_option_number_anomaly"})
_EXAMPLE_ASSIGNMENT = "not_inferred; examples retained in printed entry order"
_LINEARIZATION = "spatial_formula; text is a block transcript, not an expanded grammatical formula"
#: Emphasis the book prints, by field. The struck-out ending is formula content;
#: the highlight marks the grammar point inside an example.
_EMPHASIS = {
    "connection_rules": "strikethrough",
    "usage_notes": "strikethrough",
    "examples": "highlight_or_thick_underline",
}

#: N3-79's third example: the transcript appends the box of contracted forms the
#: book prints below the examples (x 95/209 pt, starting 44 pt below the sentence
#: instead of the 23-25 pt line pitch). It is formation material, not part of the
#: sentence. The blocks are pinned; the linearization reads the box's two
#: columns (a contraction rule, then its three rows) and drops the gap the
#: furigana left inside 食べなくちゃ.
_FORMATION_BOXES = {
    ("N3", "79", "3"): {
        "keep": 1,
        "blocks": (
            "食べなくては  　　→　　　食　べなくちゃ",
            "なくては → なくちゃ",
            "楽しくなくては　　→　　　楽しくなくちゃ",
            "健康じゃなくては",
            "→健康じゃなくちゃ",
            "食べなければ 　　→　　　食べなきゃ",
            "なければ → なきゃ",
            "楽しくなければ　　→　　　楽しくなきゃ",
            "健康じゃなければ",
            "→健康じゃなきゃ",
        ),
        "text": (
            "なくては → なくちゃ：食べなくては → 食べなくちゃ / 楽しくなくては → 楽しくなくちゃ"
            " / 健康じゃなくては → 健康じゃなくちゃ\n"
            "なければ → なきゃ：食べなければ → 食べなきゃ / 楽しくなければ → 楽しくなきゃ"
            " / 健康じゃなければ → 健康じゃなきゃ"
        ),
    },
}

_KANJI = re.compile(r"[㐀-䶿一-鿿豈-﫿々〆ヶ]")
_KANA_READING = re.compile(r"[ぁ-ゖァ-ヺー]+")
_ALPHANUMERIC = re.compile(r"[0-9A-Za-z０-９Ａ-Ｚａ-ｚ]")
_LEADING_TILDE = re.compile(r"(^|[/／・]\s*)[〜～~]+")
_HONORIFIC_PAIR = re.compile(r"^お\s*/\s*ご(?=[〜～])(.+)$")
_SPACES = re.compile(r"[ 　]+")
_TURN_END = "」"


def _fail(where: str, message: str) -> MalformedPayload:
    return MalformedPayload(f"nihongo_no_mori {where}: {message}")


def _check_keys(where: str, value: object, allowed: frozenset[str], required: frozenset[str] | None = None) -> dict:
    if not isinstance(value, dict):
        raise _fail(where, f"expected an object, got {type(value).__name__}")
    unknown = set(value) - allowed
    if unknown:
        raise _fail(where, f"unknown keys {sorted(unknown)}")
    missing = (allowed if required is None else required) - set(value)
    if missing:
        raise _fail(where, f"missing keys {sorted(missing)}")
    return value


# --------------------------------------------------------------------------
# blocks, spans and markup
# --------------------------------------------------------------------------


class _Block:
    """One printed line of a field, with its markup positioned in the stripped text."""

    def __init__(self, where: str, raw: str, markup: dict | None, emphasis_kind: str | None) -> None:
        self.text = raw.strip()
        lead = len(raw) - len(raw.lstrip())
        self.rubies: list[tuple[list[int], str]] = []
        self.emphasis: set[int] = set()
        if markup is None:
            return
        _check_keys(where, markup, _MARKUP_KEYS)

        def local(span: dict) -> int:
            if not isinstance(span, dict) or set(span) != {"start", "end", "text"}:
                raise _fail(where, f"malformed span {span!r}")
            start, end = span["start"], span["end"]
            if raw[start:end] != span["text"] or end != start + 1:
                raise _fail(where, f"span {span!r} does not quote one character of {raw!r}")
            return start - lead

        for ruby in markup["ruby"]:
            _check_keys(where, ruby, _RUBY_KEYS)
            if ruby["association"] != "geometry_inferred":
                raise _fail(where, f"unknown ruby association {ruby['association']!r}")
            # A reading's box may also touch the blank around the printed line.
            positions = sorted({p for span in ruby["base_text_spans"]
                                if 0 <= (p := local(span)) < len(self.text)})
            self.rubies.append((positions, ruby["reading"]))
        for emphasis in markup["emphasis"]:
            _check_keys(where, emphasis, _EMPHASIS_KEYS)
            if emphasis["kind"] != emphasis_kind or emphasis["association"] != "geometry_inferred":
                raise _fail(where, f"unexpected emphasis {emphasis['kind']!r} ({emphasis['association']!r})")
            for span in emphasis["text_spans"]:
                position = local(span)
                if not 0 <= position < len(self.text):
                    raise _fail(where, f"emphasis {span!r} lies outside the printed text {self.text!r}")
                self.emphasis.add(position)


def _blocks(where: str, item: dict, emphasis_kind: str | None) -> list[_Block]:
    layout = item["layout"]
    raws = [block["block_text"] for block in layout]
    if "\n".join(raw.strip() for raw in raws) != item["text"]:
        raise _fail(where, f"text {item['text']!r} is not its layout blocks {raws!r}")
    by_text: dict[str, dict] = {}
    for markup in item["markup"]:
        text = markup.get("block_text") if isinstance(markup, dict) else None
        if text not in raws or text in by_text:
            raise _fail(where, f"markup block {text!r} is not exactly one layout block")
        by_text[text] = markup
    if len(set(raws)) != len(raws):
        raise _fail(where, "repeated layout block")
    return [_Block(where, raw, by_text.get(raw), emphasis_kind) for raw in raws]


def _runs(positions: set[int] | list[int]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for position in sorted(positions):
        if runs and runs[-1][1] == position:
            runs[-1] = (runs[-1][0], position + 1)
        else:
            runs.append((position, position + 1))
    return runs


def _struck(block: _Block) -> str:
    """The block's text with its struck-out characters written `<s>…</s>`."""
    out, cursor = [], 0
    for start, end in _runs(block.emphasis):
        out.append(block.text[cursor:start])
        out.append(f"<s>{block.text[start:end]}</s>")
        cursor = end
    out.append(block.text[cursor:])
    return "".join(out)


def _resolve_ruby(text: str, positions: list[int], reading: str) -> tuple[int, int] | None:
    """The base a geometry-inferred reading belongs to, or None when unclear."""
    if not _KANA_READING.fullmatch(reading):
        return None
    touched = set(positions)
    runs = [run for run in _runs({p for p in touched if _KANJI.match(text[p])})]
    exact = [
        (start, end)
        for first, last in runs
        for start in range(first, last)
        for end in range(start + 1, last + 1)
        if is_exact_reading(text[start:end], reading)
    ]
    if exact:
        longest = max(end - start for start, end in exact)
        exact = [span for span in exact if span[1] - span[0] == longest]
        return exact[0] if len(exact) == 1 else None
    if len(runs) == 1:
        start, end = runs[0]
        whole_word = (start == 0 or not _KANJI.match(text[start - 1])) and (
            end == len(text) or not _KANJI.match(text[end]))
        # A box over `10日間` or `K大学` reads the digits or letters too.
        beside = {start - 1, end} & touched
        if whole_word and not any(_ALPHANUMERIC.match(text[p]) for p in beside if 0 <= p < len(text)):
            return start, end
    return None


def _divisions(text: str, start: int, end: int, reading: str,
               words: dict[str, frozenset[str]]) -> list[list[tuple[int, int, str]]]:
    """Every way to read `text[start:end]` as kanji and known words, in order."""
    if start == end:
        return [[]] if not reading else []
    found = []
    for size in range(1, end - start + 1):
        base = text[start:start + size]
        readings = ({reading[:cut] for cut in range(1, len(reading) + 1)
                     if is_exact_reading(base, reading[:cut])} if size == 1
                    else {known for known in words.get(base, ()) if reading.startswith(known)})
        for part in sorted(readings):
            for rest in _divisions(text, start + size, end, reading[len(part):], words):
                found.append([(start, start + size, part), *rest])
    return found


def _per_kanji(text: str, start: int, end: int, reading: str,
               words: dict[str, frozenset[str]]) -> list[tuple[int, int, str]]:
    """The reading divided over its kanji and known words when exactly one division fits."""
    if end - start > 1 and all(_KANJI.match(character) for character in text[start:end]):
        smaller = {base: known - {reading} if base == text[start:end] else known for base, known in words.items()}
        found = _divisions(text, start, end, reading, smaller)
        if len(found) == 1:
            return found[0]
    return [(start, end, reading)]


def standalone_words(files: dict[str, bytes]) -> dict[str, frozenset[str]]:
    """Multi-kanji words the books print a whole-word reading over, on their own.

    These are readings no per-kanji division explains (今日/きょう, 息子/むすこ).
    A merged box (今日勉強/きょうべんきょう) is excluded because known words and
    kanji divide it.
    """
    candidates: dict[str, set[str]] = {}
    for name in LEVEL_FILES.values():
        for line in files[name].decode("utf-8").split("\n"):
            if not line.strip():
                continue
            for item in json.loads(line)["examples"]:
                for block in _blocks("standalone words", item, _EMPHASIS["examples"]):
                    for positions, reading in block.rubies:
                        span = _resolve_ruby(block.text, positions, reading)
                        if span and span[1] - span[0] > 1:
                            base = block.text[span[0]:span[1]]
                            if not _divisions(block.text, span[0], span[1], reading, {}):
                                candidates.setdefault(base, set()).add(reading)
    words = {base: frozenset(known) for base, known in candidates.items()}
    return {
        base: frozenset(reading for reading in known
                        if not _divisions(base, 0, len(base), reading,
                                          {b: k - {reading} if b == base else k for b, k in words.items()}))
        for base, known in sorted(words.items())
    }


def _furigana(block: _Block, counts: dict[str, int]) -> list[tuple[int, int, str]]:
    resolved = []
    for positions, reading in block.rubies:
        span = _resolve_ruby(block.text, positions, reading)
        if span is None:
            counts["unresolved"] += 1
        else:
            resolved.append((span[0], span[1], reading))
    resolved.sort()
    keep = []
    for index, item in enumerate(resolved):
        before = resolved[index - 1] if index else None
        after = resolved[index + 1] if index + 1 < len(resolved) else None
        if (before and before[1] > item[0]) or (after and item[1] > after[0]):
            counts["overlapping"] += 1
            continue
        keep.append(item)
    counts["resolved"] += len(keep)
    return keep


# --------------------------------------------------------------------------
# fields
# --------------------------------------------------------------------------


def _items(where: str, entry: dict, field: str, keys: frozenset[str] = _ITEM_KEYS) -> list[dict]:
    items = entry[field]
    if not isinstance(items, list):
        raise _fail(where, f"{field} is not a list")
    for index, item in enumerate(items):
        _check_keys(f"{where} {field}[{index}]", item, keys, frozenset({"text", "layout", "markup"}))
        status = item.get("linearization_status")
        if status is not None and status != _LINEARIZATION:
            raise _fail(where, f"unknown linearization_status {status!r}")
    return items


def _prose(where: str, items: list[dict], field: str) -> list[str]:
    """Each item's printed lines, struck-out characters marked."""
    rendered = []
    for index, item in enumerate(items):
        blocks = _blocks(f"{where} {field}[{index}]", item, _EMPHASIS.get(field))
        rendered.append("\n".join(_struck(block) for block in blocks))
    return rendered


def _example(where: str, item: dict, box: dict | None, counts: dict[str, int],
             words: dict[str, frozenset[str]]) -> tuple[Example, list[str]]:
    blocks = _blocks(where, item, _EMPHASIS["examples"])
    extra: list[str] = []
    if box is not None:
        tail = tuple(block.text for block in blocks[box["keep"]:])
        # Its furigana go the way of every prose field's; emphasis would be lost.
        if tail != box["blocks"] or any(block.emphasis for block in blocks[box["keep"]:]):
            raise _fail(where, "the pinned formation box no longer matches the transcript")
        blocks = blocks[: box["keep"]]
        extra.append(box["text"])
    surface: list[str] = []
    markup: list[str] = []
    highlighted: set[int] = set()
    any_ruby = False
    offset = 0
    for index, block in enumerate(blocks):
        if index:
            # A break after 」 is a dialogue turn; any other one is a page wrap.
            joiner = "\n" if blocks[index - 1].text.endswith(_TURN_END) else ""
            surface.append(joiner)
            markup.append("<br>" if joiner else "")
            offset += len(joiner)
        furigana = _furigana(block, counts)
        any_ruby = any_ruby or bool(furigana)
        cursor = 0
        for start, end, reading in (piece for group in furigana for piece in _per_kanji(block.text, *group, words)):
            markup.append(html.escape(block.text[cursor:start], quote=False))
            markup.append(f"<ruby>{html.escape(block.text[start:end], quote=False)}<rt>{reading}</rt></ruby>")
            cursor = end
        markup.append(html.escape(block.text[cursor:], quote=False))
        surface.append(block.text)
        highlighted.update(offset + position for position in block.emphasis)
        offset += len(block.text)
    japanese = "".join(surface)
    highlight = tuple(dict.fromkeys(japanese[start:end] for start, end in _runs(highlighted)))
    return Example(
        japanese=japanese,
        highlight=highlight,
        japanese_html="".join(markup) if any_ruby else None,
    ), extra


def _expression(where: str, title: str) -> tuple[str, str | None]:
    """The lookup expression for a printed title, and its printed sense marker."""
    text = _SPACES.sub(" ", title.replace("\n", " ")).strip()
    marker = None
    if text and text[-1] in SENSE_MARKS:
        marker = text[-1]
        text = text[:-1].rstrip()
    if any(mark in text for mark in SENSE_MARKS):
        raise _fail(where, f"sense marker inside title {title!r}")
    pair = _HONORIFIC_PAIR.match(text)
    if pair:
        text = f"お{pair.group(1)} / ご{pair.group(1)}"
    text = _LEADING_TILDE.sub(r"\1", text)
    if not text or not lookup_keys(text):
        raise _fail(where, f"title {title!r} gives no lookup form")
    return text, marker


def _title_furigana(where: str, entry: dict) -> list[str]:
    """The title's printed readings. The handoff leaves their bases unresolved."""
    markup = entry["title_markup"]
    _check_keys(f"{where} title_markup", markup, frozenset({"ruby", "emphasis"}))
    if markup["emphasis"]:
        raise _fail(where, "title emphasis is not handled")
    readings = []
    for ruby in markup["ruby"]:
        _check_keys(f"{where} title ruby", ruby, _TITLE_RUBY_KEYS)
        if ruby["base_text_spans"] or ruby["span_resolution"] != "unresolved; use geometry":
            raise _fail(where, "a resolved title reading is not handled")
        readings.append(ruby["reading"])
    return readings


def _listed_variants(where: str, entry: dict, title: str) -> list[dict]:
    """The forms the book's index lists for this entry, with their relation."""
    listed: list[dict] = []
    for item in entry["source_listed_variants"]:
        _check_keys(where, item, frozenset({"text_as_printed", "relation"}))
        printed, relation = item["text_as_printed"], item["relation"]
        if relation not in _RELATIONS:
            raise _fail(where, f"unknown variant relation {relation!r}")
        if relation == "printed_index_arrow":
            _left, arrow, right = printed.partition("→")
            if not arrow or lookup_key(right) not in {lookup_key(title), *lookup_keys(title)}:
                raise _fail(where, f"index arrow {printed!r} does not point at {title!r}")
        record = {"text": printed, "relation": relation}
        if record not in listed:
            listed.append(record)
    return listed


def _location(where: str, page: dict, level: str) -> dict:
    _check_keys(where, page, _PAGE_KEYS)
    if page["source_level"] != level:
        raise _fail(where, f"page {page!r} is not in the {level} book")
    return {
        "excerptPhysicalPage": page["excerpt_physical_page"],
        "fullBookPhysicalPage": page["full_book_physical_page"],
        "printedPageLabel": page["printed_page_label"],
    }


def _notes_text(notes: list[dict]) -> str | None:
    """The entry's transcription notes, once each, with the pages they concern."""
    pages: dict[str, list[str]] = {}
    for note in notes:
        pages.setdefault(note["note"], [])
        label = note["location"]["printed_page_label"]
        if label not in pages[note["note"]]:
            pages[note["note"]].append(label)
    if not pages:
        return None
    lines = [f"Transcription note (printed p. {', '.join(labels)}): {text}" for text, labels in pages.items()]
    return "\n".join(lines)


def _note_key(note: dict) -> str:
    return json.dumps(note, ensure_ascii=False, sort_keys=True)


def parse_entry(level: str, entry: dict, counts: dict[str, int],
                words: dict[str, frozenset[str]] | None = None) -> GrammarPoint:
    where = f"{level}-{entry.get('printed_number')}"
    _check_keys(where, entry, _ENTRY_KEYS, _ENTRY_KEYS - _OPTIONAL_ENTRY_KEYS)
    if entry["source_level"] != level or entry["source"] != HANDOFF_SOURCE:
        raise _fail(where, f"entry is {entry['source_level']!r} {entry['source']!r}")
    if entry["semantic_field_notes"] != SEMANTIC_FIELD_NOTE:
        raise _fail(where, "the handoff's semantic field note changed; review the new export")
    number = entry["printed_number"]
    if not re.fullmatch(r"[0-9]{2,3}", number):
        raise _fail(where, f"printed number {number!r}")
    if entry["cross_references"]:
        raise _fail(where, "cross_references are not handled")

    status = entry["field_status"]
    if set(status) != set(_STATUS_FIELDS) or not set(status.values()) <= _STATUSES:
        raise _fail(where, f"field_status {status!r}")
    for field in _STATUS_FIELDS:
        if (status[field] == "present") != bool(entry[field]):
            raise _fail(where, f"{field} is {status[field]!r} but has {len(entry[field])} items")

    title = entry["title_as_printed"]
    expression, marker = _expression(where, title)
    markers = entry["explicit_sense_markers"]
    if marker is not None and marker not in markers:
        raise _fail(where, f"title marker {marker!r} is not among {markers!r}")

    meanings = _items(where, entry, "meanings")
    connections = _items(where, entry, "connection_rules")
    formations = _items(where, entry, "formation_examples")
    usage = _items(where, entry, "usage_notes")
    comparisons = _items(where, entry, "comparisons")
    examples = _items(where, entry, "examples", _EXAMPLE_KEYS)

    meaning_lines = _prose(where, meanings, "meanings")
    structure_lines = _prose(where, connections, "connection_rules") + _prose(where, formations, "formation_examples")

    point_examples: list[Example] = []
    printed_numbers = []
    for index, item in enumerate(examples):
        printed_numbers.append(item["printed_number"])
        box = _FORMATION_BOXES.get((level, number, item["printed_number"]))
        example, extra = _example(f"{where} example {item['printed_number']}", item, box, counts, words or {})
        point_examples.append(example)
        structure_lines.extend(extra)

    meaning = "\n".join(meaning_lines) or None
    structure = "\n".join(structure_lines) or None
    shown = "\n".join(filter(None, (meaning, structure)))
    # The handoff copies notes printed inside the connection box into
    # usage_notes, and meanings that compare forms into comparisons.
    notes_lines = [text for text in _prose(where, usage, "usage_notes") if text not in shown]
    explanation_lines = [text for text in _prose(where, comparisons, "comparisons") if text not in shown]

    for sense in entry["senses"]:
        _check_keys(f"{where} sense", sense, _SENSE_KEYS)
        if sense["example_assignment"] != _EXAMPLE_ASSIGNMENT:
            raise _fail(where, f"sense example assignment {sense['example_assignment']!r}")
        for field, source in (("meanings", meanings), ("connection_rules", connections)):
            for item in sense[field]:
                if item["text"] not in [other["text"] for other in source]:
                    raise _fail(where, f"sense {sense['printed_marker']} {field} text is not in the entry")

    notes = []
    for note in entry["source_notes"]:
        _check_keys(f"{where} note", note, _NOTE_KEYS)
        if note["kind"] not in _NOTE_KINDS or note["uncertainty_retained"] is not True:
            raise _fail(where, f"source note {note['kind']!r}")
        _location(f"{where} note", note["location"], note["location"]["source_level"])
        notes.append(note)
    transcription = _notes_text(notes)
    notes_text = "\n".join(filter(None, ["\n".join(notes_lines), transcription])) or None

    pages = entry["pages"]
    if len(pages) != 1:
        raise _fail(where, f"{len(pages)} pages")
    listed = _listed_variants(where, entry, title)
    index_references = []
    for reference in entry.get("index_references", []):
        _check_keys(f"{where} index", reference, frozenset({"label_as_printed", "page_reference_as_printed"}))
        index_references.append({"label": reference["label_as_printed"],
                                 "page": reference["page_reference_as_printed"]})

    provenance: dict[str, object] = {
        "sourceLabel": SOURCE_LABEL,
        # Also listed in `bugd.keymap.ATTACH_ONLY_SOURCES`. The flag orders the row
        # after every core row of a point it joins, so a joined point keeps its
        # name and a published redirect keeps its first target and credit.
        "attachOnly": True,
        "book": BOOKS[level],
        "bookLevel": level,
        "bookLevelNote": LEVEL_NOTE,
        "printedNumber": number,
        "titleAsPrinted": title,
        "page": _location(where, pages[0], level),
        "fieldStatus": dict(status),
    }
    title_furigana = _title_furigana(where, entry)
    if title_furigana:
        provenance["titleFurigana"] = title_furigana
    if marker:
        provenance["printedSenseMarker"] = marker
    if markers:
        provenance["explicitSenseMarkers"] = list(markers)
    if listed:
        provenance["listedVariants"] = listed
    if index_references:
        provenance["indexReferences"] = index_references
    if entry["senses"]:
        provenance["senses"] = [
            {"marker": sense["printed_marker"],
             "meanings": [item["text"] for item in sense["meanings"]],
             "connectionRules": [item["text"] for item in sense["connection_rules"]],
             "exampleAssignment": sense["example_assignment"]}
            for sense in entry["senses"]
        ]
    statuses = [item["linearization_status"] for item in connections if item.get("linearization_status")]
    if statuses:
        provenance["linearizationStatus"] = statuses
    if notes:
        provenance["sourceNotes"] = notes
    if printed_numbers != [str(index) for index in range(1, len(printed_numbers) + 1)]:
        provenance["examplePrintedNumbers"] = printed_numbers
    if (level, number) in {(key[0], key[1]) for key in _FORMATION_BOXES}:
        provenance["formationBoxFromExample"] = True

    return GrammarPoint(
        source=NihongoNoMoriExtractor.name,
        source_id=where,
        expression=expression,
        meaning=meaning,
        structure=structure,
        explanation="\n".join(explanation_lines) or None,
        notes=notes_text,
        jlpt=level,
        examples=tuple(point_examples),
        provenance=provenance,
    )


def parse_handoff(files: dict[str, bytes]) -> tuple[list[GrammarPoint], dict[str, object]]:
    """Every printed entry of the three books, in book and printed order."""
    manifest = load_json(files[MANIFEST_FILE].decode("utf-8"))
    if manifest.get("entry_counts") != EXPECTED_COUNTS or manifest.get("examples") != EXPECTED_EXAMPLES:
        raise _fail("manifest", f"counts {manifest.get('entry_counts')!r} {manifest.get('examples')!r}")
    for name, pinned in manifest.get("files", {}).items():
        raw = files.get(name)
        if raw is None or hashlib.sha256(raw).hexdigest() != pinned["sha256"] or len(raw) != pinned["bytes"]:
            raise _fail("manifest", f"{name} does not match the handoff manifest")
    if set(manifest.get("files", {})) != set(files) - {MANIFEST_FILE}:
        raise _fail("manifest", "the handoff manifest does not list exactly the locked files")

    global_notes = load_json(files[NOTES_FILE].decode("utf-8"))
    counts = {"resolved": 0, "unresolved": 0, "overlapping": 0}
    words = standalone_words(files)
    points: list[GrammarPoint] = []
    attached: set[str] = set()
    for level, name in LEVEL_FILES.items():
        lines = [line for line in files[name].decode("utf-8").split("\n") if line.strip()]
        numbers = []
        for line in lines:
            entry = json.loads(line)
            point = parse_entry(level, entry, counts, words)
            numbers.append(entry["printed_number"])
            attached.update(_note_key(note) for note in entry["source_notes"])
            points.append(point)
        if len(numbers) != EXPECTED_COUNTS[level] or len(set(numbers)) != len(numbers):
            raise _fail(level, f"{len(numbers)} entries, {len(set(numbers))} distinct numbers")
    unattached = [note for note in global_notes if _note_key(note) not in attached]
    for note in unattached:
        # Notes about the omitted exercise pages concern no teaching entry.
        if note["kind"] != "printed_option_number_anomaly":
            raise _fail("source notes", f"note is attached to no entry: {note['note']!r}")
    examples = sum(len(point.examples) for point in points)
    if examples != EXPECTED_EXAMPLES:
        raise _fail("examples", f"{examples} examples, expected {EXPECTED_EXAMPLES}")
    stats = {
        "points": len(points),
        "byLevel": {level: sum(1 for p in points if p.jlpt == level) for level in BOOKS},
        "examples": examples,
        "withStructure": sum(1 for p in points if p.structure),
        "withStruckOutText": sum(1 for p in points if "<s>" in (p.structure or "") + (p.notes or "")),
        "withTranscriptionNotes": sum(1 for p in points if "sourceNotes" in p.provenance),
        "examplesWithFurigana": sum(1 for p in points for e in p.examples if e.japanese_html),
        "furigana": counts,
        "standaloneWords": sum(1 for known in words.values() if known),
        "sourceNotes": len(global_notes),
        "sourceNotesOnExercisePagesOnly": len(unattached),
    }
    return points, stats


@register_extractor
class NihongoNoMoriExtractor(Extractor):
    name = "nihongo_no_mori"
    label = SOURCE_LABEL

    def extract(self) -> ExtractResult:
        lock = load_source_lock(self.input_dir)
        names = [*LEVEL_FILES.values(), NOTES_FILE, MANIFEST_FILE, README_FILE]
        missing = [name for name in names if name not in lock]
        if missing:
            raise MalformedPayload(f"nihongo_no_mori: locked inputs are missing: {missing}")
        files = {name: self.read_locked_bytes(name) for name in names}
        points, stats = parse_handoff(files)
        points = assign_row_uids(self.name, points)
        write_points_jsonl(self.input_dir, points)
        return ExtractResult(
            source=self.name,
            points=points,
            consumed={name: lock[name]["sha256"] for name in names},
            stats=stats,
        )


__all__ = ["BOOKS", "NihongoNoMoriExtractor", "SOURCE_LABEL", "parse_entry", "parse_handoff"]
