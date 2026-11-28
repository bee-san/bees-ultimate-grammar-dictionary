"""Nihongo no Mori: the reviewed transcription handoff of three grammar chapters."""

from __future__ import annotations

import copy
import html
import json
import pathlib
import re

import pytest

from bugd.jsonio import MalformedPayload
from bugd.keymap import ATTACH_ONLY_SOURCES, is_publication_neutral
from bugd.normalize import lookup_keys
from bugd.pipeline import point_from_json
from bugd.sources.nihongo_no_mori import (
    LEVEL_FILES,
    MANIFEST_FILE,
    NOTES_FILE,
    README_FILE,
    NihongoNoMoriExtractor,
    _per_kanji,
    parse_entry,
    parse_handoff,
)

SOURCE_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "sources" / "nihongo_no_mori"
NAMES = [*LEVEL_FILES.values(), NOTES_FILE, MANIFEST_FILE, README_FILE]


@pytest.fixture(scope="module")
def result():
    return NihongoNoMoriExtractor(SOURCE_DIR).extract()


@pytest.fixture(scope="module")
def points(result):
    return {point.source_id: point for point in result.points}


def entries(level: str) -> list[dict]:
    lines = (SOURCE_DIR / LEVEL_FILES[level]).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def entry(level: str, number: str) -> dict:
    return copy.deepcopy(next(e for e in entries(level) if e["printed_number"] == number))


def counts() -> dict[str, int]:
    return {"resolved": 0, "unresolved": 0, "overlapping": 0}


def flatten(markup: str) -> str:
    text = re.sub(r"<rt>.*?</rt>", "", markup).replace("<br>", "\n")
    return html.unescape(re.sub(r"<[^>]+>", "", text))


# --------------------------------------------------------------------------
# the whole locked handoff
# --------------------------------------------------------------------------


def test_every_printed_entry_and_example_is_extracted(result):
    assert [point.jlpt for point in result.points].count("N1") == 130
    assert [point.jlpt for point in result.points].count("N2") == 135
    assert [point.jlpt for point in result.points].count("N3") == 110
    assert result.stats["examples"] == 1125
    assert sum(len(point.examples) for point in result.points) == 1125
    assert len({point.source_id for point in result.points}) == 375
    assert result.stats["withStructure"] == 369
    assert result.consumed.keys() == set(NAMES)


def test_identity_and_attribution(points):
    point = points["N3-01"]
    assert point.row_uid == "nihongo_no_mori:" + str(list(points).index("N3-01") + 1)
    assert point.provenance["sourceLabel"] == "日本語の森 JLPT この一冊で合格する"
    assert point.provenance["book"] == "JLPT N3 この一冊で合格する"
    assert point.provenance["bookLevel"] == "N3" == point.jlpt
    assert "not an independently adjudicated" in point.provenance["bookLevelNote"]
    assert point.provenance["page"] == {
        "excerptPhysicalPage": 8, "fullBookPhysicalPage": 129, "printedPageLabel": "126"}
    assert point.provenance["indexReferences"] == [{"label": "〜せい", "page": "126p"}]
    assert point.provenance["titleAsPrinted"] == "～せい "
    assert points["N2-02"].provenance["book"] == "JLPT N2 この1冊で合格する"


def test_the_source_attaches_without_reshaping_or_renaming(points):
    assert "nihongo_no_mori" in ATTACH_ONLY_SOURCES
    assert is_publication_neutral("nihongo_no_mori")
    assert all(point.provenance["attachOnly"] is True for point in points.values())


def test_headwords_are_lookup_forms_with_the_printed_title_kept(points):
    assert points["N3-01"].expression == "せい"
    assert points["N1-01"].expression == "ようが"
    assert points["N1-02"].expression == "ようが〜まいが"
    # The printed sense marker moves to provenance; the sense stays separate.
    assert [points[f"N2-0{n}"].expression for n in (1, 2, 3)] == ["もの", "もの", "もの"]
    assert points["N2-01"].provenance["printedSenseMarker"] == "①"
    # `お / ご～する` is written out as the two forms its index labels print.
    assert points["N3-101"].expression == "お～する / ご～する"
    assert lookup_keys(points["N3-101"].expression) == ["おする", "ごする"]
    assert points["N2-31"].expression == "からには / 以上"
    assert all(lookup_keys(point.expression) for point in points.values())
    assert not any(point.expression[0] in "〜～~" for point in points.values())


def test_printed_variants_are_evidence_not_spellings(points):
    """Index forms stay in provenance; `variants` would aim redirects elsewhere."""
    assert all(point.variants == () for point in points.values())
    listed = points["N2-02"].provenance["listedVariants"]
    assert {"text": "〜もん → 〜もの②（〜べきだ）", "relation": "printed_index_arrow"} in listed
    assert {"text": "〜もの②（〜べきだ）", "relation": "printed_index_label_for_same_number"} in listed
    # N2-23 lists `〜に限る → 〜に限り` twice; it is kept once.
    assert len(points["N2-23"].provenance["listedVariants"]) == 1


# --------------------------------------------------------------------------
# fields
# --------------------------------------------------------------------------


def test_a_struck_out_ending_is_marked_not_part_of_the_formula(points, result):
    assert points["N3-01"].structure == (
        "普通形（ナA<s>だ</s> → な / N<s>だ</s> → の）＋せい（で / か / だ）\n"
        "おまえのせいで / 電車が遅れたせいだ / 部屋が暑いせいか"
    )
    assert "V<s>ない</s>" in points["N3-79"].structure
    assert result.stats["withStruckOutText"] == 116
    assert not any("<s>" in e.japanese for p in points.values() for e in p.examples)


def test_numbered_senses_keep_their_printed_markers(points):
    assert points["N2-30"].meaning == (
        "①〜だから当然（＝〜だけあって）\n②〜だからさらに（自分の気持ちを強調して言うときに使う）")
    assert [s["marker"] for s in points["N2-63"].provenance["senses"]] == ["①", "②"]
    assert points["N1-127"].meaning is None  # 〜召す prints no meaning; nothing is invented.


def test_spatial_formulas_stay_block_transcripts(points):
    point = points["N2-121"]
    assert point.structure.split("\n")[:3] == ["Vば", "(", ")"]
    assert point.provenance["linearizationStatus"] == [
        "spatial_formula; text is a block transcript, not an expanded grammatical formula"]


def test_a_line_printed_in_two_fields_is_shown_once(points):
    """The handoff copies `※Vるは使えない` from the connection box into usage_notes."""
    point = points["N2-30"]
    assert point.structure.count("※Vるは使えない") == 1
    assert point.notes is None
    # Comparisons that are the meaning line itself are not repeated either.
    assert points["N3-35"].explanation is None


def test_every_retained_source_note_is_visible(points):
    notes = json.loads((SOURCE_DIR / NOTES_FILE).read_text(encoding="utf-8"))
    shown = "\n".join(point.notes or "" for point in points.values())
    teaching = [note for note in notes if note["kind"] != "printed_option_number_anomaly"]
    assert len(teaching) == 21
    assert all(note["note"] in shown for note in teaching)
    point = points["N2-121"]
    assert point.notes.startswith("Transcription note (printed p. 279): Index もん → もの① prints 121")
    assert len(point.provenance["sourceNotes"]) == 2
    # N3-43 carries the same two notes for two index pages; each is shown once.
    assert points["N3-43"].notes.count("Transcription note (printed p. 223, 224)") == 2
    assert sum(1 for point in points.values() if "sourceNotes" in point.provenance) == 13


# --------------------------------------------------------------------------
# examples
# --------------------------------------------------------------------------


def test_page_wraps_are_joined_and_dialogue_turns_kept(points):
    wrapped = points["N1-09"].examples[1].japanese
    assert wrapped == "仲間を信じればこそ、チームワークが生まれ試合にも勝つことができるというものだ。"
    dialogue = points["N3-95"].examples[0]
    assert dialogue.japanese.split("\n")[1].startswith("吉田「はい。")
    assert "？」<br><ruby>吉<rt>よし</rt></ruby><ruby>田<rt>だ</rt></ruby>「はい。" in dialogue.japanese_html
    assert sum(e.japanese.count("\n") for p in points.values() for e in p.examples) == 18


def test_the_formation_box_printed_below_the_examples_joins_the_structure(points):
    point = points["N3-79"]
    assert point.examples[2].japanese == "寝坊した！急いで準備しなきゃ！"
    assert point.structure.endswith(
        "なければ → なきゃ：食べなければ → 食べなきゃ / 楽しくなければ → 楽しくなきゃ"
        " / 健康じゃなければ → 健康じゃなきゃ")
    assert point.provenance["formationBoxFromExample"] is True


def test_the_pinned_formation_box_fails_closed_when_the_transcript_changes():
    changed = entry("N3", "79")
    assert changed["examples"][2]["layout"][2]["block_text"] == "なくては → なくちゃ"
    changed["examples"][2]["layout"][2]["block_text"] = "なくても → なくちゃ"
    changed["examples"][2]["text"] = "\n".join(b["block_text"].strip() for b in changed["examples"][2]["layout"])
    with pytest.raises(MalformedPayload, match="formation box"):
        parse_entry("N3", changed, counts())


def test_highlights_quote_their_sentence(points):
    assert points["N3-01"].examples[0].highlight == ("せい",)
    for point in points.values():
        for example in point.examples:
            assert all(part in example.japanese for part in example.highlight)


def test_furigana_attach_to_their_kanji_and_never_change_the_sentence(points, result):
    first = points["N3-01"].examples[0].japanese_html
    assert "<ruby>結<rt>けっ</rt></ruby><ruby>果<rt>か</rt></ruby>が<ruby>悪<rt>わる</rt></ruby>かった" in first
    for point in points.values():
        for example in point.examples:
            if example.japanese_html is not None:
                assert flatten(example.japanese_html) == example.japanese
    # Jukujikun under a reading box that covers exactly the word.
    assert "<ruby>息子<rt>むすこ</rt></ruby>" in "".join(
        e.japanese_html or "" for p in points.values() for e in p.examples)
    assert result.stats["furigana"] == {"resolved": 5941, "unresolved": 16, "overlapping": 0}
    assert result.stats["standaloneWords"] == 25
    assert result.stats["examplesWithFurigana"] == 1124


def test_a_box_over_two_words_is_divided_per_kanji_and_known_word():
    """The book's ゆかいきわ over `愉快極` and きょうべんきょう over `今日勉強` were one box each."""
    words = {"今日": frozenset({"きょう"})}
    assert _per_kanji("不愉快極", 1, 4, "ゆかいきわ", words) == [(1, 2, "ゆ"), (2, 3, "かい"), (3, 4, "きわ")]
    assert _per_kanji("今日勉強", 0, 4, "きょうべんきょう", words) == [
        (0, 2, "きょう"), (2, 3, "べん"), (3, 4, "きょう")]
    # A known word is not divided into itself, and jukujikun stay whole.
    assert _per_kanji("今日", 0, 2, "きょう", words) == [(0, 2, "きょう")]
    assert _per_kanji("大人", 0, 2, "おとな", words) == [(0, 2, "おとな")]


def test_points_html_has_no_merged_or_number_readings(points):
    html_all = "".join(e.japanese_html or "" for p in points.values() for e in p.examples)
    for wrong in ("<ruby>愉快極<rt>", "<ruby>今日勉強<rt>", "<rt>とおかかん</rt>", "<rt>ケーだいがく</rt>",
                  "<rt>みっか</rt>", "<rt>はたち</rt>"):
        assert wrong not in html_all
    assert "<ruby>今日<rt>きょう</rt></ruby><ruby>勉<rt>べん</rt></ruby>" in html_all


def test_an_unclear_reading_box_gets_no_furigana():
    """`風邪` printed as か over 風 and ぜ over 邪: neither box covers a whole word."""
    sample = entry("N1", "05")
    assert sample["examples"][2]["text"].startswith("風邪が治った")
    tally = counts()
    point = parse_entry("N1", sample, tally)
    html_text = point.examples[2].japanese_html
    assert html_text.startswith("風邪が<ruby>治<rt>なお</rt></ruby>った")
    assert tally["unresolved"] == 2


# --------------------------------------------------------------------------
# fail closed
# --------------------------------------------------------------------------


def test_unknown_structure_fails_closed():
    unknown_key = entry("N3", "01")
    unknown_key["new_field"] = []
    unknown_kind = entry("N3", "01")
    unknown_kind["connection_rules"][0]["markup"][0]["emphasis"][0]["kind"] = "underline"
    drifted = entry("N3", "01")
    drifted["meanings"][0]["text"] = "～が原因で"
    status = entry("N3", "01")
    status["field_status"]["usage_notes"] = "present"
    for case in (unknown_key, unknown_kind, drifted, status):
        with pytest.raises(MalformedPayload):
            parse_entry("N3", case, counts())


def test_a_file_that_does_not_match_the_handoff_manifest_is_refused():
    files = {name: (SOURCE_DIR / name).read_bytes() for name in NAMES}
    files[LEVEL_FILES["N3"]] = files[LEVEL_FILES["N3"]].replace("せい".encode(), "せえ".encode(), 1)
    with pytest.raises(MalformedPayload, match="manifest"):
        parse_handoff(files)


def test_the_sidecar_round_trips_to_the_extracted_points(result):
    sidecar = [point_from_json(json.loads(line))
               for line in (SOURCE_DIR / "points.jsonl").read_text(encoding="utf-8").splitlines()]
    assert sidecar == result.points
