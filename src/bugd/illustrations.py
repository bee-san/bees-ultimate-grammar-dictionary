"""Source illustrations for the website and the dictionaries.

Two sources ship pictures, each from a locked archive its extractor names in
`Extractor.illustration_archive`:

* 絵でわかる日本語's illustrated edition (`edewakaru_v6.zip`) embeds one picture
  per post. A contribution names it by archive path in
  `provenance["illustration"]`; posts that are only a picture (the 自動詞・他動詞
  series) are marked `illustrationOnly`.
* DOJG v2 (`dojg_v2.zip`) draws diagrams in its Notes. A contribution lists its
  pictures, in order, in `provenance["illustrations"]`: each has a `path`, its
  `alt` text, an optional `caption` and the `figure` number its Notes print as a
  `[Figure n: …]` line where the figure stood. Several pictures can share one
  figure.

Publication stores every referenced picture beside the snapshot in two
renditions, chosen by the picture's own format and pinned in
`illustrations.json` by digest. The Pages build verifies those bytes and never
needs the archives.

* JPEG (絵でわかる日本語, 955 pictures): `website` is the producer's JPEG, byte for
  byte (99.0 MB); `dictionary` is AVIF at quality 40 (14.2 MB), packed into both
  Yomitan ZIPs through `with_media`. Furigana stay legible; the loss shows only
  under magnification.
* PNG (DOJG v2, 14 diagrams of grayscale line art on a transparent background,
  464 KB): `website` is the producer's PNG, byte for byte, shown on white;
  `dictionary` is lossless WebP flattened onto white (234 KB). Lossless keeps the
  diagrams' small text and thin strokes exactly as drawn (AVIF at quality 40
  leaves faint smudges beside them, for about 40% fewer bytes), and the white
  ground keeps black lines readable in a dark popup.

The catalog's `renditions` are the JPEG ones; other formats' are listed in
`renditionsByFormat`, and their pictures carry `sourceFormat`.
"""

from __future__ import annotations

import concurrent.futures
import copy
import hashlib
import io
import json
import pathlib
import zipfile

CATALOG_NAME = "illustrations.json"
#: Renditions live in this directory beside the snapshot; the website rendition
#: is served at the same path below the site root.
DIRECTORY = "illustrations"
#: Encoder settings per rendition. `jpeg` keeps the producer's bytes. Changing a
#: rendition re-encodes it on the next snapshot.
RENDITIONS = {
    "website": {"format": "jpeg"},
    "dictionary": {"format": "avif", "quality": 40, "speed": 4},
}
#: Renditions of a PNG picture. `png` keeps the producer's bytes.
PNG_RENDITIONS = {
    "website": {"format": "png"},
    "dictionary": {"format": "webp", "lossless": True, "background": "#ffffff"},
}
#: The renditions of a picture, by the format of its source bytes.
RENDITIONS_BY_FORMAT = {"jpeg": RENDITIONS, "png": PNG_RENDITIONS}
_EXTENSIONS = {"avif": ".avif", "webp": ".webp", "jpeg": ".jpeg", "png": ".png"}
_SIGNATURES = {"jpeg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}


def illustration_keys(point: dict) -> list[str]:
    """`<source>:<archive path>` for each of a contribution's pictures, in order."""
    provenance = point.get("provenance") or {}
    paths = [provenance.get("illustration")]
    paths += [item.get("path") for item in provenance.get("illustrations") or () if isinstance(item, dict)]
    return list(dict.fromkeys(f"{point['source']}:{path}" for path in paths if isinstance(path, str) and path))


def illustration_key(point: dict) -> str | None:
    """The key of a contribution's first picture, or None."""
    keys = illustration_keys(point)
    return keys[0] if keys else None


def figure_groups(point: dict) -> list[tuple[int, list[dict]]]:
    """A contribution's listed pictures (`illustrations`), grouped by figure number."""
    groups: dict[int, list[dict]] = {}
    for item in (point.get("provenance") or {}).get("illustrations") or ():
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            groups.setdefault(int(item.get("figure") or 1), []).append(item)
    return sorted(groups.items())


def figure_caption(number: int, items: list[dict]) -> str:
    """`Figure n: …`, from the pictures' alt text and their shared caption."""
    labels = list(dict.fromkeys(str(item.get("alt") or "").strip() for item in items))
    caption = next((str(item["caption"]).strip() for item in items if item.get("caption")), "")
    text = "; ".join(label for label in labels if label)
    if caption and caption not in text:
        text = f"{text}. {caption}" if text else caption
    return f"Figure {number}: {text}" if text else f"Figure {number}"


def is_illustration_only(point: dict) -> bool:
    return bool((point.get("provenance") or {}).get("illustrationOnly"))


def referenced(corpus: dict) -> list[str]:
    """Every picture a contribution names, sorted."""
    keys = {key for entry in corpus["entries"] for point in entry["contributions"]
            for key in illustration_keys(point)}
    return sorted(keys)


def source_format(data: bytes) -> str:
    """`jpeg` or `png`, from a picture's own bytes."""
    for name, signature in _SIGNATURES.items():
        if data.startswith(signature):
            return name
    raise ValueError("unsupported illustration: neither JPEG nor PNG")


def encode(data: bytes, settings: dict) -> bytes:
    """One rendition of a picture. `jpeg` and `png` return the producer's bytes unchanged.

    `background` flattens transparency onto that colour first.
    """
    if settings["format"] in ("jpeg", "png"):
        return data
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        if settings.get("background"):
            layer = image.convert("RGBA")
            ground = Image.new("RGBA", layer.size, settings["background"])
            ground.alpha_composite(layer)
            image = ground
        image = image.convert("RGB")
        buffer = io.BytesIO()
        if settings["format"] == "avif":
            image.save(buffer, "AVIF", quality=settings["quality"], speed=settings["speed"])
        elif settings["format"] == "webp" and settings.get("lossless"):
            image.save(buffer, "WEBP", lossless=True, quality=100, method=6)
        elif settings["format"] == "webp":
            image.save(buffer, "WEBP", quality=settings["quality"], method=6)
        else:
            raise ValueError(f"unsupported illustration format: {settings['format']}")
        return buffer.getvalue()


def _encode_job(job: tuple[str, str, bytes, dict]) -> tuple[str, str, bytes]:
    key, rendition, data, settings = job
    return key, rendition, encode(data, settings)


def file_name(key: str, settings: dict) -> str:
    """Path of a rendition below `DIRECTORY`: `<source>/<stem><ext>`."""
    source, path = key.split(":", 1)
    stem = pathlib.PurePosixPath(path).stem
    return f"{source}/{stem}{_EXTENSIONS[settings['format']]}"


def _pixel_size(data: bytes) -> tuple[int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        return image.size


def build(
    keys: list[str],
    archives: dict[str, bytes],
    output: pathlib.Path,
    *,
    previous: dict | None = None,
    renditions_by_format: dict[str, dict[str, dict]] = RENDITIONS_BY_FORMAT,
) -> dict:
    """Write every rendition of every picture in `keys` below `output`; return the catalog.

    `archives` maps a source name to its locked archive bytes. Each picture gets
    the renditions of its source format. A rendition whose source digest and
    settings match `previous` keeps its committed file, so refreshing a snapshot
    does not re-encode unchanged pictures.
    """
    names = set(renditions_by_format["jpeg"])
    for renditions in renditions_by_format.values():
        extensions = [_EXTENSIONS[settings["format"]] for settings in renditions.values()]
        if len(set(extensions)) != len(extensions):
            raise ValueError("each illustration rendition needs its own file format")
        if set(renditions) != names:
            raise ValueError("every picture format needs the same renditions")
    old_settings = {"jpeg": (previous or {}).get("renditions", {}), **(previous or {}).get("renditionsByFormat", {})}
    old_images = (previous or {}).get("images", {})
    opened = {source: zipfile.ZipFile(io.BytesIO(raw)) for source, raw in archives.items()}
    images: dict[str, dict] = {}
    jobs: list[tuple[str, str, bytes, dict]] = []
    for key in keys:
        source, path = key.split(":", 1)
        if source not in opened:
            raise ValueError(f"no locked archive for illustration {key}")
        data = opened[source].read(path)
        digest = hashlib.sha256(data).hexdigest()
        width, height = _pixel_size(data)
        kind = source_format(data)
        images[key] = {"sourceSha256": digest, "sourceByteCount": len(data), "width": width, "height": height}
        if kind != "jpeg":
            images[key]["sourceFormat"] = kind
        old = old_images.get(key, {})
        for name, settings in renditions_by_format[kind].items():
            cached = old.get(name)
            target = output / DIRECTORY / file_name(key, settings)
            if (cached and old_settings.get(kind, {}).get(name) == settings and old.get("sourceSha256") == digest
                    and target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == cached["sha256"]):
                images[key][name] = cached
            else:
                jobs.append((key, name, data, settings))
    with concurrent.futures.ProcessPoolExecutor() as pool:
        for key, name, encoded in pool.map(_encode_job, jobs, chunksize=4):
            file = file_name(key, renditions_by_format[images[key].get("sourceFormat", "jpeg")][name])
            target = output / DIRECTORY / file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(encoded)
            images[key][name] = {"file": file, "sha256": hashlib.sha256(encoded).hexdigest(),
                                 "byteCount": len(encoded)}
    expected = {output / DIRECTORY / image[name]["file"] for image in images.values() for name in names}
    for stale in (output / DIRECTORY).rglob("*") if (output / DIRECTORY).is_dir() else ():
        if stale.is_file() and stale not in expected:
            stale.unlink()
    return {"schema": 2, "renditions": renditions_by_format["jpeg"],
            "renditionsByFormat": {kind: renditions for kind, renditions in sorted(renditions_by_format.items())
                                   if kind != "jpeg"},
            "images": {key: images[key] for key in sorted(images)}}


def write_catalog(catalog: dict, output: pathlib.Path) -> bytes:
    raw = (json.dumps(catalog, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode()
    (output / CATALOG_NAME).write_bytes(raw)
    return raw


def load_catalog(directory: pathlib.Path) -> dict:
    """Read the catalog and verify every rendition file it pins."""
    catalog = json.loads((directory / CATALOG_NAME).read_text())
    for key, image in catalog["images"].items():
        for name in catalog["renditions"]:
            entry = image[name]
            relative = pathlib.PurePosixPath(entry["file"])
            if relative.is_absolute() or ".." in relative.parts or str(relative) != entry["file"]:
                raise ValueError(f"Unsafe illustration path: {entry['file']}")
            raw = (directory / DIRECTORY / entry["file"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry["sha256"] or len(raw) != entry["byteCount"]:
                raise ValueError(f"Illustration digest mismatch: {key} ({name})")
    return catalog


def with_media(corpus: dict, images: dict[str, dict]) -> dict:
    """A copy of `corpus` whose contributions name their pictures inside the ZIP.

    `images` is a catalog's `images`: each picture's `width`, `height` and
    `dictionary` rendition, packed below `media/`. The bank stage renders
    `illustrationMedia` (the one `illustration`) and `illustrationsMedia` (the
    listed `illustrations`, each with its `figure` number and caption).
    """
    def media(key: str) -> dict | None:
        item = images.get(key)
        if not item:
            return None
        return {"path": f"media/{item['dictionary']['file']}", "width": item["width"], "height": item["height"]}

    result = copy.deepcopy(corpus)
    for entry in result["entries"]:
        for point in entry["contributions"]:
            provenance = point.get("provenance") or {}
            single = provenance.get("illustration")
            found = media(f"{point['source']}:{single}") if isinstance(single, str) and single else None
            if found:
                provenance["illustrationMedia"] = found
            listed = []
            for number, items in figure_groups(point):
                for item in items:
                    found = media(f"{point['source']}:{item['path']}")
                    if found:
                        listed.append({**found, "figure": number, "alt": str(item.get("alt") or ""),
                                       "caption": figure_caption(number, items)})
            if listed:
                provenance["illustrationsMedia"] = listed
    return result


def require_complete(corpus: dict, catalog: dict) -> None:
    missing = sorted(set(referenced(corpus)) - set(catalog["images"]))
    if missing:
        raise ValueError(f"{len(missing)} illustrations are missing from the catalog, e.g. {missing[:3]}")


__all__ = [
    "CATALOG_NAME",
    "DIRECTORY",
    "RENDITIONS",
    "build",
    "encode",
    "PNG_RENDITIONS",
    "RENDITIONS_BY_FORMAT",
    "figure_caption",
    "figure_groups",
    "file_name",
    "illustration_key",
    "illustration_keys",
    "is_illustration_only",
    "load_catalog",
    "referenced",
    "require_complete",
    "source_format",
    "with_media",
    "write_catalog",
]
