# Bee's Ultimate Grammar Dictionary — Source Inventory

Each edition of "Bee's Ultimate Grammar Dictionary" combines every grammar source
into one installable ZIP with unified lookup and per-source attribution. The
original and English editions are separately installable. Progressive disclosure: compact card + closed
`details` sections for the tail (readings, extra examples, provenance).

The English edition translates new text with **Claude Haiku 5.5** (`claude-haiku-5-5`),
as requested by the user once GPT-6 Luna was retired. Luna's earlier translations
are kept and stay credited to Luna. Historical
Kanban audit workers used `global.anthropic.claude-opus-5` through Bedrock; those
audit settings do not apply to the English translation build.

The usage line at the top of each entry is AI-written by **DeepSeek**
(`deepseek-v4.1-flash`) from that entry's own source excerpts, and is marked
`AI-written by DeepSeek` on the card, on the page and in each archive's
attribution. It is not a source's words and is not edited by hand: a wrong line
is asked of the model again with the problem as feedback.

## Rebuilding from this repository

A fresh clone rebuilds the whole dictionary with `make acquire && make all`.
Every input is either committed or downloaded from a live public URL pinned in
its `SOURCE.lock.json`, and every byte is checked against the lock's SHA-256.
`make verify-rebuild` (and the weekly *Rebuild from sources* workflow) proves the
result matches the committed snapshot.

| Source | A fresh clone gets it from |
|---|---|
| AIUEO, Bunpro, 文法 | Committed `extracted.json.gz`: the Anki packages were local exports and are no longer available |
| DoJG v1.01, 毎日のんびり日本語教師 | aiko-tanaka/Grammar-Dictionaries at a pinned commit (GitHub raw) |
| DOJG v2 | Committed: a local archive with no public download |
| Donna Toki | A pinned public mirror on GitHub (raw) |
| 絵でわかる日本語 | aiko-tanaka/Grammar-Dictionaries (text banks) and Salwynn's illustrated edition on Google Drive |
| HJGP | The `Nihongo-Bunkei-Jiten.zip` asset of HuangAntimony/Nihongo-Bunkei-Jiten release v0.1.0 |
| Yokubi | Morgawr/yokubi commit tarball, pinned commit |
| IMABI | Committed pages (WordPress API acquisition) |
| NINJAL | Committed (CC BY 4.0). The lock keeps NINJAL's repository URLs, which were returning 503 on 2026-11-08 |
| HJGP EN | Committed: a PyGlossary export with no public download |
| 日本語NET | Committed: a one-off scrape of a changing website |
| くらべてわかる | Committed: a local archive with no public download |
| 日本語の森 | Committed: a reviewed transcription handoff with no public download |
| All About Particles | Committed: a local archive with no public download |
| くらべてわかる 助詞辞典 | Committed: a reviewed transcription with no public download |

When a pinned download disappears, commit the locked file (it is already
verified by digest) and drop its `url`, rather than letting the rebuild break.

## Local Anki decks (no longer available; their extractions are committed)

The three packages below were local exports. They are gone, so each source
directory commits the extraction every release was built from
(`extracted.json.gz`, pinned by the lock's `extraction` entry), and `make
extract` uses it. To re-extract a source, put the package with the locked digest
back in its directory.

### 1. 文法.apkg  (`/home/skerraut/documents/文法.apkg`, 7.5 MB)
- Notetype: `文法 Cloze`
- 534 notes / 534 cards
- Fields: 文型, 意味, 接続, JLPTレベル, 備考,
  例文1..例文15 (Japanese example sentences, HTML with <strong> highlights),
  AI丁寧度 (AI politeness/register tag), AI例文1, AI英訳1, AI例文2, AI英訳2 (AI-generated examples w/ English)
- Rich human-written 意味/接続/備考 + up to 15 real example sentences per point.
- NOTE: fields prefixed `AI…` are AI-generated — flag/segregate per user policy
  (no LLM-generated content presented as authoritative dictionary fact; keep behind a labelled disclosure or drop).

### 2. Bunpro Grammar Reference.apkg  (`/home/skerraut/Documents/Bunpro Grammar Reference.apkg`, 257 MB)
- Notetype: `Bunpro Grammar Model Final V3`
- 964 notes / 964 cards  (large — media-heavy, 14,885 zip members)
- Fields: Grammar_Order, ID, Title, Meaning, JLPT, Structure, Nuance, Nuance_JP,
  Explanation, Explanation_JP, Rest_Examples_HTML, Front/Back (multiple cloze pairs),
  Add Reverse, Text, Back Extra, Occlusion, Image, Header
- Substantive EN + JP explanations, nuance, structure, many example sentences (Rest_Examples_HTML), images.
- User confirmed Bunpro is OK to use (prior session).

### Anki .apkg extraction notes
- `collection.anki21b` inside the .apkg is a **zstd-compressed** SQLite DB (new Anki export format).
  Decompress with python `zstandard` then open as sqlite3.
- New-Anki schema: notetypes in `notetypes` table, fields in `fields` table (ord/ntid),
  note field values in `notes.flds` split on `\x1f` (US, 0x1f).
- Media files are numbered members (`0`,`1`,...) mapped by the `media` JSON manifest member.

### 3. AIUEO JLPT Grammar.apkg
- Local input: `/home/bee/Downloads/AIUEO JLPT Grammar.apkg`, locked in `data/sources/aiueo/SOURCE.lock.json`.
- Notetype: `Aiueo-Grammar`.
- 3,806 notes: 3,805 sentence notes and one literal column-header note.
- Fields: GrammarPoint, JLPTLevel, Usage, Description, SentenceJP, SentenceEN, Audio.
- 761 grammar records, each with five Japanese examples and source-authored English translations.
- Identical headword, JLPT level, formation and bilingual description are grouped;
  different senses remain separate. HTML entity differences do not create duplicates.
- Description has Japanese prose and a `【Translation】` English counterpart. Both
  survive extraction and merge. Deck audio is not repackaged.

### English edition
- Monolingual source prose and examples without an authored English translation
  are translated in a separate corpus, by Claude Haiku 5.5 since 2026-11-28 and
  by GPT-6 Luna before then. Each translation keeps the model that made it.
- Translations are labelled per source and linked to the original wording on the
  English website. Existing source-authored English takes precedence.
- Translations are keyed by input text, record kind and prompt version; incomplete
  coverage prevents publication. Normal extraction/merge builds do not call models.

## Community Yomitan dictionaries (acquired or scraped)

### DoJG — 日本語文法辞典 (DOJG v2)
- Makino & Tsutsui, *A Dictionary of Basic Japanese Grammar* (2nd edition),
  *Intermediate* and *Advanced*. English, with paired Japanese/English examples.
- Since 2026.11.28 the text comes from **DOJG v2** (`data/sources/dojg/dojg_v2.zip`,
  revision `dojg-v2.0`, a local Yomitan archive received 2026-11-28 and committed):
  738 lookup rows over 634 entries, adding the rest of *Basic* 2nd edition, the
  authors' Notes, Related expressions, formation examples and page references.
- DOJG v1.01 (aiko-tanaka/Grammar-Dictionaries `dojg/`, pinned commit) built every
  release up to 2026.11.08.1 and is still read as the headword identity of the
  published alignment. 530 of its 535 rows carry v2's text under their published
  identity (`alignedAs`, `bugd.keymap.identity_hash`), mapped by the reviewed table
  `src/bugd/data/dojg_editions.json` (`scripts/map_dojg_editions.py`); the
  extractor fails if the banks drift from it. Basic たって, だい, そして, しい and
  より's space/time sense have no v2 entry and keep their v1.01 text. 216 further v2
  spellings are attach-only; 12 are skipped because the published entry already
  shows that text.
- v2's 注 boxes (12 corrections, 17 notes on dated examples, in 29 entries) were
  added by its compiler, not by Makino & Tsutsui. They follow the authors' Notes
  under their own heading saying so, and are listed in `provenance.editorialNotes`.
- The 14 figures are shown where they stood in the Notes on the website, and just
  before the Notes on cards (PNG on the website, lossless WebP on white in the
  dictionaries). They are listed in `provenance.illustrations`.
- Six English-titled entries (Relative Clause ×2, Imperative, Rhetorical Question,
  Vmasu, Vmasu as a Noun) name no Japanese form; `popup-overrides.json` gives them
  reviewed Japanese topic labels (関係節/連体修飾節, 命令形, 反語, 連用中止法/連用形,
  連用形名詞).
- Correction overlays A1 and A8 targeted v1.01 text that v2 replaced and are
  retired (`bugd.source_corrections.RETIRED`); overlays v2 makes redundant are
  superseded with v2's wording as evidence.

### HJGP — 日本語文型辞典 (monolingual)
- Source: HuangAntimony/Nihongo-Bunkei-Jiten, pinned commit `35308928ed5cffb3a8b2f2709a54b59b896748cf`
- A Handbook of Japanese Grammar Patterns — monolingual Japanese
- 1,245 Yomitan structured-content entries with rich furigana, data-role-annotated semantic blocks
- Direct Extractor (not CommunityBankExtractor) — walks the structured content JSON tree
- An entry's 基本情報 preface is parsed like its senses: patterns, explanation, examples
  and references. Up to v2026.11.28 each preface was flattened into one line of
  `meaning`, labels included, in 663 records (and was the headline of 316 cards). They
  are aligned on that published text (`alignedAs`), so re-reading them moved nothing.
- Extraction: 1,245 points, 10,697 examples (8,355 before the prefaces were parsed)

### HJGP EN — 日本語文型辞典 英語版
- Source: 日本語文型辞典 bilingual Yomitan banks (A Handbook of Japanese Grammar Patterns for Teachers and Learners)
- English edition with bilingual examples (Japanese + English translations)
- CommunityBankExtractor with line-based text parsing
- Extraction: 1,049 points, 932 with examples (all with English translations)

### NINJAL — 日本語文型データベース
- Source: NINJAL (National Institute for Japanese Language and Linguistics), version 2026.01.26,
  DOI 10.15084/0002000610, editors Prashant Pardeshi and Yuriko Sunakawa (CC BY 4.0).
- 800 sentence patterns, 958 senses, 1,988 connections and 9,552 examples, extracted directly
  from the committed official XML (`data/sources/ninjal_bunkei/nihongo_bunkei_database20260126.zip`).
- Since 2026.11.30.2, cards and website articles render the complete structured NINJAL layout
  inspired by `W1ght/ninjal-bunkei-yomitan`: furigana (`<ruby>`) across headings, explanations,
  metadata and examples; sense numbers, semantic categories (`SenceCategory`) and NINJAL
  difficulty stars (`Level` 1–5, never coerced onto JLPT); all sense fields (`Style` / 文体,
  `Usage`, `UsageNotes` / 使うときの注意, `CommonlyUsedWordsTogether` / よく一緒に使う言葉,
  `Orthography` / 表記, `AlternativeForm` / 別の形, `SimilarExpressions` / 似ている表現,
  `ContrastingExpression` / 対比表現); and per-connection (`接続型`) examples with
  `SceneDescription` and `ExampleNote`. The two upstream `</s/>` typos and the malformed title
  for `〜と言っても過言ではない` are repaired in the structured layout while preserving every
  published flat field and keymap identity. The single entry-level `Category` placeholder
  (`分類未定` on `〜といったら`) is recorded in provenance and omitted from display.
- Monolingual Japanese; prose fields (`SenceCategory`, `Style`, `Usage`, `UsageNotes`,
  `ConnectionType`, `SceneDescription`, `ExampleNote`) and all 9,552 examples are translated
  in the English edition while keeping Japanese lexical cross-references and furigana intact.

### 日本語NET — JLPT文法解説まとめ
- Source: scraped from nihongokyoshi-net.com (replaces aiko-tanaka/Grammar-Dictionaries `nihongo_kyoushi/` May 2022 data)
- JLPT grammar explanations with meaning, structure, examples, English translations
- Split one bank per JLPT level (N1–N5)

### 絵でわかる日本語
- Source: aiko-tanaka/Grammar-Dictionaries, `edewakaru/` (text banks v1.03), plus
  Salwynn's illustrated edition `edewakaru_v6 2024-11-30` (listed in
  MarvNC/yomitan-dictionaries), which adds each post's illustration
- Grammar explained through illustrations, Japanese
- Each post's illustration is shown on its website article (the original JPEG)
  and in its popup section (AVIF, quality 40). v6 repeats the v1.03 text; its
  自動詞・他動詞 posts are pictures without text and appear as picture-only entries
- Since 2026.11.30.1, 253 posts the section parser lost text from are read again from
  the producer's own line breaks (`parse_post`): 147 had no text at all, and 106 had
  lost examples, sections or cautions. Extraction compares every re-read post with
  its source line by line and fails if a line is still missing. The other 1,148
  records are extracted exactly as before, and reviewed corrections still apply.
- Re-read posts keep their published place (`alignedAs`). 15 that had collapsed into
  another post of the same headword, because neither had any text, are separate
  senses on the same pages again (だいたい has three).

### Donna Toki — どんなときどう使う 日本語表現文型辞典
- Source: donna_v1.04 Yomitan banks
- "When and How to Use" expression pattern dictionary, English/Japanese

### 毎日のんびり日本語教師 (Nihongo no Sensei)
- Source: aiko-tanaka/Grammar-Dictionaries, `nihongo_no_sensei/`
- Grammar explanations for Japanese teachers, Japanese/Chinese

### Yokubi
- Source: Morgawr/yokubi mdBook markdown
- The Common Grammar Guide (yoku.bi), English

### IMABI
- Source: imabi.org lesson pages
- Comprehensive Japanese grammar lessons (modern + classical), English

### くらべてわかる日本語表現文型辞典 (Kurabete)
- Source: local Yomitan archive `くらべてわかる日本語表現文型辞典-yomitan.zip`, revision
  `2026.10.20.2`, locked as `data/sources/kurabete/kurabete.zip`. Book: 大阪ＹＷＣＡ専門学校／
  岡本牧子・氏原庸子, Jリサーチ出版 2008; MDX by woodcube. The producer checked all 363 patterns
  against page images of the book. Non-commercial learning use only.
- 363 patterns under 1,070 lookup rows (one point per pattern; the other spellings are
  variants). Senses (意味), examples (例文), cautions (注意) and contrasts with similar
  patterns (対比, with ○/× sentences) are kept in full; diagram images are not packaged
  and their paths are recorded in provenance. Japanese.
- Attach-only in the keymap (`bugd.keymap.ATTACH_ONLY_SOURCES`): it joins a point only
  where the existing alignment is unambiguous, and never changes existing points.

### 日本語の森 JLPT この一冊で合格する (Nihongo no Mori)
- Books: 『JLPT N1 この一冊で合格する』, 『JLPT N2 この1冊で合格する』 and 『JLPT N3
  この一冊で合格する』, 日本語の森 (https://nihongonomori.com/). Grammar chapters only.
- Input: a reviewed transcription handoff exported 2026-11-17 and received
  2026-11-28, committed in `data/sources/nihongo_no_mori/` and locked by digest:
  `N1/N2/N3-reviewed-grammar.jsonl`, `source-notes.json`, its `manifest.json` and
  `README.txt`. The page images (PDFs) are not committed.
- 375 printed entries (N1 130, N2 135, N3 110) with 1,125 examples, one point per
  entry (`source_id` = book level + printed number, e.g. `N3-01`). Meanings keep
  the printed sense distinctions; connection rules and formation examples form the
  structure, with struck-out characters as `<s>…</s>` (not literal parts of the
  formula). Example furigana come from the book's ruby; highlights from its
  emphasis. Page locators stay in provenance. Where the book's readings over
  neighbouring words merged into one box (ゆかいきわ over 愉快極), the reading is
  divided per kanji and per word the books read whole elsewhere (今日/きょう) when
  exactly one division fits; a box that also covers a number or Latin letter
  (10日間/とおかかん) gets no furigana rather than a wrong one.
- JLPT is the book's own level label, not an independent adjudication.
- The 22 original-source inconsistencies in `source-notes.json` (index number and
  page conflicts) are shown on the affected cards as transcription notes, not
  silently resolved. Japanese; translated in the English edition.
- Attach-only and publication-neutral in the keymap
  (`bugd.keymap.ATTACH_ONLY_ORDER`, `PUBLICATION_NEUTRAL_SOURCES`): it attaches
  after くらべてわかる, never moves an existing point, and may add lookup forms and
  redirect targets but never changes ones an earlier release published.

### All About Particles (Naoko Chino)
- Book: Naoko Chino, *All About Particles: A Handbook of Japanese Function Words*. English,
  with a translation for every example.
- Input: local Yomitan archive `All About Particles.zip`, revision `2026-01-09`, received
  2026-11-30 and committed as `data/sources/all_about_particles/all_about_particles.zip`.
- 69 numbered particles (the last 16 sentence-ending) with 279 senses and 634 examples,
  under 87 forms. The archive's index row (`!parti`) is not an entry; it supplies each
  particle's number and name, which head its section, because the book's notes refer to
  other particles by number ("#17, I-5"). The index and those references agree that
  だの is #45 and なり #46; the archive files them the other way round.
- Each sense keeps its own examples and notes in the book's order inside `explanation`:
  the notes refer to neighbouring examples, so the examples are not lifted into the
  `examples` list. Cards fold each sense's examples; articles show them open.
- Attach-only and publication-neutral, after 日本語の森. 27 particles join an existing
  point and 42 are separate senses on existing pages. Reviewed popup aliases cover the
  book's other forms; なぞ, なんぞ, ばかし, ばっかし, よりか and ねぇ are new headwords.

### くらべてわかる てにをは日本語助詞辞典 (Kurabete Joshi)
- Book: 佐伯玲子・影島充紀・井関幸・清島千春・氏原庸子,
  『くらべてわかる てにをは日本語助詞辞典』, Jリサーチ出版 (2024). Non-commercial learning use only.
- Input: a reviewed transcription of the book's 230 content pages (71 numbered TOC sections
  across 7 particle/affix groups plus 6 `授業用例文集` classroom-example collections), locked by
  digest in `data/sources/kurabete_joshi/` (`entries.jsonl` and `class-examples.jsonl`). The
  EPUB page images are not committed.
- 112 substantive entries (62 particles in Groups 1–5, 48 compound particles in Group 6 — the
  3 printed cross-reference-only stubs `67-1 〜ても`, `67-2 〜でも`, `67-4 〜のも` are skipped —
  and 2 affix pairs in Group 7) with 330 functions (`機能`), 496 rules (`公式`, with `○`/`×`
  judged pairs), 899 basic examples and 973 classroom examples (`授業用例文集`). Group 6 entries
  retain their `成分` breakdowns; `[接続]` formulas preserve struck-out characters as `<s>…</s>`.
  Japanese; translated in the English edition (with `○`/`×` judged Japanese sentences retained
  beside their English translations).
- Attach-only and publication-neutral, after All About Particles: 21 entries join an existing
  point, 70 are separate senses on existing pages, and 21 create new points (adding 15 compound-
  particle headwords: かと, かなあ, かね, かねえ, にさえ, にしか, にすら, にのみ, にばかり, ねえ,
  のね, のも, へと, よりは, をも). No published headword, URL or redirect changed.

## Attribution
- Preserve per-source label on every merged entry: a statement is never detached
  from the source that made it.

## Reference data (validation gates, not dictionary content)

### KANJIDIC2 — per-kanji reading gate
- Source: KANJIDIC2, Electronic Dictionary Research and Development Group (EDRDG),
  licence CC BY-SA 4.0. https://www.edrdg.org/wiki/index.php/KANJIDIC_Project
- Used only by the reading gate (`src/bugd/readings.py`) to check that a
  contribution's `reading` is a structurally possible kana rendering of its own
  written form. It is NOT dictionary content and ships as a distilled asset, not
  the full XML.
- Distilled asset: `src/bugd/data/kanji_readings.json` (on/kun/nanori readings
  only, hiragana; 13,108 kanji). Its `_provenance` block pins the upstream XML.gz
  `sha256` and `databaseVersion`; the asset is byte-reproducible from that pinned
  source via `python scripts/distil_kanjidic.py <kanjidic2.xml.gz> src/bugd/data/kanji_readings.json`
  (stdlib-only, no third-party dependency).
- Pinned upstream: kanjidic2.xml.gz, sha256
  `dccb9cf78b3a56d139350939cec2afe4efd866eff213f9be8cd0dd5cbdcfead6`,
  database version `2026-251`.

### Headword readings — JMdict, SudachiDict, Jiten
- `website/data/headword-readings.json` gives a kana reading to each kanji
  headword that no source spells exactly. Popups print it as furigana and find
  the headword by it.
- Built by `scripts/resolve_headword_readings.py --jmdict JMdict_e.gz`, an
  acquisition step; normal builds only read the committed catalog. Each record
  keeps its evidence and the basis of its decision.
- Evidence, in order of trust: a reading the source prints beside the headword;
  JMdict's reading of the whole headword, chosen by the headword's own example
  sentences when JMdict lists several; agreement of Sudachi, Jiten and
  JMdict-per-token readings; then reviewed decisions in the script's `REVIEWED`.
- JMdict: Electronic Dictionary Research and Development Group, CC BY-SA 4.0,
  https://www.edrdg.org/jmdict/j_jmdict.html. Pinned `JMdict_e.gz` sha256
  `a84c95984295173c4a6dff2d37c16697aa7b42b469146bb0a55578d940076c5f`, created
  2026-10-07.
- SudachiPy 0.6.10 with SudachiDict-full 20260116 (Apache-2.0, Works Applications).
- Jiten (https://jiten.moe, Apache-2.0) `/api/vocabulary/parse` and word
  furigana; the responses used are committed in `data/readings/jiten-responses.json`.
- Every reading still passes the exact-spelling gate in `src/bugd/readings.py`.

### Reading corrections (UGD-11c-B)
- `data/corrections/readings.json` is an evidence-backed overlay correcting nine
  upstream publisher readings that are impossible/wrong for their written form.
  Applied deterministically at merge (contribution level, keymap-preserving),
  fail-closed if any correction matches no row. Each entry cites its evidence;
  none is invented. See the file's `_meta` block.
