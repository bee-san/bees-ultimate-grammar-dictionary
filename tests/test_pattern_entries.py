"""NがNだけに has its own entry, and nothing that が published was lost for it."""
from __future__ import annotations

import dataclasses
import gzip
import json
import pathlib

import pytest

from bugd.banks import build_term_entry
from bugd.imabi_lookup import apply_lookups, load_catalog, restore_lessons
from bugd.model import Example, GrammarPoint
from bugd.pattern_entries import PatternEntryError, apply_patterns, fixed_forms, load_patterns
from bugd.pipeline import entry_from_json
from bugd.popup_lookup import apply_popup_lookups, load_overrides, lookup_plan
from bugd.readings import is_exact_reading
from bugd.site_links import grammar_path, grammar_url
from bugd.source_corrections import SourceCorrectionError, correct_point
from bugd.unify import KIND_POINT, KIND_REDIRECT, Contribution, Sense, UnifiedEntry
from bugd.website import build_site

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATTERN = "NがNだけに"
EXPLAINED_BY = {"donna_toki:90", "nihongo_no_sensei:35", "hjgp:134", "hjgp_en:154", "ninjal_bunkei:193"}
EXCERPTS = {"hjgp:134": "が", "hjgp_en:154": "が", "ninjal_bunkei:193": "だけに"}


def snapshot(name):
    return json.loads(gzip.decompress((ROOT / "website/data" / name).read_bytes()))


@pytest.fixture(scope="module")
def corpus():
    base = restore_lessons(snapshot("corpus.json.gz"), ROOT / "data/sources/imabi", ["535"])
    return apply_popup_lookups(apply_lookups(base, load_catalog()))


@pytest.fixture(scope="module")
def entries(corpus):
    found = {}
    for entry in corpus["entries"]:
        found.setdefault(entry["expression"], []).append(entry)
    return found


@pytest.fixture(scope="module")
def pages(corpus, entries, tmp_path_factory):
    """Both editions' articles for the entries this pattern touches."""
    names = (PATTERN, "が", "だけ", "だけに", "場所が場所だけに", "N1がN1だけに")
    output = tmp_path_factory.mktemp("site")
    build_site(dict(corpus, entries=[e for name in names for e in entries[name]]), output,
               translations=snapshot("translations.en.json.gz"))
    return {(name, english): (output / grammar_path(name, english=english) / "index.html").read_text()
            for name in names for english in (False, True)}


def rows(entry):
    return {point["row_uid"]: point for point in entry["contributions"]}


def links(node):
    if isinstance(node, list):
        return [link for child in node for link in links(child)]
    if isinstance(node, dict):
        own = [node["href"]] if node.get("tag") == "a" else []
        return own + links(node.get("content"))
    return []


def test_the_pattern_has_one_entry_with_every_source_that_explains_it(entries):
    (entry,) = entries[PATTERN]
    points = rows(entry)
    assert set(points) == EXPLAINED_BY
    assert "Nが特別だから" in points["donna_toki:90"]["explanation"]
    assert "同じ名詞を２度用いて" in points["nihongo_no_sensei:35"]["explanation"]
    for uid, point in points.items():
        assert point["examples"], uid
        assert point["reading"] is None, uid
        assert point["provenance"].get("section", {}).get("entry") == EXCERPTS.get(uid)


def test_excerpts_are_word_for_word_and_their_records_stay_complete(entries):
    points = rows(entries[PATTERN][0])
    for uid, home in EXCERPTS.items():
        (full,) = [rows(e)[uid] for e in entries[home] if uid in rows(e)]
        assert "section" not in full["provenance"]
        assert points[uid]["meaning"] in full["meaning"]
        assert points[uid]["meaning"] != full["meaning"]
        kept = [example for example in full["examples"] if example in points[uid]["examples"]]
        assert kept == points[uid]["examples"]  # in the record's own order: ①②③ refer to it
    assert len(points["hjgp:134"]["examples"]) == len(points["hjgp_en:154"]["examples"]) == 5


def test_moving_two_records_out_of_ga_loses_none(entries, corpus):
    moved = {"donna_toki:90", "nihongo_no_sensei:35"}
    ga = {uid for entry in entries["が"] for uid in rows(entry)}
    assert not moved & ga
    # Everything else the article published in v2026.11.30.2 is still on it.
    assert {"all_about_particles:2", "dojg:553", "dojg:552", "kurabete_joshi:1", "kurabete_joshi:26", "hjgp:134",
            "hjgp:135", "edewakaru:23", "donna_toki:63", "donna_toki:64", "hjgp_en:154", "aiueo:30", "bunpro:13",
            "bunpro:57", "yokubi:59", "ninjal_bunkei:75"} <= ga
    # だけに is the pattern's longest literal part, so it lists both in full.
    assert moved <= {uid for entry in entries["だけに"] for uid in rows(entry)}
    plan = lookup_plan(corpus, load_overrides())
    assert all(plan[uid.split(":")[0], uid]["forms"] for uid in EXPLAINED_BY)
    # An excerpt must not make its record answer for the pattern's forms.
    assert plan["hjgp", "hjgp:134"]["forms"] == ["が"]


def test_the_particle_article_keeps_its_published_address():
    assert grammar_url("が").endswith("/bees-ultimate-grammar-dictionary/grammar/e3b21956ce958d2599e4/")
    assert grammar_url("が", english=True).endswith("/en/grammar/e3b21956ce958d2599e4/")


@pytest.mark.parametrize("name", ["が", "だけ", "だけに"])
def test_broader_entries_point_to_the_pattern(entries, name):
    (entry,) = [e for e in entries[name] if e.get("seeAlso")]
    assert entry["seeAlso"] == [PATTERN]
    card = build_term_entry(entry_from_json(entry), 1)[5][0]["content"]
    compact, pointer, *blocks = card["content"]
    assert compact["data"] == {"compact": ""} and pointer["data"] == {"seeAlso": ""}
    assert links(pointer) == [f"?query={PATTERN}&wildcards=off"]
    assert blocks[0]["data"] == {"sourceBlock": ""}


def test_fixed_forms_and_other_notations_lead_to_the_pattern(entries):
    (pattern,) = [p for p in load_patterns(ROOT / "data/corrections/pattern_entries.json")
                  if p["expression"] == PATTERN]
    forms = {form: kana for form, kana, _ in fixed_forms(pattern)}
    assert {"場所が場所だけに", "値段が値段なだけに", "事が事だけに", "ことがことだけに"} <= set(forms)
    # The part from が on, for a cursor that starts at が.
    forms |= {form[form.index("が"):]: kana[kana.index("が"):] if kana else "" for form, kana in forms.items()}
    assert "が場所だけに" in forms
    for form in [*forms, *pattern["notations"]]:
        (entry,) = entries[form]
        (point,) = entry["contributions"]
        assert point["provenance"]["aliasOf"] == PATTERN
        term = build_term_entry(entry_from_json(entry), 1)
        assert f"?query={PATTERN}&wildcards=off" in links(term[5])
        assert term[1] == forms.get(form, "")
        assert not term[1] or is_exact_reading(form, term[1])


def test_both_websites_show_the_pattern_and_the_pointers(pages):
    for english in (False, True):
        target = f'href="../../{"../" if english else ""}{grammar_path(PATTERN, english=english)}"'
        # An alias page shows the explanations themselves, under its own heading.
        for name in (PATTERN, "場所が場所だけに", "N1がN1だけに"):
            page = pages[name, english]
            assert f'<h1 lang="ja">{name}</h1>' in page
            assert all(f'data-source-row="{uid}"' in page for uid in EXPLAINED_BY)
            assert page.count('class="section-of"') == len(EXCERPTS)
        for name in ("が", "だけ", "だけに"):
            see_also = pages[name, english].split('class="see-also"', 1)[1].split("</p>", 1)[0]
            assert target in see_also
    assert "This repeats the same noun" in pages[PATTERN, True]
    assert "同じ名詞を繰り返し用いて" in pages[PATTERN, False]


# --- the pipeline steps, on small records ------------------------------------


def producer_row(source_id="が", expression="が", **extra):
    return GrammarPoint(source="nihongo_no_sensei", source_id=source_id, expression=expression, reading=expression,
                        variants=("が～だけに",), explanation="…", **extra)


def test_the_printed_heading_decides_where_a_cut_record_is_filed():
    moved = correct_point(producer_row())
    assert (moved.expression, moved.reading, moved.source_id) == (PATTERN, None, "が")
    assert correct_point(moved) == moved
    sibling = dataclasses.replace(producer_row(), variants=("が〈逆接〉",))
    assert correct_point(sibling) == sibling
    # The producer's copy under the other piece still redirects, now to the pattern.
    copy = producer_row("だけに", "だけに", provenance={"syntheticLookupForm": True, "canonicalExpression": "が"})
    corrected = correct_point(copy)
    assert corrected.expression == "だけに" and corrected.provenance["canonicalExpression"] == PATTERN
    with pytest.raises(SourceCorrectionError):
        correct_point(producer_row(expression="だけ"))


def unified(expression, uid, meaning, *sentences):
    source = uid.split(":")[0]
    point = Contribution(source=source, source_id="1", source_label=source, canonical_key=expression,
                         expression=expression, reading=None, meaning=meaning, structure=None, nuance=None,
                         explanation=None, notes=None, jlpt=None, row_uid=uid,
                         examples=tuple(Example(japanese=text) for text in sentences))
    return UnifiedEntry(entry_id=expression, kind=KIND_POINT, expression=expression, reading=None,
                        axes={"variety": "standard", "era": "modern"}, bucket_key=expression,
                        lookup_forms=(expression,), senses=(Sense(expression, "", expression, (point,)),))


def small_pattern(**changes):
    return {"expression": "XがX", "records": ["a:1"],
            "sections": [{"row": "b:1", "structure": "XがX", "meaning": {"from": "二。", "to": "終。"},
                          "examples": ["時が時"]}],
            "seeAlsoFrom": ["が"], "notations": ["X1がX1"],
            "fixedForms": [{"noun": "時", "reading": "とき", "endings": {"だ": "b:1"}}], **changes}


SMALL = [unified("XがX", "a:1", "甲"), unified("が", "b:1", "一。XがX二。続き終。三。", "時が時だ。", "人が来た。")]


def test_a_pattern_is_completed_from_a_broader_record():
    entries, report = apply_patterns(SMALL, [small_pattern()], {"a": "A", "b": "B"})
    by_name = {entry.expression: entry for entry in entries}
    assert report == {"patterns": ["XがX"], "sections": 1, "redirects": 3}
    excerpt = by_name["XがX"].contributions[1]
    assert (excerpt.meaning, [e.japanese for e in excerpt.examples]) == ("二。続き終。", ["時が時だ。"])
    assert by_name["が"].see_also == ("XがX",) and by_name["が"].contributions == SMALL[1].contributions
    assert by_name["時が時だ"].reading == "ときがときだ" and by_name["が時だ"].reading == "がときだ"
    assert {by_name[form].kind for form in ("X1がX1", "時が時だ", "が時だ")} == {KIND_REDIRECT}


@pytest.mark.parametrize("change", [
    {"records": ["a:1", "b:1"]},
    {"seeAlsoFrom": ["は"]},
    {"notations": ["が"]},
    {"expression": "YがY"},
    {"fixedForms": [{"noun": "年", "reading": "とし", "endings": {"だ": "b:1"}}]},
    {"sections": [{"row": "b:1", "structure": "XがX", "meaning": {"from": "四。", "to": "終。"}, "examples": []}]},
    {"sections": [{"row": "b:1", "structure": "XがX", "meaning": {"from": "二。", "to": "終。"}, "examples": ["犬"]}]},
    {"sections": [{"row": "b:9", "structure": "XがX", "meaning": {"from": "二。", "to": "終。"}, "examples": []}]},
])
def test_a_pattern_that_no_longer_matches_its_records_fails_the_build(change):
    with pytest.raises(PatternEntryError):
        apply_patterns(SMALL, [small_pattern(**change)], {"a": "A", "b": "B"})


def test_a_partial_acquisition_leaves_out_what_it_lacks():
    assert apply_patterns([SMALL[1]], [small_pattern()], {"b": "B"})[0] == [SMALL[1]]
    entries, report = apply_patterns([SMALL[0]], [small_pattern(seeAlsoFrom=[])], {"a": "A"})
    assert report["sections"] == 0 and {e.expression for e in entries} == {"XがX", "X1がX1"}
