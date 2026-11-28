"""Sections a source repeats on one page.

A source can file one text under two spellings that the alignment puts on the
same page: DoJG's v1.01 rows `にわたって` and `にわたる` both carry DOJG v2's
entry 87, the second without its examples; 絵でわかる日本語 files `ずにはいられない`
again under the synthetic lemma `ずにはいる`. Readers should see that text once.

A section is folded into another section of the same source when it says
nothing the other does not: every field it has is the other's, its examples
are among the other's, and its pictures are the same. Both records stay on the
article (the folded one as "Also filed under …"), so every source record is
still shown in full and verifiable there. Bare listings and alias pointers are
never folded: they say something different (that the form exists, or where to
look).

Works on merged-corpus dicts and on `GrammarPoint`s alike.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

#: The fields that carry what a section says.
CONTENT_FIELDS = ("meaning", "structure", "nuance", "explanation", "notes", "nuance_ja", "explanation_ja", "jlpt")

Point = TypeVar("Point")


def _get(point: object, name: str) -> object:
    return point.get(name) if isinstance(point, dict) else getattr(point, name, None)


def _examples(point: object) -> list[str]:
    return [example["japanese"] if isinstance(example, dict) else example.japanese
            for example in (_get(point, "examples") or ())]


def _provenance(point: object) -> dict:
    provenance = _get(point, "provenance")
    return provenance if isinstance(provenance, dict) else {}


def _pictures(point: object) -> dict:
    return {key: value for key, value in _provenance(point).items()
            if "illustration" in key.lower() or key == "figures"}


def says_something(point: object) -> bool:
    """True for a section with text or examples of its own, not a pointer or listing."""
    if _provenance(point).get("aliasOf"):
        return False
    return any(_get(point, name) for name in CONTENT_FIELDS if name != "jlpt") or bool(_examples(point))


def repeats(point: object, other: object) -> bool:
    """True when `point` says nothing that `other` does not."""
    if not (says_something(point) and says_something(other)):
        return False
    if any(_get(point, name) and _get(point, name) != _get(other, name) for name in CONTENT_FIELDS):
        return False
    if not set(_examples(point)) <= set(_examples(other)):
        return False
    return _pictures(point) == _pictures(other) or not _pictures(point)


def fold(points: Sequence[Point]) -> list[tuple[Point, list[Point]]]:
    """One source's sections on a page, each with the sections that repeat it.

    Order is kept: each kept section stands where its group first appears, and
    the fullest section of a group is the one shown.
    """
    groups: list[list] = []
    for point in points:
        for group in groups:
            if repeats(point, group[0]):
                group[1].append(point)
                break
            if repeats(group[0], point):
                group[1].insert(0, group[0])
                group[0] = point
                break
        else:
            groups.append([point, []])
    return [(head, folded) for head, folded in groups]


__all__ = ["CONTENT_FIELDS", "fold", "repeats", "says_something"]
