# Bee's Ultimate Grammar Dictionary

[![Discord](https://img.shields.io/discord/754001738184392704?logo=discord&label=Discord)](https://characterdictionary.tokyo/discord)

18 Grammar Dictionaries in one
<img width="849" height="361" alt="image" src="https://github.com/user-attachments/assets/06c86e75-4dd3-4a0d-8862-b3007b0c61ae" />

now has a website https://bee-san.github.io/bees-ultimate-grammar-dictionary/ 


## Install

1. Download the [dictionary ZIP](https://bee-san.github.io/bees-ultimate-grammar-dictionary/downloads/bees-ultimate-grammar-dictionary.zip)
2. In Yomitan settings, go to Dictionaries → Import
3. Select the downloaded ZIP

You can also [browse the grammar library](https://bee-san.github.io/bees-ultimate-grammar-dictionary/)
or use the [English website](https://bee-san.github.io/bees-ultimate-grammar-dictionary/en/).
Every dictionary entry links to its page, with all contributing explanations and
examples. Search by grammar, reading or meaning, and filter by JLPT level or source.
絵でわかる日本語's illustrations and DoJG's diagrams are shown on the website and in
the dictionary popup.

Japanese popup lookup covers **all 10,455 source records** across the 17 sources.
Grammar notation such as `Nらしい` is indexed under its Japanese text (`らしい`),
with kana aliases and conjugation support for known endings. Reference articles
use Japanese topic names. See [lookup coverage and examples](docs/lookup-coverage.md).

The [English Yomitan edition](https://bee-san.github.io/bees-ultimate-grammar-dictionary/downloads/bees-ultimate-grammar-dictionary-en.zip)
is separately installable. Monolingual explanations and untranslated examples are
translated by a language model and labelled as translations, each credited to the
model that made it: **Claude Haiku 5.5** for new text, **GPT-6 Luna** for text translated
before Luna was retired. Source-authored English is retained. The English website includes the original source text for reference.

Every entry opens with one short line saying when the grammar point is really
used and what nuance it carries. The lines are AI-written by **DeepSeek**
(`deepseek-v4.1-flash`) from that entry's own source excerpts, in both editions,
and are marked `AI-written by DeepSeek` so they are never mistaken for a source's
words. Entries that are not a grammar point, or whose sources support no nuance
claim, show no line.

## What's included

Every grammar point shows a compact card with progressive disclosure — click to expand per-source details, extra examples, and provenance.

### Sources

| Source | Name | Language | Description |
|--------|------|----------|-------------|
| DoJG | 日本語文法辞典 (DOJG v2) | EN | Dictionary of Japanese Grammar (Basic 2nd ed./Intermediate/Advanced) |
| HJGP | 日本語文型辞典 | JA | A Handbook of Japanese Grammar Patterns — monolingual |
| HJGP EN | 日本語文型辞典 英語版 | EN | A Handbook of Japanese Grammar Patterns — English edition |
| NINJAL | 日本語文型データベース | JA | National Institute for Japanese Language and Linguistics grammar pattern database |
| 日本語NET | JLPT文法解説まとめ | JA | JLPT grammar explanations from nihongokyoshi-net.com |
| 絵でわかる | 絵でわかる日本語 | JA | Japanese grammar explained through illustrations |
| Donna Toki | どんなときどう使う 日本語表現文型辞典 | EN/JA | "When and How to Use" expression pattern dictionary |
| 日本語教師 | 毎日のんびり日本語教師 | JA/ZH | Grammar explanations for Japanese teachers |
| Bunpro | Bunpro Grammar Reference | EN | SRS-based grammar reference |
| 文法 | 文法 | JA | Personal grammar Anki deck |
| IMABI | IMABI | EN | Comprehensive Japanese grammar lessons (modern + classical) |
| Yokubi | Yokubi | EN | The Common Grammar Guide (yoku.bi) |
| AIUEO | AIUEO JLPT Grammar | EN/JA | 761 grammar records with 3,805 bilingual examples from the AIUEO Anki deck |
| くらべてわかる | くらべてわかる日本語表現文型辞典 | JA | 363 patterns compared with similar expressions, with ○/× example pairs (Jリサーチ出版, 2008) |
| 日本語の森 | JLPT この一冊で合格する N1–N3 | JA | 375 grammar entries with 1,125 examples from 日本語の森's JLPT books |
| All About Particles | All About Particles (Naoko Chino) | EN | 69 particles with 279 senses, each with its own translated examples |
| くらべてわかる 助詞辞典 | くらべてわかる てにをは日本語助詞辞典 | JA | 112 particle & affix entries with 機能/公式 rules, ○/× contrasts and 授業用例文集 (Jリサーチ出版, 2024) |

### What makes this different from installing them separately?

- **Single lookup**: one dictionary, one card per grammar point — not 17 separate popups
- **Merged entries**: when multiple sources describe the same grammar point, their contributions are merged into one card with per-source attribution
- **Deduplication**: the keymap stage aligns entries across sources so you don't see the same point repeated
- **Progressive disclosure**: compact by default, expand any source's details on demand

## Building from source

```
python3 -m venv .venv
source .venv/bin/activate
pip install .
make
```

The default build recreates **both full 17-source editions** from the committed
corpus and English translation cache, checks their pinned asset digests, and
verifies every dictionary-to-article link. It needs no source downloads, Anki
exports, scraper access or model credentials. The ZIPs, update indexes and
`SHA256SUMS` are written to `build/site/downloads/`.

The raw 501-page IMABI acquisition is also committed under
`data/sources/imabi/`, together with its digest lock, index and coverage report.
It contains 495 lessons; six site pages are excluded. The publication snapshot
is exactly the merged corpus the source pipeline produces (see below).

IMABI lessons are also indexed by Japanese grammar forms, so looking up `は`,
`に`, `を`, `けど` or `のだ` shows the relevant IMABI articles. The committed
`website/data/imabi-lookups.json` maps **495 lessons to 1,400 Japanese lookup
terms**, using their titles, headings, constructions, readings and topic labels.
Multiple lessons keep their own titles and explanations. Original article
addresses remain available; the linked website includes every matching lesson.
This includes the restored “About” lesson under `について`, `に関して` and
`をめぐって`, plus compound constructions such as `ことにする` and `ことがある`.

### Rebuilding from the original sources

The whole dictionary can also be rebuilt from its sources with nothing but this
repository and the sources' own public downloads:

```sh
make acquire   # download the locked sources that are not committed, and verify them
make all       # extract, align, merge, build and validate
```

`make acquire` fetches DoJG v1.01, Donna Toki, 毎日のんびり日本語教師 and 絵でわかる日本語
from their pinned upstream files, HJGP from its GitHub release, Yokubi from its
pinned commit, and 絵でわかる日本語's illustrated edition from Google Drive. Every
other input is committed: IMABI's pages, NINJAL's CC BY 4.0 database,
くらべてわかる's archive, the DOJG v2 archive, 日本語の森's transcription handoff,
HJGP EN, the scraped 日本語NET banks, and the extracted
records of the three Anki decks (AIUEO, Bunpro, 文法), whose packages are no
longer available. See [SOURCES.md](SOURCES.md#rebuilding-from-this-repository).

`make verify-rebuild` does all of this in a temporary export of the committed
tree and checks that it reproduces the committed snapshot and, with a stock-zlib
Python, the release archives byte for byte. The
[Rebuild from sources](.github/workflows/rebuild.yml) workflow runs it on GitHub
for every change to the data or code, and weekly.

The pipeline stages are:

1. **extract** — read each source's locked data into normalized `GrammarPoint` records
2. **keymap** — align entries across sources (which rows are the same grammar point?)
3. **merge** — combine aligned entries into a unified dataset
4. **build** — render the Yomitan dictionary ZIP
5. **validate** — verify against Yomitan's JSON schemas

### Website and English edition

The committed publication snapshot makes both websites and dictionary downloads
reproducible without local source decks, network scraping, or model credentials:

```sh
make site
python3 -m http.server 8000 --directory build/site
```

Open `http://localhost:8000/` or `http://localhost:8000/en/`.
GitHub Actions builds this snapshot and deploys it to GitHub Pages on `main`.
See [the publishing workflow](docs/website.md) for updating the corpus and translations.

After `make acquire` and `make all`, update the publication:

```sh
make translate-english                     # only text the committed snapshot has not translated; uses claude-haiku-5-5
make publish-data REVISION=YYYY.MM.DD[.N]  # refuses missing sources or translations
make site
```

Then regenerate the release asset lock with
`python scripts/verify_release.py --write-lock` and run `make verify-release`.
Commit the snapshot, lock and release notes. The release workflow builds and
checks those exact inputs before publishing.

Translation results are cached by source-text hash under `data/translations/`,
on top of the translations the committed snapshot already ships, so a fresh
clone needs no model call unless source text changed. The original corpus stays
unchanged. A changed source text requires a fresh translation; an incomplete
English edition fails the build.

## Adding a new source

1. Place source data in `data/sources/<name>/` with a `SOURCE.lock.json`
2. Write an extractor in `src/bugd/sources/<name>.py` (see existing extractors for patterns)
3. Register it with `@register_extractor`
4. Add to `SOURCE_PRECEDENCE` in `keymap.py` and `_SOURCE_EXPLANATION_LANG` in `banks.py`
5. Run `make all`
