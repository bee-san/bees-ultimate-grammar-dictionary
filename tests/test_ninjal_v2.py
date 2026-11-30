"""Tests for NINJAL v2 structured extraction, card rendering, website rendering and English translation."""

from __future__ import annotations

import pathlib

import pytest

from bugd.banks import build_banks, build_index, build_tag_bank
from bugd.english import collect_requests, english_corpus
from bugd.jsonio import MalformedPayload
from bugd.merge import MergedEntry
from bugd.package import build_zip, package_members
from bugd.pipeline import point_to_json
from bugd.richtext import html_to_text
from bugd.sources.ninjal_bunkei import NinjalBunkeiExtractor, to_ruby_html
from bugd.styles import STYLES_CSS
from bugd.validate import validate_zip
from bugd.website import point_page

REPO = pathlib.Path(__file__).resolve().parents[1]


def _sample_xml(*, extra_sense: str = "", category: str = "", general: str = "") -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Entry>"
        "<SentencePattern>～〓間〔あいだ〕</SentencePattern>"
        "<Reading>～あいだ</Reading>"
        f"<GeneralExplanation>{general}</GeneralExplanation>"
        + (f"<Category>{category}</Category>" if category else "")
        + "<Sense>"
        "<SenceCategory>〓時〔とき〕｜〓期間〔きかん〕</SenceCategory>"
        "<Level>4</Level>"
        "<Style>〓硬〔かた〕い〓言〔い〕い〓方〔かた〕</Style>"
        "<Usage>〓動作〔どうさ〕が〓続〔つづ〕く〓間〔あいだ〕を〓表〔あらわ〕します。</Usage>"
        "<UsageNotes>〓注意〔ちゅうい〕です。</UsageNotes>"
        "<CommonlyUsedWordsTogether>ずっと</CommonlyUsedWordsTogether>"
        "<Orthography>〜〓間〔あいだ〕・〜あいだ</Orthography>"
        "<AlternativeForm>〜〓間〔あいだ〕は</AlternativeForm>"
        "<SimilarExpressions>〜うちに</SimilarExpressions>"
        "<ContrastingExpression>〜〓間〔あいだ〕に</ContrastingExpression>"
        "<Connection>"
        "<ConnectionType>V&lt;s&gt;ます&lt;/s/&gt;＋〓間〔あいだ〕</ConnectionType>"
        "<ExampleSet>"
        "<SceneDescription>〓掲示〔けいじ〕</SceneDescription>"
        "<Example>〓日本〔にほん〕にいる｛〓間〔あいだ〕｝、ずっと〓英語〔えいご〕を〓教〔おし〕えていました。</Example>"
        "<ExampleNote>〓慣用〔かんよう〕〓的〔てき〕です。</ExampleNote>"
        "</ExampleSet>"
        "</Connection>"
        "</Sense>"
        f"{extra_sense}"
        "</Entry>"
    ).encode("utf-8")


def test_ninjal_to_ruby_html_and_fail_closed():
    assert to_ruby_html("V<s>ます</s/>＋〓間〔あいだ〕") == "V<s>ます</s>＋<ruby>間<rt>あいだ</rt></ruby>"
    assert (
        to_ruby_html("｛〓間〔あいだ〕｝です", allow_highlight=True)
        == '<span class="bugd-hl"><ruby>間<rt>あいだ</rt></ruby></span>です'
    )
    with pytest.raises(MalformedPayload):
        to_ruby_html("<b>unknown</b>")
    with pytest.raises(MalformedPayload):
        to_ruby_html("<s>unclosed")
    with pytest.raises(MalformedPayload):
        to_ruby_html("stray 〓 marker")


def test_ninjal_extracts_all_fields_and_fails_on_unknown_tags():
    ext = NinjalBunkeiExtractor(pathlib.Path("."))
    point = ext._parse_entry(_sample_xml(), "～間.xml")
    assert point is not None
    entry = point.provenance["ninjalEntry"]
    assert entry["title"] == "～間"
    assert entry["titleHtml"] == "～<ruby>間<rt>あいだ</rt></ruby>"
    assert entry["reading"] == "～あいだ"
    sense = entry["senses"][0]
    assert sense["category"] == "時｜期間"
    assert sense["level"] == 4
    assert sense["style"] == "硬い言い方"
    assert sense["commonlyUsedWords"] == "ずっと"
    assert sense["orthography"] == "〜間・〜あいだ"
    assert sense["alternativeForm"] == "〜間は"
    assert sense["similarExpressions"] == "〜うちに"
    assert sense["contrastingExpression"] == "〜間に"
    conn = sense["connections"][0]
    assert conn["connectionType"] == "V<s>ます</s>＋間"
    assert conn["connectionTypeHtml"] == "V<s>ます</s>＋<ruby>間<rt>あいだ</rt></ruby>"
    assert conn["examples"][0]["sceneDescription"] == "掲示"
    assert conn["examples"][0]["exampleNote"] == "慣用的です。"
    assert point.examples[0].japanese_html is not None
    assert html_to_text(point.examples[0].japanese_html) == point.examples[0].japanese

    with pytest.raises(MalformedPayload):
        ext._parse_entry(_sample_xml(general="unexpected"), "bad.xml")
    with pytest.raises(MalformedPayload):
        ext._parse_entry(_sample_xml(category="unexpected"), "bad.xml")
    with pytest.raises(MalformedPayload):
        ext._parse_entry(b"<Entry><UnknownTag>x</UnknownTag></Entry>", "bad.xml")


def test_ninjal_card_website_and_english_translation_pipeline(tmp_path):
    ext = NinjalBunkeiExtractor(pathlib.Path("."))
    point = ext._parse_entry(_sample_xml(), "～間.xml")
    assert point is not None

    # 1. Original Yomitan card validates against the pinned schema and uses NINJAL v2 roles.
    merged = MergedEntry(
        expression=point.expression,
        reading=point.reading,
        variants=(),
        contributions=(point,),
    )
    banks = build_banks([merged])
    term_bank = banks["term_bank_1.json"]
    zip_path = tmp_path / "ninjal.zip"
    members = package_members(
        index=build_index("test", source_labels={"ninjal_bunkei": ext.label}),
        banks=banks,
        tag_bank=build_tag_bank({"ninjal_bunkei": ext.label}),
        styles_css=STYLES_CSS,
    )
    zip_path.write_bytes(build_zip(members))
    assert validate_zip(zip_path, require_entries=True) == []
    card_json = str(term_bank)
    assert "ninjalHeader" in card_json
    assert "★★★★" in card_json
    assert "接続型" in card_json
    assert "似ている表現" in card_json
    assert "対比表現" in card_json
    assert "掲示" in card_json
    assert "けいじ" in card_json
    assert "慣用" in card_json
    assert "かんよう" in card_json

    # 2. Original website page renders .ninjal-entry once without duplicating flat fields.
    pjson = point_to_json(point)
    page_entry = {"expression": point.expression, "variants": [], "contributions": [pjson]}
    html_ja = point_page(page_entry, {"ninjal_bunkei": ext.label}, page_entry, english=False)
    assert 'class="ninjal-entry"' in html_ja
    assert "★★★★" in html_ja
    assert "<h4>Meaning</h4>" not in html_ja
    assert "<h4>In context" not in html_ja

    # 3. English edition translates plain fields without sending any <ruby> tags.
    reqs = collect_requests([pjson])
    assert all("<ruby>" not in r["text"] for r in reqs.values())
    cache = {
        "model": "claude-haiku-5-5",
        "promptVersion": 1,
        "models": {},
        "translations": {
            key: (
                "V<s>ます</s> + 間"
                if "<s>" in r["text"]
                else f"EN({r['field']}): {r['text']}"
            )
            for key, r in reqs.items()
        },
    }
    corpus = {"entries": [page_entry], "sourceLabels": {"ninjal_bunkei": ext.label}}
    en_corpus = english_corpus(corpus, cache)
    en_point = en_corpus["entries"][0]["contributions"][0]
    en_sense = en_point["provenance"]["ninjalEntry"]["senses"][0]
    assert en_sense["category"].startswith("EN(")
    assert "categoryHtml" not in en_sense
    assert en_sense["similarExpressionsHtml"] == "〜うちに"  # lexical list stays Japanese
    assert en_point["examples"][0]["english"].startswith("EN(")

    html_en = point_page(en_corpus["entries"][0], {"ninjal_bunkei": ext.label}, page_entry, english=True)
    assert "Similar expressions" in html_en
    assert "Connection" in html_en
    assert "Read the original source text" in html_en
    assert "似ている表現" in html_en  # inside original disclosure


def test_ninjal_real_archive_completeness_and_special_cases():
    input_dir = REPO / "data/sources/ninjal_bunkei"
    if not (input_dir / "SOURCE.lock.json").is_file():
        pytest.skip("ninjal_bunkei source data is not present")

    result = NinjalBunkeiExtractor(input_dir).extract()
    assert len(result.points) == 800

    counts = {
        "senses": 0,
        "connections": 0,
        "examples": 0,
        "sceneDescription": 0,
        "similarExpressions": 0,
        "style": 0,
        "alternativeForm": 0,
        "orthography": 0,
        "exampleNote": 0,
        "commonlyUsedWords": 0,
        "contrastingExpression": 0,
        "unclassifiedCategory": 0,
    }
    by_id = {}
    for p in result.points:
        by_id[p.source_id] = p
        if p.provenance.get("unclassifiedCategory") == "分類未定":
            counts["unclassifiedCategory"] += 1
        entry = p.provenance["ninjalEntry"]
        for s in entry["senses"]:
            counts["senses"] += 1
            for k in ("similarExpressions", "style", "alternativeForm", "orthography",
                      "commonlyUsedWords", "contrastingExpression"):
                if s.get(k):
                    counts[k] += 1
            for c in s.get("connections", []):
                counts["connections"] += 1
                for ex in c.get("examples", []):
                    counts["examples"] += 1
                    if ex.get("sceneDescription"):
                        counts["sceneDescription"] += 1
                    if ex.get("exampleNote"):
                        counts["exampleNote"] += 1

    assert counts == {
        "senses": 958,
        "connections": 1988,
        "examples": 9552,
        "sceneDescription": 708,
        "similarExpressions": 521,
        "style": 340,
        "alternativeForm": 188,
        "orthography": 161,
        "exampleNote": 125,
        "commonlyUsedWords": 122,
        "contrastingExpression": 119,
        "unclassifiedCategory": 1,
    }

    # Broken title stays pinned for keymap/popup-overrides, fixed in ninjalEntry display.
    kagon = by_id["〜と言っても過言ではない"]
    assert kagon.expression == "〜と言ではない"
    assert kagon.provenance["ninjalEntry"]["title"] == "〜と言っても過言ではない"
    assert "<ruby>過言<rt>かごん</rt></ruby>" in kagon.provenance["ninjalEntry"]["titleHtml"]

    # Broken </s/> repaired in ninjalEntry while legacy structure stays unchanged.
    youganai = by_id["〜ようがない"]
    assert "</s/>" in (youganai.structure or "")
    ct = youganai.provenance["ninjalEntry"]["senses"][0]["connections"][0]["connectionType"]
    assert ct == "V<s>ます</s>＋ようがない"
