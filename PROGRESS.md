# Progress (whole project)

Running log of what's actually been built, updated as work lands — see
`AGENT.md` § Keep a progress log. Team-specific progress goes in
`extraction/PROGRESS.md` and `graph/PROGRESS.md`; this file is for
whole-project milestones only.

## 2026-09-08

- **Ported the measured wins from a sister project's comparison, and
  rebuilt `ui/` on the standard library.** A sister project (Mithil's
  "Ashen Era Archive Assistant") ran this project's own router against a
  55-question blind set neither team had seen while building either
  router, and found its dominant failure was stopping one hop short and
  confidently citing the intermediate node - a structurally perfect, fully
  cited, wrong answer. See `docs/decisions.md` ADR-027 for the full
  write-up. Landed:
  - `graph/src/query/templates.py` - three hard-coded, high-precision
    question shapes tried before the existing cue-based router, plus the
    "does this answer cover the whole question?" guard
    (`graph/src/query/cue_support.py::unconsumed_relations`) applied to
    both tiers - the direct, measured fix for the failure above.
  - `graph/src/entity_resolution/near_miss.py` - a typo now gets a
    numbered, similarity-scored suggestion before the router ever spends a
    model call on it.
  - `graph/src/graph_store/{schema,build}.py` - a row resolving to a
    page's own subject is now skipped and counted
    (`Graph.self_references`), never silently added as a self-loop edge.
  - `ui/` rewritten entirely on stdlib `http.server` - `ui/server.py`,
    `render.py`, `view.py`, a hand-rolled deterministic force-directed
    `graph_view.py` (static SVG, no JavaScript, no CDN). Replaces
    Streamlit + pyvis; `ui/requirements.txt` is now empty. The live
    processing terminal became a static post-answer trace block - a
    deliberate, documented capability regression (no server-push in
    stdlib `http.server`), not a silent one.
  - 190 tests pass on the router/graph-store side (73 new/changed, every
    pre-existing router/graph-store test unchanged in observable
    behaviour); the UI rewrite is verified against a real running
    `ThreadingHTTPServer` (`ui/tests/test_server.py`), not just unit-tested
    in isolation.
  - Not ported: direction-override detection (needs its own measurement,
    tracked in `docs/TODO.md` and a GitHub issue rather than guessed at)
    and Mithil's diagram-consistency/blind-eval-harness tooling (out of
    scope - a blind question set fabricated after seeing the router has no
    evidentiary value).

## 2026-09-02

- **Found and fixed why the real running frontend still answered wiki-only**
  after the extraction fix below: `.dockerignore` had excluded
  `data/facts/*` since ADR-021's original Docker packaging, before the
  project owner's later decision to commit those files on purpose
  (`.gitignore` was updated for that decision; `.dockerignore` never was).
  Confirmed directly — `docker exec` into the running container showed
  `data/facts/` had 0 files inside the image against 70 on the host.
  Fixed, rebuilt, and restarted the actual running service
  (`docker compose build && docker compose up -d`); the live container now
  reports the full 117-entity/812-edge graph. See `docs/decisions.md`
  ADR-026(c) and `docs/failures.md` F-022 — a silent failure (container
  reported healthy throughout, every question still got a confidently
  cited answer, just missing an entire evidence tier).
- **Fixed the real cause of the extraction pipeline's "excerpt is not a
  substring" rejections**, found while auditing whether an answer actually
  draws on the whole corpus (it didn't fully — only 61/152 non-wiki
  documents had reached `data/facts/`, despite recent commit messages
  suggesting otherwise). Root cause: the corpus's own markdown formatting
  (`**bold**`, table `|` pipes, `>`/`#` line prefixes) wraps fact-bearing
  words, and the model quotes the words faithfully without the decoration
  — a correct quote, rejected by a substring check comparing against the
  raw markdown source. `extraction/src/extractor/prose.py` gained
  `_strip_markdown`, applied symmetrically to both source and excerpt
  before comparison (still rejects a genuinely fabricated excerpt — see
  `docs/decisions.md` ADR-026(b) for the full writeup and the measured
  numbers). Re-running `run_extraction.py --force` against the existing
  OpenRouter response cache (confirmed live: zero new API calls, all
  `Cache hit`) recovered facts from 9 of the 13 previously-failing
  documents at no quota cost — `data/facts/` 61 → 70 documents / 533 → 545
  facts, the built graph 800 → 812 edges (117 entities, unchanged).
  `eval/completeness.py` still 0 recall defects. Traced the remaining 4
  candidate documents' zero output back to their actual candidate
  paragraphs (not just the rejection reason) to check for lost evidence:
  found none — each paragraph either explicitly denies a relation between
  its two named entities, is bare co-mention (a title heading, a report
  author's "I examined X, Y, and Z"), or is a list the source itself says
  records no claim either way. The model's malformed output in each case
  (an empty `subject`, an object naming a role instead of an entity, one
  rotation model dumping chain-of-thought instead of JSON) was it failing
  to say "nothing here" cleanly, not evidence going missing.
- Two `graph/tests/test_graph_store.py` fixtures
  (`test_1b_013_resolves_in_two_hops_with_both_documents`,
  `test_walk_keeps_corroborating_edges_between_the_same_pair`) were found
  failing — confirmed via `git stash` that this predates today's change,
  caused by the *prior* session's extraction growth never being
  reconciled against fixtures that hardcoded "1 path" / "2 corroborating
  documents." Rewritten to assert the original wiki-sourced evidence is
  still present among the (now larger, more-corroborated) result set
  rather than the only result — 227 tests pass project-wide.
- `docs/limitations.md`'s "the graph only holds `wiki/` evidence" section,
  `README.md`/`graph/README.md`'s "117 entities, 267 edges" figures, and
  `docs/TODO.md`'s AI-reading-assistant checklist items were all stale
  (the extraction→graph merge, `ADR-026`, actually landed 2026-09-01 per
  git history, but nothing describing it was ever written into these
  files) — updated to the real, current, measured state.

## 2026-08-31 (later)

- **`ui/` rebuilt on Streamlit, replacing Flask** (project owner's call —
  one Python codebase for the whole demo surface, and native graph display
  without hand-writing a Jinja/vis-network template). Same requirement as
  before (`docs/TODO.md`: show every hop and any same-tier conflict, not
  just the final sentence) — still met, plus two things the Flask version
  did not have: the whole graph rendered via `pyvis` (`ui/graph_view.py`,
  wraps vis-network in pure Python — same colors, arrows, hover citations,
  physics-freeze-once-stable behaviour as the retired template, verified
  against the real 117-node/267-edge graph), and a live processing
  terminal on the question page (`ui/log_capture.py`) that shows the
  actual `graph.src.query.router`/`graph.src.answer.writer` trace as a
  question is answered — which entity resolved, which relations cued,
  how many candidate paths survived traversal and same-tier-conflict
  exclusion, which model phrased the answer or that it fell back to the
  template — not a narrative reconstructed after the fact, the real
  `logging` records those modules now emit at INFO level. See
  `docs/decisions.md` ADR-025 and `ui/README.md`.
- Verified against the real corpus via `streamlit.testing.v1.AppTest`
  (13 tests, `ui/tests/`) rather than Flask's `test_client()` — same
  worked example as before (Ederon Fellgard → The Leaden Accord, with the
  Purge-of-Blackport conflict surfaced), plus a dedicated check that the
  terminal is the real router trace and not cosmetic. `ui/templates/`
  (the retired Jinja templates) removed; `Dockerfile`'s `CMD` and
  healthcheck updated to `streamlit run` / `/_stcore/health`.

## 2026-08-31

- **Graph visualiser added: `/graph`.** A force-directed view of the whole
  built graph (vis-network via CDN, no new Python dependency), colored by
  entity type, edges labeled and hoverable for their source citation. New
  `/graph/data` JSON endpoint (`ui/app.py`) - serialisation for this one
  library is a UI-owned rendering concern, not something `graph_store` needs
  to know about. Verified live: 117 nodes / 267 edges match the built graph
  exactly, no dangling edges (`ui/tests/test_app.py`); DOM-inspected via
  headless Chrome to confirm vis-network actually draws a correctly-sized
  canvas from the fetched data (a one-shot `--screenshot` capture kept
  firing before the page's own async fetch completed - a Chromium headless
  quirk, not a bug in the page, so this was verified by dumping the
  rendered DOM instead; also set the physics simulation to freeze once
  stable, which incidentally fixes that same timing issue for anyone
  screenshotting it later, and reads better besides).
- **Docker packaging + one-double-click launcher.** `Dockerfile` /
  `docker-compose.yml` / `.dockerignore` at the repo root package the whole
  app (all three requirements files, one image, since `ui/app.py` already
  imports `extraction`/`graph`/`shared` directly). `Delphi.bat` / `Delphi.sh`
  / `launcher/launcher.py` build, start, health-poll, and open the browser
  automatically. A standalone Linux binary (`launcher/build_linux_binary.sh`)
  was actually built and run in this environment — confirmed it fails
  cleanly both with Docker absent and when run from the wrong folder, and
  that the frozen-binary `REPO_ROOT` fix (`sys.executable`, not `__file__`)
  works for real, not just in theory. A real `Delphi.exe` still needs one
  Windows-side PyInstaller build (`launcher/build_windows_exe.bat`) — cannot
  be produced from this Linux environment; see `docs/decisions.md` ADR-021.
- **Docker installed and the whole thing verified for real, same day.**
  Built the actual image, started the actual container, confirmed it
  reports `healthy`, and posted real questions through the running service
  — correct cited answer via a real OpenRouter model for a good question,
  correct honest "unresolved entity" for a nonsense one. That live run
  caught a real crash bug: `shared/clients/openrouter.py` didn't handle an
  OpenRouter error-body response or a container-without-IPv6-route
  `OSError` — both crashed the request with a raw 500 instead of degrading
  to the template fallback ADR-020 already built. Fixed so any single-model
  failure rotates to the next model instead of propagating; see ADR-022.
  Lesson worth keeping: unit tests passing is not the same claim as "this
  was run for real" — the two failures here only showed up under an actual
  live request.
- **Delphi answers a question end-to-end for the first time.** The question
  router, answer writer, and a minimal UI were built on top of the ported
  graph/traversal code above (`graph/PROGRESS.md` has the graph-team detail;
  this is the whole-project milestone: `Ashen_Era_Archive/` → built graph →
  a question typed into `ui/` → a cited, evidence-trailed answer, with any
  same-tier conflict surfaced rather than hidden). Verified live against
  `Architecture.md` §5's own worked example. See `docs/decisions.md`
  ADR-019/ADR-020.
- **New cross-team piece: `shared/clients/openrouter.py`.**
  `OPENROUTER_API_KEY` was already read by `shared/settings.py` with nothing
  consuming it; the answer writer's phrasing step now uses it (Gemini stays
  the OCR client, untouched). `.env.example` added at the repo root
  documenting every key this project reads and which team's work needs it.
- **New folder: `ui/`**, following the `extraction/`/`graph/` ownership
  convention (own `README.md`, own `requirements.txt`, own `tests/`) — a
  Flask demo surface, not an application; routing/phrasing logic stays in
  `graph/`.
- Still not started: merging `extraction/`'s output into the graph (the
  router currently only ever sees `wiki/` evidence — `docs/limitations.md`),
  the AI-reading-assistant escalation path, and Docker/desktop packaging for
  `ui/` (`docs/TODO.md` "Next up" — deliberately deferred until there was
  something real to package).
- **Architecture pivot, measured rather than preferential** (see
  `docs/decisions.md` ADR-017): adopted a sister prototype's deterministic
  design wholesale, in place of this repo's original graph-database +
  fuzzy-matching + LLM-query-translation plan. Both plans target the same
  competition corpus; the sister prototype measured concrete numbers for its
  choices (7/7 dev-question evidence coverage vs. a vector baseline's 0/7,
  117 entities / 267 edges built from a plain dict) where this repo's
  original plan had only a design document. `Architecture.md` rewritten
  accordingly, with its revision note explaining exactly what changed and
  why; `AGENT.md` updated to match.
- **Code ported and re-verified against this repo's own corpus copy**, not
  assumed to still work because it worked elsewhere: `extraction/src/parsers/`
  (ingestion, dedup, OCR, integrity), `graph/src/wiki_parser/` (cell
  templates, entity keys), `graph/src/graph_store/` (the graph itself),
  `graph/src/query/traverse.py` (bounded search, all alternate routes),
  `graph/src/trust/authority.py` (cross-tier ranking), `shared/clients/`
  (Gemini OCR, retry/rotation), `shared/settings.py`, and the `eval/`
  harness (deterministic scorer, response cache, answer key, corpus probes,
  the vector baseline). Fresh run against `Ashen_Era_Archive/` reproduces:
  0 corpus drift, 317 canonical documents / 30,518 evidence units, 117
  entities / 267 edges, 0 recall defects on the 9 scoreable dev questions.
  156 tests pass.
- **`shared/fact_schema.py` enriched** (a joint-decision schema change, per
  its own header) to carry ternary facts (`qualifier`), `since <year>`
  qualifiers (`year`/`year_kind`), repeated-field disambiguation (`row`), and
  denial (`assertion: asserts | denies | secret`) — the flat triple couldn't
  represent any of the four, all measured load-bearing corpus shapes.
  `data/samples/wiki_chain_ederon_fellgard.jsonl` was corrected alongside it:
  the old fixture asserted a denied claim (the Cartel as victor of the Purge
  of Blackport) as uncontested fact — see `docs/failures.md` F-021.
- **New: `graph/src/trust/conflicts.py`**, a same-tier relational conflict
  detector — the branch ADR-013 CORRECTION identified as needed but never
  built. Generalises past the one measured case (`the_iron_ring_cartel.md`
  vs. `the_purge_of_blackport.md`) to any relation flagged bidirectional,
  while correctly telling a page that's silent on a relation apart from one
  that discusses it and denies a specific instance (`docs/failures.md`
  F-014's lesson, re-applied). Verified against the live corpus: finds
  exactly the one measured conflict, does not false-flag The Silent Choir.
  See `docs/decisions.md` ADR-018.
- **`shared/entities.py` and `shared/text.py` split out** as small,
  frozen, cross-team primitives (canonical name-key normalisation; the
  negation-construction matcher `eval/scoring.py` and `conflicts.py` both
  need) — moved rather than duplicated, so a fix to either can't silently
  fail to reach the other copy.
- Still not started: the question router beyond `traverse.py`, the answer
  writer, the AI-reading-assistant escalation path, and the UI — see
  `docs/TODO.md`.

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
