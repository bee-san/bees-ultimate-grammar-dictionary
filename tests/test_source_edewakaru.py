from __future__ import annotations

import collections
import json
import pathlib

import pytest

from bugd.keymap import aligned_as, substance_hash
from bugd.pipeline import point_to_json
from bugd.source_corrections import CORRECTIONS
from bugd.sources.edewakaru import (
    ILLUSTRATED_ARCHIVE, EdewakaruExtractor, body_key, parse_post, reread_lossy_posts, visible_loss,
)
from bugd.sources.yomitan_bank import read_term_bank

SOURCE_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "sources" / "edewakaru"
requires_banks = pytest.mark.skipif(
    not all((SOURCE_DIR / name).is_file() for name in ("term_bank_1.json", ILLUSTRATED_ARCHIVE)),
    reason="edewakaru inputs not acquired")


def bold(text):
    return {"tag": "span", "style": {"fontWeight": "bold"}, "content": text}


def row(*content, expression="だいたい"):
    bank = [[expression, "", "", "", 0, [{"type": "structured-content", "content": list(content)}], 0, ""]]
    return read_term_bank(json.dumps(bank).encode(), member="term_bank_1.json")[0]


def section_parse(post):
    return EdewakaruExtractor(SOURCE_DIR).parse(post)


def reread(post):
    point = section_parse(post)
    assert visible_loss(post, point)
    content = parse_post(post, point)
    assert visible_loss(post, content) == []
    return content


def test_exact_text_keeps_only_the_producers_line_breaks():
    post = row("【例文】\n①", bold("いざ"), "告白する", {"tag": "br"}, "→次")
    assert post.text.split("\n")[1:4] == ["①", "いざ", "告白する"]
    assert post.exact_text == "【例文】\n①いざ告白する\n→次"


def test_full_width_headings_and_unnumbered_examples_are_read():
    point = reread(row(
        "だいたい（数量）｜日本語能力試験\n＊（復習：ぶるぶる）\n【だいたい（数量）】\n［意味］\n〜", bold("くらい"),
        "\n［例文］\nA：大きさはどのくらい？\nB：", bold("だいたい"), "りんごぐらいだよ\n\n"
        "母：", bold("だいたい"), "７時だよ\n（復習：〜かな・〜かしら（口語形））\n\n［説明］\n「だいたい」は「〜くらい」という意味です。\n"))
    assert point.meaning == "〜くらい"
    assert [example.japanese for example in point.examples] == [
        "A：大きさはどのくらい？\nB：だいたいりんごぐらいだよ",
        # The post this points to is named 口語形; the example is not commentary.
        "母：だいたい７時だよ\n（復習：〜かな・〜かしら（口語形））"]
    assert point.explanation == "「だいたい」は「〜くらい」という意味です。"
    # くらい is bold in the meaning, not in the example.
    assert [example.highlight for example in point.examples] == [("だいたい",), ("だいたい",)]


def test_an_example_that_opens_with_the_grammar_point_is_kept():
    point = reread(row("いざ〜となると\n【例文】\n①", bold("いざ"), "告白する", bold("となると"), "何も言えない\n→実際には\n\n②留学する"))
    assert [example.japanese for example in point.examples] == ["いざ告白するとなると何も言えない\n→実際には", "留学する"]
    assert point.examples[0].highlight == ("いざ", "となると")


def test_practice_questions_are_not_examples():
    point = reread(row("濡れる・濡らす\n【例文】\n車が", bold("濡れる"), "（自動詞）\n\n【練習】\n①車が雨に［濡れて・濡らして］いる\n②車を［濡れて・濡らして］洗う"))
    assert [example.japanese for example in point.examples] == ["車が濡れる（自動詞）"]
    assert point.explanation.startswith("【練習】\n①車が雨に")


def test_a_bold_word_inside_a_sentence_is_not_a_heading():
    post = row("〜ようでは\n【意味】\n〜したら困る\n【説明】\n人に", bold("注意"), "したり、忠告したりする時に使われます。")
    assert section_parse(post).explanation == "人に"
    point = reread(post)
    assert point.explanation == "人に注意したり、忠告したりする時に使われます。" and point.notes is None


def test_usage_cautions_and_repeated_sections_are_visible():
    point = reread(row("だいたい（非難）\n［使う時］\n相手を非難する時\n【例文】\n①無理だ\n【例文】\n「だいたい」は強い表現です。\n【注意】\n目上の人には使えません。"))
    assert point.explanation == "【使う時】\n相手を非難する時\n\n【例文】\n「だいたい」は強い表現です。"
    assert point.notes == "目上の人には使えません。"
    assert "usage" not in point.provenance and "notes" not in point.provenance


def test_text_above_headings_and_posts_without_headings_are_kept():
    point = reread(row("なんで・だって\n＊（復習：なんで？）\n【なんで＝どうして・なぜ】\n【例文】\n①なんで？"))
    assert point.explanation == "【なんで＝どうして・なぜ】"
    assert reread(row("〜がる②｜JLPT\n\n３人称には使えません。")).explanation == "３人称には使えません。"


def test_headings_run_into_a_line_still_open_their_sections():
    point = reread(row("〜すら｜JLPT　N１\n【接続】名詞［辞書形］＋すら【意味】\n〜も【例文】\n①友達の家", bold("すら"), "覚えられない"))
    assert (point.structure, point.meaning) == ("名詞［辞書形］＋すら", "〜も")
    assert [example.japanese for example in point.examples] == ["友達の家すら覚えられない"]


def test_layout_alone_is_not_a_loss():
    post = row("あげく｜JLPT\n＊（復習：〜のに）\n【〜あげく】\n【意味】\n結果\n――以上――")
    assert visible_loss(post, section_parse(post)) == []


def test_posts_that_collapsed_when_empty_come_back_as_their_own_senses():
    posts = [row(f"だいたい\n［意味］\n{meaning}") for meaning in ("〜くらい", "ほとんど", "〜くらい")]
    parsed = [section_parse(post) for post in posts]
    points, stats = reread_lossy_posts(posts, parsed, parsed)
    published = substance_hash(point_to_json(parsed[0]))
    # The first keeps the published identity, its exact repeat still collapses
    # into it, and the different sense joins the page.
    assert [(aligned_as(point_to_json(point)) or {}).get("substanceHash") for point in points] == [published, None, published]
    assert [point.provenance.get("attachOnly") for point in points] == [None, True, None]
    assert stats == {"posts": 3, "withoutAnyText": 3, "restoredSenses": 1}


def test_a_reviewed_correction_is_not_mistaken_for_lost_text():
    post = row("なり\n【意味】\n必ずそうなる")
    parsed = section_parse(post)
    corrected = parsed.__class__(**{**parsed.__dict__, "meaning": "そうなることが多い"})
    points, stats = reread_lossy_posts([post], [parsed], [corrected])
    assert points == [corrected] and stats["posts"] == 0


@requires_banks
def test_no_real_post_loses_text_a_reader_could_see():
    extractor = EdewakaruExtractor(SOURCE_DIR)
    result = extractor.extract()
    rows, _ = extractor.read_rows()
    corrected = {source_id for source, source_id in CORRECTIONS if source == "edewakaru"}
    lossy = [(post.expression, visible_loss(post, point)) for post, point in zip(rows, result.points)
             if body_key(post) and point.source_id not in corrected and visible_loss(post, point)]
    assert lossy == []
    assert not [point.expression for post, point in zip(rows, result.points)
                if body_key(post) and not (point.meaning or point.explanation or point.examples)]
    assert result.stats["reread"] == {"posts": 253, "withoutAnyText": 147, "restoredSenses": 15}


@requires_banks
def test_every_other_post_is_extracted_exactly_as_before():
    extractor = EdewakaruExtractor(SOURCE_DIR)
    result = extractor.extract()
    rows, _ = extractor.read_rows()
    kinds = collections.Counter()
    for post, point in zip(rows, result.points):
        parsed = extractor.parse(post)
        if body_key(post) and visible_loss(post, parsed):
            kinds["reread"] += 1
            assert aligned_as(point_to_json(point)) or point.provenance["attachOnly"]
            # No reviewed correction applies to a re-read post.
            assert (point.source, point.source_id) not in CORRECTIONS
            continue
        kinds["unchanged"] += 1
        assert aligned_as(point_to_json(point)) is None
        if (point.source, point.source_id) not in CORRECTIONS:
            assert (point.meaning, point.structure, point.explanation, point.examples) == (
                parsed.meaning, parsed.structure, parsed.explanation, parsed.examples)
    assert kinds == {"reread": 253, "unchanged": 1148}
