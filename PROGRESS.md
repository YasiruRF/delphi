# Progress (whole project)

Running log of what's actually been built, updated as work lands — see
`AGENT.md` § Keep a progress log. Team-specific progress goes in
`extraction/PROGRESS.md` and `graph/PROGRESS.md`; this file is for
whole-project milestones only.

## 2026-08-30

- Project scaffolded: `extraction/`, `graph/`, `shared/`, `data/` created so
  the two teams can build independently against one shared contract.
- `shared/fact_schema.py` implemented and tested — round-trip, validation,
  and trust-tier lookup, 5/5 tests passing.
- `data/samples/wiki_chain_ederon_fellgard.jsonl` added: a hand-verified
  fixture (Ederon Fellgard -> Iron-Ring Cartel -> Leaden Accord) either team
  can build and test against before the other side's pipeline exists.
- Confirmed design decision: one graph, not two. Extraction output and
  wiki-parsed facts both load into the same graph via
  `graph/src/graph_store/` — no separate "OCR graph" gets built and bridged
  in later.

## 2026-08-29

- `Architecture.md` finalized: knowledge-graph design for Track 1B — eager
  wiki ingestion, lazy on-demand extraction from the rest of the archive,
  graph-database traversal, source trust-tiering.
- `AGENT.md` established: corpus is read-only always, implementation ground
  rules, SE/CS practices, agent behavior rules.
- Project named Delphi. Git repo initialized, corpus committed, remote
  connected (`github.com/YasiruRF/delphi`).
