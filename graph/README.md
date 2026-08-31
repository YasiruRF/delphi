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
  evidence. 117 entities, 267 edges, across 15 relations — a dict, not a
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

## What this does NOT own

- OCR, PDF/DOCX parsing, or deterministic/AI prose fact-extraction from
  `chronicles/`, `codex/`, `ephemera/` — that's `extraction/`'s job. This
  module consumes `Fact`s from `data/facts/*.jsonl`; it doesn't produce them
  from non-wiki raw documents.
- Reading `Ashen_Era_Archive/wiki/` directly is fine (`wiki_parser/`'s job) —
  reading or writing anything under `chronicles/`, `codex/`, or `ephemera/` is
  not this module's job.
- Changing `shared/fact_schema.py`, `shared/entities.py`, or `shared/text.py`
  alone — joint decisions with the extraction team.

## What this does NOT own yet

- **`src/query/` beyond `traverse.py`** — the question router (match a
  question against known shapes; escalate an unmatched remainder to a model,
  counted, never asked to walk the graph itself) and the type-word tie-break
  (Architecture.md §4.4). Not yet built — see root `docs/TODO.md`.
- **`src/answer/`** — turns an already-verified, already-conflict-checked
  fact chain into a cited sentence. Not yet built.
- **`src/entity_resolution/`** — currently just `shared/entities.py`'s
  exact-match `canonical_key`, re-exported. The disambiguation-against-
  candidates escalation for an unresolved mention (Architecture.md §4.1) is
  not yet built.

## Input / output contract

- **Input:** `Ashen_Era_Archive/wiki/*.md` (read directly), plus any `Fact`s
  the extraction team has written to `data/facts/*.jsonl` (read via
  `shared.fact_schema.read_facts`).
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
python -m graph.src.graph_store.build   # 117 entities, 267 edges, 15 relations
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
