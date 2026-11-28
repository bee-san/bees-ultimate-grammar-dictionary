"""DoJG: DOJG v2's text on the identities the published v1.01 rows aligned with."""

from __future__ import annotations

import json
import pathlib

import pytest

from bugd.jsonio import MalformedPayload
from bugd.keymap import identity_hash
from bugd.pipeline import point_from_json, point_to_json
from bugd.sources.dojg import (
    EDITORIAL_HEADING,
    TURN_SEPARATOR,
    V1_MEMBER,
    V2_ARCHIVE,
    DojgExtractor,
    load_editions,
    parse_v2_content,
    v1_point,
)
from bugd.sources.polarity_repair import repair_point
from bugd.sources.yomitan_bank import read_term_bank

SOURCE_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "sources" / "dojg"
needs_v2 = pytest.mark.skipif(not (SOURCE_DIR / V2_ARCHIVE).is_file(), reason="DOJG v2 archive not present")


def div(cls, *content, **extra):
    return {"tag": "div", "data": {"class": cls}, "content": list(content), **extra}


def span(cls, *content, **extra):
    return {"tag": "span", "data": {"class": cls}, "content": list(content), **extra}


def section(cls, title, *items):
    return {"tag": "details", "data": {"class": f"section {cls}"}, "content": [
        {"tag": "summary", "content": [title]}, div("body", *items)]}


def line(japanese, english, *, speaker=None):
    ja = [span("speaker", speaker)] if speaker else []
    return div("line", div("line-ja", *ja, span("ja", *japanese)), div("en", english))


def body(*extra_blocks):
    root = div(
        "dojg",
        div("head", span("headword", "くらい"), span("romaji", "kurai"), span("pos", span("abbrev", "prt.")),
            span("source", "Basic pp. 250–253")),
        div("meaning", span("label", "Meaning"), span("", "a particle that indicates an approximate extent")),
        div("equivalents", span("label", "Equivalents"), span("", "approximately", span("sep", "; "), "about")),
        div("related", span("label", "Related"), span("", span("note-term", "ほど"))),
        section("key-sentences", "Key Sentences", div("ks", span("label", "(A)"), div("item-body",
            line(["９時間", span("highlight", "くらい"), "かかる。"], "It takes about nine hours.")))),
        section("formation", "Formation", div("formation-item", span("label", "(i)"), div("item-body",
            div("pattern", "Number ", span("highlight", "くらい")),
            div("fex", span("ja", "4 冊", span("highlight", "くらい")), span("en", "about four volumes"))))),
        section("examples", "Examples", div("ex", span("label", "(a)"), div("item-body",
            line(["いくらくらいですか。"], "About how much is it?", speaker="A:"),
            line(["５千万円くらいでしょう。"], "Probably about fifty million yen.", speaker="B:")))),
        section("notes", "Notes", div("notes", {"tag": "ol", "content": [
            {"tag": "li", "content": ["食べ", span("", "る", style={"textDecorationLine": "line-through"}), " + ます"]},
            {"tag": "li", "content": [div("figure grammar-diagram",
                {"tag": "img", "path": "img/basic-kurai-0.png", "alt": "Degrees of extent"})]},
        ]})),
        *extra_blocks,
    )
    return [{"type": "structured-content", "content": root}]


CORRECTION = {"tag": "details", "data": {"class": "section chu chu-correction"}, "content": [
    {"tag": "summary", "content": ["Correction · supported"]},
    div("body", div("chu-note", div("p", "The notes overstate this.")),
        div("chu-sources", span("label", "Sources"), span("", "大辞林 第四版")))]}


def test_a_v2_body_maps_onto_fields_and_keeps_the_compilers_box_apart():
    content = parse_v2_content(body(CORRECTION), "test")
    assert content.explanation == "a particle that indicates an approximate extent"
    assert content.meaning == "approximately; about"
    assert content.pages == "Basic pp. 250–253"
    key, dialogue = content.examples
    assert key.japanese == "９時間くらいかかる。" and key.highlight == ("くらい",)
    assert key.english == "It takes about nine hours."
    assert dialogue.japanese == f"A:いくらくらいですか。{TURN_SEPARATOR}B:５千万円くらいでしょう。"
    assert dialogue.english == f"A: About how much is it?{TURN_SEPARATOR}B: Probably about fifty million yen."
    assert content.structure == "(i) Number くらい\n4 冊くらい | about four volumes"
    notes = content.notes
    # The omitted ending stays struck; the figure leaves a numbered line where it stood.
    assert "食べ<s>る</s> + ます" in notes
    assert "<div>[Figure 1: Degrees of extent]</div>" in notes
    assert "Not reproduced" not in notes
    assert content.figures == ({"path": "img/basic-kurai-0.png", "alt": "Degrees of extent", "figure": 1},)
    # The authors' notes and Related come first; the compiler's box follows under its own heading.
    heading = notes.index(EDITORIAL_HEADING)
    assert notes.index("食べ") < notes.index("Related:") < heading < notes.index("The notes overstate this.")
    assert content.editorial == ({"kind": "correction", "label": "Correction · supported",
                                  "text": "The notes overstate this.", "sources": "大辞林 第四版"},)
    assert "overstate" not in (content.explanation + content.meaning + content.structure)


def test_unknown_v2_markup_fails_closed():
    with pytest.raises(MalformedPayload, match="unknown top-level block"):
        parse_v2_content(body(div("mystery", "x")), "test")
    with pytest.raises(MalformedPayload, match="unknown span class"):
        parse_v2_content(body(section("notes", "Notes", span("mystery", "x"))), "test")


@pytest.fixture(scope="module")
def extracted():
    return DojgExtractor(SOURCE_DIR).extract()


@needs_v2
def test_every_v1_row_keeps_its_published_identity(extracted):
    table = load_editions()
    v1_rows = read_term_bank((SOURCE_DIR / V1_MEMBER).read_bytes(), member=V1_MEMBER)
    head = extracted.points[: len(v1_rows)]
    assert [point.row_uid for point in head] == [f"dojg:{n}" for n in range(1, len(v1_rows) + 1)]
    for point, row, mapping in zip(head, v1_rows, table["rows"]):
        published = repair_point(v1_point(row))
        assert (point.source_id, point.expression, point.reading, point.variants, point.tags) == (
            published.source_id, published.expression, published.reading, published.variants, published.tags)
        if mapping["v2Sequence"] is None:
            continue
        assert point.provenance["edition"] == "dojg-v2.0"
        assert point.provenance["v2Sequence"] == mapping["v2Sequence"]
        assert identity_hash(point_to_json(point)) == mapping["alignedAs"]["substanceHash"]


@needs_v2
def test_rows_v2_has_no_entry_for_keep_their_v1_text(extracted):
    kept = [point for point in extracted.points if point.provenance.get("edition") == "DOJG_v1.01"]
    assert sorted(point.source_id for point in kept) == ["しい", "そして", "たって", "だい", "より"]
    v1_rows = read_term_bank((SOURCE_DIR / V1_MEMBER).read_bytes(), member=V1_MEMBER)
    for point in kept:
        published = repair_point(v1_point(v1_rows[int(point.row_uid.split(":")[1]) - 1]))
        assert (point.meaning, point.explanation, point.structure, point.examples) == (
            published.meaning, published.explanation, published.structure, published.examples)
    # v1 より (2) is the spatial/temporal sense; v2 has only より "than".
    (yori,) = [point for point in kept if point.source_id == "より"]
    assert yori.explanation.startswith("より (2)")


@needs_v2
def test_counts_and_attach_only_rows(extracted):
    stats = extracted.stats
    assert (stats["v1Rows"], stats["v2Entries"], stats["v2Text"], stats["v1Text"]) == (535, 634, 530, 5)
    assert (stats["attachOnly"], stats["skippedSpellings"], stats["points"]) == (216, 12, 751)
    appended = extracted.points[535:]
    assert all(point.provenance["attachOnly"] is True and not point.variants for point in appended)
    placed = {point.expression: point.provenance["attachUnder"] for point in appended
              if "attachUnder" in point.provenance}
    assert placed == {"ください": "てください", "と言わず": "といわず"}


@needs_v2
def test_compiler_boxes_are_attributed_and_never_blended_into_the_authors_text(extracted):
    boxed = [point for point in extracted.points if point.provenance.get("editorialNotes")]
    assert len({point.provenance["v2Sequence"] for point in boxed}) == 29
    for point in boxed:
        assert point.provenance["editorialAttribution"] == EDITORIAL_HEADING
        assert point.notes.count(EDITORIAL_HEADING) == len(point.provenance["editorialNotes"])
        authors = "\n".join([point.meaning or "", point.explanation or "", point.structure or "",
                             *(example.japanese + (example.english or "") for example in point.examples)])
        for note in point.provenance["editorialNotes"]:
            assert note["kind"] in ("correction", "dated")
            assert note["text"][:60] not in authors


@needs_v2
def test_every_figure_is_listed_for_publication_with_its_numbered_line(extracted):
    figured = [point for point in extracted.points if point.provenance.get("illustrations")]
    paths = {item["path"] for point in figured for item in point.provenance["illustrations"]}
    assert len(paths) == 14 and len(figured) == 14
    assert DojgExtractor.illustration_archive == "dojg_v2.zip"
    for point in figured:
        numbers = sorted({item["figure"] for item in point.provenance["illustrations"]})
        assert numbers == list(range(1, len(numbers) + 1))
        for number in numbers:
            assert point.notes.count(f"<div>[Figure {number}: ") == 1
        assert "[Figure: " not in point.notes and "Not reproduced" not in point.notes
    # である prints two figures; each keeps its own picture and caption.
    de_aru = next(point for point in figured if point.expression == "である")
    assert [(item["figure"], item["path"]) for item in de_aru.provenance["illustrations"]] == [
        (1, "img/intermediate-de-aru-0.png"), (2, "img/intermediate-de-aru-1.png")]


@needs_v2
def test_the_sidecar_round_trips(extracted):
    sidecar = [point_from_json(json.loads(text)) for text in (SOURCE_DIR / "points.jsonl").read_text().splitlines()]
    assert sidecar == extracted.points


@needs_v2
def test_a_table_that_no_longer_matches_the_banks_fails_closed(tmp_path):
    table = load_editions()
    drifted = dict(table, rows=[dict(table["rows"][0], expression="ぐらい"), *table["rows"][1:]])
    (tmp_path / "rows.json").write_text(json.dumps(drifted, ensure_ascii=False))
    undecided = dict(table, spellings=table["spellings"][1:])
    (tmp_path / "spellings.json").write_text(json.dumps(undecided, ensure_ascii=False))
    for name, message in (("rows.json", "does not match the v1 bank"), ("spellings.json", "does not decide")):
        extractor = DojgExtractor(SOURCE_DIR)
        extractor.editions_path = tmp_path / name
        extractor.write_jsonl = lambda points: None  # leave the reviewed sidecar alone
        with pytest.raises(MalformedPayload, match=message):
            extractor.extract()
