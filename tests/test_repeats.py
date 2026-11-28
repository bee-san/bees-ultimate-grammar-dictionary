from __future__ import annotations

from bugd.repeats import fold, repeats


def point(uid, expression, *, explanation="Same text.", examples=("例文。",), **extra):
    return {"row_uid": uid, "source_id": expression, "expression": expression, "explanation": explanation,
            "examples": [{"japanese": text} for text in examples], "provenance": extra.pop("provenance", {}), **extra}


def test_a_section_that_adds_nothing_is_folded_into_the_fuller_one():
    # DoJG's にわたる row carries にわたって's v2 text without the examples.
    short = point("dojg:436", "にわたる", examples=())
    full = point("dojg:435", "にわたって", examples=("一週間にわたって。",))
    assert fold([short, full]) == [(full, [short])]
    assert fold([full, short]) == [(full, [short])]


def test_different_text_examples_levels_or_pictures_are_kept_apart():
    base = point("a:1", "x")
    assert not repeats(point("a:2", "y", explanation="Other."), base)
    assert not repeats(point("a:2", "y", examples=("別の例。",)), base)
    assert not repeats(point("a:2", "y", jlpt="N2"), point("a:1", "x", jlpt="N3"))
    assert not repeats(point("a:2", "y", provenance={"illustration": "b.jpg"}),
                       point("a:1", "x", provenance={"illustration": "a.jpg"}))
    kept = fold([base, point("a:2", "y", explanation="Other.")])
    assert [head["row_uid"] for head, _ in kept] == ["a:1", "a:2"]


def test_listings_and_alias_pointers_are_never_folded():
    bare = point("a:2", "y", explanation=None, examples=())
    alias = point("a:3", "z", explanation=None, examples=(), provenance={"aliasOf": "x"})
    base = point("a:1", "x")
    assert fold([base, bare, alias]) == [(base, []), (bare, []), (alias, [])]
