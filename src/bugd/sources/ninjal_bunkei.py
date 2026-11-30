"""NINJAL 日本語文型データベース (Nihongo Bunkei Database).

Source: 国立国語研究所 (NINJAL) *Nihongo Bunkei Database*, version 2026.01.26,
DOI 10.15084/0002000610, editors プラシャント・パルデシ / 砂川 有里子. 800 sentence
patterns, one XML file per headword inside a single distribution ZIP.

Unlike the community Yomitan-bank sources this one ships hand-authored teaching
XML, so it is a plain `Extractor` rather than a `CommunityBankExtractor`. Each
`<Entry>` carries one or more `<Sense>` blocks:

    <SentencePattern>～〓間〔あいだ〕</SentencePattern>   headword (may carry furigana)
    <Reading>～あいだ</Reading>                          kana reading
    <Sense>
      <SenceCategory>〓時〔とき〕｜〓期間〔きかん〕</SenceCategory>  semantic label
      <Level>4</Level>                                 NINJAL difficulty 1–5
      <Style>…</Style>                                  文体
      <Usage>…</Usage>                                  what the pattern means
      <UsageNotes>…</UsageNotes>                        使うときの注意
      <CommonlyUsedWordsTogether>…</CommonlyUsedWordsTogether>  よく一緒に使う言葉
      <Orthography>…</Orthography>                      表記
      <AlternativeForm>…</AlternativeForm>              別の形
      <SimilarExpressions>…</SimilarExpressions>        似ている表現
      <ContrastingExpression>…</ContrastingExpression>  対比表現
      <Connection>
        <ConnectionType>Vる〓間〔あいだ〕…</ConnectionType> 接続型
        <ExampleSet>
          <SceneDescription>…</SceneDescription>
          <Example>…｛〓間〔あいだ〕｝…</Example>
          <ExampleNote>…</ExampleNote>
        </ExampleSet>
      </Connection>
    </Sense>

Producer conventions, per the distribution readme:

* Furigana is written inline as ``〓漢字〔かな〕``; flat plain-text fields keep
  the base form and drop the parenthetical reading, while the structured
  ``provenance["ninjalEntry"]`` payload and ``Example.japanese_html`` preserve
  every reading as ``<ruby>漢字<rt>かな</rt></ruby>``.
* The grammar point inside an example is wrapped in ``｛…｝``; those substrings
  become an `Example.highlight` and `<span class="bugd-hl">…</span>` rather
  than being re-derived by string search.
* Omitted endings use ``<s>…</s>`` (two entries carry the typo ``</s/>`` which
  is repaired to ``</s>`` in the structured layout).
* Line breaks are encoded ``&#10;`` and decoded by the XML parser.

The flat fields (`expression`, `reading`, `meaning`, `structure`, `notes`,
`examples`) are kept identical to prior releases so every published keymap
alignment, URL, headline, popup override and cached English translation stays
unchanged. The complete per-sense, per-connection structured layout (inspired by
`W1ght/ninjal-bunkei-yomitan`) is stored in `provenance["ninjalEntry"]` and
rendered once on both cards and website articles without repeating the flat
fields.

Level is NINJAL's own teaching-difficulty axis (1–5), **not** a JLPT level, so —
exactly as DoJG's print-volume tag is — it is recorded in provenance and never
coerced onto the JLPT scale (the fail-closed "levels are read, never guessed"
policy the community base enforces).
"""

from __future__ import annotations

import html
import io
import re
import zipfile
import xml.etree.ElementTree as ET

from ..jsonio import MalformedPayload, dump_json
from ..model import Example, GrammarPoint
from ..richtext import html_to_text
from .base import Extractor, ExtractResult, load_source_lock
from .community import JSONL_NAME, clean
from .registry import register_extractor

#: The one locked ZIP holding every per-headword XML file.
_ARCHIVE = "nihongo_bunkei_database20260126.zip"

#: `〓漢字〔かな〕` → `漢字`: keep the base form, drop the reading annotation.
_FURIGANA = re.compile(r"〓([^〔〓]*)〔([^〕]*)〕")
#: The grammar point highlighted inside an example sentence.
_HIGHLIGHT = re.compile(r"｛([^｝]*)｝")
#: Inline tokens permitted inside NINJAL XML text once highlights are peeled.
_INLINE_TOKEN = re.compile(r"(<s>|</s>|〓[^〔〓]*〔[^〕]*〕)")

#: The one malformed title in the official 2026.01.26 XML distribution.
#: `strip_furigana` on the raw string yields `〜と言ではない`, which published
#: alignment and `popup-overrides.json` pin as `expression`; the structured
#: display layout repairs it to `〜と言っても過言ではない` with full furigana.
_MALFORMED_TITLE_RAW = "〜と〓言〔い</rt>っても<ruby>過言<rt>かごん〕ではない"
_MALFORMED_TITLE_FIXED = "〜と〓言〔い〕っても〓過言〔かごん〕ではない"

#: The one non-empty entry-level `<Category>` value in the distribution.
_UNCLASSIFIED_CATEGORY_RAW = "〓分類〔ぶんるい〕〓未定〔みてい〕"
_UNCLASSIFIED_CATEGORY_PLAIN = "分類未定"

#: Closed XML schema allowlists — unknown tags fail extraction rather than being
#: silently dropped.
_ENTRY_TAGS = frozenset({"SentencePattern", "Reading", "GeneralExplanation", "Category", "Sense"})
_SENSE_TAGS = frozenset(
    {
        "SenceCategory",
        "Level",
        "Style",
        "Usage",
        "UsageNotes",
        "CommonlyUsedWordsTogether",
        "Orthography",
        "AlternativeForm",
        "SimilarExpressions",
        "ContrastingExpression",
        "Connection",
    }
)
_CONNECTION_TAGS = frozenset({"ConnectionType", "ExampleSet"})
_EXAMPLE_SET_TAGS = frozenset({"SceneDescription", "Example", "ExampleNote"})


def member_name(info: zipfile.ZipInfo) -> str:
    """Recover a member's real (CP932) filename.

    779 of the distribution's 800 members carry the UTF-8 name flag and decode
    correctly; the other 21 do not, so `zipfile` decodes their Shift-JIS bytes
    as cp437 and produces mojibake like ``Åóé╡Åπé¬éΦé▄é╖`` for 召し上がります.
    Re-encoding that cp437 string recovers the original bytes, which then
    decode as CP932 — verified to roundtrip for every member and to keep all
    800 stems unique.
    """
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("cp932")
    except UnicodeEncodeError:
        return info.filename


def strip_furigana(text: str) -> str:
    """Drop inline ``〓base〔reading〕`` annotations, keeping the base form.

    A lone ``〓`` marker with no ``〔…〕`` (never observed but cheap to guard) is
    also removed so it can never leak into rendered text.
    """
    return _FURIGANA.sub(r"\1", text).replace("〓", "")


def _check_plain_segment(segment: str, *, where: str) -> None:
    """Fail closed if stray producer markup survived tokenization."""
    for ch in ("〓", "〔", "〕", "｛", "｝", "<", ">"):
        if ch in segment:
            raise MalformedPayload(
                f"ninjal_bunkei ({where}): unrecognised inline markup {ch!r} in {segment!r}"
            )


def _convert_inline(raw: str, *, where: str) -> str:
    """Convert `〓base〔reading〕` and `<s>…</s>` to safe HTML; fail on unknowns."""
    out: list[str] = []
    strike_depth = 0
    pos = 0
    for match in _INLINE_TOKEN.finditer(raw):
        plain = raw[pos : match.start()]
        if plain:
            _check_plain_segment(plain, where=where)
            out.append(html.escape(plain, quote=False))
        token = match.group(1)
        if token == "<s>":
            strike_depth += 1
            out.append("<s>")
        elif token == "</s>":
            if strike_depth <= 0:
                raise MalformedPayload(f"ninjal_bunkei ({where}): unmatched </s> in {raw!r}")
            strike_depth -= 1
            out.append("</s>")
        else:
            m = _FURIGANA.fullmatch(token)
            assert m is not None
            base, reading = m.group(1), m.group(2)
            _check_plain_segment(base, where=where)
            _check_plain_segment(reading, where=where)
            if not base:
                raise MalformedPayload(f"ninjal_bunkei ({where}): empty furigana base in {raw!r}")
            if not reading:
                # Official XML occasionally leaves an empty reading (`〓有名〔〕`).
                out.append(html.escape(base, quote=False))
            else:
                out.append(
                    f"<ruby>{html.escape(base, quote=False)}"
                    f"<rt>{html.escape(reading, quote=False)}</rt></ruby>"
                )
        pos = match.end()
    tail = raw[pos:]
    if tail:
        _check_plain_segment(tail, where=where)
        out.append(html.escape(tail, quote=False))
    if strike_depth != 0:
        raise MalformedPayload(f"ninjal_bunkei ({where}): unclosed <s> in {raw!r}")
    return "".join(out)


def to_ruby_html(raw: str, *, allow_highlight: bool = False, where: str = "text") -> str:
    """Convert NINJAL inline markup into clean HTML with `<ruby>` and `<s>`.

    Repairs the two known `</s/>` closer typos into `</s>`. When
    `allow_highlight=True`, `｛…｝` grammar highlights become
    `<span class="bugd-hl">…</span>`. Fails closed on any unrecognised tag or
    unmatched markup marker.
    """
    cleaned = clean(raw.replace("</s/>", "</s>"))
    if not cleaned:
        return ""
    if not allow_highlight:
        return _convert_inline(cleaned, where=where)

    out: list[str] = []
    pos = 0
    for match in _HIGHLIGHT.finditer(cleaned):
        before = cleaned[pos : match.start()]
        if before:
            out.append(_convert_inline(before, where=where))
        inner = _convert_inline(match.group(1), where=where)
        if inner:
            out.append(f'<span class="bugd-hl">{inner}</span>')
        pos = match.end()
    after = cleaned[pos:]
    if after:
        out.append(_convert_inline(after, where=where))
    return "".join(out)


def _plain_and_html(raw: str | None, *, where: str) -> tuple[str | None, str | None]:
    """Return `(plain_text, ruby_html)` for an optional XML field."""
    if not raw or not raw.strip():
        return None, None
    repaired = raw.replace("</s/>", "</s>")
    plain = clean(strip_furigana(repaired))
    if not plain:
        return None, None
    ruby = to_ruby_html(repaired, where=where)
    return plain, ruby


def _validate_children(parent: ET.Element, allowed: frozenset[str], *, where: str) -> None:
    for child in parent:
        if child.tag not in allowed:
            raise MalformedPayload(
                f"ninjal_bunkei ({where}): unexpected XML tag <{child.tag}> inside <{parent.tag}>"
            )


def example_from_text(raw: str) -> Example | None:
    """Turn one `<Example>` into an Example, lifting its ``｛…｝`` highlights."""
    highlights = tuple(
        clean(strip_furigana(match)) or ""
        for match in _HIGHLIGHT.findall(raw)
    )
    highlights = tuple(text for text in highlights if text)
    japanese = clean(strip_furigana(raw).replace("｛", "").replace("｝", ""))
    if not japanese:
        return None
    japanese_html = to_ruby_html(raw, allow_highlight=True, where="Example")
    if html_to_text(japanese_html) != " ".join(japanese.split()):
        raise MalformedPayload(
            f"ninjal_bunkei (Example): ruby HTML surface {html_to_text(japanese_html)!r} "
            f"differs from plain text {japanese!r}"
        )
    return Example(
        japanese=japanese,
        english=None,
        highlight=highlights,
        japanese_html=japanese_html,
    )


@register_extractor
class NinjalBunkeiExtractor(Extractor):
    name = "ninjal_bunkei"
    label = "NINJAL 日本語文型データベース"

    def extract(self) -> ExtractResult:
        lock = load_source_lock(self.input_dir)
        if _ARCHIVE not in lock:
            raise MalformedPayload(
                f"{self.name}: locked archive is missing: {_ARCHIVE}"
            )
        raw = self.read_locked_bytes(_ARCHIVE)

        points: list[GrammarPoint] = []
        members = 0
        skipped = 0
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = sorted(
                (
                    info
                    for info in archive.infolist()
                    if not info.is_dir() and info.filename.endswith(".xml")
                ),
                key=member_name,
            )
            for info in entries:
                members += 1
                point = self._parse_entry(archive.read(info.filename), member_name(info))
                if point is None:
                    skipped += 1
                    continue
                points.append(point)

        self.write_jsonl(points)
        return ExtractResult(
            source=self.name,
            points=points,
            consumed={_ARCHIVE: lock[_ARCHIVE]["sha256"]},
            stats={
                "members": members,
                "points": len(points),
                "skipped": skipped,
                "withExamples": sum(1 for point in points if point.examples),
                "withJlpt": sum(1 for point in points if point.jlpt),
            },
        )

    def _parse_entry(self, raw: bytes, filename: str) -> GrammarPoint | None:
        try:
            root = ET.fromstring(raw)
        except ET.ParseError as exc:  # a corrupt member is a build defect
            raise MalformedPayload(f"{self.name}: {filename} is not valid XML: {exc}")

        if root.tag != "Entry":
            raise MalformedPayload(f"{self.name}: {filename} root tag is <{root.tag}>, expected <Entry>")
        _validate_children(root, _ENTRY_TAGS, where=filename)

        general = (root.findtext("GeneralExplanation") or "").strip()
        if general:
            raise MalformedPayload(
                f"{self.name}: {filename} has non-empty <GeneralExplanation>: {general!r}"
            )

        entry_category_raw = (root.findtext("Category") or "").strip()
        unclassified_category: str | None = None
        if entry_category_raw:
            if entry_category_raw != _UNCLASSIFIED_CATEGORY_RAW:
                raise MalformedPayload(
                    f"{self.name}: {filename} has unexpected <Category>: {entry_category_raw!r}"
                )
            # Explicitly ignored in display (v2 omits this "unclassified" placeholder)
            # and recorded in provenance so no XML value is silently dropped.
            unclassified_category = _UNCLASSIFIED_CATEGORY_PLAIN

        raw_pattern = (root.findtext("SentencePattern") or "").strip()
        pattern = strip_furigana(raw_pattern)
        reading = clean(strip_furigana((root.findtext("Reading") or "").strip()))
        expression = clean(pattern) or reading
        if not expression:
            return None

        fixed_pattern_raw = (
            _MALFORMED_TITLE_FIXED if raw_pattern == _MALFORMED_TITLE_RAW else raw_pattern
        )
        title_plain, title_html = _plain_and_html(fixed_pattern_raw, where=f"{filename}:SentencePattern")
        if not title_plain:
            title_plain = expression
            title_html = html.escape(expression, quote=False)

        senses = root.findall("Sense")
        # Per-sense substance is flattened into the single-record contract: each
        # sense contributes a labelled block, so a multi-sense pattern keeps all
        # its senses instead of collapsing to the first. Keeping these flat
        # fields identical preserves published alignment, URLs and cache keys.
        categories: list[str] = []
        levels: list[str] = []
        meaning_parts: list[str] = []
        notes_parts: list[str] = []
        structure_parts: list[str] = []
        examples: list[Example] = []
        ninjal_senses: list[dict[str, object]] = []

        for index, sense in enumerate(senses):
            _validate_children(sense, _SENSE_TAGS, where=f"{filename}:Sense[{index + 1}]")
            prefix = f"[{index + 1}] " if len(senses) > 1 else ""
            sense_where = f"{filename}:Sense[{index + 1}]"

            category, category_html = _plain_and_html(
                sense.findtext("SenceCategory"), where=f"{sense_where}:SenceCategory"
            )
            if category:
                categories.append(category)
            level_raw = (sense.findtext("Level") or "").strip()
            level_num: int | None = None
            if level_raw:
                if level_raw not in {"1", "2", "3", "4", "5"}:
                    raise MalformedPayload(
                        f"{self.name}: {sense_where} has unexpected <Level>: {level_raw!r}"
                    )
                levels.append(level_raw)
                level_num = int(level_raw)

            style, style_html = _plain_and_html(sense.findtext("Style"), where=f"{sense_where}:Style")
            usage, usage_html = _plain_and_html(sense.findtext("Usage"), where=f"{sense_where}:Usage")
            if usage:
                meaning_parts.append(prefix + usage if prefix else usage)
            usage_notes, usage_notes_html = _plain_and_html(
                sense.findtext("UsageNotes"), where=f"{sense_where}:UsageNotes"
            )
            if usage_notes:
                notes_parts.append(prefix + usage_notes if prefix else usage_notes)

            common_words, common_words_html = _plain_and_html(
                sense.findtext("CommonlyUsedWordsTogether"),
                where=f"{sense_where}:CommonlyUsedWordsTogether",
            )
            orthography, orthography_html = _plain_and_html(
                sense.findtext("Orthography"), where=f"{sense_where}:Orthography"
            )
            alternative_form, alternative_form_html = _plain_and_html(
                sense.findtext("AlternativeForm"), where=f"{sense_where}:AlternativeForm"
            )
            similar_exprs, similar_exprs_html = _plain_and_html(
                sense.findtext("SimilarExpressions"), where=f"{sense_where}:SimilarExpressions"
            )
            contrasting_expr, contrasting_expr_html = _plain_and_html(
                sense.findtext("ContrastingExpression"),
                where=f"{sense_where}:ContrastingExpression",
            )

            connections_data: list[dict[str, object]] = []
            for conn_index, connection in enumerate(sense.findall("Connection")):
                conn_where = f"{sense_where}:Connection[{conn_index + 1}]"
                _validate_children(connection, _CONNECTION_TAGS, where=conn_where)
                raw_conn_type = (connection.findtext("ConnectionType") or "").strip()
                # Preserve exact legacy string (including the 2 `</s/>` typos)
                # in `structure` so `substance_hash` is byte-identical.
                legacy_conn_type = clean(strip_furigana(raw_conn_type))
                if legacy_conn_type:
                    structure_parts.append(legacy_conn_type)
                conn_type, conn_type_html = _plain_and_html(
                    raw_conn_type, where=f"{conn_where}:ConnectionType"
                )

                conn_examples: list[dict[str, object]] = []
                for ex_set_index, example_set in enumerate(connection.findall("ExampleSet")):
                    es_where = f"{conn_where}:ExampleSet[{ex_set_index + 1}]"
                    _validate_children(example_set, _EXAMPLE_SET_TAGS, where=es_where)
                    scene, scene_html = _plain_and_html(
                        example_set.findtext("SceneDescription"),
                        where=f"{es_where}:SceneDescription",
                    )
                    ex_note, ex_note_html = _plain_and_html(
                        example_set.findtext("ExampleNote"),
                        where=f"{es_where}:ExampleNote",
                    )
                    ex_elements = example_set.findall("Example")
                    parsed_in_set: list[int] = []
                    for element in ex_elements:
                        example = example_from_text(element.text or "")
                        if example is not None:
                            parsed_in_set.append(len(examples))
                            examples.append(example)
                    if not parsed_in_set:
                        if scene or ex_note:
                            raise MalformedPayload(
                                f"{self.name}: {es_where} has SceneDescription/ExampleNote without an Example"
                            )
                        continue
                    for pos_in_set, ex_idx in enumerate(parsed_in_set):
                        ex_entry: dict[str, object] = {"index": ex_idx}
                        if pos_in_set == 0 and scene:
                            ex_entry["sceneDescription"] = scene
                            ex_entry["sceneDescriptionHtml"] = scene_html
                        if pos_in_set == len(parsed_in_set) - 1 and ex_note:
                            ex_entry["exampleNote"] = ex_note
                            ex_entry["exampleNoteHtml"] = ex_note_html
                        conn_examples.append(ex_entry)

                if conn_type or conn_examples:
                    conn_dict: dict[str, object] = {}
                    if conn_type:
                        conn_dict["connectionType"] = conn_type
                        conn_dict["connectionTypeHtml"] = conn_type_html
                    if conn_examples:
                        conn_dict["examples"] = conn_examples
                    connections_data.append(conn_dict)

            sense_dict: dict[str, object] = {}
            if len(senses) > 1:
                sense_dict["number"] = index + 1
            if category:
                sense_dict["category"] = category
                sense_dict["categoryHtml"] = category_html
            if level_num is not None:
                sense_dict["level"] = level_num
            if style:
                sense_dict["style"] = style
                sense_dict["styleHtml"] = style_html
            if usage:
                sense_dict["usage"] = usage
                sense_dict["usageHtml"] = usage_html
            if usage_notes:
                sense_dict["usageNotes"] = usage_notes
                sense_dict["usageNotesHtml"] = usage_notes_html
            if common_words:
                sense_dict["commonlyUsedWords"] = common_words
                sense_dict["commonlyUsedWordsHtml"] = common_words_html
            if orthography:
                sense_dict["orthography"] = orthography
                sense_dict["orthographyHtml"] = orthography_html
            if alternative_form:
                sense_dict["alternativeForm"] = alternative_form
                sense_dict["alternativeFormHtml"] = alternative_form_html
            if similar_exprs:
                sense_dict["similarExpressions"] = similar_exprs
                sense_dict["similarExpressionsHtml"] = similar_exprs_html
            if contrasting_expr:
                sense_dict["contrastingExpression"] = contrasting_expr
                sense_dict["contrastingExpressionHtml"] = contrasting_expr_html
            if connections_data:
                sense_dict["connections"] = connections_data
            ninjal_senses.append(sense_dict)

        ninjal_entry: dict[str, object] = {
            "title": title_plain,
            "titleHtml": title_html,
            "senses": ninjal_senses,
        }
        if reading and reading != title_plain:
            ninjal_entry["reading"] = reading

        provenance: dict[str, object] = {
            "sourceLabel": self.label,
            "sourceFile": filename,
            "ninjalEntry": ninjal_entry,
        }
        if categories:
            provenance["senseCategories"] = categories
        if levels:
            # NINJAL's teaching-difficulty axis, kept verbatim as provenance —
            # deliberately NOT mapped onto JLPT, which this source does not
            # publish.
            provenance["ninjalLevels"] = levels
        if unclassified_category:
            provenance["unclassifiedCategory"] = unclassified_category

        return GrammarPoint(
            source=self.name,
            source_id=filename[:-4] if filename.endswith(".xml") else filename,
            expression=expression,
            reading=reading if reading and reading != expression else None,
            meaning="\n\n".join(meaning_parts) or None,
            structure="\n".join(dict.fromkeys(structure_parts)) or None,
            notes="\n\n".join(notes_parts) or None,
            jlpt=None,
            examples=tuple(examples),
            provenance=provenance,
        )

    def write_jsonl(self, points: list[GrammarPoint]) -> None:
        """Write this source's records as JSONL beside its locked bytes.

        Mirrors `CommunityBankExtractor.write_jsonl` so a reviewer can read one
        source's normalized records without running the merge stage.
        """
        from ..pipeline import point_to_json

        path = self.input_dir / JSONL_NAME
        path.write_text(
            "".join(dump_json(point_to_json(point)) + "\n" for point in points),
            encoding="utf-8",
        )


__all__ = [
    "NinjalBunkeiExtractor",
    "example_from_text",
    "member_name",
    "strip_furigana",
    "to_ruby_html",
]
