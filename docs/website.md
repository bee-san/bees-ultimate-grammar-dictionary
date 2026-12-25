# Grammar library and English edition

The website and Yomitan dictionaries share stable, SHA-256-derived addresses for
each written lookup form. Pages contain the full corpus, including all senses and
examples; the popup's four-sense and six-example display budgets do not apply.
English pages use the same addresses under `/en/`. Each English dictionary card
links to its English page. The original edition links to the original page.

The site is static HTML/CSS/JavaScript. Entry explanations work without JavaScript;
the library search loads a compact index and supports meaning, reading, JLPT and
source filters. All paths work beneath the repository's GitHub Pages prefix.

## Build a published snapshot

```sh
python3 -m pip install .
make site
python3 -m http.server 8000 --directory build/site
```

`website/data/manifest.json` pins the compressed corpus, translation cache,
DeepSeek usage lines and IMABI lookup catalog by
SHA-256 and byte count. `scripts/build_site.py` checks those digests, refuses an
empty corpus or incomplete translation cache, generates both sites, and builds
and schema-validates both downloadable Yomitan ZIPs. Source content is attributed
on every page and retains its original licensing.

The Pages workflow builds from this snapshot rather than scraping or invoking a
model in CI. Enable GitHub Pages with **GitHub Actions** as its source. Pushes to
`main` deploy automatically; pull requests build without deploying.

## Refresh content

1. Run `make acquire`. It downloads every source input pinned by
   `data/sources/*/SOURCE.lock.json` that is not committed, from the URL its lock
   records, and verifies its digest (see `SOURCES.md`, "Rebuilding from this
   repository"). The three Anki packages are no longer available, so extraction
   copies their committed `extracted.json.gz`. To re-extract one, put the
   package with the locked digest in its source directory.
2. Run `make all` to extract, align, merge and validate the complete corpus.
3. Run `make translate-english`. This calls the authenticated `claude` CLI in
   print mode with `--model claude-haiku-5-5`, no tools, no settings and no MCP
   servers. No API key is stored in the repository. Jobs receive only translation
   input, use a JSON output schema, and validate every returned record id, a copy
   of the start of that record's text (so an answer cannot be filed under its
   neighbour), and the answering model before caching the result. Re-running resumes by content hash, and
   text the committed snapshot already translates is never sent again.
4. Run `make publish-data REVISION=YYYY.MM.DD[.N]` to update the compressed
   publication snapshot. It requires every registered source, every requested
   English translation and a usage line (or a recorded skip) for every entry.
5. Run `make site`, inspect both editions in a browser, then commit the changed
   snapshot, manifests and code. The next Pages deployment rebuilds them.

The generated output lives under `build/site/`. Dictionary downloads and their
SHA-256 checksums are in `build/site/downloads/`. The English archive has its own
dictionary title and update index, so the two editions can be installed together.

## Usage lines

`scripts/generate_usage_notes.py` asks DeepSeek (`deepseek-v4.1-flash`, OpenAI
chat completions at `https://inference.compute.cheap/v1`) for one plain English
line per dictionary entry, at most 120 characters, saying when the point is
really used and what nuance it carries. The model sees only that entry's own
source excerpts (headword, reading, meanings, formation and trimmed explanations
and examples), and may answer that the entry is not a grammar point or that its
sources support no nuance claim; those are stored as skipped with the reason and
show no line. Answers are checked (id and headword echoed, one English line,
length, no HTML or markdown) and asked again with the failure as feedback.
`make usage-notes` resumes by entry identity, input hash and prompt version from
`data/usage-notes/usage.json`; the key is read from `COMPUTE_CHEAP_API_KEY` (or
`--env-file`) and never stored. Builds stay offline.

An alias or redirect entry has no source text of its own, so it is never sent
to the model: it inherits the line (or the skip reason) of the entry its
headword points to, copied from the stored notes and marked `inherited` with
the target's identity in `inheritedFrom`. Only illustration-only rows, which
have neither source text nor a target, stay without a line
(`no-source-text`). `--publish website/data/usage-notes.json.gz` writes the
publication file: the model, the prompt version and one record per entry
(`ok` with its line, `inherited` with its line and source, or `skipped` with
its reason), sorted and gzipped with a fixed mtime and OS byte so the same notes
always produce the same bytes and digest on any Python or zlib. It refuses to write while any entry is
still an error. `--reask file.json` (an object of entry identity to problem
text) drops those stored answers and asks DeepSeek again with the problem as
feedback, so a weak line is rewritten by the model, never by hand.

`make publish-data` pins that file in `manifest.json` and re-emits it, so a
fresh clone with no local cache reproduces the same bytes. `scripts/build_site.py`
checks the digest (a notes file that does not match fails the build) and copies
each line onto its entry as `usageLine`, keyed by entry identity, which is built
from the headword and its source rows and so survives translation. The line is
the first element of the card, above the compact block, in both dictionaries,
and sits under the heading of the matching article on both websites. It is
labelled `AI-written by DeepSeek` in the card, on the page and in the archive's
attribution; an entry the model skipped renders nothing at all. `usage-notes.json.gz`
is not part of `corpus.json.gz`: the corpus stays exactly what the sources
produce, and the lines are attached at build time.

## Illustrations

絵でわかる日本語's illustrations come from Salwynn's illustrated edition
(`data/sources/edewakaru/edewakaru_v6.zip`, locked by digest). Its text repeats
the v1.03 banks, so the v1.03 rows keep their identities and gain the picture of
the post with the same text. v6 rows that re-file a v1.03 post under another
headword are skipped. The rest, the 自動詞・他動詞 posts that are pictures without
text, are attach-only: they join the finished alignment and never move an
existing contribution, headword or redirect.

DOJG v2's 14 figures (line diagrams, PNG) come from its locked archive in the same way.

`make publish-data` writes two renditions of every referenced picture into
`website/data/illustrations/`: the producer's file, unchanged, for the website,
and a smaller one for the dictionaries: AVIF at quality 40 for JPEG
illustrations, lossless WebP on white for the transparent PNG diagrams
(`bugd.illustrations.RENDITIONS`).
`illustrations.json` pins each file and the manifest pins the catalog. Unchanged
pictures are not re-encoded. The Pages build verifies those bytes, shows the
website rendition on each article page and packs the other into both
dictionaries under `media/`. A card declares each picture at its native size; Yomitan scales it
down to the popup's width. Release verification checks every published and
packed picture against the catalog and every card's picture path.

## Translation policy

Source-authored English is used whenever supplied. Mono Japanese/Chinese prose
and missing example translations are translated faithfully with Claude Haiku 5.5.
GPT-6 Luna made the translations up to v2026.11.08.1 and has been retired; they
are kept, and every translation stays credited to the model that made it. The
cache's `model` names the model of every translation its `models` map does not
list, and cards, pages and the English index credit exactly the models used.
A text the model returns unchanged (a formula, an English sentence) is not
labelled or credited as a translation. A translation must keep every HTML
element tag of its source (`<s>` marks struck-out characters): the English
build refuses one that does not, and `make translate-english` redoes it.
Grammar forms, construction formulas, omissions, negation and register are
preserved. AI-generated example channels from the original sources remain
separate. Translation provenance is stored beside each transformed contribution;
the source corpus is not overwritten. English pages include expandable original
definitions, and Japanese example sentences remain visible with their readings.

Coverage and schema checks establish completeness and structure, not a human
review of every translated sentence. Readers can compare the original wording
through each page's disclosure or switch to the original edition.

## Reproducible releases

`make` (or `make release`) builds both full editions from the committed snapshot
and verifies the release. `website/data/release.json` pins the exact archive and
index bytes. Verification also reads every committed IMABI file through its
digest lock, accounts for every lesson, checks all 17 sources, validates both
archives against the pinned Yomitan schemas, and checks every article link and
heading in both editions.

Verification checks every source record's Japanese lookup terms for a rendered
source disclosure in each actual ZIP and its complete record on the full
article. It also preserves all 6,408 previously published written headwords,
including the Japanese aliases introduced by the previous IMABI release.

### IMABI lookup indexing

The older corpus used English lesson titles as IMABI headwords. The committed
`imabi-lookups.json` indexes all 495 lessons under 1,400 Japanese forms and topic
labels, using titles, section headings, constructions and readings. Forms in examples
are not harvested indiscriminately. Optional forms and combined headings are
expanded explicitly in the catalog, with evidence retained for review.

`bugd.imabi_lookup.apply_lookups` adds the lesson contributions after cross-source
alignment. A link means that the article discusses a form; it does not assert
that all forms in the article are equivalent. It keeps each lesson's full text,
identity and attribution, and retains every original entry and article URL.
The same projection runs for acquired-source and snapshot builds. Applying it
twice has no effect. The base compressed corpus and translation cache remain
unchanged. The manifest explicitly restores lesson 535 ("About") from the locked
raw source before indexing, preserving every existing source-record identity.
Its 38 examples already have source-authored English translations.

Multiple IMABI articles are labelled by lesson title. The popup shows up to four
lessons and notes when more are available; the linked article includes them all.
Broad lessons about pronunciation, writing or vocabulary use Japanese topic
labels, so they can be found without knowing an English lesson title.

### All-source popup indexing

`bugd.popup_lookup` adds literal lookup aliases after source alignment. It removes
placeholder and sense notation, expands alternatives and optional particles,
and uses the longest literal component of discontinuous patterns. It never
joins words across a wildcard. Strict whole-spelling checks prevent malformed
source readings from becoming aliases.

`popup-overrides.json` holds reviewed row-specific constructions for ambiguous
titles. Source IDs, meanings and structures guard the evidence against drift.
Publication fails if a source record has no Japanese form. Partial acquisition
builds retain new, unreviewed source records for subsequent catalog review.
Known literal endings receive conservative Yomitan conjugation classes.

### Patterns explained inside a broader entry

Some sources explain a pattern only as one section of a broader entry: both HJGP
editions explain NがNだけに as the third section of が. The keymap files a source
row under one point, so readers who look the pattern up would not find it. Two
steps put such a pattern under its own headword:

1. A record that is only about the pattern but was filed under a piece of its
   heading is moved by a `RestoreHeading` correction in
   `bugd.source_corrections`. どんなとき and 毎日のんびり日本語教師 print `が～だけに`;
   their banks cut it into `が` and `だけに`.
2. `data/corrections/pattern_entries.json` (`bugd.pattern_entries`, applied by
   `make merge`) adds word-for-word excerpts of the broader records, which stay
   complete where they are; a "See also" pointer on the entries readers try
   first; and redirects from other notations and from the fixed forms the sources
   write, such as `場所が場所だけに`.

Popups match literal text, so hovering finds the pattern only with a noun listed
there. With any other noun, hovering だけに shows the explanations and the pointer.
An excerpt, form or pointer that no longer matches its record fails the merge.

See [coverage and hover examples](lookup-coverage.md). Run
`PYTHONPATH=src python scripts/audit_popup_coverage.py` for current per-source
counts, and `make verify-popup` with Node.js 24 for sentence/cursor tests against
both ZIPs using the committed, digest-pinned upstream Yomitan engine.

To edit the catalog, review the corresponding locked `pages/<id>.json`, keep its
exact title and heading evidence, then update the catalog digest and effective
entry count in `manifest.json`. Extraction fails if the evidence no longer
matches the acquired page. Use a new revision and regenerate the release lock
with the publication commands below.

The IMABI raw pages are an independently locked acquisition. The publication
snapshot is exactly what the source pipeline produces from the locked inputs:
`make verify-rebuild` exports the committed tree, acquires and rebuilds
everything, and compares the result with the committed snapshot (gzip files by
content) and, under stock zlib, with the release lock. The *Rebuild from
sources* workflow runs it for every change to data or code, and weekly to catch
an upstream download that disappears. Releases still build from the snapshot,
so they never depend on an upstream website being up.

When updating the publication, publish the snapshot under a new revision, run
`make site`, copy `build/site/downloads/index.json` to `dist/index.json`, then run
`PYTHONPATH=src python scripts/verify_release.py --write-lock`. Write the lock with a
Python linked against stock zlib (the CI runner's), for example `uv venv -p 3.12`:
zlib-ng, as on CachyOS, compresses the same content into different ZIP bytes and
the release workflow then fails on the digest check. Review the
output, run `make verify-release` and `make verify-popup`, and commit all changed inputs with notes at
`docs/releases/v<revision>.md`. A push of the revised snapshot to `main` triggers
the release workflow, which builds and verifies before uploading both ZIPs,
both indexes and `SHA256SUMS`. A workflow dispatch can retry a failed release:
`gh workflow run release.yml --ref main` (the workflow also runs on any push to
`main` that changes `website/data/manifest.json` or `.github/workflows/release.yml`).
