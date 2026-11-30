"""All About Particles — Naoko Chino's handbook of Japanese function words.

Source: a local Yomitan archive (revision `2026-01-09`), locked as
`all_about_particles.zip`. English, with a translation for every example.

The archive holds one index row (`!parti`: the book's 69 numbered particles, the
last 16 under "Sentence-ending Particles") and 86 lookup rows over 69 bodies.
A particle with several forms (など, なんか, なぞ, なんぞ) repeats its body under
each, so rows with one body are one particle, even when apart: ても (#4) also
has a でも row, after でも's own entry (#5). Its first form is the headword and
the others become `variants`; ね also names ねぇ, which has no row of its own.

The index row is not a grammar point. It gives each particle's number,
romanized name and section, and is matched to the rows by form and section, not
by position: the bank files なり (#46) before だの (#45).

Each body is kept whole, in the book's order, as the point's `explanation`:
numbered senses (some under I, II… headings; `*` is the book's own mark), each
with its notes and a foldable example list. The examples are NOT lifted into
`examples`. A sense's examples illustrate that sense only, and the notes between
them refer to their neighbours ("first example below", "when making a contrast,
wa can replace ga:"), so one flat list would detach both. Notes the producer
placed at the head of an example list come before the fold instead, where they
can be read without opening it; notes and `a)`, `b)` labels between examples
stay exactly where they are, as lines of their own.

The notes refer to other particles by number ("#17, I-5"), so each point carries
its index line as `sectionTitle`, which heads its section on cards and pages.

Markup this module does not recognise fails extraction.
"""

from __future__ import annotations

import html
import io
import re
import zipfile

from ..jsonio import MalformedPayload, load_json
from ..model import GrammarPoint
from .base import Extractor, ExtractResult, assign_row_uids, load_source_lock, write_points_jsonl
from .registry import register_extractor

ARCHIVE_NAME = "all_about_particles.zip"
BANK_MEMBER = "term_bank_1.json"
SOURCE_LABEL = "All About Particles (Naoko Chino)"
EXPECTED_TITLE = "All About Particles"
EXPECTED_REVISION = "2026-01-09"
INDEX_ROW = "!parti"
SENTENCE_ENDING_HEADING = "Sentence-ending Particles"
SENTENCE_ENDING_TAG = "Sentence-ending"
TERM_ROW_LENGTH = 8

_INDEX_LINE = re.compile(r"(\d+)\. (\S.*?) ([ぁ-ゖ]+(?:（[ぁ-ゖ]+）)?)")
#: The text each line outside the example lists opens with.
_SECTION = re.compile(r"[IVX]+\. ")
_SENSE = re.compile(r"\*?\d+\. ")
_NOTE = re.compile(r"Note: ")
#: Lines among the examples: a note, or the label of a group of examples.
_EXAMPLE_LINE = re.compile(r"(?:Note: |[a-z]\))")
_STYLES = {
    (("fontWeight", "bold"),): "bold",
    (("fontStyle", "italic"),): "italic",
    (("color", "#808080"),): "english",
}


def _children(node: object) -> list:
    content = node.get("content", []) if isinstance(node, dict) else node
    return content if isinstance(content, list) else [content]


def _kind(node: object) -> str:
    """`text`, `br`, `bold`, `italic`, `english`, or a block tag; anything else fails."""
    if isinstance(node, str):
        return "text"
    if isinstance(node, dict):
        tag = node.get("tag")
        if tag == "span" and set(node) == {"tag", "style", "content"}:
            style = _STYLES.get(tuple(node["style"].items()))
            if style:
                return style
        elif (tag == "br" and set(node) == {"tag"}) or (
            tag in ("details", "summary", "ul", "li") and set(node) == {"tag", "content"}
        ):
            return tag
    raise MalformedPayload(f"all_about_particles: unrecognised markup {str(node)[:120]!r}")


def _inline(nodes: list, *, highlight: bool = False) -> str:
    """Inline nodes as HTML. `highlight`: bold marks the particle in an example."""
    parts = []
    for node in nodes:
        kind = _kind(node)
        if kind == "text":
            parts.append(html.escape(node, quote=False))
        elif kind == "br":
            parts.append("<br>")
        elif kind == "bold":
            inner = _inline(_children(node), highlight=highlight)
            parts.append(f'<span class="bugd-hl">{inner}</span>' if highlight else f"<b>{inner}</b>")
        elif kind == "italic":
            parts.append(f"<i>{_inline(_children(node), highlight=highlight)}</i>")
        else:
            raise MalformedPayload(f"all_about_particles: {kind} inside a line of text")
    return "".join(parts).strip()


def plain(fragment: str) -> str:
    """The text of an HTML fragment this module wrote."""
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def _lines(nodes: list) -> list[str]:
    """Split inline nodes into lines at their line breaks."""
    lines: list[list] = [[]]
    for node in nodes:
        if _kind(node) == "br":
            lines.append([])
        else:
            lines[-1].append(node)
    return [line for line in map(_inline, lines) if line]


def _example_lines(nodes: list) -> list[str]:
    # One label is printed without its space: `b)Dekireba`.
    lines = [re.sub(r"^(<b>[a-z]\)</b>)(?=\S)", r"\1 ", line) for line in _lines(nodes)]
    for line in lines:
        if not _EXAMPLE_LINE.match(plain(line)):
            raise MalformedPayload(f"all_about_particles: unexpected line among examples: {plain(line)!r}")
    return lines


def _example(item: dict) -> tuple[str, list[str]]:
    """One example as an HTML list item, and the lines the producer put after it."""
    nodes = _children(item)
    kinds = [_kind(node) for node in nodes]
    if kinds.count("english") != 1:
        raise MalformedPayload(f"all_about_particles: example without one translation: {str(item)[:120]!r}")
    split = kinds.index("english")
    if kinds[split - 1 : split] != ["br"] or (len(nodes) > split + 1 and kinds[split + 1] != "br"):
        raise MalformedPayload(f"all_about_particles: translation not on its own line: {str(item)[:120]!r}")
    japanese = _inline(nodes[: split - 1], highlight=True)
    english = _inline(_children(nodes[split]))
    if not japanese or not english:
        raise MalformedPayload(f"all_about_particles: incomplete example: {str(item)[:120]!r}")
    return (
        f'<li class="bugd-example"><span class="bugd-ja">{japanese}</span>'
        f'<span class="bugd-en">{english}</span></li>',
        _example_lines(nodes[split + 1 :]),
    )


def _example_list(block: dict) -> tuple[list[str], str, int]:
    """A sense's leading notes, its folded example list, and its example count."""
    parts = _children(block)
    if [_kind(part) for part in parts] != ["summary", "ul"] or parts[0]["content"] != "Examples":
        raise MalformedPayload("all_about_particles: an example list has an unexpected layout")
    nodes = _children(parts[1])
    start = next((index for index, node in enumerate(nodes) if _kind(node) == "li"), len(nodes))
    opening = _example_lines(nodes[:start])
    notes = []
    while opening and _NOTE.match(plain(opening[0])):
        notes.append(opening.pop(0))

    body = [f"<div>{line}</div>" for line in opening]
    run: list[str] = []
    count = 0

    def flush() -> None:
        if run:
            body.append('<ul class="bugd-examples">' + "".join(run) + "</ul>")
            run.clear()

    for node in nodes[start:]:
        if _kind(node) != "li":
            raise MalformedPayload("all_about_particles: text between two examples")
        example, after = _example(node)
        run.append(example)
        count += 1
        if after:
            flush()
            body.extend(f"<div>{line}</div>" for line in after)
    flush()
    if not count:
        raise MalformedPayload("all_about_particles: an example list is empty")
    return notes, "<details><summary>Examples</summary><div>" + "".join(body) + "</div></details>", count


def parse_body(glossary: list) -> dict:
    """One particle's body as HTML, with its sense and example counts."""
    if (len(glossary) != 1 or not isinstance(glossary[0], dict)
            or glossary[0].get("type") != "structured-content"):
        raise MalformedPayload("all_about_particles: expected one structured-content glossary item")
    blocks: list[str] = []
    pending: list = []
    senses = examples = 0

    def flush() -> str:
        """Write the pending lines; returns the last one's text."""
        last = ""
        for line in _lines(pending):
            last = plain(line)
            if not (_SECTION.match(last) or _SENSE.match(last) or _NOTE.match(last)):
                raise MalformedPayload(f"all_about_particles: unexpected line: {last!r}")
            blocks.append(f"<div>{line}</div>")
        pending.clear()
        return last

    for node in _children(glossary[0]):
        if _kind(node) != "details":
            pending.append(node)
            continue
        if not _SENSE.match(flush()):
            raise MalformedPayload("all_about_particles: an example list does not follow a sense")
        notes, folded, count = _example_list(node)
        blocks.extend(f"<div>{note}</div>" for note in notes)
        blocks.append(folded)
        senses += 1
        examples += count
    if flush() or not senses:
        raise MalformedPayload("all_about_particles: a sense has no examples")
    return {"explanation": "".join(blocks), "senses": senses, "examples": examples}


def parse_index(glossary: list) -> list[dict]:
    """The book's numbered particles, from the index row."""
    particles: list[dict] = []
    sentence_ending = False
    for line in map(plain, _lines(_children(glossary[0]))):
        if line == SENTENCE_ENDING_HEADING and not sentence_ending:
            sentence_ending = True
            continue
        match = _INDEX_LINE.fullmatch(line)
        if not match or int(match[1]) != len(particles) + 1:
            raise MalformedPayload(f"all_about_particles: unexpected index line: {line!r}")
        particles.append({
            "number": int(match[1]), "name": match[2], "printed": match[3],
            "title": line, "sentenceEnding": sentence_ending,
        })
    if not particles:
        raise MalformedPayload("all_about_particles: the index is empty")
    return particles


def parse_rows(rows: list) -> tuple[list[GrammarPoint], dict]:
    for row in rows:
        if (not isinstance(row, list) or len(row) != TERM_ROW_LENGTH
                or not isinstance(row[0], str) or not row[0] or row[1] != row[0]):
            raise MalformedPayload(f"all_about_particles: unexpected row {str(row)[:120]!r}")
    if not rows or rows[0][0] != INDEX_ROW:
        raise MalformedPayload("all_about_particles: the bank does not open with its index")
    index = parse_index(rows[0][5])

    groups: list[dict] = []
    for expression, _reading, tags, _rules, _score, glossary, _sequence, _term_tags in rows[1:]:
        group = next((group for group in groups if group["glossary"] == glossary), None)
        if group is None:
            groups.append({"rows": [expression], "tags": tags, "glossary": glossary})
            continue
        if tags != group["tags"]:
            raise MalformedPayload(f"all_about_particles: {expression} has its own tags")
        group["rows"].append(expression)
    # に is both #13 and, as a sentence-ending particle, #69.
    by_heading: dict[tuple[str, bool], dict] = {}
    for group in groups:
        tags = group["tags"].split()
        group["forms"] = [tag for tag in tags if tag != SENTENCE_ENDING_TAG] or group["rows"]
        heading = (group["forms"][0], SENTENCE_ENDING_TAG in tags)
        if group["rows"][0] != heading[0] or not set(group["rows"]) <= set(group["forms"]) or heading in by_heading:
            raise MalformedPayload(f"all_about_particles: unexpected forms for {group['rows']}: {group['tags']!r}")
        by_heading[heading] = group
    headings = [(particle["printed"].split("（")[0], particle["sentenceEnding"]) for particle in index]
    if len(set(headings)) != len(headings) or set(headings) != set(by_heading):
        unmatched = sorted(set(headings) ^ set(by_heading))
        raise MalformedPayload(f"all_about_particles: the index does not match the rows: {unmatched}")

    points: list[GrammarPoint] = []
    senses = examples = 0
    for particle, heading in zip(index, headings):
        group = by_heading[heading]
        forms = group["forms"]
        expression = forms[0]
        body = parse_body(group["glossary"])
        senses += body["senses"]
        examples += body["examples"]
        title = particle["title"]
        if particle["sentenceEnding"]:
            title += " (sentence-ending particle)"
        points.append(
            GrammarPoint(
                source=AllAboutParticlesExtractor.name,
                source_id=str(particle["number"]),
                expression=expression,
                variants=tuple(forms[1:]),
                explanation=body["explanation"],
                provenance={
                    "sourceLabel": SOURCE_LABEL,
                    # Orders the row after every core row of a point it joins;
                    # see `bugd.keymap.ATTACH_ONLY_ORDER`.
                    "attachOnly": True,
                    "bankMember": BANK_MEMBER,
                    "entryNumber": particle["number"],
                    "romanizedName": particle["name"],
                    "sectionTitle": title,
                    "lookupRows": group["rows"],
                    "senseCount": body["senses"],
                    "inlineExamples": body["examples"],
                },
            )
        )
    return points, {
        "termRows": len(rows),
        "indexRows": 1,
        "points": len(points),
        "lookupForms": sum(1 + len(point.variants) for point in points),
        "senses": senses,
        "inlineExamples": examples,
    }


@register_extractor
class AllAboutParticlesExtractor(Extractor):
    name = "all_about_particles"
    label = SOURCE_LABEL

    def extract(self) -> ExtractResult:
        lock = load_source_lock(self.input_dir)
        with zipfile.ZipFile(io.BytesIO(self.read_locked_bytes(ARCHIVE_NAME))) as bundle:
            index = load_json(bundle.read("index.json").decode("utf-8-sig"))
            banks = [name for name in bundle.namelist() if re.fullmatch(r"term_bank_\d+\.json", name)]
            if banks != [BANK_MEMBER]:
                raise MalformedPayload(f"all_about_particles: unexpected term banks {banks}")
            rows = load_json(bundle.read(BANK_MEMBER).decode("utf-8"))
        if index.get("title") != EXPECTED_TITLE or index.get("revision") != EXPECTED_REVISION:
            raise MalformedPayload(
                f"all_about_particles: archive is {index.get('title')!r} {index.get('revision')!r}, "
                f"expected {EXPECTED_TITLE!r} {EXPECTED_REVISION!r}"
            )
        points, stats = parse_rows(rows)
        points = assign_row_uids(self.name, points)
        write_points_jsonl(self.input_dir, points)
        stats["revision"] = index["revision"]
        return ExtractResult(
            source=self.name,
            points=points,
            consumed={ARCHIVE_NAME: lock[ARCHIVE_NAME]["sha256"]},
            stats=stats,
        )


__all__ = ["AllAboutParticlesExtractor", "parse_body", "parse_index", "parse_rows", "plain"]
