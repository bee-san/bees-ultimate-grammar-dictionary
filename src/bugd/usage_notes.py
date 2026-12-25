"""DeepSeek-written usage lines: one plain English line per dictionary entry.

The line sits at the very top of a Yomitan card and tells a learner when the
grammar point is really used and what nuance it carries. It is written by
DeepSeek from that entry's own source excerpts only, never from the model's
memory, and never edited by hand: if a line is wrong, the prompt or the checks
change and DeepSeek is asked again.

This module holds the parts both the generator and the build need: the entry
identity, the trimmed input record, the output checks, and the cache format.
`scripts/generate_usage_notes.py` is the CLI that calls the API.

Cache: `entries` maps an entry's identity to a record that pins the input hash
and prompt version it was written for. A record is reused only when both still
match, so a rerun redoes exactly the entries whose input or prompt changed.
Rows that share a headword but differ in their source records have different
identities and so get their own lines. Alias entries carry no source text of
their own and inherit the line of the entry they redirect to.
"""

from __future__ import annotations

import collections
import hashlib
import json
import pathlib
import re

from . import reproducible

#: The only model that writes usage lines.
MODEL = "deepseek-v4.1-flash"
#: The name readers see, credited beside every line.
MODEL_NAME = "DeepSeek"
#: The discreet mark that tells a reader the line is AI-written, not a source's.
CREDIT = f"AI-written by {MODEL_NAME}"
#: The archive-level credit, beside the sources and the translators in index.json.
ATTRIBUTION = f"Usage lines: {CREDIT} ({MODEL})."
#: OpenAI-compatible chat-completions endpoint.
API_BASE = "https://inference.compute.cheap/v1"
#: Part of every cache record, so a prompt change redoes every entry.
PROMPT_VERSION = 3
#: The compressed publication file `make publish-data` pins in the manifest.
FILE_NAME = "usage-notes.json.gz"

MAX_LINE_CHARS = 120
MIN_LINE_CHARS = 15

#: Reasons a record carries no line. The first is decided by the script (an
#: entry with no source text of its own); the others are the model's own
#: answers, so a model that cannot ground a nuance says so instead of guessing.
NO_SOURCE_TEXT = "no-source-text"
NOT_A_GRAMMAR_POINT = "not-a-grammar-point"
NO_NUANCE_IN_SOURCES = "no-nuance-in-sources"
MODEL_SKIP_REASONS = (NOT_A_GRAMMAR_POINT, NO_NUANCE_IN_SOURCES)
SKIP_REASONS = (NO_SOURCE_TEXT, *MODEL_SKIP_REASONS)

#: An alias or redirect entry has no source text of its own; it carries the
#: line (or skip reason) of the entry its headword points to, copied from the
#: stored notes with no API call. `inheritedFrom` names that entry's identity.
INHERITED = "inherited"

#: Sources that explain in English (same classification as `bugd.banks`).
#: English excerpts are offered to the model before Japanese ones, one of each
#: per round, so a multi-source entry gets both a learner-facing and a
#: nuance-rich Japanese source instead of four English ones.
ENGLISH_SOURCES = frozenset(
    {"aiueo", "all_about_particles", "bunpro", "dojg", "donna_toki", "hjgp_en", "imabi", "yokubi"}
)

#: Characters of source text sent for one entry, and per source block.
INPUT_BUDGET = 1600
BLOCK_BUDGET = 900
MIN_BLOCK_CHARS = 240

#: Per-field clips inside one source block.
FIELD_LIMITS = {
    "meaning": 200,
    "structure": 70,
    "nuance": 200,
    "explanation": 380,
    "notes": 350,
}
EXAMPLE_LIMIT = 90

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_HTML = re.compile(r"<[A-Za-z/][^>]*>|&[A-Za-z]+;|&#\d+;")
_MARKDOWN = re.compile(r"\*\*|__|`|^#|^[-*•]\s|\[[^\]]*\]\(|https?://")
_FILLER = re.compile(
    r"^(this (grammar|pattern|expression|point|construction|phrase|form|entry)\b"
    r"|it is used\b|this is used\b)",
    re.IGNORECASE,
)


def _get(record: object, name: str, default: object = None) -> object:
    """Read a field from a snapshot dict or a dataclass record alike."""
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def contribution_key(point: object) -> str:
    """A source row's stable identity: `<source>:<row_uid or source_id>`."""
    source = _get(point, "source") or ""
    ident = _get(point, "row_uid") or _get(point, "source_id") or _get(point, "expression") or ""
    return f"{source}:{ident}"


def entry_identity(entry: object) -> str:
    """A stable 16-hex identity for one dictionary entry.

    Built from the headword and the sorted identities of the entry's own source
    rows, so two entries that share a headword but rest on different records
    (different senses) get different identities and different lines, while the
    same entry keeps its identity across rebuilds.
    """
    expression = _get(entry, "expression") or ""
    keys = sorted(contribution_key(point) for point in (_get(entry, "contributions") or []))
    payload = json.dumps([expression, keys], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def plain(text: object) -> str:
    """Source text as one plain line: no HTML, no cloze markers, no strike marks."""
    if not isinstance(text, str) or not text.strip():
        return ""
    if _HTML.search(text):
        from .richtext import html_to_text, unstrike

        text = unstrike(html_to_text(text))
    if "{{c" in text:
        from .richtext import strip_cloze

        text = strip_cloze(text)
    return re.sub(r"\s+", " ", text).strip()


def clip(text: str, limit: int) -> str:
    """At most `limit` characters, cut at a word or sentence boundary."""
    if len(text) <= limit:
        return text
    cut = text[: max(1, limit - 1)]
    for mark in ("。", ". ", "; ", " ", "、"):
        position = cut.rfind(mark)
        if position >= limit // 2:
            cut = cut[: position + len(mark)] if mark in ("。", ". ", "; ") else cut[:position]
            break
    return cut.rstrip(" ,;:、") + "…"


def _example(point: object) -> dict | None:
    """One human-written example sentence, with its translation when the source has one."""
    for example in _get(point, "examples") or []:
        if _get(example, "ai_generated"):
            continue
        japanese = plain(_get(example, "japanese"))
        if not japanese:
            continue
        item = {"ja": clip(japanese, EXAMPLE_LIMIT)}
        english = plain(_get(example, "english"))
        if english:
            item["en"] = clip(english, EXAMPLE_LIMIT)
        return item
    return None


def _source_block(point: object) -> dict | None:
    """One source's trimmed contribution to the input record."""
    source = _get(point, "source") or ""
    block: dict = {"source": source}
    for field, limit in FIELD_LIMITS.items():
        if field == "nuance":
            text = plain(_get(point, "nuance")) or plain(_get(point, "nuance_ja"))
        elif field == "explanation":
            text = plain(_get(point, "explanation")) or plain(_get(point, "explanation_ja"))
        else:
            text = plain(_get(point, field))
        if text:
            block[field] = clip(text, limit)
    example = _example(point)
    if example:
        block["example"] = example
    if len(block) == 1:
        return None
    return block


#: Order fields are fitted into a block budget: the nuance-bearing prose first.
_FIELD_ORDER = ("meaning", "structure", "nuance", "explanation", "notes")


def _block_length(block: dict) -> int:
    total = len(block.get("source", ""))
    for field in _FIELD_ORDER:
        total += len(block.get(field, ""))
    example = block.get("example")
    if example:
        total += len(example.get("ja", "")) + len(example.get("en", ""))
    return total


def fit_block(block: dict, budget: int) -> dict | None:
    """The block with its fields fitted into `budget` characters, or None."""
    fitted: dict = {"source": block["source"]}
    remaining = budget - len(block["source"])
    for field in _FIELD_ORDER:
        text = block.get(field)
        if not text or remaining < 20:
            continue
        piece = clip(text, min(len(text), remaining))
        fitted[field] = piece
        remaining -= len(piece)
    example = block.get("example")
    if example and remaining >= 40:
        item = {"ja": clip(example["ja"], min(len(example["ja"]), remaining))}
        remaining -= len(item["ja"])
        if example.get("en") and remaining >= 20:
            item["en"] = clip(example["en"], min(len(example["en"]), remaining))
        fitted["example"] = item
    if len(fitted) == 1:
        return None
    return fitted


def _interleave(blocks: list[dict]) -> list[dict]:
    """English-source blocks first, then Japanese, alternating one of each."""
    english = [b for b in blocks if b["source"] in ENGLISH_SOURCES]
    japanese = [b for b in blocks if b["source"] not in ENGLISH_SOURCES]
    ordered: list[dict] = []
    for index in range(max(len(english), len(japanese))):
        if index < len(english):
            ordered.append(english[index])
        if index < len(japanese):
            ordered.append(japanese[index])
    return ordered


def build_input(entry: object) -> dict:
    """The trimmed input record for one entry: headword, reading, meanings, formation, sources."""
    expression = _get(entry, "expression") or ""
    contributions = list(_get(entry, "contributions") or [])
    blocks = [block for block in (_source_block(point) for point in contributions) if block]
    record: dict = {"headword": expression}
    reading = _get(entry, "reading") or next(
        (plain(_get(point, "reading")) for point in contributions if _get(point, "reading")), ""
    )
    if reading and reading != expression:
        record["reading"] = reading
    levels = sorted({_get(point, "jlpt") for point in contributions if _get(point, "jlpt")})
    if levels:
        record["jlpt"] = levels
    forms = [form for form in (_get(entry, "variants") or []) if form and form != expression]
    if forms:
        record["forms"] = list(dict.fromkeys(forms))[:4]
    sources: list[dict] = []
    remaining = INPUT_BUDGET
    for block in _interleave(blocks):
        if remaining < MIN_BLOCK_CHARS:
            break
        fitted = fit_block(block, min(BLOCK_BUDGET, remaining))
        if fitted:
            sources.append(fitted)
            remaining -= _block_length(fitted)
    record["sources"] = sources
    return record


def has_source_text(entry: object) -> bool:
    """True when the entry has any source text of its own to ground a line in."""
    return bool(build_input(entry)["sources"])


def input_json(record: dict) -> str:
    """The canonical JSON text of an input record (what the model sees and what is hashed)."""
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def input_hash(record: dict) -> str:
    return hashlib.sha256(input_json(record).encode("utf-8")).hexdigest()


def clean_line(line: object) -> str:
    """Strip whitespace and one pair of surrounding quotes from a model answer."""
    if not isinstance(line, str):
        return ""
    text = line.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    return text


def validate_line(line: object) -> tuple[bool, str]:
    """Strict output checks: one plain English line, length, no HTML or markdown."""
    text = clean_line(line)
    if not text:
        return False, "empty"
    if "\n" in text or "\r" in text:
        return False, "more than one line"
    if len(text) > MAX_LINE_CHARS:
        return False, "too long"
    if len(text) < MIN_LINE_CHARS:
        return False, "too short"
    if _HTML.search(text):
        return False, "HTML"
    if _MARKDOWN.search(text):
        return False, "markdown"
    if "。" in text:
        return False, "Japanese sentence"
    if len(_LATIN_WORD.findall(text)) < 4:
        return False, "not English"
    if len(_CJK.findall(text)) > 24:
        return False, "too much Japanese"
    if _FILLER.match(text):
        return False, "filler opening"
    if text[-1] in ",;:":
        return False, "unfinished"
    return True, ""


def read_cache(data: object, origin: str = "usage-note cache") -> dict:
    """A cache in memory, checked for shape."""
    if not isinstance(data, dict):
        raise ValueError(f"{origin} is not an object")
    if data.get("promptVersion") != PROMPT_VERSION:
        raise ValueError(f"{origin} has a different prompt version")
    entries = data.get("entries", {})
    if not isinstance(entries, dict):
        raise ValueError(f"{origin} entries are not an object")
    usage = data.get("usage") or {}
    return {
        "model": data.get("model", MODEL),
        "promptVersion": PROMPT_VERSION,
        "usage": {
            "calls": int(usage.get("calls", 0)),
            "promptTokens": int(usage.get("promptTokens", 0)),
            "completionTokens": int(usage.get("completionTokens", 0)),
            "totalTokens": int(usage.get("totalTokens", 0)),
        },
        "entries": dict(entries),
    }


def empty_cache() -> dict:
    return {"model": MODEL, "promptVersion": PROMPT_VERSION,
            "usage": {"calls": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0},
            "entries": {}}


def load_cache(path: pathlib.Path) -> dict:
    """The local cache; a file written for an older prompt starts fresh."""
    if not path.is_file():
        return empty_cache()
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get("promptVersion") != PROMPT_VERSION:
        return empty_cache()
    return read_cache(data, str(path))


def cache_to_json(cache: dict) -> dict:
    """The compact on-disk form: sorted keys, no whitespace."""
    cache = read_cache(cache)
    return {
        "model": cache["model"],
        "promptVersion": PROMPT_VERSION,
        "usage": cache["usage"],
        "entries": {key: cache["entries"][key] for key in sorted(cache["entries"])},
    }


def save_cache(path: pathlib.Path, cache: dict) -> None:
    """Write the cache atomically, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(cache_to_json(cache), ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    )
    temporary.replace(path)


def record_is_current(record: object, digest: str, prompt_version: int = PROMPT_VERSION) -> bool:
    """True when a cached record answers this exact input and prompt version."""
    if not isinstance(record, dict):
        return False
    if record.get("promptVersion") != prompt_version or record.get("inputHash") != digest:
        return False
    # "error" records are retried on the next run.
    return record.get("status") in ("ok", "skipped", INHERITED)


def skipped_record(headword: str, digest: str, reason: str) -> dict:
    return {"headword": headword, "inputHash": digest, "promptVersion": PROMPT_VERSION,
            "model": MODEL, "status": "skipped", "reason": reason}


def ok_record(headword: str, digest: str, line: str) -> dict:
    return {"headword": headword, "inputHash": digest, "promptVersion": PROMPT_VERSION,
            "model": MODEL, "status": "ok", "line": line}


def inherited_record(headword: str, digest: str, line: str, source: str) -> dict:
    """An alias entry's record: the line of the entry it redirects to."""
    return {"headword": headword, "inputHash": digest, "promptVersion": PROMPT_VERSION,
            "model": MODEL, "status": INHERITED, "line": line, "inheritedFrom": source}


def inherited_skip_record(headword: str, digest: str, reason: str, source: str) -> dict:
    """An alias entry whose target was skipped: the same skip reason, inherited."""
    return {"headword": headword, "inputHash": digest, "promptVersion": PROMPT_VERSION,
            "model": MODEL, "status": "skipped", "reason": reason, "inheritedFrom": source}


def error_record(headword: str, digest: str, error: str) -> dict:
    return {"headword": headword, "inputHash": digest, "promptVersion": PROMPT_VERSION,
            "model": MODEL, "status": "error", "error": error}


def line_for(entries: dict, identity: str) -> str | None:
    """The line a published notes file holds for an entry identity, or None."""
    record = entries.get(identity)
    if not isinstance(record, dict) or record.get("status") not in ("ok", INHERITED):
        return None
    line = record.get("line")
    return line if isinstance(line, str) and line else None


def counts(entries: dict) -> dict:
    """Counts by status and skip reason, for reports."""
    statuses = collections.Counter(record.get("status", "?") for record in entries.values())
    reasons = collections.Counter(
        record.get("reason", "?") for record in entries.values() if record.get("status") == "skipped"
    )
    return {"total": len(entries), "ok": statuses.get("ok", 0), "inherited": statuses.get(INHERITED, 0),
            "skipped": statuses.get("skipped", 0), "error": statuses.get("error", 0),
            "skipReasons": dict(sorted(reasons.items()))}


# --------------------------------------------------------------------------- aliases

def alias_target(entry: object) -> str | None:
    """The headword an alias or redirect entry points to, or None."""
    for point in _get(entry, "contributions") or []:
        provenance = _get(point, "provenance") or {}
        target = provenance.get("aliasOf") if isinstance(provenance, dict) else None
        if target:
            return str(target)
    return None


def _alias_source_label(entry: object) -> str:
    for point in _get(entry, "contributions") or []:
        provenance = _get(point, "provenance") or {}
        if isinstance(provenance, dict) and provenance.get("aliasOf"):
            return str(provenance.get("sourceLabel") or "")
    return ""


def _fold(text: object) -> str:
    return "".join(str(text or "").split())


def alias_target_entry(entry: object, by_expression: dict) -> object | None:
    """The entry an alias redirects to: the one entry its headword names.

    A headword can carry two entries with different senses (different source
    rows). The alias belongs to the entry whose forms include the alias's own
    spelling, else to the entry that holds the alias's source, else to the
    entry with the most source rows (ties broken by identity, so the choice is
    stable across rebuilds).
    """
    target = alias_target(entry)
    if not target:
        return None
    others = by_expression.get(target, [])
    candidates = [other for other in others if has_source_text(other)]
    if not candidates:
        # The target is itself an alias; follow the chain through it.
        candidates = [other for other in others if alias_target(other)]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    spelling = _fold(_get(entry, "expression"))
    by_form = [other for other in candidates
               if any(_fold(form) == spelling for form in (_get(other, "variants") or []))]
    if len(by_form) == 1:
        return by_form[0]
    label = _alias_source_label(entry)
    if label:
        by_source = [other for other in candidates
                     if any((_get(point, "provenance") or {}).get("sourceLabel") == label
                            for point in (_get(other, "contributions") or []))]
        if len(by_source) == 1:
            return by_source[0]
    return min(candidates, key=lambda other: (-len(_get(other, "contributions") or []), entry_identity(other)))


def resolve_inherited(entries: list, records: dict) -> int:
    """Fill every alias entry from the entry it redirects to. Returns records changed.

    Copies the target's line (or its skip reason) with no API call and records
    the target's identity in `inheritedFrom`. Chains of aliases settle in as
    many passes as they are long. An alias whose target has no answer yet is
    left alone; one whose target failed is an error, so the next run retries.
    """
    by_expression: dict = collections.defaultdict(list)
    identity_of: dict = {}
    for entry in entries:
        identity = entry_identity(entry)
        identity_of[id(entry)] = identity
        by_expression[_get(entry, "expression") or ""].append(entry)
    aliases = [entry for entry in entries if alias_target(entry)]
    changed = 0
    for _ in range(len(aliases) + 1):
        progress = False
        for entry in aliases:
            identity = identity_of[id(entry)]
            digest = input_hash(build_input(entry))
            headword = _get(entry, "expression") or ""
            target_entry = alias_target_entry(entry, by_expression)
            if target_entry is None:
                new = error_record(headword, digest, f"alias target {alias_target(entry)!r} not found")
            else:
                source = identity_of[id(target_entry)]
                target_record = records.get(source)
                status = target_record.get("status") if isinstance(target_record, dict) else None
                if status in ("ok", INHERITED) and target_record.get("line"):
                    new = inherited_record(headword, digest, target_record["line"], source)
                elif status == "skipped":
                    new = inherited_skip_record(headword, digest, str(target_record.get("reason") or ""), source)
                elif status == "error":
                    new = error_record(headword, digest, f"alias target {alias_target(entry)!r} has no line yet")
                else:
                    continue  # target not answered yet; try again on the next pass
            if records.get(identity) != new:
                records[identity] = new
                changed += 1
                progress = True
        if not progress:
            break
    return changed


# --------------------------------------------------------------------------- publication

def published_notes(cache: dict) -> dict:
    """The publication form of the notes: model, prompt version, and one record per entry.

    Only answered entries are published; an error means the run is incomplete
    and raises here rather than shipping a gap.
    """
    cache = read_cache(cache)
    entries: dict = {}
    for identity in sorted(cache["entries"]):
        record = cache["entries"][identity]
        status = record.get("status")
        if status == "ok":
            entries[identity] = {"status": "ok", "line": record["line"]}
        elif status == INHERITED:
            entries[identity] = {"status": INHERITED, "line": record["line"],
                                 "inheritedFrom": record["inheritedFrom"]}
        elif status == "skipped":
            item = {"status": "skipped", "reason": record.get("reason", "")}
            if record.get("inheritedFrom"):
                item["inheritedFrom"] = record["inheritedFrom"]
            entries[identity] = item
        else:
            raise ValueError(f"usage note {identity} has no answer ({status!r})")
    return {"model": cache["model"], "promptVersion": PROMPT_VERSION, "entries": entries}


def read_published(data: object, origin: str = "published usage notes") -> dict:
    """A published notes file back in cache form, so it can be re-emitted byte for byte.

    `publish_snapshot.py` uses this on a fresh clone, where the local cache
    (`data/usage-notes/usage.json`, not committed) is absent: the committed
    publication file is the only copy of the notes, and `published_bytes` of
    what this returns must equal the file it read.
    """
    if not isinstance(data, dict):
        raise ValueError(f"{origin} is not an object")
    if data.get("promptVersion") != PROMPT_VERSION:
        raise ValueError(f"{origin} has a different prompt version")
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise ValueError(f"{origin} entries are not an object")
    records: dict = {}
    for identity, item in entries.items():
        if not isinstance(item, dict):
            raise ValueError(f"{origin} record {identity} is not an object")
        status = item.get("status")
        if status == "ok":
            records[identity] = {"status": "ok", "line": item.get("line")}
        elif status == INHERITED:
            records[identity] = {"status": INHERITED, "line": item.get("line"),
                                 "inheritedFrom": item.get("inheritedFrom")}
        elif status == "skipped":
            records[identity] = {"status": "skipped", "reason": item.get("reason", ""),
                                 **({"inheritedFrom": item["inheritedFrom"]}
                                    if item.get("inheritedFrom") else {})}
        else:
            raise ValueError(f"{origin} record {identity} has an unknown status {status!r}")
    return {"model": data.get("model", MODEL), "promptVersion": PROMPT_VERSION,
            "usage": {"calls": 0, "promptTokens": 0, "completionTokens": 0, "totalTokens": 0},
            "entries": records}


def load_published(path: pathlib.Path) -> dict:
    """The published notes file at `path`, in the form `line_for` reads."""
    import gzip as _gzip

    raw = path.read_bytes()
    data = json.loads(_gzip.decompress(raw) if path.suffix == ".gz" else raw)
    return read_published(data, str(path))


def attach_lines(corpus: dict, notes: dict) -> dict:
    """Copy each entry's line onto the entry as `usageLine`, in place.

    The line is keyed by entry identity, which is built from the headword and
    its source rows, so it survives translation and reaches the English edition
    unchanged. An entry the model skipped gets no key at all, so nothing is
    rendered for it.
    """
    entries = (notes or {}).get("entries") or {}
    for entry in corpus["entries"]:
        line = line_for(entries, entry_identity(entry))
        if line:
            entry["usageLine"] = line
    return corpus


def published_bytes(cache: dict) -> bytes:
    """Reproducible gzip bytes: sorted keys, no whitespace, fixed mtime and OS byte.

    The OS byte is pinned to 255 (unknown) rather than left to the linked zlib,
    which writes 3 on some Pythons and 255 on others; the committed file carries
    255, so the same notes always compress to the same bytes and digest.
    """
    text = json.dumps(published_notes(cache), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")) + "\n"
    return reproducible.gzip_bytes(text.encode("utf-8"))


def write_published(path: pathlib.Path, cache: dict) -> tuple[str, int]:
    """Write the compressed notes atomically. Returns (sha256 hex, byte count)."""
    raw = published_bytes(cache)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(raw)
    temporary.replace(path)
    return hashlib.sha256(raw).hexdigest(), len(raw)
