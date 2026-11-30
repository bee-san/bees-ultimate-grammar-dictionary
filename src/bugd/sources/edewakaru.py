"""絵でわかる日本語 — E de wakaru.

Source: `aiko-tanaka/Grammar-Dictionaries` `edewakaru/`, revision
`edewakaru_v1.03;2022-09-01`, 1248 entries across four banks. Structured-content
entries laid out as:

    〜なりとも｜日本語能力試験　JLPT　N１文法
    【接続】 ...
    【意味】 ...
    【例文】 ①sentence  →rephrasing
    【説明】 ...

The producer's distinctive feature is that example sentences are followed by a
`→` rephrasing in plainer Japanese. Those rephrasings are the pedagogical point
of this source, so they are kept with their sentence rather than discarded or
mistaken for separate examples.

Two locked editions are read:

* the text-only v1.03 banks, which built every published release so far, and
* Salwynn's illustrated build (`edewakaru_v6.zip`, revision
  `edewakaru_v6 2024-11-30`), listed in MarvNC's yomitan-dictionaries
  collection. It repeats the v1.03 text verbatim, adds the post's illustration
  to every row, and adds the producer's 自動詞・他動詞 series, whose posts are
  pictures with no text at all.

The v1.03 rows are emitted first, unchanged and in their original order, so
each keeps its `row_uid`, headword and article. Each gains the illustration of
the v6 row with the same text. v6 rows whose text v1.03 already has are not
emitted again: measured, all four such rows (`大抵`, `拍子に`, `拍子で`, `弾みで`)
re-file an existing post under another headword, and would show it twice. The
remaining v6 rows are appended, marked `attachOnly` so they join the finished
alignment without moving any existing contribution (see
`bugd.keymap.attach_late_rows`). A row with an illustration and no text is
marked `illustrationOnly`: it has nothing to show in a text dictionary.

Up to v2026.11.30 the section parser lost text from some posts. It read the text
with every bold span on a line of its own, so a sentence opening with the
grammar point left its ① alone on a line and was dropped, and a bold 注意 inside
a sentence was taken for a heading. It knew only 【】 and [] headings, not ［］;
kept only the first of a repeated section; ignored text before the first
heading and examples without numbers; and stored 使う時, 注意 and 口語形 where
nothing shows them. `visible_loss` finds every such post by comparing its lines
with what a reader can see. Those posts are read again by `parse_post`, from the
producer's own line breaks; one that still loses a line fails extraction. Every
other post is extracted exactly as before.

A re-read post keeps the alignment identity its published text gave it
(`alignedAs`), so none moves. Posts with the same headword that only their
missing text made identical had collapsed into one (だいたい's three senses).
The first keeps that identity; the others are `attachOnly`, so each joins the
page as a section of its own.
"""

from __future__ import annotations

import dataclasses
import io
import re
import zipfile

from ..axes import partition_axes
from ..jsonio import MalformedPayload, load_json
from ..keymap import substance_hash
from ..model import Example, GrammarPoint
from ..signature import signature
from ..source_corrections import correct_point
from .base import ExtractResult, load_source_lock
from .community import (
    CommunityBankExtractor,
    clean,
    jlpt_from_tags,
    split_sections,
)
from .registry import register_extractor
from .yomitan_bank import BOLD_END, BOLD_START, TermRow, read_term_bank

#: Salwynn's illustrated edition, locked beside the v1.03 banks.
ILLUSTRATED_ARCHIVE = "edewakaru_v6.zip"
#: Producer revision the union below was measured against. A different archive
#: must be reviewed (and this pin moved) before it can be extracted.
ILLUSTRATED_REVISION = "edewakaru_v6 2024-11-30"
ILLUSTRATED_MEMBERS = ("term_bank_1.json", "term_bank_2.json")
_WHITESPACE = re.compile(r"\s+")
from .yomitan_bank import TermRow

_HEADINGS = {
    "接続": "structure",
    "意味": "meaning",
    "例文": "examples",
    "基本例文": "examples",
    "説明": "explanation",
    "使う時": "usage",
    "注意": "notes",
    "口語形": "colloquial",
}

#: The producer numbers examples with circled digits.
_CIRCLED = re.compile(r"^[\s　]*[①-⑳❶-❿][\s　.．、]*")
#: A plainer-Japanese restatement of the preceding sentence.
_REPHRASING = re.compile(r"^[\s　]*[→⇒][\s　]*")
_TITLE_LEVEL = re.compile(r"JLPT[\s　]*([NＮ][\s　]*[1-5１-５])")
#: Blog-ring footer and end-of-post marker the producer appends to every post.
#: Measured over the source: 2,246 `にほんブログ村` lines, 1,057 `――以上――`
#: lines and 492 `語学(日本語)ランキング` lines were shipping as dictionary
#: content, ending each explanation with repeated link captions. They are site
#: chrome, not lexicographic content. `語学(日本語)ランキング` was found by the
#: UGD-14 round-6 visual gate and occurs in exactly that one form, always as its
#: own line, so an exact-line match cannot swallow real prose.
_POST_CHROME = frozenset({
    "にほんブログ村",
    "――以上――",
    "ーー以上ーー",
    "--以上--",
    "語学(日本語)ランキング",
    "語学（日本語）ランキング",
})

#: The same markers, matched as a TRAILING RUN rather than a whole line.
#:
#: The exact-line rule above cannot see a marker the producer concatenated onto
#: the end of a sentence with no newline, and 4 such leaks reached the packaged
#: banks (`だって`, `なんで`, `みたいな`, `みたいに`). Measured over the source the
#: glued form is bounded and always a TAIL: 14 trailing `――以上――`, 2 trailing
#: `にほんブログ村`, and 13 occurrences inside a repeated tail run such as
#: `…語学(日本語)ランキングにほんブログ村にほんブログ村にほんブログ村――以上――`.
#:
#: Anchored at end-of-line and allowed to repeat, so the whole run goes in one
#: pass. Deliberately NOT a free-floating substring match: these captions could
#: legitimately be quoted mid-sentence, and only a tail is provably chrome.
_TRAILING_CHROME = re.compile(
    "(?:" + "|".join(re.escape(marker) for marker in sorted(_POST_CHROME)) + r"|[\s　])+$"
)


def _strip_post_chrome(body: str | None) -> str | None:
    """Drop the producer's blog-ring footer from a prose block.

    Handles both forms the source uses: the marker as its own line, and a run of
    markers glued onto the end of real content.
    """
    if not body:
        return body
    kept = []
    for line in body.split("\n"):
        if line.strip() in _POST_CHROME:
            continue
        # Only strip when the tail actually contains a marker, so an ordinary
        # line merely ending in whitespace is left byte-identical.
        candidate = _TRAILING_CHROME.sub("", line)
        if candidate != line and any(marker in line for marker in _POST_CHROME):
            line = candidate
        kept.append(line)
    return "\n".join(kept)


@register_extractor
class EdewakaruExtractor(CommunityBankExtractor):
    name = "edewakaru"
    label = "絵でわかる日本語"
    members = tuple(f"term_bank_{index}.json" for index in range(1, 5))
    illustration_archive = ILLUSTRATED_ARCHIVE

    def read_rows(self) -> tuple[list[TermRow], dict[str, str]]:
        legacy, consumed = super().read_rows()
        raw = self.read_locked_bytes(ILLUSTRATED_ARCHIVE)
        consumed[ILLUSTRATED_ARCHIVE] = load_source_lock(self.input_dir)[ILLUSTRATED_ARCHIVE]["sha256"]
        return union_rows(legacy, read_illustrated(raw)), consumed

    def extract(self) -> ExtractResult:
        result = super().extract()
        rows, _ = self.read_rows()
        if len(rows) != len(result.points):
            raise MalformedPayload("edewakaru: every row must yield exactly one point")
        # Assigned, not rebuilt: the result's points are already corrected.
        parsed = [self.parse(row) for row in rows]
        result.points, result.stats["reread"] = reread_lossy_posts(rows, parsed, result.points)
        result.stats["withExamples"] = sum(1 for point in result.points if point.examples)
        self.write_jsonl(result.points)
        return result

    def parse(self, row: TermRow) -> GrammarPoint | None:
        illustrated = row.member.startswith(f"{ILLUSTRATED_ARCHIVE}:")
        if illustrated and not body_key(row):
            return self._illustration_only(row)
        sections = split_sections(row.text, _HEADINGS)

        # The level appears in the entry's own title line (`…｜JLPT　N１文法`);
        # the term tag names the producer's difficulty band (初級/中級/上級), which
        # is not a JLPT level and must not be coerced into one.
        title_line = row.text.split("\n", 1)[0]
        level_match = _TITLE_LEVEL.search(title_line) or _TITLE_LEVEL.search(row.text)
        jlpt = jlpt_from_tags(level_match.group(1) if level_match else "")

        provenance = self.base_provenance(row)
        provenance["producerBand"] = row.term_tags
        for optional in ("usage", "notes", "colloquial"):
            if optional in sections:
                provenance[optional] = clean(_strip_post_chrome(sections[optional]))
        if row.images:
            provenance["illustration"] = row.images[0]
        if illustrated:
            provenance["attachOnly"] = True

        return GrammarPoint(
            source=self.name,
            source_id=str(row.sequence) if row.sequence else row.expression,
            expression=row.expression,
            variants=row.variants,
            reading=clean(row.reading),
            meaning=clean(_strip_post_chrome(sections.get("meaning"))),
            structure=clean(_strip_post_chrome(sections.get("structure"))),
            explanation=clean(_strip_post_chrome(sections.get("explanation"))),
            jlpt=jlpt,
            examples=_numbered_examples(
                _strip_post_chrome(sections.get("examples")), row.highlights
            ),
            tags=(row.term_tags,) if row.term_tags else (),
            provenance=provenance,
        )

    def _illustration_only(self, row: TermRow) -> GrammarPoint:
        """A post that is only a picture: the 自動詞・他動詞 series.

        Its `definitionTags` hold a sense label for the picture (`（不注意・失敗）`,
        `倒れる・倒す①`), not alternative spellings, so they are kept as the
        caption and never become lookup forms.
        """
        provenance = self.base_provenance(row)
        provenance["producerBand"] = row.term_tags
        provenance["illustration"] = row.images[0]
        provenance["attachOnly"] = True
        provenance["illustrationOnly"] = True
        if row.definition_tags.strip():
            provenance["illustrationLabel"] = row.definition_tags.strip()
        return GrammarPoint(
            source=self.name,
            source_id=str(row.sequence) if row.sequence else row.expression,
            expression=row.expression,
            reading=clean(row.reading),
            tags=(row.term_tags,) if row.term_tags else (),
            provenance=provenance,
        )


def body_key(row: TermRow) -> str:
    """A row's text with all whitespace removed: both editions' identity for it."""
    return _WHITESPACE.sub("", row.text)


def read_illustrated(raw: bytes) -> list[TermRow]:
    """Read the illustrated edition's banks, failing closed on drift.

    Every row must carry exactly one illustration and every illustration must be
    a member of the archive, so a later build can always resolve it.
    """
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        index = load_json(archive.read("index.json").decode("utf-8"))
        if index.get("revision") != ILLUSTRATED_REVISION:
            raise MalformedPayload(
                f"{ILLUSTRATED_ARCHIVE}: expected revision {ILLUSTRATED_REVISION!r}, "
                f"found {index.get('revision')!r}"
            )
        names = set(archive.namelist())
        rows: list[TermRow] = []
        for member in ILLUSTRATED_MEMBERS:
            rows.extend(read_term_bank(archive.read(member), member=f"{ILLUSTRATED_ARCHIVE}:{member}"))
    for row in rows:
        if len(row.images) != 1:
            raise MalformedPayload(
                f"{row.member}: {row.expression!r} has {len(row.images)} illustrations, expected 1"
            )
        if row.images[0] not in names:
            raise MalformedPayload(f"{row.member}: missing illustration {row.images[0]!r}")
    return rows


def union_rows(legacy: list[TermRow], illustrated: list[TermRow]) -> list[TermRow]:
    """v1.03 rows with their illustrations, then the rows only v6 has.

    A v1.03 row takes the illustration of the v6 row with the same text, keyed
    first by headword and text, then by text alone; one text never carries two
    different pictures in v6. A v6 row is appended only when v1.03 has no row
    with its text. A picture-only row is identified by its headword and picture,
    because several verbs have more than one (割る: a general and an accidental
    sense).
    """
    by_pair: dict[tuple[str, str], tuple[str, ...]] = {}
    by_body: dict[str, set[tuple[str, ...]]] = {}
    for row in illustrated:
        key = body_key(row)
        if key:
            by_pair.setdefault((row.expression, key), row.images)
            by_body.setdefault(key, set()).add(row.images)
    conflicting = [key for key, pictures in by_body.items() if len(pictures) > 1]
    if conflicting:
        raise MalformedPayload(
            f"{ILLUSTRATED_ARCHIVE}: {len(conflicting)} texts carry different illustrations"
        )

    rows: list[TermRow] = []
    legacy_texts: set[str] = set()
    for row in legacy:
        key = body_key(row)
        if not key:
            raise MalformedPayload(f"{row.member}: {row.expression!r} has no text")
        pictures = by_pair.get((row.expression, key)) or next(iter(by_body.get(key, ())), ())
        rows.append(dataclasses.replace(row, images=pictures))
        legacy_texts.add(key)
    seen: set[tuple[str, str, tuple[str, ...]]] = set()
    for row in illustrated:
        key = body_key(row)
        if key in legacy_texts:
            continue
        identity = (row.expression, key, () if key else row.images)
        if identity in seen:
            continue
        seen.add(identity)
        rows.append(row)
    return rows


def _numbered_examples(
    body: str | None, highlights: tuple[str, ...]
) -> tuple[Example, ...]:
    """Collect circled-digit examples, keeping each `→` rephrasing attached.

    `read_term_bank` puts every glossary node on its own line, so when the
    producer's `→` rephrasing OPENS with a bold span the arrow is left alone on
    its line (`…泣いてしまった` / `→` / `とても` / `嬉しい` / …) and the words that
    follow it are the paraphrase, not a continuation of the specimen. The earlier
    logic only started a rephrasing when text sat on the SAME line as the arrow,
    so a bare `→` was dropped and every following line glued onto the specimen —
    `嬉しさのあまり泣いてしまったとても嬉しいので泣いてしまった`, the exact run-on the
    UGD-08c beauty round filed five times (findings 1, 2, 4, 5, 13). Measured over
    edewakaru's four banks: 158 arrow-alone lines across 61 example fields; the
    3,779 arrows carrying their own text are unaffected.

    So the arrow toggles a rephrasing accumulator: once a `→` is seen, later
    continuation lines extend the CURRENT rephrasing rather than the specimen, and
    a following `→` opens the next rephrasing. A circled digit closes the example.
    """
    if not body:
        return ()
    examples: list[Example] = []
    sentence: str | None = None
    rephrasings: list[str] = []
    #: True once a `→` has opened a rephrasing for the current specimen. While set,
    #: an unmarked continuation line extends the last rephrasing, not the sentence.
    in_rephrasing = False

    def flush() -> None:
        nonlocal sentence, in_rephrasing
        if sentence:
            japanese = clean(sentence)
            if japanese:
                text = japanese
                for rephrasing in rephrasings:
                    cleaned = clean(rephrasing)
                    if cleaned:
                        text += f"\n→{cleaned}"
                marked = tuple(marker for marker in highlights if marker in japanese)
                # `english` stays None: the rephrasing is Japanese, and this
                # build never machine-translates.
                examples.append(Example(japanese=text, english=None, highlight=marked))
        sentence = None
        rephrasings.clear()
        in_rephrasing = False

    for line in body.split("\n"):
        if not line.strip():
            continue
        if _CIRCLED.match(line):
            flush()
            sentence = _CIRCLED.sub("", line).strip()
        elif _REPHRASING.match(line) and sentence:
            # A `→` opens a NEW rephrasing whether or not it carries its own text.
            # A bare arrow (the paraphrase begins with a bold span on the next
            # line) still starts one, so the words after it accumulate here rather
            # than fusing onto the specimen.
            rephrasings.append(_REPHRASING.sub("", line).strip())
            in_rephrasing = True
        elif in_rephrasing:
            rephrasings[-1] += line.strip()
        elif sentence:
            sentence += line.strip()
    flush()
    return tuple(examples)


# --------------------------------------------------------------------------
# Posts the section parser loses text from
# --------------------------------------------------------------------------

_NAMES = "|".join(sorted(map(re.escape, _HEADINGS), key=len, reverse=True))
#: A section heading: a known name in any of the producer's brackets, possibly
#: followed by the start of its body, or alone on its line.
_POST_HEADING = re.compile(rf"^[\s　]*(?:[【［\[][\s　]*({_NAMES})[\s　]*[】］\]](.*)|({_NAMES})[\s　]*)$")
#: The main headings, when the producer ran one into the end of the line above.
_GLUED_HEADING = re.compile(r"(?<=[^\n\s　「『（(])(?=【(?:接続|意味|例文|説明)】)")
#: A line that is only a bracketed label (`【余裕のある人へ】`, `［練習］`).
_LABEL = re.compile(r"[【［\[][^】］\]]+[】］\]][\s　]*(?:[（(].*[）)])?")
#: A label that states the meaning itself (`【なんで＝どうして・なぜ】`).
_EQUATION = re.compile(r"[＝=]")
#: Pointers to other posts, printed above the first heading.
_REVIEW_POINTER = re.compile(r"^[＊*（(].*復習[：:]")
#: A line that continues the example above it across a blank line.
_EXAMPLE_CONTINUES = re.compile(r"^[→⇒＝=（(]")
#: The producer talking to the reader about the pattern, not an example of it.
_COMMENTARY = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]|文型|口語形|覚え(?:て|られ)|という意味|使われ|使います|使いましょう")
_IGNORED = re.compile(r"[\s　①-⑳❶-❿→⇒]")


def _squeeze(text: str | None) -> str:
    return _IGNORED.sub("", text or "")


def _post_lines(row: TermRow) -> list[str]:
    """A post's lines below its title, without the site's footer."""
    body = _GLUED_HEADING.sub("\n", row.exact_text.partition("\n")[2])
    return [line.strip() for line in (_strip_post_chrome(body) or "").split("\n")]


def _bold_by_line(row: TermRow) -> dict[str, tuple[str, ...]]:
    """What the producer made bold on each line of a post, by the line's text.

    A word bold in the explanation is often plain in an example, so each example
    is highlighted only where its own lines are bold.
    """
    bold: dict[str, dict[str, None]] = {}
    inside = False
    for line in row.marked_text.split("\n"):
        spans: list[str] = [""] if inside else []
        for character in line:
            if character == BOLD_START:
                inside = True
                spans.append("")
            elif character == BOLD_END:
                inside = False
            elif inside:
                spans[-1] += character
        key = _squeeze(line.replace(BOLD_START, "").replace(BOLD_END, ""))
        bold.setdefault(key, {}).update(dict.fromkeys(span.strip() for span in spans if span.strip()))
    return {key: tuple(spans) for key, spans in bold.items()}


def _preamble_end(lines: list[str]) -> int:
    return next((index for index, line in enumerate(lines) if _POST_HEADING.match(line)), len(lines))


def _title(row: TermRow) -> str:
    return _squeeze(re.split(r"[｜|]", row.exact_text.partition("\n")[0])[0])


def _is_layout_label(line: str) -> bool:
    return bool(_LABEL.fullmatch(line)) and not _EQUATION.search(line)


def _is_title(line: str, row: TermRow) -> bool:
    return bool(_LABEL.fullmatch(line)) and _squeeze(line)[1:-1] == _title(row)


def visible_loss(row: TermRow, point: GrammarPoint) -> list[str]:
    """The lines of a post that a reader of `point` cannot see.

    Section headings, the title, and the review pointers and lone labels above
    the first heading are the post's layout rather than its content.
    """
    shown = _squeeze("".join(filter(None, (point.meaning, point.structure, point.nuance,
                                           point.explanation, point.notes)))
                     + "".join(example.japanese for example in point.examples))
    lines = _post_lines(row)
    start = _preamble_end(lines)
    preamble_is_labels = all(
        not line or _is_layout_label(line) or _REVIEW_POINTER.match(line) for line in lines[:start]
    ) and start < len(lines)
    lost = []
    for index, line in enumerate(lines):
        if index < start and (preamble_is_labels or _REVIEW_POINTER.match(line) or _is_title(line, row)):
            continue
        heading = _POST_HEADING.match(line)
        text = _squeeze((heading.group(2) or "") if heading else line)
        if text and text not in shown:
            lost.append(line)
    return lost


def _blocks(lines: list[str]) -> list[list[str]]:
    """Lines grouped at blank lines."""
    blocks: list[list[str]] = [[]]
    for line in lines:
        if line:
            blocks[-1].append(line)
        elif blocks[-1]:
            blocks.append([])
    return [block for block in blocks if block]


def _post_examples(lines: list[str]) -> tuple[list[str], list[str]]:
    """An example section's examples, and whatever prose follows them.

    Numbered examples start at their circled digit; unnumbered ones are the
    blocks between blank lines. Each keeps its lines: dialogue turns and `→`
    rephrasings. The first label or commentary block ends the examples. What
    follows a label has its own numbering (【練習】 numbers its questions), so
    only the section's first block decides which kind this is.
    """
    items: list[list[str]] = []
    blocks = _blocks(lines)
    numbered = bool(blocks) and bool(_CIRCLED.match(blocks[0][0]))
    for position, block in enumerate(blocks):
        continues = bool(items) and bool(_EXAMPLE_CONTINUES.match(block[0]))
        said = "".join(line for line in block if "復習" not in line)
        starts = bool(_CIRCLED.match(block[0])) if numbered else not _COMMENTARY.search(said)
        if _LABEL.fullmatch(block[0]) or not (continues or starts):
            rest = "\n\n".join("\n".join(later) for later in blocks[position:])
            return ["\n".join(item) for item in items], rest.split("\n")
        for index, line in enumerate(block):
            if numbered and _CIRCLED.match(line):
                items.append([])
                line = _CIRCLED.sub("", line)
            elif not numbered and index == 0 and not continues:
                items.append([])
            if line:
                items[-1].append(_REPHRASING.sub("→", line))
    return ["\n".join(item) for item in items], []


def parse_post(row: TermRow, point: GrammarPoint) -> GrammarPoint:
    """`point` with its text read again from the producer's own lines."""
    lines = _post_lines(row)
    start = _preamble_end(lines)
    prose: list[str] = []
    fields: dict[str, str] = {}
    examples: list[str] | None = None

    def add_prose(body: list[str], heading: str = "") -> None:
        text = clean("\n".join(body))
        if text:
            prose.append(f"{heading}\n{text}" if heading else text)

    preamble = [line for line in lines[:start] if not _REVIEW_POINTER.match(line) and not _is_title(line, row)]
    if start == len(lines) or any(line and not _is_layout_label(line) for line in preamble):
        add_prose(preamble)

    while start < len(lines):
        match = _POST_HEADING.match(lines[start])
        name = match.group(1) or match.group(3)
        end = start + 1 + _preamble_end(lines[start + 1:])
        body = [(match.group(2) or "").strip(), *lines[start + 1:end]]
        start = end
        section = _HEADINGS[name]
        if section == "examples" and examples is None:
            examples, rest = _post_examples(body)
            add_prose(rest)
        elif section in ("meaning", "structure", "notes") and section not in fields:
            text = clean("\n".join(body))
            if text:
                fields[section] = text
        else:
            # 説明 is the prose itself. Every other section, and any repeat,
            # keeps its heading so its text stays labelled.
            add_prose(body, "" if section == "explanation" else f"【{name}】")

    bold = _bold_by_line(row)

    def example(text: str) -> Example:
        # As for every other post, the `→` rephrasings' own emphasis is not the
        # grammar point in context.
        spans = dict.fromkeys(span for line in text.split("\n") if not line.startswith("→")
                              for span in bold.get(_squeeze(line), ()))
        return Example(japanese=text, highlight=tuple(span for span in spans if span in text))

    provenance = {key: value for key, value in point.provenance.items()
                  if key not in ("usage", "notes", "colloquial")}
    return dataclasses.replace(
        point,
        meaning=fields.get("meaning"),
        structure=fields.get("structure"),
        notes=fields.get("notes"),
        explanation="\n\n".join(prose) or None,
        examples=tuple(map(example, filter(None, map(clean, examples or ())))),
        provenance=provenance,
    )


def reread_lossy_posts(
    rows: list[TermRow], parsed: list[GrammarPoint], points: list[GrammarPoint]
) -> tuple[list[GrammarPoint], dict[str, int]]:
    """Re-read each post its published extraction loses text from, keeping its place.

    `parsed` is what the section parser made of each row and `points` the same
    records after repairs and corrections. Loss is judged on `parsed`: a reviewed
    correction changes text on purpose, and re-reading the post would undo it.
    """
    from ..pipeline import point_to_json

    stats = {"posts": 0, "withoutAnyText": 0, "restoredSenses": 0}
    #: Published identity -> the content of the row that keeps it.
    keepers: dict[tuple[str, str], GrammarPoint] = {}
    result: list[GrammarPoint] = []
    for row, uncorrected, point in zip(rows, parsed, points):
        if not body_key(row):
            result.append(point)
            continue
        record = point_to_json(point)
        identity = (point.source_id, substance_hash(record))
        content = point
        if visible_loss(row, uncorrected):
            content = parse_post(row, point)
            still_lost = visible_loss(row, content)
            if still_lost:
                raise MalformedPayload(f"edewakaru: {row.member} {row.expression!r} still loses {still_lost[:3]}")
            # A correction for a re-read post applies to its new text, or fails.
            content = correct_point(content)
            stats["posts"] += 1
            stats["withoutAnyText"] += not (point.meaning or point.explanation or point.examples)
        keeper = keepers.setdefault(identity, content)
        if content is not point:
            same = all(getattr(content, name) == getattr(keeper, name)
                       for name in ("meaning", "structure", "explanation", "notes", "examples"))
            provenance = dict(content.provenance)
            if same:
                attachment = signature(point.structure)
                provenance["alignedAs"] = {
                    "substanceHash": identity[1],
                    "axes": list(partition_axes(record)),
                    "signature": sorted(attachment) if attachment else None,
                }
            else:
                provenance["attachOnly"] = True
                stats["restoredSenses"] += 1
            content = dataclasses.replace(content, provenance=provenance)
        result.append(content)
    return result, stats


__all__ = ["EdewakaruExtractor", "parse_post", "reread_lossy_posts", "visible_loss"]
