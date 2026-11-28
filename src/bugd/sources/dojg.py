"""DoJG — 日本語文法辞典(全集): Makino & Tsutsui's Dictionary of Japanese Grammar.

Two locked editions are read:

* **DOJG v1.01** (`term_bank_1.json`, `aiko-tanaka/Grammar-Dictionaries`
  `dojg/`, revision `DOJG_v1.01;2022-04-30`): 535 plain-text rows, which built
  every published release up to 2026.11.08.1. Its glossary is laid out as

      文法項目 | くらい | 基本
       [解説] [意味] [例文A] [例文B] [接続]

* **DOJG v2** (`dojg_v2.zip`, revision `dojg-v2.0`): the same three books, with
  *Basic* in its 2nd edition, as Yomitan structured content. 738 rows share 634
  entry bodies by sequence number; each row is one lookup spelling. It adds the
  authors' Notes, Related expressions, page references, formation examples and
  key-sentence highlights, and boxes marked 注 that the v2 compiler added
  (corrections of a claim, notes on dated examples). The compiler states that
  the authors' text is unchanged.

The v2 text replaces the v1 text without moving any published point. The 535
v1 rows are emitted first, in their original order, so each keeps its
`row_uid`, `source_id`, headword, reading and variants. A row that
`src/bugd/data/dojg_editions.json` maps to a v2 entry carries that entry's text
and the alignment identity the published keymap gave it (`alignedAs`: its v1
substance hash, partition axes and attachment signature; see
`bugd.keymap.identity_hash`). The four rows v2 has no entry for keep their v1
text and say so in provenance. Every v2 spelling not already emitted is then
appended, marked `attachOnly` (see `bugd.keymap.attach_late_rows`): the rest of
*Basic* 2nd edition, senses v2 splits out, and spellings of mapped entries
such as 他方で.

Field mapping, the same for both editions: the book's "Meaning" (v1 解説) →
`explanation`; its "Equivalents" (v1 意味) → `meaning`; "Formation" (v1 接続)
→ `structure`; key sentences and examples, each paired with the authors'
English, → `examples`; Notes, Related and figure captions → `notes`. The 注
boxes are not the authors' text, so they follow the Notes under their own
heading naming the v2 compiler, and are listed in `editorialNotes`. Each figure
leaves a `[Figure n: caption]` line where it stood in the Notes, and its
pictures are listed in `illustrations` (path, alt text, caption, figure number):
`bugd.illustrations` packs them into both dictionaries and shows each figure in
place of its line on the website.

DoJG's volume (基本/中級/上級) is its own difficulty axis, recorded as provenance
and never mapped onto JLPT. Unrecognised v2 markup fails extraction.
"""

from __future__ import annotations

import dataclasses
import html
import io
import json
import pathlib
import re
import zipfile

from ..illustrations import figure_caption
from ..jsonio import MalformedPayload, load_json
from ..model import Example, GrammarPoint
from .base import ExtractResult, assign_row_uids, load_source_lock
from .community import CommunityBankExtractor, clean, split_sections
from .polarity_repair import repair_point
from .registry import register_extractor
from .yomitan_bank import TermRow, read_term_bank

V1_MEMBER = "term_bank_1.json"
V2_ARCHIVE = "dojg_v2.zip"
V2_MEMBERS = ("term_bank_1.json", "term_bank_2.json")
V1_EDITION = "DOJG_v1.01"
V2_EDITION = "dojg-v2.0"
DEFAULT_EDITIONS = pathlib.Path(__file__).resolve().parents[1] / "data" / "dojg_editions.json"

#: DoJG's term tags name the print volume, not a JLPT level.
VOLUME_TAGS = {
    "DOJG基本": "基本 (Basic)",
    "DOJG中級編": "中級編 (Intermediate)",
    "DOJG上級編": "上級編 (Advanced)",
}
V1_VOLUMES = {"DOJG基本": "basic", "DOJG中級編": "intermediate", "DOJG上級編": "advanced"}
V2_VOLUMES = {"基本": "basic", "中級": "intermediate", "上級": "advanced"}
#: Each volume under the v1 tag and label every published DoJG row carries.
VOLUME_TAG = {volume: tag for tag, volume in V1_VOLUMES.items()}
#: v2 term tags beyond the volume. `注` marks an entry with a correction box.
V2_REGISTERS = {"written": "Used mainly in written language", "spoken": "Used mainly in spoken language"}

#: How the v2 compiler's boxes are introduced. They are not the authors' text.
EDITORIAL_HEADING = "Added in DOJG v2 by its compiler, not part of Makino and Tsutsui's text"

_HEADINGS = {
    "解説": "explanation",
    "意味": "meaning",
    "例文A": "examples_a",
    "例文B": "examples_b",
    "接続": "structure",
}

# Sentence bullets: `(ks).`, `(ksa).`, `(a).`, `(b).` …
_BULLET = re.compile(r"^[\s　]*\(([a-z]{1,4})\)[\s.．　]*")
_HEADER = re.compile(r"^[\s　]*文法項目[\s　]*\|(?P<item>[^|]*)\|(?P<volume>[^|\n]*)")
#: The turns of a dialogue example, as DoJG's v1 rows already separate them.
TURN_SEPARATOR = "  "


# --------------------------------------------------------------------------
# DOJG v1.01
# --------------------------------------------------------------------------


def v1_point(row: TermRow, label: str = "DoJG 日本語文法辞典(全集)") -> GrammarPoint:
    """One v1.01 row, exactly as every release up to 2026.11.08.1 extracted it."""
    text = row.text
    sections = split_sections(text, _HEADINGS)

    header = _HEADER.search(text)
    volume_tag = row.term_tags
    volume = VOLUME_TAGS.get(volume_tag)
    if volume is None and header is not None:
        volume = clean(header.group("volume"))

    examples = _paired_examples(sections.get("examples_a")) + _paired_examples(
        sections.get("examples_b")
    )

    provenance: dict[str, object] = {
        "sourceLabel": label,
        "bankMember": row.member,
        "producerTermTags": row.term_tags,
    }
    if row.links:
        provenance["producerLinks"] = list(row.links)
    if row.deinflectors:
        provenance["partOfSpeech"] = row.deinflectors
    # The volume is DoJG's own difficulty axis. It is recorded as provenance
    # rather than mapped onto JLPT, which DoJG does not publish.
    if volume:
        provenance["volume"] = volume
    provenance["glossaryFormat"] = "plain-text"

    tags = (volume_tag,) if volume_tag else ()
    return GrammarPoint(
        source="dojg",
        source_id=str(row.sequence) if row.sequence else row.expression,
        expression=row.expression,
        variants=row.variants,
        reading=clean(row.reading),
        meaning=clean(sections.get("meaning")),
        structure=clean(sections.get("structure")),
        explanation=clean(sections.get("explanation")),
        jlpt=None,
        examples=examples,
        tags=tags,
        provenance=provenance,
    )


def v1_forms(row: TermRow) -> set[str]:
    """The spellings a v1 row answers to: headword, reading and declared variants."""
    return {form for form in (row.expression, row.reading, *row.variants) if form}


def _paired_examples(body: str | None) -> tuple[Example, ...]:
    """Pair each bulleted Japanese sentence with the English line beneath it."""
    if not body:
        return ()
    examples: list[Example] = []
    japanese: str | None = None
    english: list[str] = []

    def flush() -> None:
        nonlocal japanese
        if japanese:
            sentence = clean(japanese)
            if sentence:
                examples.append(
                    Example(japanese=sentence, english=clean("\n".join(english)))
                )
        japanese = None
        english.clear()

    for line in body.split("\n"):
        if not line.strip():
            continue
        match = _BULLET.match(line)
        if match:
            flush()
            japanese = _BULLET.sub("", line).strip()
        elif japanese is not None:
            english.append(line.strip())
    flush()
    return tuple(examples)


# --------------------------------------------------------------------------
# DOJG v2 structured content
# --------------------------------------------------------------------------


def _class(node: object) -> str:
    if isinstance(node, dict):
        data = node.get("data")
        if isinstance(data, dict) and isinstance(data.get("class"), str):
            return data["class"]
    return ""


def _children(node: object) -> list[object]:
    if not isinstance(node, dict):
        return []
    content = node.get("content")
    if content is None:
        return []
    return content if isinstance(content, list) else [content]


def _find(node: object, cls: str) -> list[dict]:
    """Every descendant element with exactly this class, in document order."""
    found: list[dict] = []
    for child in _children(node):
        if isinstance(child, dict):
            if _class(child) == cls:
                found.append(child)
            found.extend(_find(child, cls))
    return found


def plain(node: object) -> str:
    """The text of a node: ruby readings and images dropped, `<br>` as a newline."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(plain(child) for child in node)
    if not isinstance(node, dict):
        return ""
    tag = node.get("tag")
    if tag == "br":
        return "\n"
    if tag in ("rt", "rp", "img"):
        return ""
    return "".join(plain(child) for child in _children(node))


def _highlights(node: object) -> list[str]:
    marked = [plain(item).strip() for item in _find(node, "highlight")]
    return list(dict.fromkeys(text for text in marked if text))


#: Inline styles and the HTML tags that carry them through `bugd.richtext`.
_STYLE_TAGS = (
    ("textDecorationLine", "line-through", "s"),
    ("textDecorationLine", "underline", "u"),
    ("fontWeight", "bold", "b"),
    ("fontStyle", "italic", "i"),
    ("verticalAlign", "sub", "sub"),
    ("verticalAlign", "super", "sup"),
)
_HTML_TAGS = {"ol", "ul", "li", "table", "thead", "tbody", "tr", "td", "th"}
#: Elements whose class only names their role; their content is kept as is.
_TRANSPARENT = {
    "", "ja", "en", "note-term", "abbrev", "ex-cite", "ex-cite-span", "key-cite", "key-cite-span",
    "cite-entry", "cite-section", "explain", "sep", "speaker", "count", "item-content", "item-body",
    "example-item", "table-wrap", "numbered-notes", "numbered-subnotes", "relation-arrow", "arrow",
    "strength-label", "conjugation-table", "transformation", "dialogue-turn", "dialogue-speaker",
    "line", "line-ja", "ex-jap", "ex-eng", "label", "sense", "chu-note", "notes", "item-label",
}
_BLOCK = {"p", "line", "dialogue-turn", "example-item", "notes-example-stacked", "context", "caption",
          "figcaption", "relation-arrow"}


class _NotesHtml:
    """Render the Notes (and the 注 boxes) as HTML `bugd.richtext` converts.

    The authors' lists, tables, headings and emphasis are kept, including struck
    text, which marks omitted endings. Each figure becomes a numbered
    `[Figure n: caption]` line, and its pictures are collected in `figures`.
    Any element this module does not know fails.
    """

    def __init__(self, where: str) -> None:
        self.where = where
        self.figures: list[dict[str, object]] = []
        self.figure_count = 0

    def render(self, node: object) -> str:
        if isinstance(node, str):
            return html.escape(node, quote=False)
        if isinstance(node, list):
            return "".join(self.render(child) for child in node)
        if not isinstance(node, dict):
            raise MalformedPayload(f"{self.where}: unexpected structured content {node!r}")
        tag, cls = node.get("tag"), _class(node)
        if tag == "br":
            return "<br>"
        if tag == "img":
            return self._figure([node], "")
        if tag == "div" and cls in ("figure grammar-diagram", "example", "example notes-example-stacked"):
            return self._compound(node, cls)
        inner = "".join(self.render(child) for child in _children(node))
        if tag == "a":
            return inner
        if tag in _HTML_TAGS:
            attributes = "".join(
                f' {name.lower()}="{int(node[name])}"' for name in ("colSpan", "rowSpan") if node.get(name)
            )
            return f"<{tag}{attributes}>{inner}</{tag}>"
        if tag == "span":
            if cls == "highlight":
                inner = f"<b>{inner}</b>"
            elif cls not in _TRANSPARENT:
                raise MalformedPayload(f"{self.where}: unknown span class {cls!r}")
            style = node.get("style") or {}
            for key, value, wrapper in _STYLE_TAGS:
                if style.get(key) == value:
                    inner = f"<{wrapper}>{inner}</{wrapper}>"
            return inner
        if tag == "div":
            if cls in ("h3", "h4"):
                return f"<div><b>{inner}</b></div>"
            if cls == "example-number":
                return f"{inner} "
            if cls in _BLOCK or cls in _TRANSPARENT:
                return f"<div>{inner}</div>" if cls in _BLOCK else inner
            raise MalformedPayload(f"{self.where}: unknown div class {cls!r}")
        raise MalformedPayload(f"{self.where}: unknown tag {tag!r}")

    def _compound(self, node: dict, cls: str) -> str:
        """A figure (images + caption) or a numbered notes example, each rendered once."""
        children = _children(node)
        if cls == "figure grammar-diagram":
            images = [child for child in children if isinstance(child, dict) and child.get("tag") == "img"]
            captions = [plain(child).strip() for child in children
                        if not (isinstance(child, dict) and child.get("tag") == "img")]
            return self._figure(images, " ".join(text for text in captions if text))
        number = "".join(plain(child) for child in children if _class(child) == "example-number")
        body = "".join(self.render(child) for child in children if _class(child) != "example-number")
        return f"<div>{html.escape(number.strip(), quote=False)} {body}</div>"

    def _figure(self, images: list[dict], caption: str) -> str:
        self.figure_count += 1
        items = []
        for image in images:
            path = image.get("path")
            if not isinstance(path, str) or not path.startswith("img/"):
                raise MalformedPayload(f"{self.where}: figure without an archive path")
            alt = str(image.get("alt") or "").strip()
            items.append({"path": path, "alt": alt, **({"caption": caption} if caption else {}),
                          "figure": self.figure_count})
        self.figures.extend(items)
        return f"<div>[{html.escape(figure_caption(self.figure_count, items), quote=False)}]</div>"


@dataclasses.dataclass(frozen=True)
class V2Content:
    """One v2 entry body, mapped onto `GrammarPoint` fields."""

    headword: str
    sense: str | None
    pages: str | None
    part_of_speech: str | None
    meaning: str | None
    explanation: str | None
    structure: str | None
    notes: str | None
    examples: tuple[Example, ...]
    figures: tuple[dict, ...]
    editorial: tuple[dict, ...]

    @property
    def sentences(self) -> list[str]:
        """Every Japanese sentence the entry prints, for edition matching."""
        return [example.japanese for example in self.examples]


@dataclasses.dataclass(frozen=True)
class V2Row:
    expression: str
    reading: str
    term_tags: str
    part_of_speech: str
    member: str


@dataclasses.dataclass(frozen=True)
class V2Entry:
    sequence: int
    volume: str
    term_tags: str
    rows: tuple[V2Row, ...]
    content: V2Content

    @property
    def expressions(self) -> list[str]:
        """Distinct spellings, in bank order. Rows differing only in reading are one."""
        return list(dict.fromkeys(row.expression for row in self.rows))


def _sentence_items(section: dict, where: str) -> list[Example]:
    examples: list[Example] = []
    for item in _children(_body(section, where)):
        cls = _class(item)
        if cls not in ("ks", "ex", "context"):
            raise MalformedPayload(f"{where}: unknown example item {cls!r}")
        if cls == "context":
            # A situation stated before a key sentence; it is not a sentence.
            continue
        lines = _find(item, "line")
        if not lines:
            raise MalformedPayload(f"{where}: example item without lines")
        japanese: list[str] = []
        english: list[str] = []
        marked: list[str] = []
        for line in lines:
            speaker = "".join(plain(node) for node in _find(line, "speaker")).strip()
            sentence = "".join(plain(node) for node in _find(line, "ja")).strip()
            translation = " ".join(plain(node).strip() for node in _find(line, "en")).strip()
            if not sentence:
                raise MalformedPayload(f"{where}: example line without Japanese")
            japanese.append(f"{speaker}{sentence}")
            if translation:
                english.append(f"{speaker} {translation}" if speaker else translation)
            marked.extend(_highlights(line))
        examples.append(Example(
            japanese=clean(TURN_SEPARATOR.join(japanese)) or "",
            english=TURN_SEPARATOR.join(english) if english else None,
            highlight=tuple(dict.fromkeys(marked)),
        ))
    return examples


def _body(section: dict, where: str) -> dict:
    bodies = [child for child in _children(section) if _class(child) == "body"]
    if len(bodies) != 1:
        raise MalformedPayload(f"{where}: a section needs exactly one body")
    return bodies[0]


def _formation(section: dict, where: str) -> str | None:
    """Formation as `bugd.banks` renders DoJG structure: one pattern or example per line."""
    lines: list[str] = []
    for item in _children(_body(section, where)):
        cls = _class(item)
        if cls == "formation-item":
            label = "".join(plain(node) for node in _children(item) if _class(node) == "label").strip()
            for body in (node for node in _children(item) if _class(node) == "item-body"):
                for part in _children(body):
                    part_cls = _class(part)
                    if part_cls == "pattern":
                        lines.append(f"{label} {plain(part).strip()}".strip())
                    elif part_cls == "fex":
                        ja = "".join(plain(node) for node in _find(part, "ja")).strip()
                        en = " ".join(plain(node).strip() for node in _find(part, "en")).strip()
                        lines.append(f"{ja} | {en}" if en else ja)
                    elif part_cls in ("p", "") and plain(part).strip():
                        lines.append(plain(part).strip())
                    elif part_cls == "table-wrap" or (isinstance(part, dict) and part.get("tag") == "table"):
                        lines.extend(_table_lines(part))
                    elif plain(part).strip():
                        raise MalformedPayload(f"{where}: unknown formation part {part_cls!r}")
        elif cls == "table-wrap" or (isinstance(item, dict) and item.get("tag") == "table"):
            lines.extend(_table_lines(item))
        elif plain(item).strip():
            raise MalformedPayload(f"{where}: unknown formation item {cls!r}")
    text = "\n".join(re.sub(r"[ \t　]+", " ", line).strip() for line in lines if line.strip())
    return text or None


def _table_lines(node: dict) -> list[str]:
    rows = []
    def walk(item: object) -> None:
        if isinstance(item, dict):
            if item.get("tag") == "tr":
                cells = [plain(cell).strip() for cell in _children(item) if isinstance(cell, dict)]
                rows.append(" | ".join(cells))
                return
            for child in _children(item):
                walk(child)
    walk(node)
    return rows


def parse_v2_content(glossary: list[object], where: str) -> V2Content:
    """Map one v2 body onto model fields, failing on any block it does not know."""
    if len(glossary) != 1 or not isinstance(glossary[0], dict) or glossary[0].get("type") != "structured-content":
        raise MalformedPayload(f"{where}: expected one structured-content glossary")
    root = glossary[0]["content"]
    if _class(root) != "dojg":
        raise MalformedPayload(f"{where}: not a DOJG v2 body")
    head = meaning = explanation = structure = None
    related: list[str] = []
    examples: list[Example] = []
    notes_html: list[str] = []
    editorial: list[dict] = []
    renderer = _NotesHtml(where)
    for block in _children(root):
        cls = _class(block)
        if cls == "head":
            head = block
        elif cls == "meaning":
            explanation = clean(_labelled(block))
        elif cls == "equivalents":
            meaning = clean(_labelled(block))
        elif cls == "related":
            related.append(_labelled(block).strip())
        elif cls in ("section key-sentences", "section examples"):
            examples.extend(_sentence_items(block, where))
        elif cls == "section formation":
            structure = _formation(block, where)
        elif cls == "section notes":
            notes_html.append(renderer.render(_children(_body(block, where))))
        elif cls in ("section chu chu-correction", "section chu chu-dated"):
            summary = "".join(plain(child) for child in _children(block) if isinstance(child, dict)
                              and child.get("tag") == "summary").strip()
            body = _body(block, where)
            paragraphs = [renderer.render(node) for node in _children(body) if _class(node) != "chu-sources"]
            sources = [_labelled(node).strip() for node in _children(body) if _class(node) == "chu-sources"]
            kind = "correction" if cls.endswith("correction") else "dated"
            editorial.append({
                "kind": kind,
                "label": summary,
                "text": clean(html.unescape(re.sub(r"<[^>]+>", " ", "".join(paragraphs)))),
                **({"sources": sources[0]} if sources else {}),
            })
            box = [f"<div><b>{html.escape(EDITORIAL_HEADING, quote=False)} · {html.escape(summary, quote=False)}</b></div>",
                   *(f"<div>{p}</div>" for p in paragraphs)]
            if sources:
                box.append(f"<div>Sources: {html.escape(sources[0], quote=False)}</div>")
            notes_html.append("".join(box))
        else:
            raise MalformedPayload(f"{where}: unknown top-level block {cls!r}")
    if head is None:
        raise MalformedPayload(f"{where}: no head block")

    def head_part(name: str) -> str | None:
        parts = [plain(child).strip() for child in _children(head) if _class(child) == name]
        return parts[0] if parts and parts[0] else None

    # Related comes after the authors' notes and before any editorial box.
    split = len(notes_html) - len(editorial)
    related_html = [f"<div><b>Related:</b> {html.escape(item, quote=False)}</div>" for item in related if item]
    notes_html = notes_html[:split] + related_html + notes_html[split:]
    notes = "".join(f"<div>{part}</div>" for part in notes_html if part.strip())
    return V2Content(
        headword=head_part("headword") or "",
        sense=head_part("sense"),
        pages=head_part("source"),
        part_of_speech=head_part("pos"),
        meaning=meaning,
        explanation=explanation,
        structure=structure,
        notes=notes or None,
        examples=tuple(example for example in examples if example.japanese),
        figures=tuple(renderer.figures),
        editorial=tuple(editorial),
    )


def _labelled(block: dict) -> str:
    """A `label` + value block's value text."""
    return "".join(plain(child) for child in _children(block) if _class(child) != "label")


def read_v2_entries(raw: bytes) -> list[V2Entry]:
    """Every v2 entry, by first appearance, with its rows and parsed body."""
    rows_by_sequence: dict[int, list[tuple[V2Row, list[object]]]] = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for member in V2_MEMBERS:
            payload = load_json(archive.read(member).decode("utf-8"))
            if not isinstance(payload, list):
                raise MalformedPayload(f"{V2_ARCHIVE}:{member}: a term bank must be a JSON array")
            for index, row in enumerate(payload):
                if not isinstance(row, list) or len(row) != 8 or not isinstance(row[4], int):
                    raise MalformedPayload(f"{V2_ARCHIVE}:{member}[{index}]: malformed term row")
                rows_by_sequence.setdefault(row[4], []).append((
                    V2Row(expression=row[0].strip(), reading=str(row[1] or "").strip(),
                          term_tags=str(row[2] or ""), part_of_speech=str(row[3] or ""),
                          member=f"{V2_ARCHIVE}:{member}"),
                    row[5],
                ))
    entries: list[V2Entry] = []
    for sequence, items in rows_by_sequence.items():
        glossaries = {json.dumps(glossary, sort_keys=True) for _row, glossary in items}
        if len(glossaries) != 1:
            raise MalformedPayload(f"{V2_ARCHIVE}: sequence {sequence} rows disagree on their body")
        tags = {row.term_tags for row, _glossary in items}
        if len(tags) != 1:
            raise MalformedPayload(f"{V2_ARCHIVE}: sequence {sequence} rows disagree on their tags")
        (term_tags,) = tags
        volume = V2_VOLUMES.get(term_tags.split()[0] if term_tags else "")
        if volume is None:
            raise MalformedPayload(f"{V2_ARCHIVE}: sequence {sequence} names no volume: {term_tags!r}")
        entries.append(V2Entry(
            sequence=sequence,
            volume=volume,
            term_tags=term_tags,
            rows=tuple(row for row, _glossary in items),
            content=parse_v2_content(items[0][1], f"{V2_ARCHIVE} sequence {sequence}"),
        ))
    return entries


def load_editions(path: pathlib.Path = DEFAULT_EDITIONS) -> dict:
    table = load_json(path.read_text(encoding="utf-8"))
    if not isinstance(table, dict) or table.get("schemaVersion") != 1 or not isinstance(table.get("rows"), list):
        raise MalformedPayload(f"malformed DoJG editions table: {path}")
    return table


# --------------------------------------------------------------------------
# The extractor
# --------------------------------------------------------------------------


@register_extractor
class DojgExtractor(CommunityBankExtractor):
    name = "dojg"
    label = "DoJG 日本語文法辞典(全集)"
    members = (V1_MEMBER,)
    illustration_archive = V2_ARCHIVE
    editions_path = DEFAULT_EDITIONS

    def extract(self) -> ExtractResult:
        v1_rows, consumed = self.read_rows()
        if V2_ARCHIVE not in load_source_lock(self.input_dir):
            # A lock that predates DOJG v2 (the pipeline tests' one-row bank) builds
            # the v1.01 extraction alone. The committed lock names v2, so a missing
            # archive is reported as not acquired instead of reaching this branch.
            points = [v1_point(row, self.label) for row in v1_rows]
            for point in points:
                point.provenance["edition"] = V1_EDITION
            return self._result([repair_point(point) for point in points], consumed,
                                {"v1Rows": len(v1_rows), "v1Text": len(points)})
        v2_raw = self.read_locked_bytes(V2_ARCHIVE)
        consumed[V2_ARCHIVE] = load_source_lock(self.input_dir)[V2_ARCHIVE]["sha256"]
        entries = {entry.sequence: entry for entry in read_v2_entries(v2_raw)}
        table = load_editions(self.editions_path)
        self._check_table(table, v1_rows, consumed)

        points: list[GrammarPoint] = []
        emitted: dict[int, set[str]] = {}
        stats = {"v1Rows": len(v1_rows), "v2Entries": len(entries), "v2Text": 0, "v1Text": 0, "attachOnly": 0}
        for row, mapping in zip(v1_rows, table["rows"]):
            sequence = mapping["v2Sequence"]
            if sequence is None:
                point = v1_point(row, self.label)
                point.provenance.update({"edition": V1_EDITION, "v2Counterpart": None})
                stats["v1Text"] += 1
            else:
                entry = entries[sequence]
                point = self._v2_point(
                    entry,
                    source_id=mapping["sourceId"],
                    expression=row.expression,
                    reading=clean(row.reading),
                    variants=row.variants,
                    volume_tag=row.term_tags,
                    extra={"v1Row": mapping["v1Row"], "alignedAs": mapping["alignedAs"]},
                )
                emitted.setdefault(sequence, set()).add(row.expression)
                stats["v2Text"] += 1
            points.append(point)

        # Every spelling no v1 row carries is decided by the table: appended
        # (optionally placed under an existing bucket) or skipped because the
        # published corpus already reaches the entry's text through it.
        plan = {(item["v2Sequence"], item["expression"]): item for item in table["spellings"]}
        expected = {(entry.sequence, expression) for entry in entries.values() for expression in entry.expressions
                    if expression not in emitted.get(entry.sequence, set())}
        if set(plan) != expected:
            raise MalformedPayload(
                "DoJG editions table does not decide exactly the unmapped v2 spellings: "
                f"missing {sorted(expected - set(plan))[:5]}, unknown {sorted(set(plan) - expected)[:5]}"
            )
        for item in table["spellings"]:
            if not item["emit"]:
                stats["skippedSpellings"] = stats.get("skippedSpellings", 0) + 1
                continue
            entry, expression = entries[item["v2Sequence"]], item["expression"]
            reading = next((row.reading for row in entry.rows if row.expression == expression and row.reading), "")
            # The entry's other spellings are not declared as variants: for a
            # discontinuous pattern (～ほうが～より, お～になる) they are its pieces,
            # not equivalent forms, and a variant is a declared redirect target.
            extra: dict[str, object] = {"attachOnly": True, "v2Spellings": entry.expressions}
            if item.get("attachUnder"):
                extra["attachUnder"] = item["attachUnder"]
            points.append(self._v2_point(
                entry,
                source_id=str(entry.sequence),
                expression=expression,
                reading=clean(reading),
                variants=(),
                volume_tag=VOLUME_TAG[entry.volume],
                extra=extra,
            ))
            stats["attachOnly"] += 1

        # The same publisher-polarity repair every community bank gets (see
        # `CommunityBankExtractor.extract`), so v1 identities are unchanged.
        return self._result([repair_point(point) for point in points], consumed, stats)

    def _result(self, points: list[GrammarPoint], consumed: dict[str, str], stats: dict) -> ExtractResult:
        points = assign_row_uids(self.name, points)
        self.write_jsonl(points)
        return ExtractResult(
            source=self.name,
            points=points,
            consumed=consumed,
            stats={
                **stats,
                "points": len(points),
                "withExamples": sum(1 for point in points if point.examples),
                "withJlpt": 0,
                "withEditorialNotes": sum(1 for p in points if p.provenance.get("editorialNotes")),
                "withFigures": sum(1 for p in points if p.provenance.get("illustrations")),
            },
        )

    def _v2_point(self, entry: V2Entry, *, source_id: str, expression: str, reading: str | None,
                  variants: tuple[str, ...], volume_tag: str, extra: dict) -> GrammarPoint:
        content = entry.content
        rows = [row for row in entry.rows if row.expression == expression] or list(entry.rows)
        provenance: dict[str, object] = {
            "sourceLabel": self.label,
            "edition": V2_EDITION,
            "bankMember": rows[0].member,
            "producerTermTags": entry.term_tags,
            "v2Sequence": entry.sequence,
            "volume": VOLUME_TAGS[volume_tag],
            "glossaryFormat": "structured-content",
            "printedHeadword": content.headword,
        }
        if content.sense:
            provenance["printedSense"] = content.sense
        if content.pages:
            provenance["pages"] = content.pages
        if content.part_of_speech:
            provenance["printedPartOfSpeech"] = content.part_of_speech
        if rows[0].part_of_speech:
            provenance["partOfSpeech"] = rows[0].part_of_speech
        registers = [V2_REGISTERS[tag] for tag in entry.term_tags.split()[1:] if tag in V2_REGISTERS]
        if registers:
            provenance["register"] = registers[0]
        if content.figures:
            provenance["illustrations"] = [dict(figure) for figure in content.figures]
        if content.editorial:
            provenance["editorialNotes"] = [dict(note) for note in content.editorial]
            provenance["editorialAttribution"] = EDITORIAL_HEADING
        provenance.update(extra)
        return GrammarPoint(
            source=self.name,
            source_id=source_id,
            expression=expression,
            variants=variants,
            reading=reading,
            meaning=content.meaning,
            structure=content.structure,
            explanation=content.explanation,
            notes=content.notes,
            jlpt=None,
            examples=content.examples,
            tags=(volume_tag,),
            provenance=provenance,
        )

    def _check_table(self, table: dict, v1_rows: list[TermRow], consumed: dict[str, str]) -> None:
        """Fail closed when the locked banks are not the ones the table was reviewed on."""
        if table["v1"]["sha256"] != consumed[V1_MEMBER] or table["v2"]["sha256"] != consumed[V2_ARCHIVE]:
            raise MalformedPayload("DoJG editions table was built from other bank bytes")
        if len(table["rows"]) != len(v1_rows):
            raise MalformedPayload("DoJG editions table does not cover every v1 row")
        for number, (row, mapping) in enumerate(zip(v1_rows, table["rows"]), start=1):
            if mapping["v1Row"] != number or mapping["expression"] != row.expression:
                raise MalformedPayload(f"DoJG editions table row {number} does not match the v1 bank")
            if mapping["v2Sequence"] is not None and not isinstance(mapping.get("alignedAs"), dict):
                raise MalformedPayload(f"DoJG editions table row {number} has no alignment identity")


__all__ = [
    "DojgExtractor",
    "EDITORIAL_HEADING",
    "VOLUME_TAGS",
    "load_editions",
    "parse_v2_content",
    "read_v2_entries",
    "v1_forms",
    "v1_point",
]
