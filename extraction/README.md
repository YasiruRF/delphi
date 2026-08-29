# Extraction team

Owns everything between "a raw document in `Ashen_Era_Archive/`" and "a `Fact`
written to `data/facts/`". This is the OCR + prose-extraction side of Delphi
(see root `Architecture.md` §3.3/§4.3 — this module *is* the Scan Reader,
Reading Assistant, and Gap Filler components described there).

## What this owns

- **`src/ocr/`** — turns a scanned document (`*.scan.pdf` in `ephemera/`) into
  plain text.
- **`src/parsers/`** — turns a `.pdf`/`.docx` into plain text (non-scanned
  documents already have a text layer; no OCR needed for these).
- **`src/extractor/`** — the AI reading assistant: given plain text and the
  source file it came from, finds relationship statements in it and emits
  `Fact` objects (see `shared/fact_schema.md`).

## What this does NOT own

- Reading `Ashen_Era_Archive/` is fine. **Writing, renaming, or converting a
  file in it, in place, is never fine** — see root `AGENT.md`. Any converted
  text (OCR output, parsed prose) is an in-memory or `data/`-written artifact,
  never saved back next to the source.
- Anything about the graph database, embeddings, entity resolution across
  documents, or query answering — that's `graph/`'s job. This module's job
  ends the moment a `Fact` is written to disk.
- Changing `shared/fact_schema.py` alone — that's a joint decision with the
  graph team (see that file's header).

## Input / output contract

- **Input:** files under `Ashen_Era_Archive/{chronicles,codex,ephemera}/`
  (read-only).
- **Output:** one JSONL file per source document under `data/facts/`, each
  line a `Fact` per `shared/fact_schema.md`. Naming convention:
  `data/facts/<archive-folder>__<source-filename-without-ext>.jsonl`, e.g.
  `data/facts/ephemera__letter_concerning_ashreach.jsonl`.

Per `Architecture.md` §3.3/§4.3, this doesn't have to run over the whole
non-wiki corpus eagerly — it can be invoked on-demand for one document at a
time when the graph team's query hits a gap. Build it so it *can* run that
way (one document in, one JSONL file out), even if the first version just
processes a batch of documents.

## Running independently

This team never needs `graph/` to exist to test its own work:

```
pip install -r extraction/requirements.txt
pytest extraction/tests/
```

Validate output against the shared contract without touching the graph team's
code at all:

```python
from shared.fact_schema import read_facts
facts = list(read_facts("data/facts/whatever_you_just_produced.jsonl"))
```

`data/samples/` has a small hand-verified example of what correct output
looks like (from the wiki, so deterministic — but the shape is identical to
what an AI-extracted fact from `ephemera/` should look like, `confidence` set
instead of null).
