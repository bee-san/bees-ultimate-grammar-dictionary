"""Kurabete Joshi — くらべてわかる てにをは日本語助詞辞典 (J Research, 2024).

Book: 佐伯玲子・影島充紀・井関幸・清島千春・氏原庸子,
『くらべてわかる てにをは日本語助詞辞典』, Jリサーチ出版 (2024).

Source: a reviewed transcription of the book's 230 content pages (71 numbered
TOC sections across 7 particle/affix groups plus 6 授業用例文集 classroom-example
collections), locked by SHA-256 in `data/sources/kurabete_joshi/`:

* `entries.jsonl` — 115 printed items (62 single particles in Groups 1–5, 51
  compound-particle sub-entries in Group 6 including 3 cross-reference stubs,
  and 2 affix pairs in Group 7).
* `class-examples.jsonl` — 105 particle blocks (973 classroom example sentences)
  from the six `授業用例文集` sections, matched 1-to-1 to their entries.

The 3 Group-6 cross-reference stubs (`67-1 〜ても`, `67-2 〜でも`, `67-4 〜のも`)
contain only `⇒ p.XX 参照` pointers to entries already present in this source
and are skipped so no empty stub record is emitted; the remaining 112
substantive entries each become one `GrammarPoint`.

Attach-only and publication-neutral in the keymap (`bugd.keymap.ATTACH_ONLY_ORDER`,
`PUBLICATION_NEUTRAL_SOURCES`): it attaches after `all_about_particles`, never
moves an existing point, and never changes published headwords or redirects.
"""

from __future__ import annotations

import json
import re

from ..jsonio import MalformedPayload
from ..model import Example, GrammarPoint
from .base import Extractor, ExtractResult, assign_row_uids, load_source_lock, write_points_jsonl
from .community import clean
from .registry import register_extractor

SOURCE_LABEL = "くらべてわかる てにをは日本語助詞辞典"
ENTRIES_FILE = "entries.jsonl"
CLASS_EXAMPLES_FILE = "class-examples.jsonl"

EXPECTED_TOTAL_RECORDS = 115
EXPECTED_SUBSTANTIVE = 112
EXPECTED_CLASS_BLOCKS = 105

_CANONICAL_GROUPS = frozenset(
    {
        "グループ１　格助詞",
        "グループ２　並列助詞",
        "グループ３　接続助詞",
        "グループ４　副助詞",
        "グループ５　終助詞",
        "グループ６　複合助詞",
        "グループ７　接頭辞・接尾辞",
    }
)
_GROUP_SHORT = {
    "グループ１　格助詞": "格助詞",
    "グループ２　並列助詞": "並列助詞",
    "グループ３　接続助詞": "接続助詞",
    "グループ４　副助詞": "副助詞",
    "グループ５　終助詞": "終助詞",
    "グループ６　複合助詞": "複合助詞",
    "グループ７　接頭辞・接尾辞": "接頭辞・接尾辞",
}

_ENTRY_KEYS = frozenset(
    {
        "entry_number",
        "group",
        "headword",
        "components",
        "pages",
        "cross_reference_only",
        "functions",
        "extra_notes",
    }
)
_FUNCTION_KEYS = frozenset({"section", "label", "title", "note", "connection", "examples", "formulas"})
_EXAMPLE_KEYS = frozenset({"text", "highlights"})
_FORMULA_KEYS = frozenset({"label", "rule", "note", "items"})
_CLASS_KEYS = frozenset({"group", "particle", "entry_numbers", "sets"})
_CLASS_SET_KEYS = frozenset({"number", "sentences"})

_SENSE_SUFFIX = re.compile(r"\s*([①②③④⑤⑥⑦⑧⑨⑩])$")
_PAREN_VARIANT = re.compile(r"^(.+?)（([^（）]+)）$")
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def _fail(where: str, message: str) -> MalformedPayload:
    return MalformedPayload(f"kurabete_joshi {where}: {message}")


def _check_keys(where: str, obj: object, allowed: frozenset[str]) -> dict:
    if not isinstance(obj, dict):
        raise _fail(where, f"expected object, got {type(obj).__name__}")
    unknown = set(obj) - allowed
    missing = allowed - set(obj)
    if unknown:
        raise _fail(where, f"unknown keys {sorted(unknown)}")
    if missing:
        raise _fail(where, f"missing keys {sorted(missing)}")
    return obj


def _clean_form(text: str) -> str:
    return text.strip().strip("〜～~").strip()


def split_headword(raw: str) -> tuple[str, tuple[str, ...], str | None]:
    """Split a printed headword into `(expression, variants, sense_marker)`.

    Leading/trailing placeholder tildes are stripped (`〜が` -> `が`,
    `お〜` -> `お`) so no synthetic `〜…` redirect headwords are created;
    the printed form with tildes stays in `sectionTitle`.
    """
    text = raw.strip()
    marker: str | None = None
    m = _SENSE_SUFFIX.search(text)
    if m:
        marker = m.group(1)
        text = text[: m.start()].strip()

    pm = _PAREN_VARIANT.fullmatch(text)
    if pm:
        primary = _clean_form(pm.group(1))
        alt = _clean_form(pm.group(2))
        variants = (alt,) if alt and alt != primary else ()
        return primary, variants, marker

    parts = [_clean_form(p) for p in re.split(r"[／、]", text)]
    parts = [p for p in parts if p]
    if not parts:
        raise _fail(f"headword {raw!r}", "empty headword")
    return parts[0], tuple(dict.fromkeys(p for p in parts[1:] if p != parts[0])), marker


def _build_explanation(entry: dict) -> str:
    """Format every 機能 and its 公式 rules / ○・× contrast boxes in book order."""
    blocks: list[str] = []
    last_section = ""
    for fn in entry["functions"]:
        section = fn["section"]
        if section and section != last_section:
            blocks.append(f"【{section}】")
            last_section = section
        heading_label = fn["label"] or "機能"
        title = fn["title"]
        heading = f"【{heading_label}】{title}" if title else f"【{heading_label}】"
        fn_lines: list[str] = [heading]
        if fn["note"]:
            fn_lines.append(fn["note"])
        for fm in fn["formulas"]:
            flabel = fm["label"] or "公式"
            rule = fm["rule"]
            fn_lines.append(f"{flabel}：{rule}" if rule else f"{flabel}：")
            if fm["note"]:
                fn_lines.append(fm["note"])
            for item in fm["items"]:
                fn_lines.extend(line for line in item.split("\n") if line.strip())
        blocks.append("\n".join(fn_lines))
    return "\n\n".join(blocks)


def _build_meaning(entry: dict) -> str | None:
    titles = [fn["title"] for fn in entry["functions"] if fn["title"]]
    if not titles:
        return None
    if len(titles) == 1:
        return titles[0]
    lines = []
    for idx, title in enumerate(titles):
        prefix = _CIRCLED[idx] if idx < len(_CIRCLED) else f"({idx + 1})"
        lines.append(f"{prefix} {title}")
    return "\n".join(lines)


def _build_structure(entry: dict) -> str | None:
    parts: list[str] = []
    if entry["components"]:
        parts.append(f"成分：{entry['components']}")
    for fn in entry["functions"]:
        conn = fn["connection"]
        if conn and conn not in parts:
            parts.append(conn)
    return "\n".join(parts) or None


def _example_from_dict(item: dict, where: str) -> Example:
    _check_keys(where, item, _EXAMPLE_KEYS)
    text = clean(str(item["text"]))
    if not text:
        raise _fail(where, "empty example text")
    raw_hl = item["highlights"]
    if not isinstance(raw_hl, list):
        raise _fail(where, "highlights must be a list")
    highlights = tuple(h for h in (clean(str(x)) for x in raw_hl) if h and h in text)
    return Example(japanese=text, english=None, highlight=highlights)


def parse_corpus(entries_raw: list[dict], class_raw: list[dict]) -> tuple[list[GrammarPoint], dict]:
    """Validate and convert locked JSONL records into GrammarPoint records."""
    if len(entries_raw) != EXPECTED_TOTAL_RECORDS:
        raise _fail("entries", f"expected {EXPECTED_TOTAL_RECORDS} records, got {len(entries_raw)}")
    if len(class_raw) != EXPECTED_CLASS_BLOCKS:
        raise _fail("class-examples", f"expected {EXPECTED_CLASS_BLOCKS} blocks, got {len(class_raw)}")

    # Index classroom examples by entry_number
    class_by_entry: dict[str, list[Example]] = {}
    class_example_count = 0
    for idx, block in enumerate(class_raw):
        where = f"class-examples[{idx}]"
        _check_keys(where, block, _CLASS_KEYS)
        if block["group"] not in _CANONICAL_GROUPS:
            raise _fail(where, f"unknown group {block['group']!r}")
        entry_nums = block["entry_numbers"]
        sets = block["sets"]
        if not isinstance(entry_nums, list) or not entry_nums:
            raise _fail(where, "entry_numbers must be a non-empty list")
        if not isinstance(sets, list) or not sets:
            raise _fail(where, "sets must be a non-empty list")
        parsed_sets: list[tuple[int, list[Example]]] = []
        for s_idx, st in enumerate(sets):
            s_where = f"{where}.sets[{s_idx}]"
            _check_keys(s_where, st, _CLASS_SET_KEYS)
            exs = [
                _example_from_dict(s, f"{s_where}.sentences[{k}]")
                for k, s in enumerate(st["sentences"])
            ]
            class_example_count += len(exs)
            parsed_sets.append((int(st["number"]), exs))

        if len(entry_nums) == 1:
            target = entry_nums[0]
            for _, exs in parsed_sets:
                class_by_entry.setdefault(target, []).extend(exs)
        else:
            # Multi-sense Group 6 entries (`〜にも ①/②`, `〜との ①/②/③`, `〜ては、〜では ①/②/③`):
            # match set number (1..N) to the corresponding sense entry when aligned,
            # or attach to the first entry if the book merged them under fewer sets.
            for set_num, exs in parsed_sets:
                slot_idx = set_num - 1 if 1 <= set_num <= len(entry_nums) else 0
                class_by_entry.setdefault(entry_nums[slot_idx], []).extend(exs)

    points: list[GrammarPoint] = []
    skipped_xref = 0
    seen_numbers: set[str] = set()
    basic_example_count = 0

    for idx, entry in enumerate(entries_raw):
        where = f"entries[{idx}]"
        _check_keys(where, entry, _ENTRY_KEYS)
        num = entry["entry_number"]
        if not isinstance(num, str) or not num:
            raise _fail(where, "empty entry_number")
        if num in seen_numbers:
            raise _fail(where, f"duplicate entry_number {num!r}")
        seen_numbers.add(num)
        if entry["group"] not in _CANONICAL_GROUPS:
            raise _fail(where, f"unknown group {entry['group']!r}")

        if entry["cross_reference_only"]:
            skipped_xref += 1
            continue

        functions = entry["functions"]
        if not isinstance(functions, list) or not functions:
            raise _fail(where, f"substantive entry {num} has no functions")

        examples: list[Example] = []
        seen_sentences: set[str] = set()
        for f_idx, fn in enumerate(functions):
            f_where = f"{where}.functions[{f_idx}]"
            _check_keys(f_where, fn, _FUNCTION_KEYS)
            for fm_idx, fm in enumerate(fn["formulas"]):
                _check_keys(f"{f_where}.formulas[{fm_idx}]", fm, _FORMULA_KEYS)
            for e_idx, ex_dict in enumerate(fn["examples"]):
                ex = _example_from_dict(ex_dict, f"{f_where}.examples[{e_idx}]")
                basic_example_count += 1
                if ex.japanese not in seen_sentences:
                    seen_sentences.add(ex.japanese)
                    examples.append(ex)

        for ex in class_by_entry.pop(num, ()):
            if ex.japanese not in seen_sentences:
                seen_sentences.add(ex.japanese)
                examples.append(ex)

        expression, variants, marker = split_headword(entry["headword"])
        short_group = _GROUP_SHORT[entry["group"]]
        section_title = f"{num}. {entry['headword']}（{short_group}）"
        extra_notes = [n for n in entry["extra_notes"] if isinstance(n, str) and n.strip()]

        provenance: dict[str, object] = {
            "sourceLabel": SOURCE_LABEL,
            "attachOnly": True,
            "entryNumber": num,
            "group": entry["group"],
            "sectionTitle": section_title,
            "pages": list(entry["pages"]),
        }
        if marker:
            provenance["printedSenseMarker"] = marker
        if entry["components"]:
            provenance["components"] = entry["components"]

        points.append(
            GrammarPoint(
                source=KurabeteJoshiExtractor.name,
                source_id=num,
                expression=expression,
                variants=variants,
                meaning=_build_meaning(entry),
                structure=_build_structure(entry),
                explanation=_build_explanation(entry) or None,
                notes="\n\n".join(extra_notes) or None,
                jlpt=None,
                examples=tuple(examples),
                provenance=provenance,
            )
        )

    if class_by_entry:
        raise _fail("class-examples", f"unmatched entry_numbers: {sorted(class_by_entry)}")
    if len(points) != EXPECTED_SUBSTANTIVE:
        raise _fail("entries", f"expected {EXPECTED_SUBSTANTIVE} substantive points, got {len(points)}")

    return points, {
        "records": len(entries_raw),
        "points": len(points),
        "skippedCrossReferences": skipped_xref,
        "basicExamples": basic_example_count,
        "classExamples": class_example_count,
        "withExamples": sum(1 for p in points if p.examples),
        "withJlpt": 0,
    }


def _load_jsonl(raw: bytes, filename: str) -> list[dict]:
    items: list[dict] = []
    for lineno, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise _fail(f"{filename}:{lineno}", f"invalid JSON: {exc}")
    return items


@register_extractor
class KurabeteJoshiExtractor(Extractor):
    name = "kurabete_joshi"
    label = SOURCE_LABEL

    def extract(self) -> ExtractResult:
        lock = load_source_lock(self.input_dir)
        for fname in (ENTRIES_FILE, CLASS_EXAMPLES_FILE):
            if fname not in lock:
                raise _fail("lock", f"missing locked file {fname}")
        entries_raw = _load_jsonl(self.read_locked_bytes(ENTRIES_FILE), ENTRIES_FILE)
        class_raw = _load_jsonl(self.read_locked_bytes(CLASS_EXAMPLES_FILE), CLASS_EXAMPLES_FILE)
        points, stats = parse_corpus(entries_raw, class_raw)
        points = assign_row_uids(self.name, points)
        write_points_jsonl(self.input_dir, points)
        return ExtractResult(
            source=self.name,
            points=points,
            consumed={
                ENTRIES_FILE: lock[ENTRIES_FILE]["sha256"],
                CLASS_EXAMPLES_FILE: lock[CLASS_EXAMPLES_FILE]["sha256"],
            },
            stats=stats,
        )


__all__ = ["KurabeteJoshiExtractor", "SOURCE_LABEL", "parse_corpus", "split_headword"]
