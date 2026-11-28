Nihongo no Mori — reviewed grammar source handoff for Bee's Ultimate Grammar Dictionary

START HERE
Use N1-reviewed-grammar.jsonl, N2-reviewed-grammar.jsonl and N3-reviewed-grammar.jsonl as the import inputs. Each UTF-8 line is one complete source teaching entry: 130 N1 + 135 N2 + 110 N3 = 375 entries, containing 1,125 examples. These files contain reviewed source transcription, not untouched OCR. No generated grammar explanations, translations, semantic merges or classification targets have been added.

SOURCE AND LOCATORS
Only the grammar excerpts were transcribed: 120 N1 pages, 120 N2 pages and 107 N3 pages. Source labels and printed entry numbers are retained. Each entry has excerpt physical page, full-book physical page and observed printed page label. These are different numbering systems. Use source level + printed number + page to identify source material. Internal project IDs and local paths have been removed. The original books and extraction files are unchanged.

CONTENT
Headings, printed variants, meanings, connection rules, usage notes, examples, formation examples, comparisons, index references, explicit senses and missing-field status are retained. Empty arrays mean a field was not identified in the printed entry; do not fill them by guessing. Source levels are book labels, not independently adjudicated JLPT levels. Shared examples have not been assigned to individual senses without source evidence.

LAYOUT AND FORMULAS
JSON is the authoritative handoff format. Layout boxes are PDF points from the top-left of the page. Markup retains furigana and inferred graphical marks, including strikethrough. Internal character identifiers were converted to text_spans/base_text_spans: zero-based Unicode code-point start offsets and exclusive end offsets into the nearest block_text. The spans also quote the corresponding text. Geometry-inferred associations remain labelled as such; an unresolved span must be checked using geometry/source evidence. A struck-out suffix is not a literal part of the grammar formula. Preserve separate layout components and any linearization_status; do not flatten spatial formulas into invented rules.

REVIEW LIMITS
The extraction records report review of all 375 headings and connection fields and 14,869 OCR/native discrepancy or visibility-correction regions, with no pending transcription reviews. This does not certify independent proofreading of every page or perfect linguistic accuracy. The 22 known original-source inconsistencies remain in source-notes.json; relevant notes are also attached to affected entries. Preserve conflicting printed claims rather than silently repairing the book.

IMPORT GUIDANCE
Keep source attribution and printed sense distinctions. Treat variants as source evidence, not automatic equivalence across meanings. Inspect source-notes.json before resolving index references. Keep retained warnings visible during import review. This package omits exercises, answer keys, whole-page OCR, images, raw extraction tooling, review logs and the downstream study registry. Those are not necessary for the initial dictionary import. Request the relevant source page if a layout or ambiguity cannot be resolved from this package.

FILES
Three reviewed JSONL input files; source-notes.json; this README; manifest.json with counts and file checksums. The accompanying ZIP contains the same handoff files for convenient transfer.
