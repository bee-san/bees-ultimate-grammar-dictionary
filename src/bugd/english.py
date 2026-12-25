"""Content-addressed model translations and the separate English corpus.

The original corpus is never rewritten. Missing or stale translations fail the
English build, rather than silently leaving Japanese explanations in it.

Every translation is credited to the model that made it. GPT-6 Luna translated
everything up to v2026.11.08.1 and is no longer available; those translations
are kept and stay credited to Luna. Text nothing has translated yet goes to
`MODEL`. A cache keeps one `model` for all its translations plus, in `models`,
the model of each translation that another model made.
"""

from __future__ import annotations

import collections
import copy
import gzip
import hashlib
import json
import pathlib
import re
from collections.abc import Iterable, Iterator

#: The model that translates text the cache does not translate yet.
MODEL = "claude-haiku-5-5"
#: Every model whose translations the English edition may carry, with the name
#: readers see. A translation by any other model fails the build.
MODEL_NAMES = {"gpt-6-luna": "GPT-6 Luna", "claude-haiku-5-5": "Claude Haiku 5.5"}
#: Part of every cache key, so a new prompt would retranslate everything. Luna
#: and Haiku share prompt version 1: the prompt text is unchanged.
PROMPT_VERSION = 1
MONOLINGUAL_SOURCES = {"bunpou", "edewakaru", "hjgp", "kurabete", "kurabete_joshi", "nihongo_net", "nihongo_no_mori", "nihongo_no_sensei", "ninjal_bunkei"}
FIELDS = ("meaning", "structure", "nuance", "explanation", "notes")
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_LATIN_WORDS = re.compile(r"[A-Za-z]{3,}")


#: Sources whose prose quotes judged Japanese sentences on lines marked ○ or ×.
#: The judgement is about the Japanese wording, so the English edition keeps it.
JUDGED_SENTENCE_SOURCES = {"kurabete", "kurabete_joshi"}
_JUDGED = ("○", "×")


def restore_judged_sentences(original: str, translated: str) -> str:
    """Keep each ○/× Japanese sentence beside its English translation.

    Models translate most judged sentences into English only, which loses the
    contrast they illustrate (`×After studying hard, …`). Lines are paired in
    order; when the counts differ the translation is returned unchanged.
    """
    source = [line for line in original.split("\n") if line[:1] in _JUDGED]
    lines = translated.split("\n")
    targets = [index for index, line in enumerate(lines) if line[:1] in _JUDGED]
    if not source or len(source) != len(targets):
        return translated
    for japanese, index in zip(source, targets):
        english = lines[index]
        if english[:1] != japanese[:1] or japanese[1:].strip() in english:
            continue
        lines[index] = f"{japanese} — {english[1:].strip()}"
    return "\n".join(lines)


#: The translations the committed publication snapshot ships.
SNAPSHOT_CACHE = pathlib.Path(__file__).resolve().parents[2] / "website/data/translations.en.json.gz"


def read_cache(data: dict, origin: str = "translation cache") -> dict:
    """A cache in its in-memory form, with the model of every translation in `models`.

    Accepts both the on-disk form, where `model` covers every translation that
    `models` does not list, and the in-memory form, where `models` lists all.
    """
    if not isinstance(data, dict) or data.get("promptVersion") != PROMPT_VERSION:
        raise ValueError(f"{origin} has a different prompt version")
    translations = data.get("translations", {})
    listed = data.get("models", {})
    if set(listed) - set(translations):
        raise ValueError(f"{origin} credits a model with a translation it does not contain")
    models = {}
    for key in translations:
        model = listed.get(key, data.get("model"))
        if model not in MODEL_NAMES:
            raise ValueError(f"{origin} has a translation by an unknown model: {model!r}")
        models[key] = model
    return {"promptVersion": PROMPT_VERSION, "translations": dict(translations), "models": models}


def cache_to_json(cache: dict) -> dict:
    """The compact on-disk form: the commonest model in `model`, the others listed."""
    cache = read_cache(cache)
    counts = collections.Counter(cache["models"].values())
    default = min(counts, key=lambda model: (-counts[model], model)) if counts else MODEL
    return {"model": default, "promptVersion": PROMPT_VERSION,
            "models": {key: model for key, model in sorted(cache["models"].items()) if model != default},
            "translations": cache["translations"]}


def load_translation_cache(path: pathlib.Path, snapshot: pathlib.Path = SNAPSHOT_CACHE) -> dict:
    """The local translation cache, on top of the translations the snapshot ships.

    `data/translations/` is not committed, so a fresh clone starts from the
    snapshot's translations and only text that changed needs a model call.
    """
    cache = {"promptVersion": PROMPT_VERSION, "translations": {}, "models": {}}
    for layer in (snapshot, path):
        if not layer.is_file():
            continue
        raw = layer.read_bytes()
        data = read_cache(json.loads(gzip.decompress(raw) if layer.suffix == ".gz" else raw), str(layer))
        cache["translations"].update(data["translations"])
        cache["models"].update(data["models"])
    return cache


#: HTML elements whose tags a translation must keep. Anything else in angle
#: brackets is prose (Luna rendered ≪上司に≫ as `<To a superior>`).
_HTML_ELEMENTS = frozenset("""a abbr b bdi bdo blockquote br code dd del details div dl dt em h1 h2 h3 h4 h5 h6
    hr i img ins kbd li mark ol p pre q rb rp rt rtc ruby s samp section small span strong sub summary sup
    table tbody td tfoot th thead tr u ul var wbr""".split())
_TAG = re.compile(r"</?([A-Za-z][A-Za-z0-9]*)\b[^>]*>")


def markup(text: str) -> collections.Counter[str]:
    """The HTML element tags in a text, by name, as often as they occur."""
    return collections.Counter(name.lower() for name in _TAG.findall(text) if name.lower() in _HTML_ELEMENTS)


def same_markup(source: str, translation: str) -> bool:
    """True when a translation keeps every HTML tag of its source, as often.

    Markup carries meaning here: `<s>だ</s>` is a struck-out character, and a
    translation that drops the tag turns it into a literal part of the formula.
    """
    return markup(source) == markup(translation)


def credit(models: Iterable[str]) -> str:
    """Readers' names for these models, oldest first: `GPT-6 Luna and Claude Haiku 5.5`."""
    present = set(models)
    names = [name for model, name in MODEL_NAMES.items() if model in present]
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def translation_models(provenances: Iterable[dict | None]) -> list[str]:
    """The models that translated any contribution with one of these provenances."""
    return sorted({model for provenance in provenances
                   for model in ((provenance or {}).get("englishTranslation") or {}).get("models", ())})


def translation_key(text: str, kind: str = "definition") -> str:
    return hashlib.sha256(f"{PROMPT_VERSION}:{kind}:{text}".encode("utf-8")).hexdigest()


def needs_translation(text: object, *, monolingual: bool = False) -> bool:
    if not isinstance(text, str) or not _CJK.search(text):
        return False
    # English-authored explanations often quote Japanese. They already have an
    # English reader; source-declared monolingual prose is translated in full.
    return monolingual or len(_LATIN_WORDS.findall(text)) < 3


_NINJAL_SENSE_FIELDS = ("category", "style", "usage", "usageNotes")
_NINJAL_EXAMPLE_FIELDS = ("sceneDescription", "exampleNote")


def _ninjal_entry_fields(point: dict) -> Iterator[tuple[str, str, str, dict, str, str]]:
    """Yield translatable plain-text fields inside `provenance['ninjalEntry']`.

    Japanese lexical lists (orthography, alternative forms, similar/contrasting
    expressions, collocations) stay in Japanese with furigana in both editions.
    """
    entry = (point.get("provenance") or {}).get("ninjalEntry")
    if not isinstance(entry, dict):
        return
    for si, sense in enumerate(entry.get("senses") or ()):
        if not isinstance(sense, dict):
            continue
        for attr in _NINJAL_SENSE_FIELDS:
            text = sense.get(attr)
            if needs_translation(text, monolingual=True):
                yield f"ninjal:s{si}:{attr}", "definition", text, sense, attr, f"{attr}Html"
        for ci, conn in enumerate(sense.get("connections") or ()):
            if not isinstance(conn, dict):
                continue
            ct = conn.get("connectionType")
            if needs_translation(ct, monolingual=True):
                yield (
                    f"ninjal:s{si}:c{ci}:connectionType",
                    "definition",
                    ct,
                    conn,
                    "connectionType",
                    "connectionTypeHtml",
                )
            for ei, ex in enumerate(conn.get("examples") or ()):
                if not isinstance(ex, dict):
                    continue
                for attr in _NINJAL_EXAMPLE_FIELDS:
                    text = ex.get(attr)
                    if needs_translation(text, monolingual=True):
                        yield (
                            f"ninjal:s{si}:c{ci}:e{ei}:{attr}",
                            "definition",
                            text,
                            ex,
                            attr,
                            f"{attr}Html",
                        )


def point_requests(point: dict) -> Iterator[tuple[str, str, str]]:
    mono = point["source"] in MONOLINGUAL_SOURCES
    for field in FIELDS:
        text = point.get(field)
        if needs_translation(text, monolingual=mono):
            yield field, "definition", text
    for field in ("nuance", "explanation"):
        if not point.get(field) and point.get(field + "_ja"):
            yield field + "_ja", "definition", point[field + "_ja"]
    for index, example in enumerate(point.get("examples", [])):
        if not example.get("english") and not example.get("ai_generated"):
            yield f"example:{index}", "sentence", example["japanese"]
    for field, kind, text, *_ in _ninjal_entry_fields(point):
        yield field, kind, text


def collect_requests(points: list[dict]) -> dict[str, dict]:
    result = {}
    for point in points:
        for field, kind, text in point_requests(point):
            key = translation_key(text, kind)
            result.setdefault(key, {"id": key, "kind": kind, "text": text,
                                    "grammar": point["expression"], "field": field})
    return result


def english_corpus(corpus: dict, cache: dict) -> dict:
    cache = read_cache(cache, "English translations")
    translations, models = cache["translations"], cache["models"]
    used: set[str] = set()
    result = copy.deepcopy(corpus)
    for entry in result["entries"]:
        for point in entry["contributions"]:
            originals = {}
            point_models: set[str] = set()
            translated_examples = 0
            ninjal_targets = {
                field: (target, attr, html_attr)
                for field, _, _, target, attr, html_attr in _ninjal_entry_fields(point)
            }
            for field, kind, text in list(point_requests(point)):
                key = translation_key(text, kind)
                translated = translations.get(key)
                if not isinstance(translated, str) or not translated.strip():
                    raise ValueError(f"Missing English translation: {point['source']} {point['expression']} {field} ({key})")
                if not same_markup(text, translated):
                    raise ValueError(f"English translation changes the markup: {point['source']} {point['expression']} {field} ({key})")
                if translated.strip() == text.strip():
                    # The model returned the text unchanged: a formula, an
                    # English sentence, a list of characters. Nothing was
                    # translated, so nothing is labelled or credited as such.
                    continue
                point_models.add(models[key])
                if field.startswith("example:"):
                    point["examples"][int(field.split(":")[1])]["english"] = translated
                    translated_examples += 1
                elif field in ninjal_targets:
                    target, attr, html_attr = ninjal_targets[field]
                    originals[field] = text
                    target[attr] = translated
                    target.pop(html_attr, None)
                else:
                    originals[field] = text
                    if point["source"] in JUDGED_SENTENCE_SOURCES:
                        translated = restore_judged_sentences(text, translated)
                    point[field.removesuffix("_ja")] = translated
            # Source-authored English counterparts take precedence. The English
            # website retains the complete original as a disclosure separately.
            point["nuance_ja"] = None
            point["explanation_ja"] = None
            if originals or translated_examples:
                point.setdefault("provenance", {})["englishTranslation"] = {
                    "models": sorted(point_models), "promptVersion": PROMPT_VERSION, "original": originals,
                    "exampleCount": translated_examples,
                }
                used |= point_models
    result["edition"] = "en"
    result["translationModels"] = sorted(used)
    return result


def build_english_dictionary(corpus: dict, cache: dict, output, *, revision: str,
                             media: dict[str, bytes] | None = None,
                             usage_credit: str | None = None) -> dict:
    """Build and validate a separately installable English Yomitan edition.

    `media` holds the pictures the corpus names (see `bugd.illustrations.with_media`).
    """
    import pathlib
    from .banks import build_banks, build_index, build_tag_bank
    from .package import build_zip, package_members
    from .pipeline import entry_from_json, SchemaValidationError
    from .site_links import SITE_URL, grammar_url
    from .styles import STYLES_CSS
    from .validate import validate_zip

    translated = english_corpus(corpus, cache)
    entries = [entry_from_json(entry) for entry in translated["entries"]]
    labels = corpus.get("sourceLabels", {})
    filename = "bees-ultimate-grammar-dictionary-en.zip"
    index = build_index(revision, source_labels=labels,
                        index_url=f"{SITE_URL}/downloads/index.en.json",
                        download_url=f"{SITE_URL}/downloads/{filename}",
                        usage_credit=usage_credit)
    index["title"] += " (English)"
    index["url"] = f"{SITE_URL}/en/"
    translators = credit(translated["translationModels"])
    index["description"] = f"English edition with {translators} translations of monolingual explanations and examples. Original wording is available on each linked grammar page."
    index["attribution"] = index.get("attribution", "") + f" English translations: {translators}."
    banks = build_banks(entries)
    for bank in banks.values():
        for row in bank:
            footer = row[5][0]["content"]["content"][-1]
            footer["content"]["href"] = grammar_url(row[0], english=True)
    output = pathlib.Path(output)
    output.mkdir(parents=True, exist_ok=True)
    path = output / filename
    members = package_members(index=index, banks=banks,
                              tag_bank=build_tag_bank(labels), styles_css=STYLES_CSS, media=media)
    path.write_bytes(build_zip(members))
    failures = validate_zip(path, require_entries=True)
    if failures:
        raise SchemaValidationError(path, failures)
    (output / "index.en.json").write_text(members["index.json"], encoding="utf-8")
    return {"zipPath": str(path), "entries": len(entries), "translations": len(cache["translations"])}
