from __future__ import annotations

import json
import pathlib

import pytest

from bugd.jsonio import MalformedPayload
from bugd.keymap import aligned_as, identity_hash, substance_hash
from bugd.pipeline import point_to_json
from bugd.sources.hjgp import HjgpExtractor, _parse_entry

SOURCE_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "sources" / "hjgp"


def node(role, *content, kind=None):
    return {"tag": "div", "data": {"role": role, **({"kind": kind} if kind else {})}, "content": list(content)}


def block(kind, label, *body):
    return node("block", node("block-heading", label, kind=kind), node("block-body", *body, kind=kind), kind=kind)


def preface(title="基本情報"):
    return node("preface", node("sense-title", title),
                node("pattern-list", node("pattern-item", "ＮあってのＮ"), node("pattern-item", "ＮあってこそのＮ")),
                block("explains", "説明", "ＸがあるからＹも成り立つ。"),
                block("examples", "例文", node("example-line", "① ", "学生あっての大学だ。"),
                      node("example-line", "② ", "お客様あっての商売だ。")))


def test_a_preface_is_read_like_any_other_sense():
    _, _, explanations, examples, structures = _parse_entry([node("entry", preface())])
    assert explanations == ["ＸがあるからＹも成り立つ。"]
    assert structures == ["ＮあってのＮ", "ＮあってこそのＮ"]
    assert [example.japanese for example in examples] == ["学生あっての大学だ。", "お客様あっての商売だ。"]


def test_the_flattened_reading_that_published_identities_rest_on_is_unchanged():
    _, _, explanations, examples, structures = _parse_entry([node("entry", preface())], flat_preface=True)
    assert explanations == [
        "基本情報ＮあってのＮＮあってこそのＮ説明ＸがあるからＹも成り立つ。例文① 学生あっての大学だ。② お客様あっての商売だ。"]
    assert not examples and not structures


def test_an_unknown_preface_title_fails_closed():
    with pytest.raises(MalformedPayload):
        _parse_entry([node("entry", preface("補足"))])


@pytest.mark.skipif(not (SOURCE_DIR / "term_bank_1.json").is_file(), reason="HJGP bank not acquired")
def test_no_real_article_is_one_flattened_line_and_each_keeps_its_published_identity():
    points = HjgpExtractor(SOURCE_DIR).extract().points
    assert len(points) == 1245
    assert not [point.expression for point in points if "基本情報" in json.dumps(point_to_json(point), ensure_ascii=False)]
    assert sum(len(point.examples) for point in points) == 10697
    pinned = [record for record in map(point_to_json, points) if aligned_as(record)]
    assert len(pinned) == 663
    assert all(identity_hash(record) != substance_hash(record) for record in pinned)
