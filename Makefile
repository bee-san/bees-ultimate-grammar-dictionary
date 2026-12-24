# Bee's Ultimate Grammar Dictionary — build pipeline
#
# Stages, each reading only the previous stage's on-disk artifact:
#   extract  -> data/extracted/<source>.json
#   keymap   -> data/merge/keymap.json + AMBIGUITY.md
#   merge    -> data/merge/unified.jsonl (+ unified.stats.json)
#               and data/merged/corpus.json (bank-generator input)
#   build    -> build/bees-ultimate-grammar-dictionary.zip
#   validate -> pinned official Yomitan schema validation (python + node)

# Prefer the project venv over whatever `python3` happens to resolve to. A bare
# `python3` can be an unrelated interpreter on PATH (here: the agent runner's own
# venv), which lacks `zstandard` and fails `extract` on the Anki-backed sources
# while the pure-Python schema fallback silently makes `build` ~7x slower.
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

# Resolve node through the shell rather than letting make exec a bare `node`.
# make short-circuits single-word recipes to a direct exec and uses its own PATH
# walk, which on this host hits an empty `/usr/bin/node` DIRECTORY that shadows
# the real interpreter and fails with "Permission denied".
NODE ?= $(shell command -v node 2>/dev/null || echo node)

PYTHONPATH := src
export PYTHONPATH

# Reproducible builds: fixed hash seed, UTC, C locale.
export PYTHONHASHSEED := 0
export TZ := UTC
export LC_ALL := C.UTF-8
export SOURCE_DATE_EPOCH := 0

ZIP := build/bees-ultimate-grammar-dictionary.zip

# The default builds both complete editions from committed publication inputs.
# `all` remains the original-source extraction and merge pipeline.
.DEFAULT_GOAL := release

# Each stage reads the previous stage's files, so `make -j` must not run them
# side by side: `make -j acquire all` would merge a half-written extraction.
.NOTPARALLEL:

.PHONY: all personal release verify-release verify-rebuild verify-popup acquire extract keymap merge build site translate-english usage-notes publish-data validate validate-node audit-packaged \
        audit-attribution test scan-polarity clean help

help:
	@printf 'targets: release (default, offline snapshot) verify-release verify-rebuild acquire extract keymap merge build validate validate-node audit-packaged test scan-polarity all clean\n'

# Download every locked source input this checkout lacks, from its pinned URL,
# and verify it. Inputs with no live download are committed (see SOURCES.md).
acquire:
	$(PY) scripts/acquire_sources.py

extract:
	$(PY) -m bugd.cli extract

# Cross-source canonical keymap (data/merge/keymap.json). Consumed by `merge`.
keymap:
	$(PY) scripts/build_keymap.py
	$(PY) scripts/audit_keymap.py
	$(PY) scripts/render_ambiguity_report.py

# Unified dataset (data/merge/unified.jsonl + unified.stats.json) and its
# projection onto the bank generator's input (data/merged/corpus.json). The audit
# runs as part of the target: it re-derives conservation, findability and
# ordering from the emitted artifact, so a merge that lost rows cannot pass.
merge:
	$(PY) -m bugd.cli merge
	$(PY) scripts/audit_unified.py
	$(PY) scripts/audit_readings.py
	$(PY) scripts/resolve_reading_disagreements.py

build:
	$(PY) -m bugd.cli build

# Translation is explicit and resumable; normal dictionary builds stay offline.
translate-english:
	$(PY) scripts/translate_english.py --corpus data/merged/corpus.json

# Usage lines are written by DeepSeek and cached locally; builds stay offline.
usage-notes:
	$(PY) scripts/generate_usage_notes.py

# `make publish-data REVISION=YYYY.MM.DD[.N]` starts a new revision; without
# REVISION the snapshot keeps its current one.
publish-data:
	$(PY) scripts/publish_snapshot.py $(if $(REVISION),--revision $(REVISION))

site:
	$(PY) scripts/build_site.py --snapshot website/data

release: site
	mkdir -p dist
	cp build/site/downloads/index.json dist/index.json
	$(PY) scripts/verify_release.py

verify-release:
	$(PY) scripts/verify_release.py

# Rebuild the dictionary from nothing but the committed tree and live source
# downloads, in a temporary export, and check it reproduces the committed
# snapshot and release lock.
verify-rebuild:
	$(PY) scripts/verify_rebuild.py

# Uses the committed upstream Yomitan engine, with no npm or network access.
verify-popup:
	$(PY) scripts/verify_popup.py

validate:
	$(PY) -m bugd.cli validate

# Packaged-bytes audits. `validate` proves the archive matches Yomitan's pinned
# schemas; these prove it carries the WORK -- per-source attribution, working
# redirects, and each source's own JLPT level on the 158 entries whose sources
# disagree. A gate that is never run is not a gate, so both are targets.
# Deterministic attribution regressions (UGD-11d). Both read the merged artifact,
# take ~2s, and need no LLM or network, so any future merge change has to pass them:
#   coherence  - every claim a contribution makes fits inside ONE source row, so no
#                card can present a blend of two records as one source's statement.
#   precision  - the claim handle names a unique row. Run with --handle rowUid: the
#                acceptance gate is collidingClaimIds == 0. `--handle sourceId` is
#                the control and still reports the filed 289, since source_id is
#                deliberately still the producer's non-unique headword.
# UGD-11d's LLM passes (build_dossiers/llm_audit/adjudicate/synthesize/...) are
# audit tooling, not build steps, and are deliberately NOT wired in here.
audit-attribution:
	$(PY) scripts/audit/attribution_coherence.py
	$(PY) scripts/audit/attribution_precision.py data/merge/unified.jsonl data/merge/attribution_precision.json --handle rowUid

audit-packaged:
	$(PY) scripts/audit_packaged_merge.py
	$(PY) scripts/audit_packaged_jlpt.py

# Independent Node/ajv cross-check of the same artifact against the same pinned
# schemas. Requires `npm install`.
validate-node:
	$(NODE) scripts/validate_yomitan.mjs $(ZIP)

test:
	$(PY) -m pytest -q

# Corpus scan for the UGD-11c-A polarity-flipped-headword property: after
# extraction, no 〜ある headword may contradict its own (negative) reading.
# Reads data/extracted, so run `make extract` first.
scan-polarity:
	$(PY) scripts/scan_polarity_flips.py

# The whole dictionary, from every source `data/sources/` actually holds.
# Extraction skips (with a reason) any source whose locked bytes are not
# acquired, so this target works on a partial checkout too -- it just builds a
# smaller dictionary.
all: extract keymap merge build validate

# `all` under the name that says what it is. The dictionary is built for the
# person running the build, out of the sources that person has.
personal: all

clean:
	rm -rf build dist data/extracted data/merged
