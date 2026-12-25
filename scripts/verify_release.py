#!/usr/bin/env python3
"""Verify full release assets, source coverage and every published article link."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import pathlib
import re
import zipfile

from build_site import read_json, snapshot_editions
from verify_popup import source_names as rendered_sources
from bugd import usage_notes
from bugd.illustrations import DIRECTORY as ILLUSTRATIONS_DIR, illustration_keys
from bugd.imabi_lookup import load_catalog
from bugd.package import referenced_media
from bugd.popup_lookup import load_overrides, lookup_plan
from bugd.site_links import grammar_path, grammar_url
from bugd.sources import source_names
from bugd.sources.base import load_source_lock
from bugd.sources.imabi import ImabiExtractor
from bugd.validate import validate_zip
from bugd.website import source_label


def verify(snapshot: pathlib.Path, output: pathlib.Path, *, write_lock: bool = False) -> dict:
    editions = snapshot_editions(snapshot)
    corpus, revision = editions["corpus"], editions["revision"]
    usage_notes.attach_lines(corpus, editions["usageNotes"])
    # One page per written form: where two entries share an expression, the
    # page carries the first entry's line, exactly as `bugd.website` groups them.
    page_lines: dict[str, str] = {}
    for entry in corpus["entries"]:
        if entry.get("usageLine") and entry["expression"] not in page_lines:
            page_lines[entry["expression"]] = entry["usageLine"]
    lookups = load_catalog(snapshot / "imabi-lookups.json")
    lookup_terms = {form for lesson in lookups.values() for form in lesson["expressions"]}
    old_expressions = {entry["expression"] for entry in read_json(snapshot / "corpus.json.gz")["entries"]}
    old_expressions.update(json.loads((snapshot / "published-headwords.json").read_text())["expressions"])
    plan = lookup_plan(corpus, load_overrides(snapshot / "popup-overrides.json"))
    if any(not item["forms"] for item in plan.values()):
        raise ValueError("Every published source record needs a Japanese lookup")
    if any(not item["forms"] for item in plan.values()):
        raise ValueError("Every published source record needs a Japanese lookup")
    source_coverage = {source: sum(key[0] == source for key in plan) for source in corpus["sourceLabels"]}
    required = set(source_names())
    if set(corpus["sourceLabels"]) != required:
        raise ValueError("Release snapshot must contain every registered source")
    points = [point for entry in corpus["entries"] for point in entry["contributions"]]
    if not required <= {point["source"] for point in points}:
        raise ValueError("A release source has no contributed records")

    source_dir = snapshot.parents[1] / "data/sources/imabi"
    extractor = ImabiExtractor(source_dir)
    source_lock = load_source_lock(source_dir)
    for name in source_lock:
        extractor.read_locked_bytes(name)
    acquired = json.loads((source_dir / "SOURCE.lock.json").read_text())
    listing = json.loads((source_dir / "index.json").read_text())
    page_files = {name for name in source_lock if name.startswith("pages/")}
    if listing["count"] != acquired["expectedTotal"] or len(page_files) != listing["count"]:
        raise ValueError("IMABI acquisition does not match its expected page count")
    if {page["file"] for page in listing["pages"]} != page_files:
        raise ValueError("IMABI index does not account for every locked page")
    extracted = extractor.extract()
    imabi_ids = {point["source_id"] for point in points if point["source"] == "imabi"}
    if imabi_ids != {point.source_id for point in extracted.points}:
        raise ValueError("Publication snapshot is missing an acquired IMABI lesson")

    downloads = output / "downloads"
    assets = {}
    checked_rows = {}
    packed_pictures = {}
    for english, filename, index_name in (
        (False, "bees-ultimate-grammar-dictionary.zip", "index.json"),
        (True, "bees-ultimate-grammar-dictionary-en.zip", "index.en.json"),
    ):
        path = downloads / filename
        failures = validate_zip(path, require_entries=True)
        if failures:
            raise ValueError(f"Invalid {filename}: {failures}")
        count = 0
        expressions = set()
        imabi_terms = set()
        popup_sources = {}
        article_rows = {}
        image_paths = set()
        with zipfile.ZipFile(path) as archive:
            index_bytes = archive.read("index.json")
            index = json.loads(index_bytes)
            if index["revision"] != revision:
                raise ValueError(f"Wrong revision in {filename}")
            if (downloads / index_name).read_bytes() != index_bytes:
                raise ValueError(f"Update index differs from {filename}")
            if not english:
                updater = snapshot.parents[1] / "dist/index.json"
                if json.loads(updater.read_text()) != index:
                    raise ValueError("Committed original update index differs from the release")
            row_index = 0
            for name in sorted((n for n in archive.namelist() if re.fullmatch(r"term_bank_\d+\.json", n)),
                               key=lambda n: int(n.split("_")[-1].split(".")[0])):
                for row in json.loads(archive.read(name)):
                    image_paths.update(referenced_media(row[5]))
                    expressions.add(row[0])
                    popup_sources.setdefault(row[0], set()).update(rendered_sources(row[5]))
                    if row[0] in lookup_terms and has_imabi_source(row[5]):
                        imabi_terms.add(row[0])
                    footer = row[5][0]["content"]["content"][-1]["content"]
                    if footer.get("href") != grammar_url(row[0], english=english):
                        raise ValueError(f"Wrong article link: {filename} {row[0]}")
                    # The DeepSeek usage line is the card's first element, above
                    # the compact block; an entry without one starts with the
                    # compact block and shows no usage box at all.
                    entry = corpus["entries"][row_index]
                    if entry["expression"] != row[0]:
                        raise ValueError(f"Term-bank order differs from the corpus: {filename} row {row_index}")
                    kids = row[5][0]["content"]["content"]
                    line = entry.get("usageLine")
                    if line:
                        if kids[0].get("data") != {"usageLine": ""} or kids[0]["content"][0]["content"] != line:
                            raise ValueError(f"Usage line is not the first element of the card: {filename} {row[0]}")
                        if kids[0]["content"][-1]["content"] != usage_notes.CREDIT:
                            raise ValueError(f"Usage line carries no credit: {filename} {row[0]}")
                    elif kids[0].get("data") != {"compact": ""}:
                        raise ValueError(f"Card without a usage line does not open with the compact block: {filename} {row[0]}")
                    row_index += 1
                    article = output / grammar_path(row[0], english=english) / "index.html"
                    heading = f'<h1 lang="ja">{html.escape(row[0])}</h1>'
                    page = article.read_text() if article.is_file() else ""
                    if heading not in page:
                        raise ValueError(f"Missing article or wrong heading: {filename} {row[0]}")
                    if line:
                        if 'class="usage-line"' not in page:
                            raise ValueError(f"Article does not show the usage line: {filename} {row[0]}")
                        if page.index('class="usage-line"') > page.index('class="entry-meaning"'):
                            raise ValueError(f"Usage line is not above the meaning: {filename} {row[0]}")
                    elif row[0] not in page_lines and 'class="usage-line"' in page:
                        raise ValueError(f"Article shows a usage line for an entry without one: {filename} {row[0]}")
                    article_rows[row[0]] = {html.unescape(uid) for uid in re.findall(r'data-source-row="([^"]+)"', page)}
                    count += 1
            packed_pictures[filename] = verify_packed_illustrations(archive, image_paths, editions["illustrations"], filename)
        if count != len(corpus["entries"]):
            raise ValueError(f"Entry count differs from full snapshot: {filename}")
        if not old_expressions <= expressions:
            raise ValueError(f"Previously published headwords were removed: {filename}")
        if lookup_terms != imabi_terms:
            raise ValueError(f"Missing IMABI lookups in {filename}: {sorted(lookup_terms - imabi_terms)}")
        for (_, row_uid), item in plan.items():
            label = source_label(item["point"], corpus["sourceLabels"])
            for form in item["forms"]:
                if label not in popup_sources.get(form, set()):
                    raise ValueError(f"Missing popup source {row_uid}: {filename} {form}")
                if row_uid not in article_rows.get(form, set()):
                    raise ValueError(f"Missing full source explanation {row_uid}: {filename} {form}")
        # The popup has a four-sense budget. Every indexed lesson must still be
        # reachable on the article, with its own title, in both editions.
        for form in sorted(lookup_terms):
            article = output / grammar_path(form, english=english) / "index.html"
            page = article.read_text()
            section = page.split('id="source-imabi"', 1)[-1].split('</section>', 1)[0]
            for lesson in lookups.values():
                if form in lesson["expressions"]:
                    heading = f'<h3 class="sense-heading">{html.escape(lesson["title"])}</h3>'
                    if heading not in section:
                        raise ValueError(f"Missing IMABI lesson {lesson['pageId']}: {filename} {form}")
        checked_rows[filename] = count

    figures = verify_illustrations(corpus, editions["illustrations"], output)
    figures["packedInArchives"] = packed_pictures

    sums = "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in sorted(downloads.glob("*.zip"))
    )
    if (downloads / "SHA256SUMS").read_text() != sums:
        raise ValueError("Release SHA256SUMS does not match the actual archives")
    for name in (
        "bees-ultimate-grammar-dictionary.zip", "bees-ultimate-grammar-dictionary-en.zip",
        "index.json", "index.en.json", "SHA256SUMS",
    ):
        raw = (downloads / name).read_bytes()
        assets[name] = {"sha256": hashlib.sha256(raw).hexdigest(), "byteCount": len(raw)}
    result = {"revision": revision, "sources": sorted(required), "entries": len(corpus["entries"]),
              "japaneseLookupRecords": source_coverage,
              "imabiLessons": len(imabi_ids), "imabiLookupLessons": len(lookups),
              "imabiLookupTerms": len(lookup_terms), "illustrations": figures, "assets": assets}
    lock_path = snapshot / "release.json"
    if write_lock:
        lock_path.write_text(json.dumps(result, indent=2) + "\n")
    elif json.loads(lock_path.read_text()) != result:
        raise ValueError("Release bytes differ from website/data/release.json")
    return {"revision": revision, "sources": len(required), "imabiPages": listing["count"],
            "imabiLessons": len(imabi_ids), "imabiLookupLessons": len(lookups),
            "imabiLookupTerms": len(lookup_terms), "preservedHeadwords": len(old_expressions),
            "japaneseLookupRecords": source_coverage, "illustrations": figures,
            "verifiedArticleLinks": checked_rows, "assets": assets}


def verify_illustrations(corpus: dict, catalog: dict | None, output: pathlib.Path) -> dict:
    """Every illustrated record shows each of its pictures on its article in both editions."""
    if catalog is None:
        raise ValueError("Release snapshot has no illustration catalog")
    images = catalog["images"]
    for item in images.values():
        published = output / ILLUSTRATIONS_DIR / item["website"]["file"]
        raw = published.read_bytes() if published.is_file() else b""
        if hashlib.sha256(raw).hexdigest() != item["website"]["sha256"]:
            raise ValueError(f"Published illustration differs from its catalog: {item['website']['file']}")
    records = pictured = 0
    by_source: dict[str, int] = {}
    for entry in corpus["entries"]:
        for point in entry["contributions"]:
            keys = illustration_keys(point)
            if not keys:
                continue
            records += 1
            by_source[point["source"]] = by_source.get(point["source"], 0) + 1
            for english in (False, True):
                page = (output / grammar_path(entry["expression"], english=english) / "index.html").read_text()
                for key in keys:
                    if key not in images:
                        raise ValueError(f"Illustration missing from the catalog: {key}")
                    if f'{ILLUSTRATIONS_DIR}/{html.escape(images[key]["website"]["file"])}"' not in page:
                        raise ValueError(f"Article does not show its illustration: {entry['expression']} {key}")
                if "[Figure " in page and any(f"[Figure {item.get('figure')}" in page
                                              for item in point.get("provenance", {}).get("illustrations", ())):
                    raise ValueError(f"Article shows a figure line instead of its figure: {entry['expression']}")
            pictured += bool(point.get("provenance", {}).get("illustrationOnly"))
    return {"pictures": len(images),
            "byteCount": {name: sum(item[name]["byteCount"] for item in images.values()) for name in catalog["renditions"]},
            "illustratedRecords": records, "illustratedRecordsBySource": dict(sorted(by_source.items())),
            "pictureOnlyRecords": pictured}


def verify_packed_illustrations(archive: zipfile.ZipFile, image_paths: set[str], catalog: dict | None,
                                filename: str) -> int:
    """The ZIP packs exactly the pictures its cards show, each byte-for-byte from the catalog."""
    if catalog is None:
        raise ValueError("Release snapshot has no illustration catalog")
    expected = {f"media/{item['dictionary']['file']}": item["dictionary"]["sha256"] for item in catalog["images"].values()}
    packed = {name for name in archive.namelist() if name.startswith("media/")}
    if image_paths != packed:
        raise ValueError(f"Packed media differs from the card pictures in {filename}: {sorted(image_paths ^ packed)[:5]}")
    for member in packed:
        if member not in expected or hashlib.sha256(archive.read(member)).hexdigest() != expected[member]:
            raise ValueError(f"Packed illustration differs from its catalog: {filename} {member}")
    return len(packed)


def has_imabi_source(node: object) -> bool:
    if isinstance(node, list):
        return any(has_imabi_source(child) for child in node)
    if isinstance(node, dict):
        if "sourceName" in node.get("data", {}) and node.get("content") == "IMABI":
            return True
        return has_imabi_source(node.get("content"))
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=pathlib.Path, default=pathlib.Path("website/data"))
    parser.add_argument("--output", type=pathlib.Path, default=pathlib.Path("build/site"))
    parser.add_argument("--write-lock", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.snapshot, args.output, write_lock=args.write_lock), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
