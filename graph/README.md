# Graph team

Owns everything between "a `Fact`" and "an answer to a question". This is the
wiki-parsing, embeddings, graph-database, and query side of Delphi (see root
`Architecture.md` — this module *is* the Table Reader, Name Matcher, Trust
Ranker, Map Walker, and Answer Writer components described there).

## What this owns

- **`src/wiki_parser/`** — the deterministic Table Reader: parses
  `Ashen_Era_Archive/wiki/*.md` infobox tables and `[[WikiLinks]]` directly
  into `Fact` objects. No AI needed for this part (§3.2).
- **`src/entity_resolution/`** — the Name Matcher: merges aliases/epithets
  onto one canonical entity, using embeddings for fuzzy matching where exact
  string matching isn't enough (§3.4).
- **`src/trust/`** — the Trust Ranker: arbitrates when two `Fact`s disagree,
  using `source_tier` (§3.5).
- **`src/graph_store/`** — loads `Fact`s into a real graph database and keeps
  it queryable (§4.2). Also owns embeddings used for semantic seed-node
  lookup, if exact name matching doesn't find a starting point.
- **`src/query/`** — the Map Walker: translates a question into a graph
  query, runs it, and triggers the extraction team's lazy-read path when a
  query comes back empty (§4.3) — see "Where this meets extraction/" below.
- **`src/answer/`** — the Answer Writer: turns an already-verified fact-chain
  into a cited sentence. Never asked to do the multi-hop reasoning itself
  (§4.5) — the chain is already proven correct by the time this runs.

## What this does NOT own

- OCR, PDF/DOCX parsing, or prose fact-extraction — that's `extraction/`'s
  job. This module consumes `Fact`s; it doesn't produce them from raw
  documents (except via `wiki_parser/`, which is the one exception because
  wiki tables need no AI and no OCR).
- Reading `Ashen_Era_Archive/wiki/` directly is fine (that's `wiki_parser/`'s
  job) — reading or writing anything under `chronicles/`, `codex/`, or
  `ephemera/` is not this module's job.
- Changing `shared/fact_schema.py` alone — that's a joint decision with the
  extraction team.

## Input / output contract

- **Input:** `Ashen_Era_Archive/wiki/*.md` (read directly), plus any `Fact`s
  the extraction team has written to `data/facts/*.jsonl` (read via
  `shared.fact_schema.read_facts`).
- **Output:** answers to questions, each with the source file(s) for every
  hop in its chain.

## Where this meets `extraction/`

When `src/query/` walks the graph and a hop is missing, that's the trigger
described in `Architecture.md` §4.3: ask the extraction team's pipeline to
process a specific document (or hand off a list of "documents likely to
mention X" for it to process), wait for a new file to land in `data/facts/`,
load it, and retry the query. The two teams don't need to be online at the
same time for this to work while building — during development, this module
can just build its own tests around whatever `Fact`s already sit in
`data/facts/`/`data/samples/`, and swap in the real extraction pipeline later
without changing anything else.

## Running independently

This team never needs `extraction/` to exist or run to test its own work —
`data/samples/` has hand-verified `Fact`s to build and test against:

```
pip install -r graph/requirements.txt
pytest graph/tests/
```
