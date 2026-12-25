"""Regressions for the cross-source matcher (`bugd.keymap`).

Two layers, deliberately separated:

* **unit** — synthetic records exercising one rule at a time, so a failure names
  the guard that broke rather than "the corpus moved";
* **corpus** — properties asserted against the real `data/extracted/*.json` when
  it is present, because the guards were derived from measurements of that corpus
  and a silent drift in it is exactly what these tests exist to catch. They skip
  cleanly when the extracted artifacts are absent (fresh clone, PR CI).

The corpus counts are pinned. If a source is re-extracted and a count moves, the
test fails on purpose: a changed fold count is a review event, not a detail.
"""

from __future__ import annotations

import collections
import json
import pathlib
import tempfile

import pytest

from bugd.jsonio import MalformedPayload, dump_json
from bugd.keymap import (
    ATTACH_ONLY_ORDER,
    Row,
    alias_targets,
    build_keymap,
    canonical_key,
    disambiguate,
    index_buckets,
    is_declared_alias,
    partition_rows,
    propose_variant_links,
    substance_hash,
    variant_in_degree,
    variant_keys,
)
from bugd.keymap_io import PAIR_SEPARATOR, parse_keymap
from bugd.polarity import is_polarity_flip, polarity

EXTRACTED = pathlib.Path("data/extracted")


def record(
    source_id: str,
    expression: str,
    *,
    reading: str | None = None,
    meaning: str | None = None,
    structure: str | None = None,
    variants: tuple[str, ...] = (),
    provenance: dict[str, object] | None = None,
    examples: tuple[dict[str, object], ...] = (),
    **extra: object,
) -> dict[str, object]:
    """One normalized source row in the on-disk shape the matcher consumes."""
    return {
        "source_id": source_id,
        "expression": expression,
        "reading": reading if reading is not None else expression,
        "meaning": meaning,
        "structure": structure,
        "nuance": None,
        "explanation": None,
        "notes": None,
        "jlpt": None,
        "variants": list(variants),
        "tags": [],
        "examples": [dict(example) for example in examples],
        "ai_generated": {},
        "provenance": dict(provenance or {}),
        **extra,
    }


def rows_of(**sources: list[dict[str, object]]) -> tuple[list[Row], list, dict[str, int]]:
    return partition_rows({name: points for name, points in sources.items()})


def test_source_authored_compound_heading_keeps_each_lookup_form(tmp_path) -> None:
    directory = tmp_path / 'extracted'
    directory.mkdir()
    payload = {'source': 'aiueo', 'points': [
        record('a', '〜に 即して・〜に 則して', reading='', meaning='According to.'),
        record('b', '〜に 値する・〜に 値しない', reading='', meaning='Worth doing or not worth doing.'),
    ]}
    (directory / 'aiueo.json').write_text(dump_json(payload))
    keymap = build_keymap(directory)
    forms = _keys_by_form(keymap)
    assert forms['に即して'] & forms['に則して']
    assert all(not {'pos', 'neg'} <= {polarity(form) for form in p['lookupForms']} for p in keymap['points'])


# --------------------------------------------------------------------------
# identity
# --------------------------------------------------------------------------


def test_substance_hash_ignores_whitespace_in_examples_but_not_content() -> None:
    base = record("x", "から", examples=({"japanese": "朝 から 夜", "english": "a"},))
    spaced = record("x", "から", examples=({"japanese": "朝から夜", "english": "a"},))
    different = record("x", "から", examples=({"japanese": "朝から昼", "english": "a"},))
    assert substance_hash(base) == substance_hash(spaced)
    assert substance_hash(base) != substance_hash(different)


def test_source_id_alone_does_not_identify_a_row() -> None:
    """Two senses sharing a source_id must stay two rows with two keys."""
    rows, _, stats = rows_of(
        edewakaru=[
            record("も", "も", meaning="also", structure="名詞"),
            record("も", "も", meaning="even", structure="動ます形"),
        ]
    )
    assert stats["substantiveRows"] == 2
    assert len({row.row_id for row in rows}) == 2
    keys = {canonical_key(row.bucket, d) for row, d, _ in disambiguate(rows)}
    assert len(keys) == 2


def test_byte_identical_rows_collapse_to_one() -> None:
    duplicate = record("ったらない", "ったらない", meaning="extremely")
    rows, _, stats = rows_of(dojg=[duplicate, dict(duplicate)])
    assert stats["substantiveRows"] == 1
    assert stats["duplicateRowsCollapsed"] == 1


def test_row_without_a_lookup_key_fails_closed() -> None:
    with pytest.raises(MalformedPayload, match="no lookup key"):
        rows_of(dojg=[record("blank", "〜")])


def test_row_without_a_source_id_fails_closed() -> None:
    broken = record("x", "から")
    broken["source_id"] = ""
    with pytest.raises(MalformedPayload, match="source_id"):
        rows_of(dojg=[broken])


# --------------------------------------------------------------------------
# alias demotion
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "provenance",
    [
        {"aliasOf": "あいまって"},
        {"syntheticLookupForm": True},
        {"entryShape": "alias-redirect"},
    ],
)
def test_every_declared_alias_shape_is_recognized(provenance: dict[str, object]) -> None:
    assert is_declared_alias(record("x", "相まって", provenance=provenance))


def test_an_unflagged_row_is_never_inferred_to_be_an_alias() -> None:
    """A bodyless row is not an alias unless the producer says so."""
    assert not is_declared_alias(record("x", "から"))


def test_alias_targets_prefer_explicit_fields_over_links() -> None:
    alias = record(
        "相まって",
        "相まって",
        variants=("あいまって",),
        provenance={
            "aliasOf": "あいまって",
            "producerLinks": ["?query=とあいまって"],
            "entryShape": "alias-redirect",
        },
    )
    assert alias_targets(alias)[0] == "あいまって"
    assert "とあいまって" in alias_targets(alias)


def test_alias_rows_never_become_contributors() -> None:
    payload = {
        "donna_toki": [
            record("あいまって", "あいまって", meaning="combined with"),
            record(
                "相まって",
                "相まって",
                provenance={"aliasOf": "あいまって", "entryShape": "alias-redirect"},
            ),
        ]
    }
    rows, aliases, stats = partition_rows(payload)
    assert stats["substantiveRows"] == 1
    assert len(aliases) == 1
    assert rows[0].expression == "あいまって"


def test_alias_twin_of_a_substantive_row_is_dropped() -> None:
    """One source shipping a row both flagged and unflagged keeps the real one."""
    body = record("ようが", "ようが", meaning="whether or not")
    twin = dict(body)
    twin["provenance"] = {"syntheticLookupForm": True}
    rows, aliases, stats = partition_rows({"nihongo_no_sensei": [body, twin]})
    assert stats["substantiveRows"] == 1
    assert stats["aliasTwinsOfSubstantiveDropped"] == 1
    assert aliases == []
    assert rows[0].expression == "ようが"


# --------------------------------------------------------------------------
# Tier A: bijection folds, collisions refused
# --------------------------------------------------------------------------


def test_bijective_bucket_folds_to_one_key() -> None:
    payload = build_keymap_from(
        dojg=[record("ながら", "ながら", meaning="while")],
        edewakaru=[record("ながら", "ながら", meaning="although")],
    )
    points = payload["points"]
    assert len(points) == 1
    assert points[0]["sourceCount"] == 2
    assert points[0]["canonicalKey"] == "ながら"


def test_collision_bucket_is_refused_not_folded() -> None:
    """One source with two senses of a key blocks the cross-source fold."""
    payload = build_keymap_from(
        dojg=[record("ながら", "ながら", meaning="while", structure="動ます形")],
        edewakaru=[
            record("ながら", "ながら", meaning="although", structure="名詞"),
            record("ながら2", "ながら", meaning="while", structure="動辞書形"),
        ],
    )
    assert payload["report"]["tierA"]["refusedCollisionBuckets"] == 1
    assert payload["report"]["tierA"]["bijectiveBuckets"] == 0
    # No point may contain rows from both sources: the correspondence is unknown.
    assert all(point["sourceCount"] == 1 for point in payload["points"])


def test_single_source_fan_is_not_reported_as_a_cross_source_collision() -> None:
    payload = build_keymap_from(
        edewakaru=[
            record("も", "も", meaning="also", structure="名詞"),
            record("も2", "も", meaning="even", structure="動ます形"),
        ]
    )
    report = payload["report"]["tierA"]
    assert report["refusedCollisionBuckets"] == 0
    assert report["singleSourceBuckets"] == 1
    assert len(payload["points"]) == 2


def test_classical_never_folds_onto_modern() -> None:
    payload = build_keymap_from(
        dojg=[record("ごとし", "ごとし", meaning="like", notes="古語の助動詞")],
        edewakaru=[record("ごとし", "ごとし", meaning="like")],
    )
    keys = {point["canonicalKey"] for point in payload["points"]}
    assert keys == {"ごとし", "standard/classical:ごとし"}


def test_dialect_never_folds_onto_standard() -> None:
    payload = build_keymap_from(
        dojg=[record("やん", "やん", meaning="isn't it", notes="関西弁")],
        edewakaru=[record("やん", "やん", meaning="isn't it")],
    )
    assert len(payload["points"]) == 2


def test_register_does_not_partition_but_is_recorded() -> None:
    """A point described as 硬い by one source still folds, and records it."""
    payload = build_keymap_from(
        dojg=[record("にて", "にて", meaning="at", notes="硬い表現です")],
        edewakaru=[record("にて", "にて", meaning="at")],
    )
    assert len(payload["points"]) == 1
    assert payload["points"][0]["observedRegisters"] == ["formal"]


# --------------------------------------------------------------------------
# disambiguators
# --------------------------------------------------------------------------


def test_disambiguator_prefers_signature_then_form_then_ordinal() -> None:
    signature_rows, _, _ = rows_of(
        dojg=[
            record("a", "そう", structure="動ます形"),
            record("b", "そう", structure="名詞"),
        ]
    )
    assert {basis for _, _, basis in disambiguate(signature_rows)} == {"signature"}

    form_rows, _, _ = rows_of(
        dojg=[record("a", "〜ずに"), record("b", "ずに")],
    )
    assert {basis for _, _, basis in disambiguate(form_rows)} == {"form"}

    opaque_rows, _, _ = rows_of(
        dojg=[record("a", "から", meaning="one"), record("b", "から", meaning="two")],
    )
    labels = disambiguate(opaque_rows)
    assert {basis for _, _, basis in labels} == {"sense"}
    assert sorted(d for _, d, _ in labels) == ["sense1", "sense2"]


def test_ordinal_disambiguator_is_stable_under_input_reordering() -> None:
    first = record("a", "から", meaning="one")
    second = record("b", "から", meaning="two")
    forward, _, _ = rows_of(dojg=[first, second])
    backward, _, _ = rows_of(dojg=[second, first])
    assert [(row.row_id.source_id, d) for row, d, _ in disambiguate(forward)] == [
        (row.row_id.source_id, d) for row, d, _ in disambiguate(backward)
    ]


def test_canonical_key_shape() -> None:
    assert canonical_key((("standard", "modern"), "から"), "") == "から"
    assert canonical_key((("standard", "modern"), "から"), "sense2") == "から#sense2"
    assert canonical_key((("standard", "classical"), "ごとし"), "") == "standard/classical:ごとし"


def build_keymap_from(**sources: list[dict[str, object]]) -> dict[str, object]:
    """Run the whole matcher over synthetic sources via a temp directory."""
    with tempfile.TemporaryDirectory() as directory:
        path = pathlib.Path(directory)
        for name, points in sources.items():
            (path / f"{name}.json").write_text(
                dump_json({"source": name, "points": points}), encoding="utf-8"
            )
        return build_keymap(path)


# --------------------------------------------------------------------------
# Tier B guards. Each test states the fold that must NOT happen.
# --------------------------------------------------------------------------


def link_between(**sources: list[dict[str, object]]):
    rows, _, _ = rows_of(**sources)
    return propose_variant_links(rows, index_buckets(rows))


def test_reading_identity_folds_two_spellings_of_one_point() -> None:
    accepted, _ = link_between(
        dojg=[record("今更", "今更", reading="いまさら", variants=("いまさら",))],
        edewakaru=[record("いまさら", "いまさら", reading="いまさら")],
    )
    assert [link.reason for link in accepted] == ["reading-identity"]


def test_reciprocal_declaration_folds_an_okurigana_pair() -> None:
    accepted, _ = link_between(
        dojg=[record("を踏まえて", "を踏まえて", reading="をふまえて", variants=("を踏まえ",))],
        edewakaru=[record("を踏まえ", "を踏まえ", reading="をふまえ", variants=("を踏まえて",))],
    )
    assert [link.reason for link in accepted] == ["reciprocal"]


def test_polarity_flip_is_refused_even_when_the_producer_declares_it() -> None:
    """The most dangerous fold in the corpus: affirmative onto its negation."""
    accepted, refused = link_between(
        dojg=[
            record(
                "ないことはある",
                "ないことはある",
                reading="ないことはある",
                variants=("ないことはない",),
            )
        ],
        edewakaru=[
            record(
                "ないことはない",
                "ないことはない",
                reading="ないことはない",
                variants=("ないことはある",),
            )
        ],
    )
    assert accepted == []
    assert "polarity-flip" in {item.guard for item in refused}


def test_affirmative_containing_nai_is_not_mistaken_for_a_negative() -> None:
    """`ないことはある` contains ない but is affirmative: polarity reads the tail."""
    assert polarity("ないことはある") == "pos"
    assert polarity("ないことはない") == "neg"
    assert is_polarity_flip("ないことはある", "ないことはない")


def test_polarity_abstains_on_an_unrecognized_tail() -> None:
    """`ずに`/`ないで` are one point; only one side has a readable polarity tail."""
    assert polarity("ないで") == "none"
    assert not is_polarity_flip("ずに", "ないで")
    assert not is_polarity_flip("ている", "ておる")


def test_generic_hub_is_refused() -> None:
    """A key many rows point at is a copula, not a specific variant claim."""
    pointers = [
        record(f"p{index}", f"限り{index}だ", reading=f"かぎり{index}だ", variants=("です",))
        for index in range(4)
    ]
    accepted, refused = link_between(
        dojg=pointers,
        edewakaru=[record("です", "です", reading="です")],
    )
    assert accepted == []
    assert "generic-hub" in {item.guard for item in refused}


def test_single_character_key_is_refused() -> None:
    accepted, refused = link_between(
        dojg=[record("所", "所", reading="ところ", variants=("へ",))],
        edewakaru=[record("へ", "へ", reading="へ", variants=("所",))],
    )
    assert accepted == []
    assert "key-too-short" in {item.guard for item in refused}


def test_one_way_link_with_a_different_reading_is_refused() -> None:
    """A one-directional claim between differently-read forms is relatedness."""
    accepted, refused = link_between(
        dojg=[record("ばかりして", "ばかりして", reading="ばかりして", variants=("てばかりはいられない",))],
        edewakaru=[record("てばかりはいられない", "てばかりはいられない", reading="てばかりはいられない")],
    )
    assert accepted == []
    assert {item.guard for item in refused} <= {"one-way-different-reading", "polarity-flip"}


def test_variant_into_a_homograph_fan_is_not_a_usable_claim() -> None:
    """An ambiguous target cannot attest identity, so no link is proposed."""
    accepted, _ = link_between(
        dojg=[record("にわたって", "にわたって", reading="にわたって", variants=("にわたる",))],
        edewakaru=[
            record("a", "にわたる", reading="にわたる", meaning="one"),
            record("b", "にわたる", reading="にわたる", meaning="two"),
        ],
    )
    assert accepted == []


def test_chained_links_are_refused_rather_than_transitively_closed() -> None:
    """を中心に/を中心にして/を中心として must not become one 3-way point."""
    accepted, refused = link_between(
        dojg=[record("を中心にして", "を中心にして", reading="をちゅうしんにして", variants=("を中心に", "を中心として"))],
        edewakaru=[
            record("を中心に", "を中心に", reading="をちゅうしんに", variants=("を中心にして",)),
            record("を中心として", "を中心として", reading="をちゅうしんとして", variants=("を中心にして",)),
        ],
    )
    assert accepted == []
    assert "chained-not-pairwise" in {item.guard for item in refused}


def test_a_reading_silent_source_does_not_block_an_orthographic_fold() -> None:
    """A row that states no reading supplies no evidence -- and must not veto.

    Only five of the ten sources state a reading at all, so a bucket routinely
    mixes reading-bearing and reading-silent rows. Treating "no reading" as
    disagreement meant any reading-less source joining the target bucket
    permanently blocked the fold: `や否や` split from `やいなや` the moment
    bunpou/511 landed there beside donna_toki.

    Asserted as the property (silence does not veto), not as the one pair.
    """
    accepted, _ = link_between(
        dojg=[record("や否や", "や否や", reading="やいなや", variants=("やいなや",))],
        donna_toki=[record("やいなや", "やいなや", reading="やいなや")],
        # An absent reading normalizes to "" (verified on the real bunpou row).
        bunpou=[record("511", "やいなや", reading="")],
    )
    assert [link.reason for link in accepted] == ["reading-identity"]


def test_a_contradicting_reading_still_refuses_the_fold() -> None:
    """Silence is not evidence, but a DIFFERENT stated reading is a refusal.

    The counterpart to the test above: the relaxation must only ignore rows that
    say nothing, never rows that disagree. Without this, ignoring readings
    wholesale proposed polarity errors such as `てはいく` <-> `てはいけない`.
    """
    accepted, _ = link_between(
        dojg=[record("や否や", "や否や", reading="やいなや", variants=("やいなや",))],
        donna_toki=[record("やいなや", "やいなや", reading="やいなや")],
        nihongo_net=[record("other", "やいなや", reading="やひや")],
    )
    assert accepted == []


def test_two_rows_stating_the_same_reading_remain_ambiguous() -> None:
    """The linked endpoint must be the unique row that attests the reading.

    Two rows both stating the proposer's reading is a homograph fan, not
    corroboration: there is no single record to point at.
    """
    accepted, _ = link_between(
        dojg=[record("や否や", "や否や", reading="やいなや", variants=("やいなや",))],
        donna_toki=[record("やいなや", "やいなや", reading="やいなや")],
        nihongo_net=[record("also", "やいなや", reading="やいなや")],
    )
    assert accepted == []


def test_a_reading_silent_proposer_cannot_claim_a_multi_source_bucket() -> None:
    """The proposer's own reading is the evidence; without it there is none.

    Called directly rather than through the corpus: no reading-less row in the
    real corpus reaches the multi-source branch (measured: 0), so a mutation
    deleting this guard survives a full-suite run as a no-op. Guard branches that
    the corpus does not exercise must be probed with synthetic inputs or they are
    untested by construction.
    """
    from bugd.keymap import _link_target

    rows, _, _ = rows_of(
        dojg=[record("や否や", "や否や", reading="", variants=("やいなや",))],
        donna_toki=[record("やいなや", "やいなや", reading="やいなや")],
        bunpou=[record("511", "やいなや", reading="")],
    )
    proposer = next(r for r in rows if r.row_id.source == "dojg")
    others = {
        r.row_id.source: [r] for r in rows if r.row_id.source != "dojg"
    }
    assert _link_target(proposer, others) is None


def test_variant_in_degree_counts_distinct_rows() -> None:
    rows, _, _ = rows_of(
        dojg=[
            record("a", "から", variants=("です",)),
            record("b", "まで", variants=("です",)),
        ]
    )
    assert variant_in_degree(rows)["です"] == 2


def test_variant_keys_exclude_the_rows_own_forms() -> None:
    assert variant_keys(record("x", "から", variants=("から", "かれ"))) == ["かれ"]


# --------------------------------------------------------------------------
# alias polarity: a lookup form is a fold from the user's point of view
# --------------------------------------------------------------------------


def test_alias_redirect_across_a_polarity_flip_is_refused() -> None:
    payload = build_keymap_from(
        nihongo_no_sensei=[
            record("うとしない", "うとしない", meaning="does not try to"),
            record(
                "うとする",
                "うとする",
                provenance={"aliasOf": "うとしない", "entryShape": "alias-redirect"},
            ),
        ]
    )
    forms = payload["points"][0]["lookupForms"]
    assert "うとする" not in forms
    assert payload["report"]["aliases"]["byResolution"].get("polarity-flip") == 1


def test_two_individually_safe_aliases_cannot_jointly_mix_polarity() -> None:
    """は欲しくない[neg] and を欲しがっている[pos] are each fine vs が欲しい[none]."""
    payload = build_keymap_from(
        edewakaru=[
            record("が欲しい", "が欲しい", meaning="want"),
            record(
                "は欲しくない",
                "は欲しくない",
                provenance={"aliasOf": "が欲しい", "entryShape": "alias-redirect"},
            ),
            record(
                "を欲しがっている",
                "を欲しがっている",
                provenance={"aliasOf": "が欲しい", "entryShape": "alias-redirect"},
            ),
        ]
    )
    for point in payload["points"]:
        polarities = {polarity(form) for form in point["lookupForms"]}
        assert not {"pos", "neg"} <= polarities


def test_alias_with_an_unresolvable_target_creates_no_point() -> None:
    payload = build_keymap_from(
        donna_toki=[
            record("から", "から", meaning="because"),
            record(
                "存在しない",
                "存在しない",
                provenance={"aliasOf": "まったく無関係", "entryShape": "alias-redirect"},
            ),
        ]
    )
    assert [point["canonicalKey"] for point in payload["points"]] == ["から"]
    assert payload["report"]["aliases"]["byResolution"].get("unresolved") == 1


# --------------------------------------------------------------------------
# keymap.json round-trip through the reader the merge stage uses
# --------------------------------------------------------------------------


def test_keymap_round_trips_through_the_consumer() -> None:
    payload = build_keymap_from(
        dojg=[record("ながら", "ながら", meaning="while")],
        edewakaru=[record("ながら", "ながら", meaning="although")],
    )
    mapping = parse_keymap(payload)
    assert len(mapping) == len(payload["assignments"])
    assert set(mapping.values()) == {"ながら"}


def test_flat_three_part_and_legacy_two_part_shapes_both_parse() -> None:
    three = {"assignments": {PAIR_SEPARATOR.join(("dojg", "から", "abc")): "から"}}
    two = {"assignments": {PAIR_SEPARATOR.join(("dojg", "から")): "から"}}
    assert parse_keymap(three) == {("dojg", "から", "abc"): "から"}
    assert parse_keymap(two) == {("dojg", "から", ""): "から"}


def test_two_senses_sharing_a_source_id_survive_the_round_trip() -> None:
    """The reason substanceHash is part of the identity at all."""
    payload = {
        "assignments": [
            {"source": "edewakaru", "sourceId": "も", "substanceHash": "a", "canonicalKey": "も#s1"},
            {"source": "edewakaru", "sourceId": "も", "substanceHash": "b", "canonicalKey": "も#s2"},
        ]
    }
    assert len(parse_keymap(payload)) == 2


def test_contradictory_assignment_fails_closed() -> None:
    payload = {
        "assignments": [
            {"source": "dojg", "sourceId": "から", "substanceHash": "a", "canonicalKey": "から"},
            {"source": "dojg", "sourceId": "から", "substanceHash": "a", "canonicalKey": "まで"},
        ]
    }
    with pytest.raises(MalformedPayload, match="two canonical keys"):
        parse_keymap(payload)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"assignments": 3},
        {"assignments": [{"source": "", "sourceId": "x", "canonicalKey": "k"}]},
        {"assignments": [{"source": "d", "sourceId": "x", "canonicalKey": ""}]},
        {"assignments": {"no-separator": "k"}},
    ],
)
def test_malformed_keymap_payloads_fail_closed(payload: object) -> None:
    with pytest.raises(MalformedPayload):
        parse_keymap(payload)


# --------------------------------------------------------------------------
# Real-corpus properties. Pinned: a moved count is a review event.
# --------------------------------------------------------------------------

#: The pinned corpus counts below are properties of the WHOLE corpus, so these
#: tests are only meaningful when every contributing source has been extracted.
#: Gating on "any *.json exists" made a single-source extraction (e.g. `bugd.cli
#: --source yokubi extract` while iterating on one extractor) report 7 loud
#: failures such as `assert 132 == 4972`, which read as keymap defects but were
#: only a partial corpus. Require the full set, and skip with a message naming
#: exactly which sources are missing.
CORPUS_SOURCES = (
    "aiueo", "bunpou", "bunpro", "dojg", "donna_toki", "edewakaru",
    "hjgp", "hjgp_en", "imabi", "nihongo_net", "nihongo_no_mori", "nihongo_no_sensei",
    "kurabete", "ninjal_bunkei", "yokubi",
)


def _missing_corpus_sources() -> list[str]:
    if not EXTRACTED.is_dir():
        return list(CORPUS_SOURCES)
    return [name for name in CORPUS_SOURCES if not (EXTRACTED / f"{name}.json").is_file()]


pytestmark_corpus = pytest.mark.skipif(
    bool(_missing_corpus_sources()),
    reason=(
        "pinned counts need the full corpus; missing extracted sources: "
        f"{', '.join(_missing_corpus_sources()) or 'none'} (run `make extract`)"
    ),
)


@pytest.fixture(scope="module")
def corpus() -> dict[str, object]:
    missing = _missing_corpus_sources()
    if missing:
        pytest.skip(
            "pinned counts need the full corpus; missing extracted sources: "
            f"{', '.join(missing)} (run `make extract`)"
        )
    return build_keymap(EXTRACTED)


@pytestmark_corpus
def test_corpus_counts_are_pinned(corpus: dict[str, object]) -> None:
    report = corpus["report"]
    # Full fourteen-source import. Per-source conservation is pinned again by
    # the unified corpus tests; counts here guard the canonical grouping. The
    # Tier A/B counts are the thirteen core sources' alone: `kurabete` is
    # attach-only, so adding it moved only the row totals and the point count.
    # edewakaru's 153 picture-only v6 rows (2026.11.08) are attach-only too:
    # +153 rows and substantive rows, +148 points. IMABI's lesson 535 ("About",
    # 2026.11.08.1) comes from extraction now, not a publication-time restore.
    # DOJG v2 keeps every v1 row's published identity (`alignedAs`), so Tier A/B
    # are unchanged; its 216 appended spellings are attach-only. nihongo_no_mori
    # (2026.11.28) is an attach-only source: 375 rows. Both are new in 2026.11.28.
    # all_about_particles (2026.11.30) is attach-only too: 69 rows. HJGP's 663
    # re-read prefaces keep their published identity, so they change no count.
    # 2026.11.30.1: 15 edewakaru posts that had collapsed into a post of the same
    # headword, because neither had any text, are separate senses again.
    # 2026.11.30.2: kurabete_joshi (くらべてわかる てにをは日本語助詞辞典) is
    # attach-only and publication-neutral: 112 substantive entries.
    # 2026.12.24: the two records of NがNだけに left が and fold into one new point.
    assert report["corpus"]["rows"] == 12117
    assert report["corpus"]["declaredAliasRows"] == 1453
    assert report["corpus"]["duplicateRowsCollapsed"] == 209
    assert report["corpus"]["substantiveRows"] == 10455
    assert report["tierA"]["bijectiveBuckets"] == 1315
    assert report["tierA"]["refusedCollisionBuckets"] == 221
    assert report["tierB"]["accepted"] == 39
    assert len(corpus["points"]) == 6245
    by_source = report["attachOnly"]["bySource"]
    assert by_source["kurabete"]["counts"] == {"joined": 222, "new": 49, "separate": 92}
    assert by_source["nihongo_no_mori"]["counts"] == {"joined": 241, "new": 29, "separate": 105}
    assert by_source["all_about_particles"]["counts"] == {"joined": 27, "separate": 42}
    assert by_source["kurabete_joshi"]["counts"] == {"joined": 21, "new": 21, "separate": 70}


@pytestmark_corpus
def test_every_substantive_row_is_assigned_exactly_once(corpus: dict[str, object]) -> None:
    assignments = corpus["assignments"]
    identities = {(a["source"], a["sourceId"], a["substanceHash"]) for a in assignments}
    assert len(identities) == len(assignments)
    assert len(assignments) == corpus["report"]["corpus"]["substantiveRows"]
    contributors = sum(len(point["contributors"]) for point in corpus["points"])
    assert contributors == len(assignments)


@pytestmark_corpus
def test_no_canonical_point_mixes_affirmative_and_negative(corpus: dict[str, object]) -> None:
    """The single most dangerous fold, asserted over the whole real corpus."""
    offenders = [
        point["canonicalKey"]
        for point in corpus["points"]
        if {"pos", "neg"} <= {polarity(form) for form in point["lookupForms"]}
    ]
    assert offenders == []


@pytestmark_corpus
@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("ないことはある", "ないことはない"),
        ("と言ったらある", "といったらない"),
        ("と言えなくもある", "と言えなくもない"),
        ("限りだ", "です"),
        ("それなりに", "の"),
    ],
)
def test_known_hazard_pairs_stay_separate(corpus: dict[str, object], left: str, right: str) -> None:
    keys = _keys_by_form(corpus)
    assert not (keys.get(left, set()) & keys.get(right, set()))


@pytestmark_corpus
@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("今更", "いまさら"),
        ("一旦", "いったん"),
        ("や否や", "やいなや"),
        ("を踏まえて", "を踏まえ"),
        ("に即して", "に則して"),
    ],
)
def test_known_orthographic_pairs_are_folded(
    corpus: dict[str, object], left: str, right: str
) -> None:
    keys = _keys_by_form(corpus)
    assert keys.get(left, set()) & keys.get(right, set()), f"{left}/{right} not folded"


@pytestmark_corpus
def test_a_homograph_fan_is_never_collapsed(corpus: dict[str, object]) -> None:
    """A source may contribute two rows to one point only via a Tier B pair."""
    merged = {item["canonicalKey"] for item in corpus["report"]["tierB"]["pointsMerged"]}
    offenders = []
    for point in corpus["points"]:
        per_source = collections.Counter(c["source"] for c in point["contributors"])
        if any(count > 1 for count in per_source.values()) and point["canonicalKey"] not in merged:
            offenders.append(point["canonicalKey"])
    assert offenders == []


@pytestmark_corpus
def test_tier_b_merges_never_cascade(corpus: dict[str, object]) -> None:
    merges = corpus["report"]["tierB"]["pointsMerged"]
    absorbed = collections.Counter(item["canonicalKey"] for item in merges)
    assert absorbed and max(absorbed.values()) == 1
    live = {point["canonicalKey"] for point in corpus["points"]}
    assert not [item for item in merges if item["absorbedKey"] in live]


@pytestmark_corpus
def test_classical_points_are_axis_scoped(corpus: dict[str, object]) -> None:
    for point in corpus["points"]:
        if point["axes"]["era"] == "classical":
            assert point["canonicalKey"].startswith(("standard/classical:", "dialect/classical:"))


@pytestmark_corpus
def test_no_declared_alias_row_is_a_contributor(corpus: dict[str, object]) -> None:
    alias_ids, substantive_ids = set(), set()
    for path in sorted(EXTRACTED.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for row in payload["points"]:
            identity = (payload["source"], row["source_id"], substance_hash(row))
            (alias_ids if is_declared_alias(row) else substantive_ids).add(identity)
    leaked = [
        contributor
        for point in corpus["points"]
        for contributor in point["contributors"]
        if (contributor["source"], contributor["sourceId"], contributor["substanceHash"])
        in alias_ids - substantive_ids
    ]
    assert leaked == []


@pytestmark_corpus
def test_build_is_deterministic(corpus: dict[str, object]) -> None:
    assert dump_json(build_keymap(EXTRACTED)) == dump_json(corpus)


@pytestmark_corpus
def test_published_artifact_matches_a_fresh_build() -> None:
    """data/merge/keymap.json must not drift from the producing code."""
    published = pathlib.Path("data/merge/keymap.json")
    if not published.is_file():
        pytest.skip("keymap.json not built; run scripts/build_keymap.py")
    assert dump_json(json.loads(published.read_text(encoding="utf-8"))) == dump_json(
        build_keymap(EXTRACTED)
    )


def _keys_by_form(corpus: dict[str, object]) -> dict[str, set[str]]:
    keys: dict[str, set[str]] = {}
    for point in corpus["points"]:
        for form in point["lookupForms"]:
            keys.setdefault(form, set()).add(point["canonicalKey"])
    return keys


# --------------------------------------------------------------------------
# Downstream grouping: a refusal must not become N unrelated cards
# --------------------------------------------------------------------------


def test_refused_senses_share_a_bucket_key_for_downstream_grouping() -> None:
    """The card generator groups on bucketKey, never by splitting canonicalKey."""
    payload = build_keymap_from(
        edewakaru=[
            record("a", "ない", meaning="one"),
            record("b", "ない", meaning="two"),
            record("c", "ない", meaning="three"),
        ]
    )
    points = payload["points"]
    assert len(points) == 3
    assert {point["bucketKey"] for point in points} == {"ない"}
    assert sorted(point["disambiguator"] for point in points) == ["sense1", "sense2", "sense3"]


def test_a_folded_point_has_an_empty_disambiguator() -> None:
    payload = build_keymap_from(
        dojg=[record("ながら", "ながら", meaning="while")],
        edewakaru=[record("ながら", "ながら", meaning="although")],
    )
    point = payload["points"][0]
    assert point["disambiguator"] == ""
    assert point["bucketKey"] == point["canonicalKey"] == "ながら"


def test_bucket_key_excludes_the_axis_prefix() -> None:
    """bucketKey is the bare headword; the axis lives in axes/canonicalKey."""
    payload = build_keymap_from(
        dojg=[record("ごとし", "ごとし", meaning="like", notes="古語")],
    )
    point = payload["points"][0]
    assert point["canonicalKey"] == "standard/classical:ごとし"
    assert point["bucketKey"] == "ごとし"
    assert point["axes"] == {"variety": "standard", "era": "classical"}


@pytestmark_corpus
def test_every_refused_collision_stays_groupable(corpus: dict[str, object]) -> None:
    """Each refused sense card must be reachable by grouping on bucketKey.

    A sense may legitimately leave its origin bucket: Tier B moved
    `ことになる#sense5` into the `こととなる` point when the producers attested the
    pair. So the assertion is that every named key still *exists* and carries a
    bucketKey that groups it with its siblings — not that the whole set shares one
    bucket, which Tier B is allowed to break.
    """
    by_key = {point["canonicalKey"]: point for point in corpus["points"]}
    for item in corpus["report"]["tierA"]["refusedCollisions"]:
        for key in item["canonicalKeys"]:
            assert key in by_key, f"{key} named by a refusal but no longer a point"
            point = by_key[key]
            # Its bucketKey must group it with the other cards of that same bucket.
            siblings = [
                other
                for other in corpus["points"]
                if other["bucketKey"] == point["bucketKey"]
                and other["axes"] == point["axes"]
            ]
            assert point in siblings


@pytestmark_corpus
def test_no_refusal_names_a_key_tier_b_later_absorbed(corpus: dict[str, object]) -> None:
    """Collisions are recorded before Tier B; the report must be restated after.

    Measured: `ことになる#sense5`, `に従って#sense4` and `ようとする#sense6` were each
    absorbed into a variant pair after their bucket was recorded as refused. A
    report naming a key that no longer exists sends a reviewer to a dead card.
    """
    live = {point["canonicalKey"] for point in corpus["points"]}
    dangling = [
        key
        for item in corpus["report"]["tierA"]["refusedCollisions"]
        for key in item["canonicalKeys"]
        if key not in live
    ]
    assert dangling == []


@pytestmark_corpus
def test_absorbed_tier_b_keys_leave_no_dangling_bucket(corpus: dict[str, object]) -> None:
    live = {point["canonicalKey"] for point in corpus["points"]}
    for item in corpus["report"]["tierB"]["pointsMerged"]:
        assert item["absorbedKey"] not in live
        assert item["canonicalKey"] in live


# --------------------------------------------------------------------------
# Attach-only sources join finished core points and never re-cluster them.
# --------------------------------------------------------------------------


def test_attach_only_rows_never_change_the_core_clustering() -> None:
    core = {
        "dojg": [record("1", "や否や", reading="やいなや", variants=("やいなや",))],
        "donna_toki": [record("2", "やいなや", reading="やいなや", variants=("や否や",))],
        "hjgp": [record("3", "ないことはない", meaning="core")],
    }
    late = [
        record("10", "や否や", reading="やいなや", variants=("やいなや",)),
        record("11", "ないことはない", meaning="one"),
        record("12", "ないことはない", meaning="two"),
        record("13", "新しい", meaning="new"),
    ]
    before = build_keymap_from(**core)
    after = build_keymap_from(**core, kurabete=late)

    def core_assignments(payload):
        return {
            (a["source"], a["sourceId"]): a["canonicalKey"]
            for a in payload["assignments"]
            if a["source"] != "kurabete"
        }

    assert core_assignments(after) == core_assignments(before)
    late_keys = {a["sourceId"]: a["canonicalKey"] for a in after["assignments"] if a["source"] == "kurabete"}
    # One unambiguous core point: joined. Two late senses on a core key: kept apart.
    assert late_keys["10"] == core_assignments(before)[("dojg", "1")]
    assert late_keys["11"] != late_keys["12"]
    assert core_assignments(before)[("hjgp", "3")] not in (late_keys["11"], late_keys["12"])
    assert late_keys["13"] == "新しい"
    assert after["report"]["attachOnly"]["counts"] == {"joined": 1, "new": 1, "separate": 2}


def test_a_later_attach_only_source_never_moves_an_earlier_ones_rows() -> None:
    """Each late source attaches in its own pass, in the order they were added.

    In one shared pass, kurabete's single `もの` row and nihongo_no_mori's two
    would make three late rows in one bucket, and kurabete's row would turn
    from a joined contribution into a separate sense.
    """
    core = {"dojg": [record("1", "もの", meaning="core")]}
    kurabete = [record("7", "もの", meaning="kurabete")]
    mori = [
        record("N2-01", "もの", meaning="one", provenance={"attachOnly": True}),
        record("N2-02", "もの", meaning="two", provenance={"attachOnly": True}),
    ]
    before = build_keymap_from(**core, kurabete=kurabete)
    after = build_keymap_from(**core, kurabete=kurabete, nihongo_no_mori=mori)

    def keys(payload, source):
        return {a["sourceId"]: a["canonicalKey"] for a in payload["assignments"] if a["source"] == source}

    assert keys(after, "kurabete") == keys(before, "kurabete") == {"7": "もの"}
    assert keys(after, "dojg") == keys(before, "dojg")
    assert sorted(keys(after, "nihongo_no_mori").values()) == ["もの#nihongo_no_mori1", "もの#nihongo_no_mori2"]
    report = after["report"]["attachOnly"]
    assert report["sources"] == list(ATTACH_ONLY_ORDER)
    assert report["bySource"]["kurabete"]["counts"] == {"joined": 1}
    assert report["bySource"]["nihongo_no_mori"]["counts"] == {"separate": 2}


def test_a_publication_neutral_row_adds_no_alternatives_to_a_shared_bucket() -> None:
    """`はずがない / わけがない` is filed under `はずがない`; `わけがない` stays its own point."""
    core = {
        "dojg": [record("1", "はずがない", meaning="hazu")],
        "hjgp": [record("2", "わけがない", meaning="wake")],
    }
    mori = [
        record("N3-33", "はずがない / わけがない", reading=None, meaning="both", provenance={"attachOnly": True}),
        record("N9-01", "てならない / てたまらない", reading=None, meaning="new", provenance={"attachOnly": True}),
    ]
    before = build_keymap_from(**core)
    after = build_keymap_from(**core, nihongo_no_mori=mori)
    points = {p["canonicalKey"]: p for p in after["points"]}
    old = {p["canonicalKey"]: p for p in before["points"]}
    assert points["はずがない"]["expression"] == old["はずがない"]["expression"]
    assert "わけがない" not in points["はずがない"]["lookupForms"]
    assert points["はずがない"]["lookupForms"] == [*old["はずがない"]["lookupForms"], "はずがない / わけがない"]
    assert points["わけがない"]["lookupForms"] == old["わけがない"]["lookupForms"]
    # A bucket no other source fills keeps the printed alternatives findable.
    assert "てたまらない" in points["てならない"]["lookupForms"]


def test_attach_only_rows_name_no_point_they_join() -> None:
    """A late row with an ASCII id still sorts after the core rows of its point."""
    core = {"ninjal_bunkei": [record("あげく", "〜あげく", meaning="core")]}
    mori = [record("N2-46", "あげく", meaning="late", provenance={"attachOnly": True})]
    before = build_keymap_from(**core)
    after = build_keymap_from(**core, nihongo_no_mori=mori)
    point = next(p for p in after["points"] if p["canonicalKey"] == "あげく")
    assert point["expression"] == next(p for p in before["points"] if p["canonicalKey"] == "あげく")["expression"]
    assert [c["source"] for c in point["contributors"]] == ["ninjal_bunkei", "nihongo_no_mori"]


# --------------------------------------------------------------------------
# Rows a core source gained in a later edition (provenance `attachOnly`).
# --------------------------------------------------------------------------

ADDED = {"attachOnly": True}


def picture(source_id: str, expression: str, path: str) -> dict[str, object]:
    return record(source_id, expression, provenance={
        **ADDED, "illustrationOnly": True, "illustration": path})


def test_added_rows_never_change_the_core_clustering() -> None:
    core = {
        "dojg": [record("1", "見る", meaning="see")],
        "edewakaru": [record("上げる", "上げる", meaning="grammar")],
    }
    before = build_keymap_from(**core)
    after = build_keymap_from(dojg=core["dojg"], edewakaru=[
        *core["edewakaru"],
        picture("見る", "見る", "img/a.jpeg"),
        picture("上げる", "上げる", "img/b.jpeg"),
    ])
    old = {(a["source"], a["sourceId"], a["substanceHash"]): a["canonicalKey"] for a in before["assignments"]}
    new = {(a["source"], a["sourceId"], a["substanceHash"]): a["canonicalKey"] for a in after["assignments"]}
    assert {key: new[key] for key in old} == old
    points = {p["canonicalKey"]: p for p in after["points"]}
    # No edewakaru row on 見る yet: the picture joins that point.
    assert {c["source"] for c in points["見る"]["contributors"]} == {"dojg", "edewakaru"}
    # 上げる already has an edewakaru row: the picture is its own sense under that bucket.
    assert points["上げる#edewakaru"]["bucketKey"] == "上げる"
    assert len(points["上げる"]["contributors"]) == 1
    added = after["report"]["attachOnly"]["addedRows"]["counts"]
    assert added == {"joined": 1, "separate": 1}


def test_added_row_joins_the_point_its_spelling_redirects_to() -> None:
    sources = {
        "edewakaru": [
            record("た弾みに", "た弾みに", meaning="grammar"),
            record("拍子で", "拍子で", meaning="same post, new headword", provenance=ADDED),
        ],
        "nihongo_no_sensei": [record("拍子で", "拍子で", provenance={"aliasOf": "た弾みに"})],
    }
    keymap = build_keymap_from(**sources)
    late = next(p for p in keymap["points"] if any(
        c["source"] == "edewakaru" and c["sourceId"] == "拍子で" for c in p["contributors"]))
    # Filed under the redirect's target, so `拍子で` stays a redirect, not a new entry.
    assert late["bucketKey"] == "た弾みに"
    assert "拍子で" not in {p["canonicalKey"] for p in keymap["points"]}


def test_pictures_of_one_verb_stay_separate_rows() -> None:
    rows, _, stats = rows_of(edewakaru=[
        picture("割る", "割る", "img/general.jpeg"),
        picture("割る", "割る", "img/accident.jpeg"),
    ])
    assert len(rows) == 2
    assert stats.get("duplicateRowsCollapsed", 0) == 0


# --------------------------------------------------------------------------
# Rows whose text a later edition replaced (provenance `alignedAs`).
# --------------------------------------------------------------------------


def _pinned(published: dict[str, object], **text: object) -> dict[str, object]:
    """`published` with new text, carrying the identity the keymap gave it."""
    from bugd.axes import partition_axes
    from bugd.signature import signature

    sig = signature(published.get("structure"))
    return {**published, **text, "provenance": {**published["provenance"], "alignedAs": {
        "substanceHash": substance_hash(published),
        "axes": list(partition_axes(published)),
        "signature": sorted(sig) if sig is not None else None,
    }}}


def test_a_pinned_row_aligns_exactly_as_published() -> None:
    from bugd.keymap import identity_hash

    published = record("ごとし", "ごとし", meaning="like", structure="名詞＋の＋ごとし")
    other = record("ごとし", "ごとし", meaning="as if")
    before = build_keymap_from(dojg=[published], hjgp=[other])
    # The new edition calls it classical (古語) and writes a different formation:
    # read from its text, the row would move into the classical partition.
    rewritten = dict(published, structure="Vplain ごとし", notes="古語の助動詞")
    moved = build_keymap_from(dojg=[rewritten], hjgp=[other])
    assert {p["canonicalKey"] for p in moved["points"]} != {p["canonicalKey"] for p in before["points"]}
    pinned = _pinned(published, structure="Vplain ごとし", notes="古語の助動詞")
    after = build_keymap_from(dojg=[pinned], hjgp=[other])
    assert after["assignments"] == before["assignments"]
    assert [(p["canonicalKey"], p["expression"], p["axes"]) for p in after["points"]] == [
        (p["canonicalKey"], p["expression"], p["axes"]) for p in before["points"]]
    assert identity_hash(pinned) == substance_hash(published) != substance_hash(pinned)


def test_a_malformed_pin_fails_closed() -> None:
    broken = record("x", "ごとし", provenance={"alignedAs": {"substanceHash": "h", "axes": ["standard"]}})
    with pytest.raises(MalformedPayload, match="alignedAs"):
        rows_of(dojg=[broken])


def test_an_added_row_several_points_answer_to_is_placed_explicitly() -> None:
    core = {
        "hjgp": [record("てください", "てください", meaning="please do")],
        "edewakaru": [record("をください", "をください", meaning="please give me")],
        "nihongo_no_sensei": [
            record("ください1", "ください", provenance={"aliasOf": "てください"}),
            record("ください2", "ください", provenance={"aliasOf": "をください"}),
        ],
    }
    added = record("574", "ください", meaning="a polite request", provenance=dict(ADDED))
    with pytest.raises(MalformedPayload, match=r"place them explicitly.*dojg:574:ください"):
        build_keymap_from(dojg=[added], **core)
    placed = dict(added, provenance={**ADDED, "attachUnder": "てください"})
    keymap = build_keymap_from(dojg=[placed], **core)
    home = next(p for p in keymap["points"] if any(c["source"] == "dojg" for c in p["contributors"]))
    assert home["canonicalKey"] == "てください"
    assert {c["source"] for c in home["contributors"]} == {"hjgp", "dojg"}
    with pytest.raises(MalformedPayload, match="which no existing point holds"):
        build_keymap_from(dojg=[dict(added, provenance={**ADDED, "attachUnder": "てくれ"})], **core)
