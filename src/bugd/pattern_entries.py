"""Entries for patterns that a source explains only inside a broader entry.

日本語文型辞典 has no headword for NがNだけに: it is the third section of its entry
が, so its explanation reached nobody who looked the pattern up. The keymap
assigns one source row to one point, which is right for the row, and cannot put
one section of it somewhere else.

`data/corrections/pattern_entries.json` is the reviewed list of such patterns.
For an entry the merge already built it adds, after alignment:

* **sections**: a verbatim excerpt of another entry's record, with that record's
  own attribution. The full record stays where it is. An excerpt is a copy, not
  a source record: `provenance["section"]` names the entry it comes from, and
  record counts and popup planning leave it out;
* **see also**: a pointer to the pattern on the entries where readers look first;
* **redirects**: other notations of the pattern, and the fixed forms the sources
  write (`場所が場所だけに`). Popups match text literally, so a pattern with a
  changing noun can be hovered only in forms that are listed. Each form is also
  listed from its が on, for a cursor that starts there.

Nothing here is authored: an excerpt or fixed form that is not in the named
record word for word fails the build. A pattern of a source that this build did
not acquire is left out, as the rest of that source is.
"""

from __future__ import annotations

import dataclasses
import pathlib

from .jsonio import MalformedPayload, load_json
from .unify import KIND_POINT, KIND_REDIRECT, Contribution, Sense, UnifiedEntry, natural_key, redirect_id_for

DEFAULT_PATTERNS_PATH = pathlib.Path("data/corrections/pattern_entries.json")


class PatternEntryError(MalformedPayload):
    """A pattern entry no longer matches the records it was reviewed against."""


def load_patterns(path: pathlib.Path = DEFAULT_PATTERNS_PATH) -> list[dict]:
    payload = load_json(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schemaVersion") != 1:
        raise PatternEntryError(f"unsupported pattern entry catalog: {path}")
    return payload["patterns"]


def _span(text: str | None, span: dict, where: str) -> str:
    """The part of `text` from `span["from"]` to the end of `span["to"]`."""
    text = text or ""
    if text.count(span["from"]) != 1:
        raise PatternEntryError(f"{where}: {span['from']!r} does not occur exactly once")
    start = text.index(span["from"])
    end = text.find(span["to"], start)
    if end < 0:
        raise PatternEntryError(f"{where}: {span['to']!r} does not follow {span['from']!r}")
    return text[start:end + len(span["to"])]


def _texts(contribution: Contribution) -> list[str]:
    fields = (contribution.meaning, contribution.structure, contribution.explanation, contribution.notes)
    return [text for text in fields if text] + [example.japanese for example in contribution.examples]


def excerpt(record: Contribution, section: dict, *, entry: str, canonical_key: str) -> Contribution:
    """One section of `record`, word for word, attributed to it."""
    where = f"section of {record.row_uid}"
    if section["structure"] not in f"{record.structure}\n{record.meaning}":
        raise PatternEntryError(f"{where}: no construction {section['structure']!r}")
    examples = []
    for wanted in section["examples"]:
        found = [example for example in record.examples if wanted in example.japanese]
        if len(found) != 1:
            raise PatternEntryError(f"{where}: {len(found)} examples contain {wanted!r}")
        examples += found
    provenance = {key: value for key, value in record.provenance.items() if key in ("sourceLabel", "attribution")}
    provenance["section"] = {"entry": entry}
    return Contribution(
        source=record.source, source_id=record.source_id, source_label=record.source_label,
        canonical_key=canonical_key, expression=record.expression, reading=None,
        meaning=_span(record.meaning, section["meaning"], where), structure=section["structure"],
        nuance=None, explanation=None, notes=None, jlpt=record.jlpt, row_uid=record.row_uid,
        examples=tuple(examples), provenance=provenance,
    )


def fixed_forms(pattern: dict) -> list[tuple[str, str, str]]:
    """`(form, kana reading or "", row that writes it)` for every listed fixed form."""
    forms = []
    for item in pattern["fixedForms"]:
        noun, kana = item["noun"], item.get("reading") or item["noun"]
        for ending, row_uid in item["endings"].items():
            tail = f"が{noun}{ending}"
            forms.append((noun + tail, f"{kana}が{kana}{ending}" if kana != noun else "", row_uid))
    return forms


def apply_patterns(
    entries: list[UnifiedEntry], patterns: list[dict], labels: dict[str, str]
) -> tuple[list[UnifiedEntry], dict[str, object]]:
    """Add every listed pattern's sections, pointers and redirects to `entries`."""
    entries = list(entries)
    report: dict[str, object] = {"patterns": [], "sections": 0, "redirects": 0}

    def acquired(row_uid: str) -> bool:
        return row_uid.split(":", 1)[0] in labels

    for pattern in patterns:
        expression = pattern["expression"]
        records = [uid for uid in pattern["records"] if acquired(uid)]
        if not records:
            continue
        rows = {c.row_uid: (entry, c) for entry in entries for c in entry.contributions}
        position = next((i for i, entry in enumerate(entries)
                         if entry.kind == KIND_POINT and entry.expression == expression), None)
        if position is None:
            raise PatternEntryError(f"no entry {expression!r} to complete")
        home = entries[position]
        missing = set(records) - {c.row_uid for c in home.contributions}
        if missing:
            raise PatternEntryError(f"{expression!r} does not hold {sorted(missing)}")

        sections = []
        for section in pattern["sections"]:
            if not acquired(section["row"]):
                continue
            if section["row"] not in rows:
                raise PatternEntryError(f"{expression!r}: no record {section['row']}")
            parent, record = rows[section["row"]]
            key = f"{home.bucket_key}#{record.source}"
            sections.append(Sense(canonical_key=key, disambiguator=record.source, expression=expression,
                                  contributions=(excerpt(record, section, entry=parent.expression,
                                                         canonical_key=key),)))
        entries[position] = dataclasses.replace(home, senses=(*home.senses, *sections))

        for name in pattern["seeAlsoFrom"]:
            found = [i for i, entry in enumerate(entries) if entry.kind == KIND_POINT and entry.expression == name]
            if not found:
                raise PatternEntryError(f"{expression!r}: no entry {name!r} to point from")
            for i in found:
                entries[i] = dataclasses.replace(entries[i], see_also=(*entries[i].see_also, expression))

        redirects: dict[str, tuple[str, str]] = {}
        first_label = labels[records[0].split(":", 1)[0]]
        for notation in pattern["notations"]:
            redirects[notation] = ("", first_label)
        for form, kana, row_uid in fixed_forms(pattern):
            if not acquired(row_uid):
                continue
            if row_uid not in rows or not any(form in text for text in _texts(rows[row_uid][1])):
                raise PatternEntryError(f"{row_uid} does not write {form!r}")
            label = labels[row_uid.split(":", 1)[0]]
            redirects.setdefault(form, (kana, label))
            redirects.setdefault(form[form.index("が"):], (kana[kana.index("が"):] if kana else "", label))
        taken = {entry.expression for entry in entries} & set(redirects)
        if taken:
            raise PatternEntryError(f"{expression!r}: already entries of their own: {sorted(taken)}")
        for form, (kana, label) in redirects.items():
            entries.append(UnifiedEntry(
                entry_id=redirect_id_for(form), kind=KIND_REDIRECT, expression=form, reading=kana or None,
                axes={"variety": "standard", "era": "modern"}, bucket_key=form, lookup_forms=(form,),
                redirect_targets=(expression,), redirect_basis="redirect", redirect_sources=(label,),
            ))
        report["patterns"].append(expression)
        report["sections"] += len(sections)
        report["redirects"] += len(redirects)

    entries.sort(key=lambda entry: (natural_key(entry.expression), entry.entry_id))
    return entries, report


__all__ = ["DEFAULT_PATTERNS_PATH", "PatternEntryError", "apply_patterns", "excerpt", "fixed_forms", "load_patterns"]
