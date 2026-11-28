#!/usr/bin/env python3
"""Map every DOJG v1.01 row to its DOJG v2 entry and freeze its alignment identity.

`src/bugd/data/dojg_editions.json` is the reviewed table `bugd.sources.dojg`
reads. It is an acquisition step, like the reading catalog: normal builds only
read the committed table, and the extractor fails closed when the locked banks
no longer match it.

A v1 row maps to the v2 entry of the same volume that shares a headword with it
and best reproduces its example sentences; a row with no shared headword maps
only when at least 80% of its sentences reappear (a renamed heading). Anything
less is left unmapped and keeps its v1 text. Book revisions reword sentences
(`九時間` → `９時間`, `・` → `／`), so sentences are compared by character
bigrams after NFKC folding, not byte for byte.

Each mapped row also records the identity the published alignment gave it:
its keymap substance hash, partition axes and attachment signature, read from
the v1 extraction every release up to 2026.11.08.1 was built from (`--v1-extraction`,
`data/extracted/dojg.json` of that build). The keymap and merge use these for
the row, so the v2 text cannot move a published point (see
`bugd.keymap.identity_hash`).

    PYTHONPATH=src python scripts/map_dojg_editions.py --v1-extraction <dojg.json>
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import pathlib
import re
import unicodedata

from bugd.axes import partition_axes
from bugd.keymap import substance_hash
from bugd.normalize import lookup_key
from bugd.signature import signature
from bugd.sources.dojg import (
    DEFAULT_EDITIONS,
    V1_MEMBER,
    V1_VOLUMES,
    V2_ARCHIVE,
    read_v2_entries,
    v1_forms,
    v1_point,
)
from bugd.sources.yomitan_bank import read_term_bank

SOURCE_DIR = pathlib.Path("data/sources/dojg")
#: A row whose headword v2 does not share maps only on this much sentence overlap.
RENAMED_OVERLAP = 0.8
#: A sentence counts as reproduced at this bigram Dice similarity.
SENTENCE_MATCH = 0.6

#: Rows reviewed to have no v2 counterpart although a v2 entry shares their headword.
#: Every other low-overlap headword match was checked against its v2 explanation
#: and is the same sense reworded by Basic's 2nd edition.
REVIEWED_UNMAPPED = {
    67: "v1 より (2) marks a set point in space or time (赤道より北, 三時より前); v2 has only "
        "より 'than' (430) and ～ほうが～より (603), and none of its sentences",
}

#: Appended v2 spellings that several existing points answer to, placed by review
#: under the bucket of the point they belong with (see `bugd.keymap`, `attachUnder`).
REVIEWED_PLACEMENTS = [
    {"v2Sequence": 574, "expression": "ください", "attachUnder": "てください",
     "reason": "Basic ～ください teaches V te ください, V ないでください and お Vmasu ください, the "
               "てください family; ください also spells をください, which this entry does not teach"},
]

_IGNORED = re.compile(r"[\s。、，,．.！？!?「」『』（）()・／/〜～:：A-Za-z0-9]")


def _norm(sentence: str) -> str:
    return _IGNORED.sub("", unicodedata.normalize("NFKC", sentence))


def _bigrams(sentence: str) -> frozenset[str]:
    return frozenset(sentence[i : i + 2] for i in range(len(sentence) - 1))


def _similar(left: frozenset[str], right: frozenset[str]) -> float:
    if not left or not right:
        return 0.0
    return 2 * len(left & right) / (len(left) + len(right))


def overlap(v1_sentences: list[frozenset[str]], v2_sentences: list[frozenset[str]]) -> float:
    """Share of v1 sentences that reappear in v2 (each scored by its best match)."""
    if not v1_sentences:
        return 0.0
    total = 0.0
    for sentence in v1_sentences:
        best = max((_similar(sentence, other) for other in v2_sentences), default=0.0)
        total += 1.0 if best >= SENTENCE_MATCH else best
    return total / len(v1_sentences)


class Published:
    """What the published corpus already answers to, from its keymap and merge."""

    def __init__(self, keymap: dict, unified: pathlib.Path) -> None:
        self.point_of_row = {(a["source"], a["sourceId"], a["substanceHash"]): a["canonicalKey"]
                             for a in keymap["assignments"]}
        self.points = {point["canonicalKey"]: point for point in keymap["points"]}
        self.buckets = {point["bucketKey"] for point in keymap["points"]}
        self.redirects: dict[str, list[str]] = {}
        self.entry_of_point: dict[str, str] = {}
        for line in unified.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry.get("kind") == "redirect":
                self.redirects[entry["expression"]] = list(entry.get("redirectTargets") or [])
            for sense in entry.get("senses") or ():
                self.entry_of_point[sense["canonicalKey"]] = entry["expression"]

    def reaches(self, spelling: str, keys: set[str]) -> str | None:
        """How `spelling` already finds one of the points `keys`, or None."""
        for key in sorted(keys):
            point = self.points[key]
            if spelling in point["lookupForms"]:
                return f"a lookup form of {key}"
            if lookup_key(spelling) == point["bucketKey"]:
                return f"filed in the bucket of {key}"
        entries = {self.entry_of_point.get(key) for key in keys}
        if set(self.redirects.get(spelling, ())) & entries:
            return f"a published redirect to {sorted(set(self.redirects[spelling]) & entries)}"
        return None


def spelling_plan(entries, rows: list[dict], published: Published) -> list[dict]:
    """Which v2 spellings no v1 row already emits are appended, and where.

    A spelling is skipped when the published corpus already reaches the same
    entry's text through it, or when an earlier spelling of the entry has the
    same lookup key: either would show the text twice in one article. A spelling
    that is a published redirect, and would otherwise become a point of its own
    and replace that redirect, is placed under the redirect's one target; one with
    several targets must be placed by review (`REVIEWED_PLACEMENTS`).
    """
    reviewed = {(item["v2Sequence"], item["expression"]): item for item in REVIEWED_PLACEMENTS}
    used: set[tuple[int, str]] = set()
    by_entry: dict[int, list[dict]] = collections.defaultdict(list)
    for row in rows:
        if row["v2Sequence"] is not None:
            by_entry[row["v2Sequence"]].append(row)
    plan: list[dict] = []
    for entry in entries:
        mapped = by_entry.get(entry.sequence, [])
        keys = {published.point_of_row[("dojg", row["sourceId"], row["alignedAs"]["substanceHash"])] for row in mapped}
        seen_keys = {lookup_key(row["expression"]) for row in mapped}
        # Spellings filed in their own bucket first, so one that would only be
        # placed under a redirect's target never displaces the entry's own spelling.
        def placed_later(spelling: str) -> bool:
            return spelling in published.redirects and lookup_key(spelling) not in published.buckets

        for spelling in sorted(entry.expressions, key=placed_later):
            if spelling in {row["expression"] for row in mapped}:
                continue
            item: dict[str, object] = {"v2Sequence": entry.sequence, "expression": spelling}
            plan.append(item)
            reached = published.reaches(spelling, keys) if keys else None
            if reached:
                item.update({"emit": False, "basis": f"already reached: {reached}"})
                continue
            key = (entry.sequence, spelling)
            if key in reviewed:
                used.add(key)
                item.update({"attachUnder": reviewed[key]["attachUnder"], "basis": f"reviewed: {reviewed[key]['reason']}"})
            elif spelling in published.redirects and lookup_key(spelling) not in published.buckets:
                targets = published.redirects[spelling]
                if len(targets) != 1:
                    raise SystemExit(f"{spelling!r} (sequence {entry.sequence}) redirects to {targets}; place it by review")
                item.update({"attachUnder": targets[0],
                             "basis": f"a published redirect to {targets[0]!r}; filed with it so the redirect page keeps its target"})
            else:
                item["basis"] = "not yet answered by this entry's text"
            filed = lookup_key(str(item.get("attachUnder") or spelling))
            if filed in seen_keys:
                item.pop("attachUnder", None)
                item.update({"emit": False, "basis": f"files under {filed!r}, where an earlier spelling of this entry already is"})
                continue
            item["emit"] = True
            seen_keys.add(filed)
    stale = set(reviewed) - used
    if stale:
        raise SystemExit(f"reviewed placements name no appended spelling: {sorted(stale)}")
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--v1-extraction", type=pathlib.Path, required=True)
    parser.add_argument("--published-keymap", type=pathlib.Path, required=True,
                        help="data/merge/keymap.json of the same published build")
    parser.add_argument("--published-unified", type=pathlib.Path, required=True,
                        help="data/merge/unified.jsonl of the same published build")
    parser.add_argument("--output", type=pathlib.Path, default=DEFAULT_EDITIONS)
    args = parser.parse_args()

    v1_raw = (SOURCE_DIR / V1_MEMBER).read_bytes()
    v2_raw = (SOURCE_DIR / V2_ARCHIVE).read_bytes()
    v1_rows = read_term_bank(v1_raw, member=V1_MEMBER)
    entries = read_v2_entries(v2_raw)
    published = json.loads(args.v1_extraction.read_text(encoding="utf-8"))["points"]
    if len(published) != len(v1_rows):
        raise SystemExit(f"{args.v1_extraction} has {len(published)} points, the v1 bank {len(v1_rows)} rows")

    v2_sentences = {
        entry.sequence: [b for s in entry.content.sentences if len(b := _bigrams(_norm(s))) >= 3]
        for entry in entries
    }
    v2_terms = {entry.sequence: {form for row in entry.rows for form in (row.expression, row.reading) if form}
                for entry in entries}
    v2_union = {sequence: frozenset().union(*sentences) if sentences else frozenset()
                for sequence, sentences in v2_sentences.items()}

    rows: list[dict[str, object]] = []
    claims: collections.Counter[int] = collections.Counter()
    for number, (row, record) in enumerate(zip(v1_rows, published), start=1):
        point = v1_point(row)
        if record["source_id"] != point.source_id or record["row_uid"] != f"dojg:{number}":
            raise SystemExit(f"v1 row {number} does not match the published extraction")
        volume = V1_VOLUMES[row.term_tags]
        forms = v1_forms(row)
        sentences = [b for e in point.examples if len(b := _bigrams(_norm(e.japanese))) >= 3]
        mine = frozenset().union(*sentences) if sentences else frozenset()
        same_volume = [entry for entry in entries if entry.volume == volume]
        # Only entries sharing a headword, or among the five sharing most of the
        # row's sentence bigrams, can reach the renamed-heading threshold.
        nearest = sorted(same_volume, key=lambda e: (-len(mine & v2_union[e.sequence]), e.sequence))[:5]
        scored = []
        for entry in {e.sequence: e for e in [*same_volume, *nearest]}.values():
            named = bool(forms & v2_terms[entry.sequence])
            if not named and entry not in nearest:
                continue
            score = overlap(sentences, v2_sentences[entry.sequence])
            if named or score >= RENAMED_OVERLAP:
                scored.append((named, score, entry.sequence))
        named = [item for item in scored if item[0]]
        pool = named or scored
        pool.sort(key=lambda item: (-item[1], item[2]))
        item: dict[str, object] = {
            "v1Row": number,
            "sourceId": point.source_id,
            "expression": row.expression,
            "volume": volume,
            "v1Examples": len(sentences),
        }
        if number in REVIEWED_UNMAPPED:
            item.update({"v2Sequence": None, "basis": f"reviewed: {REVIEWED_UNMAPPED[number]}"})
        elif pool:
            best = pool[0]
            item.update({
                "v2Sequence": best[2],
                "basis": "headword+examples" if best[0] else "examples",
                "exampleOverlap": round(best[1], 2),
            })
            if len(pool) > 1:
                item["otherCandidates"] = [{"v2Sequence": seq, "exampleOverlap": round(score, 2)}
                                           for _named, score, seq in pool[1:3]]
            item["alignedAs"] = {
                "substanceHash": substance_hash(record),
                "axes": list(partition_axes(record)),
                "signature": sorted(sig) if (sig := signature(record.get("structure"))) is not None else None,
            }
            claims[best[2]] += 1
        else:
            item.update({"v2Sequence": None, "basis": "no v2 entry of this volume shares its headword or examples"})
        rows.append(item)

    table = {
        "schemaVersion": 1,
        "comment": "Generated by scripts/map_dojg_editions.py; reviewed. See bugd.sources.dojg.",
        "v1": {"member": V1_MEMBER, "sha256": hashlib.sha256(v1_raw).hexdigest(), "rows": len(v1_rows),
               "publishedExtraction": {"sha256": hashlib.sha256(args.v1_extraction.read_bytes()).hexdigest(),
                                       "builtBy": "release 2026.11.08.1 (commit 0e527b8)"}},
        "v2": {"archive": V2_ARCHIVE, "sha256": hashlib.sha256(v2_raw).hexdigest(), "entries": len(entries)},
        "rows": rows,
        "spellings": spelling_plan(
            entries, rows, Published(json.loads(args.published_keymap.read_text(encoding="utf-8")), args.published_unified)
        ),
    }
    args.output.write_text(json.dumps(table, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    mapped = sum(1 for item in rows if item["v2Sequence"] is not None)
    print(f"{mapped}/{len(rows)} v1 rows mapped onto {len(claims)} of {len(entries)} v2 entries; wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
