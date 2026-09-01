# Extraction team

Owns everything between "a raw document in `Ashen_Era_Archive/`" and "a `Fact`
written to `data/facts/`". This is the ingestion, OCR, and prose-extraction
side of Delphi (see root `Architecture.md` §3.1/§3.3 — this module *is* the
Scan Reader, the deterministic claim extractor, and the AI reading
assistant).

**Revised 2026-08-31**, ported from a sister prototype measured against this
same corpus (see root `docs/decisions.md` ADR-017): most of what this module
does needs no AI at all. python-docx/pdfplumber read `.docx`/`.pdf` text
layers directly, and a deterministic regex-based extractor finds contested
dated-attribute claims in prose with no model call. A model is used for OCR
(the 17 scanned documents) and, since ADR-026, for the AI reading assistant
(`src/extractor/prose.py`) — see "What this owns" below for how that stays
bounded rather than a blind read of the whole archive.

## What this owns

- **`src/parsers/`** — document discovery, collection-dependent
  deduplication, corpus integrity verification, and the ingestion pipeline
  that turns raw files into `EvidenceUnit`s (text plus provenance). Ported
  from the sister prototype's `src/ingest/`.
- **`src/ocr/`** — turns a scanned document into plain text via Gemini
  vision (`shared/clients/gemini.py`), cached so a re-run costs no quota.
- **`src/extractor/claims.py`** — the deterministic dated-attribute claim
  extractor (founding/forging-year disputes): subject-anchored, strips
  Markdown emphasis before matching (every competing value in the corpus is
  wrapped in `**...**` and every authoritative one is bare — an extractor
  that skips this finds zero conflicts and reports full confidence, the
  worst failure this layer can have), and resolves anaphoric subjects
  ("Its forged year is 360 AS") only against a *known* entity via
  `shared/entities.canonical_key` — never the filename subject or the
  nearest capitalised phrase, both of which were tried and both filed a
  real claim against the wrong entity (`docs/failures.md` F-009).
- **`src/extractor/prose.py` + `run_extraction.py`** — the AI reading
  assistant (ADR-026): a deterministic prefilter (a paragraph is a
  candidate only once it names 2+ known graph entities, via the matcher
  `shared/entities.find_known_mentions`) narrows the whole non-wiki corpus
  down to a small candidate set before any model call, batched one call
  per document via OpenRouter (never Gemini — AGENT.md's corrected
  environment notes). The model is bounded to the closed
  117-entity/15-relation vocabulary and never trusted past an exact match;
  every fact's `source_excerpt` is mechanically checked to actually appear
  in its paragraph. Runs once, ahead of time
  (`python -m extraction.src.extractor.run_extraction`), never live.

## What this does NOT own

- Reading `Ashen_Era_Archive/` is fine. **Writing, renaming, or converting a
  file in it, in place, is never fine** — see root `AGENT.md`. Any converted
  text (OCR output, parsed prose) is an in-memory or `data/`-written artifact,
  never saved back next to the source.
- Anything about the graph store, wiki-table parsing, traversal, or the
  same-tier relational conflict check (`graph/src/trust/conflicts.py`) — that's
  `graph/`'s job. This module's job ends the moment a `Fact` is written to
  disk (or, for wiki pages, the graph team reads the archive directly — see
  `shared/fact_schema.md`).
- Changing `shared/fact_schema.py`, `shared/entities.py`, or `shared/text.py`
  alone — those are joint decisions with the graph team (see each file's own
  header/docstring for why they're shared).

## What this does NOT own yet

- A literal-attribute slot for `claims.py`'s founded/forged year output.
  `data/facts/` can carry a literal `Fact`, but the graph's `Edge` model is
  entity-to-entity only, so nothing currently wires these into the graph —
  explicitly deferred, see `docs/decisions.md` ADR-026.

## Input / output contract

- **Input:** files under `Ashen_Era_Archive/{chronicles,codex,ephemera}/`
  (read-only).
- **Output:** one JSONL file per source document under `data/facts/`, each
  line a `Fact` per `shared/fact_schema.md`. Naming convention:
  `data/facts/<archive-folder>__<source-filename-without-ext>.jsonl`.

## Running independently

```
pip install -r extraction/requirements.txt
pytest extraction/tests/
```

Reproduce the real numbers against `Ashen_Era_Archive/`:

```
python -m extraction.src.parsers.integrity   # corpus matches config/corpus_manifest.sha256?
python -m extraction.src.parsers.pipeline    # 317 canonical documents, ~30.5k evidence units
```

Validate output against the shared contract without touching the graph team's
code at all:

```python
from shared.fact_schema import read_facts
facts = list(read_facts("data/facts/whatever_you_just_produced.jsonl"))
```

`data/samples/` has a hand-verified example — including the one measured
same-tier conflict, recorded as a genuine `assertion: "denies"` row rather
than silently dropped (see `docs/failures.md` F-021 for why that distinction
is in the fixture on purpose).
