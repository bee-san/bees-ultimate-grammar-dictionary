from __future__ import annotations

import collections
import json
import pathlib
import re
import zipfile

import pytest

from bugd.banks import build_term_entry
from bugd.jsonio import MalformedPayload
from bugd.keymap import ATTACH_ONLY_ORDER, is_publication_neutral
from bugd.merge import MergedEntry
from bugd.pipeline import point_from_json
from bugd.popup_lookup import load_overrides
from bugd.richtext import html_to_content
from bugd.sources.all_about_particles import (
    ARCHIVE_NAME, BANK_MEMBER, AllAboutParticlesExtractor, parse_body, parse_rows, plain,
)
from bugd.website import prose

SOURCE_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "sources" / "all_about_particles"
requires_archive = pytest.mark.skipif(
    not (SOURCE_DIR / ARCHIVE_NAME).is_file(), reason="All About Particles archive not present")

BR = {"tag": "br"}


def bold(text):
    return {"tag": "span", "style": {"fontWeight": "bold"}, "content": text}


def italic(text):
    return {"tag": "span", "style": {"fontStyle": "italic"}, "content": text}


def example(before, particle, after, english, *tail):
    content = [before, bold(particle), after, BR, {"tag": "span", "style": {"color": "#808080"}, "content": english}]
    return {"tag": "li", "content": [*content, *([BR, *tail] if tail else [])]}


def examples(*items):
    return {"tag": "details", "content": [
        {"tag": "summary", "content": "Examples"}, {"tag": "ul", "content": list(items)}]}


def glossary(*content):
    return [{"type": "structured-content", "content": list(content)}]


def row(expression, body, tags=""):
    return [expression, expression, tags, "", 0, body, 0, ""]


BODY = glossary("1. Indicates a place.", examples(example("図書館", "に", "いる。", "I’m in the library.")))
OTHER = glossary("1. Adds emphasis.", examples(example("いい", "に", "。", "Good.")))
INDEX = glossary("1. Ni (nimo) に（にも）", BR, bold("Sentence-ending Particles"), BR, "2. Ni に")


def test_a_sense_keeps_its_own_examples_and_the_notes_between_them():
    body = parse_body(glossary(
        bold("I. Marks the subject."), BR,
        "1. Used with ", italic("aru"), ".",
        examples(
            bold("Note:"), " Compare ", italic("de"), " (#12).", BR, bold("a)"), " Things.",
            example("本", "が", "ある。", "There’s a book.",
                    bold("Note:"), " ", italic("Wa"), " can replace ", italic("ga"), ":"),
            example("本", "は", "ある。", "There IS a book."),
        ),
        "*2. Used with people.",
        examples(example("人", "が", "いる。", "Someone’s there.")),
    ))
    assert body["senses"] == 2 and body["examples"] == 3
    html = body["explanation"]
    # The note that opens a sense is readable without unfolding its examples.
    assert html.index("Compare <i>de</i> (#12).") < html.index("<details>") < html.index("<b>a)</b> Things.")
    # A note between two examples stays between them.
    assert html.index("There’s a book.") < html.index("can replace <i>ga</i>:") < html.index("There IS a book.")
    assert html.index("There IS a book.") < html.index("*2. Used with people.") < html.index("Someone’s there.")
    assert '本<span class="bugd-hl">が</span>ある。' in html


def test_forms_sharing_a_body_are_one_particle_even_when_apart():
    points, stats = parse_rows([
        row("!parti", INDEX), row("に", BODY, "に にも"), row("に", OTHER, "Sentence-ending"), row("にも", BODY, "に にも"),
    ])
    assert [(p.source_id, p.expression, p.variants) for p in points] == [("1", "に", ("にも",)), ("2", "に", ())]
    assert [p.provenance["sectionTitle"] for p in points] == [
        "1. Ni (nimo) に（にも）", "2. Ni に (sentence-ending particle)"]
    assert stats["lookupForms"] == 3


@pytest.mark.parametrize("body", [
    glossary("1. Sense with no examples."),
    glossary("Unnumbered prose.", examples(example("a", "に", "b", "c"))),
    glossary("1. Sense.", examples({"tag": "li", "content": ["訳なし"]})),
    glossary("1. Sense.", examples("stray text", example("a", "に", "b", "c"))),
    glossary("1. Sense.", {"tag": "table", "content": []}, examples(example("a", "に", "b", "c"))),
    glossary("1. ", {"tag": "span", "style": {"color": "red"}, "content": "x"}, examples(example("a", "に", "b", "c"))),
])
def test_unknown_markup_or_layout_fails_closed(body):
    with pytest.raises(MalformedPayload):
        parse_body(body)


def test_rows_the_index_does_not_list_fail_closed():
    with pytest.raises(MalformedPayload):
        parse_rows([row("!parti", INDEX), row("に", BODY, "に にも"), row("にも", BODY, "に にも")])
    with pytest.raises(MalformedPayload):
        parse_rows([row("に", BODY)])


def test_inline_examples_get_the_cards_own_example_roles():
    html = parse_body(BODY)["explanation"]
    content = json.dumps(html_to_content(html), ensure_ascii=False)
    for role in ('{"examples": ""}', '{"example": ""}', '{"ja": ""}', '{"en": ""}', '{"hl": ""}'):
        assert role in content
    assert '"lang": "ja"' in content and '"lang": "en"' in content
    # Any other class is still dropped.
    assert "data" not in json.dumps(html_to_content('<div class="example"><b class="x">a</b></div>'))


def test_the_article_shows_the_examples_unfolded_and_the_card_folds_them():
    points, _ = parse_rows([row("!parti", INDEX), row("に", BODY, "に"), row("に", OTHER, "Sentence-ending")])
    page = prose(points[0].explanation)
    assert "<details open>" in page
    assert '<span class="example-japanese" lang="ja">' in page and '<span class="example-english" lang="en">' in page
    card = json.dumps(build_term_entry(MergedEntry("に", contributions=points), 1), ensure_ascii=False)
    assert '"open"' not in card
    # Each section is headed by the number the book's notes refer to.
    assert "1. Ni (nimo) に（にも）" in card and "2. Ni に (sentence-ending particle)" in card


def test_the_source_can_only_add_to_what_is_published():
    assert "all_about_particles" in ATTACH_ONLY_ORDER
    assert ATTACH_ONLY_ORDER.index("nihongo_no_mori") < ATTACH_ONLY_ORDER.index("all_about_particles")
    assert is_publication_neutral("all_about_particles")


@requires_archive
def test_the_locked_archive_is_kept_whole():
    result = AllAboutParticlesExtractor(SOURCE_DIR).extract()
    assert result.stats == {"termRows": 87, "indexRows": 1, "points": 69, "lookupForms": 87,
                            "senses": 279, "inlineExamples": 634, "revision": "2026-01-09"}
    assert [point.source_id for point in result.points] == [str(n) for n in range(1, 70)]
    sidecar = [point_from_json(json.loads(line)) for line in (SOURCE_DIR / "points.jsonl").read_text().splitlines()]
    assert sidecar == result.points

    # Every body's text survives exactly, whitespace and the fold's label aside.
    def text(node):
        if isinstance(node, str):
            return node
        if isinstance(node, list):
            return "".join(map(text, node))
        return "" if node.get("tag") == "summary" else text(node.get("content", ""))

    squeeze = lambda value: re.sub(r"\s+", "", value)
    with zipfile.ZipFile(SOURCE_DIR / ARCHIVE_NAME) as bundle:
        rows = json.loads(bundle.read(BANK_MEMBER))[1:]
    bodies = {json.dumps(r[5]): squeeze(text(r[5])) for r in rows}
    assert collections.Counter(bodies.values()) == collections.Counter(
        squeeze(plain(point.explanation.replace("<summary>Examples</summary>", ""))) for point in result.points)


@requires_archive
def test_the_books_cross_references_name_the_numbered_particles():
    points = AllAboutParticlesExtractor(SOURCE_DIR).extract().points
    letters = lambda value: re.sub(r"[^a-z]", "", value.lower())
    names = {p.source_id: letters(p.provenance["romanizedName"].split("(")[0]) for p in points}
    checked = 0
    for point in points:
        for name, number in re.findall(r"<i>([^<]{1,20})</i> ?\(#(\d+)", point.explanation):
            assert letters(name) == names[number], (point.expression, name, number)
            checked += 1
    assert checked > 80


@requires_archive
def test_every_form_the_book_files_is_a_popup_lookup():
    overrides = load_overrides()
    for point in AllAboutParticlesExtractor(SOURCE_DIR).extract().points:
        forms = [point.expression, *point.variants]
        record = overrides.get((point.source, point.row_uid))
        assert forms == (record["forms"] if record else [point.expression])
