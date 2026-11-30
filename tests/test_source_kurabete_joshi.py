"""Tests for the くらべてわかる てにをは日本語助詞辞典 (kurabete_joshi) extractor."""

from __future__ import annotations

import pathlib

import pytest

from bugd.jsonio import MalformedPayload
from bugd.keymap import ATTACH_ONLY_ORDER, is_publication_neutral
from bugd.sources.kurabete_joshi import (
    EXPECTED_SUBSTANTIVE,
    KurabeteJoshiExtractor,
    parse_corpus,
    split_headword,
)

REPO = pathlib.Path(__file__).resolve().parents[1]


def test_split_headword_handles_variants_and_sense_markers():
    assert split_headword("〜が") == ("が", (), None)
    assert split_headword("〜て、〜で") == ("て", ("で",), None)
    assert split_headword("〜が／〜けれど／〜けれども") == (
        "が",
        ("けれど", "けれども"),
        None,
    )
    assert split_headword("〜くらい（ぐらい）") == ("くらい", ("ぐらい",), None)
    assert split_headword("〜ね（ねえ）") == ("ね", ("ねえ",), None)
    assert split_headword("〜にも ①") == ("にも", (), "①")
    assert split_headword("〜ては、〜では ②") == ("ては", ("では",), "②")
    assert split_headword("お〜、ご〜") == ("お", ("ご",), None)
    assert split_headword("〜さ、〜み") == ("さ", ("み",), None)


def test_parse_corpus_fails_closed_on_wrong_counts():
    with pytest.raises(MalformedPayload):
        parse_corpus([], [])


def test_kurabete_joshi_is_attach_only_and_publication_neutral():
    assert ATTACH_ONLY_ORDER[-1] == "kurabete_joshi"
    assert is_publication_neutral("kurabete_joshi")


def test_kurabete_joshi_real_archive_extraction():
    input_dir = REPO / "data/sources/kurabete_joshi"
    if not (input_dir / "SOURCE.lock.json").is_file():
        pytest.skip("kurabete_joshi source data is not present")

    result = KurabeteJoshiExtractor(input_dir).extract()
    assert result.source == "kurabete_joshi"
    assert len(result.points) == EXPECTED_SUBSTANTIVE
    assert result.stats["skippedCrossReferences"] == 3
    assert result.stats["withJlpt"] == 0

    by_id = {p.source_id: p for p in result.points}
    assert len(by_id) == EXPECTED_SUBSTANTIVE
    for p in result.points:
        assert p.source == "kurabete_joshi"
        assert p.jlpt is None
        assert p.provenance["attachOnly"] is True
        assert p.provenance["sectionTitle"]
        assert p.provenance["pages"]
        assert p.meaning
        assert p.explanation

    # Entry 1 (〜が) has both basic and classroom examples and ○/× contrasts.
    ga = by_id["1"]
    assert ga.expression == "が"
    assert "○" in (ga.explanation or "") and "×" in (ga.explanation or "")
    assert len(ga.examples) >= 30

    # Group 6 compound particle preserves components and <s> omission in connection.
    kana = by_id["68-1"]
    assert kana.expression == "かな"
    assert "終助詞" in (kana.structure or "")
    assert "<s>だ</s>" in (kana.structure or "")

    # Group 7 affix pair keeps variants and table notes.
    ogo = by_id["70"]
    assert ogo.expression == "お"
    assert ogo.variants == ("ご",)
    assert ogo.notes and "一覧" in ogo.notes
