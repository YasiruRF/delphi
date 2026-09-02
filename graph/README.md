# Graph team

Owns everything between "a `Fact`" and "an answer to a question". This is the
wiki-parsing, graph-storage, trust, and query side of Delphi (see root
`Architecture.md` — this module *is* the Table Reader, Trust Ranker,
Relational Conflict Detector, Map Walker, and (once built) Question Router
and Answer Writer described there).

**Revised 2026-08-31**, ported from a sister prototype measured against this
same corpus (see root `docs/decisions.md` ADR-017): the original plan here was
a real graph database (Neo4j/Kuzu), sentence-transformer embeddings for alias
matching, and an LLM that translates each question into a database query. All
three were measured out — see `Architecture.md` §7 and `graph/requirements.txt`
for the numbers. The map is a Python dict of lists; entity resolution is exact
match only; there is no query language to translate into, because there is no
query-planning database underneath.

## What this owns

- **`src/wiki_parser/`** — the deterministic Table Reader: parses
  `Ashen_Era_Archive/wiki/*.md` infobox tables directly into `Edge`/`Fact`
  objects, using the twelve cell templates actually measured in the corpus
  (`cells.py`) — bare links, multi-valued `;`-lists, ternary two-argument
  clauses ("Fought in X for Y" — one fact, two objects, both word orders),
  `since <year>` qualifiers, and plain-text mentions resolved by exact name
  match. No AI needed for this part.
- **`src/graph_store/`** — `Node`/`Edge`/`Graph` (`schema.py`) and the
  row-by-row builder (`build.py`) that constructs the map from ingested
  evidence. 117 entities, 812 edges (as of 2026-09-02; was 267 wiki-only) across 15 relations — a dict, not a
  database (`config/relations.yaml` maps the corpus's 109 measured infobox
  field names onto those 15).
- **`src/trust/`** — the Trust Ranker, in two parts:
  - `authority.py` — cross-tier arbitration, config-driven
    (`config/authority.yaml`): the higher tier wins the answer, the
    disagreement stays recorded.
  - `conflicts.py` — the same-tier relational conflict detector, for
    disagreements `authority.py` cannot adjudicate by construction (two
    `wiki/` pages disagreeing, say). Tells a page that's silent on a relation
    apart from a page that discusses it and denies one instance — collapsing
    that distinction was a measured failure (`docs/failures.md` F-014).
- **`src/query/traverse.py`** — the Map Walker: bounded search from a
  starting entity, returning *every* alternate route to a target, not just
  the first found (`docs/failures.md` F-019: two equal-length routes can
  carry different evidence, and a `seen`-set that discards alternates can
  silently drop the one route carrying the contested claim's actual source).
- **`src/query/router.py`** — the Question Router: matches a question to a
  known shape by cue words (never word order), escalating an unmatched
  entity or relation to a model, counted, never asked to walk the graph
  itself (ADR-019). Falls back to a `profile` of every fact touching an
  entity when no relation is named at all (ADR-023).
- **`src/answer/writer.py`** — the Answer Writer: turns an already-verified,
  already-conflict-checked fact chain into a cited sentence via OpenRouter,
  falling back to a deterministic template with no key (ADR-020).
- **`src/entity_resolution/disambiguate.py`** — exact-match entity mention
  resolution (`shared.entities.find_known_mentions`, ADR-011) plus the
  model escalation for a mention nothing matches, trusted only on an exact
  match back against a known name (ADR-019).
- **`src/graph_store/facts.py`** — converts `extraction/`'s `Fact`s
  (`data/facts/*.jsonl`) into `Edge`s, merged into the same graph the wiki
  pass builds (`build_graph()`'s additive facts pass, ADR-026). A `Fact`
  naming something outside the graph's own keyspace produces no edge,
  never a fabricated node.

## What this does NOT own

- OCR, PDF/DOCX parsing, or the prose-to-`Fact` extraction itself from
  `chronicles/`, `codex/`, `ephemera/` — that's `extraction/`'s job
  (`extraction/src/extractor/prose.py`, `claims.py`). This module consumes
  `Fact`s from `data/facts/*.jsonl` (`src/graph_store/facts.py`); it
  doesn't produce them from non-wiki raw documents.
- Reading `Ashen_Era_Archive/wiki/` directly is fine (`wiki_parser/`'s job) —
  reading or writing anything under `chronicles/`, `codex/`, or `ephemera/` is
  not this module's job.
- Changing `shared/fact_schema.py`, `shared/entities.py`, or `shared/text.py`
  alone — joint decisions with the extraction team.

## What this does NOT own yet

- A literal-attribute slot on `Node` — `extraction/src/extractor/claims.py`'s
  founded/forged year output has nowhere to go in the current `Edge` model
  (entity-to-entity only). Explicitly deferred, not an oversight — see
  `docs/decisions.md` ADR-026.

## Input / output contract

- **Input:** `Ashen_Era_Archive/wiki/*.md` (read directly), plus `Fact`s the
  extraction team has written to `data/facts/*.jsonl` (read via
  `shared.fact_schema.read_facts`, merged via `src/graph_store/facts.py`).
- **Output:** answers to questions, each with the source file(s) for every
  hop in its chain, and any same-tier conflict found along the way reported
  rather than silently resolved.

## Running independently

```
pip install -r graph/requirements.txt
pytest graph/tests/
```

Reproduce the real numbers against `Ashen_Era_Archive/`:

```
python -m graph.src.graph_store.build   # 117 entities, 812 edges, 15 relations
```

```python
from graph.src.graph_store.build import build_graph
from graph.src.trust.conflicts import find_relational_conflicts
from shared.settings import get_settings

g = build_graph()
find_relational_conflicts(g, corpus_root=get_settings().require_corpus())
# -> [RelationalConflict(relation='victor_of', entity='iron_ring_cartel',
#     excluded_target='purge_of_blackport', status='denies', ...)]
```

`data/samples/` has hand-verified `Fact`s to build and test against without
`extraction/` needing to exist or run.
