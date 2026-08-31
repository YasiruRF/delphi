# Progress — graph team

See `AGENT.md` § Keep a progress log for the convention.

## 2026-08-31 (later)

- **INFO-level logging added at router.py/writer.py/disambiguate.py's
  existing decision points** — which entity resolved, which relations were
  cued or escalated, how many candidate paths survived traversal /
  same-tier-conflict exclusion / the tie-break, which model answered or
  that phrasing fell back to the template. Driven by `ui/`'s new live
  processing terminal (ADR-025), but additive-only: no logic changed, all
  108 `graph/tests/` pass unchanged with it in place. `shared/clients/
  openrouter.py` gained two matching lines (per-model attempt, cache hit).

## 2026-08-31

- **Entity-disambiguation escalation moved off Gemini, onto OpenRouter.**
  `graph/src/entity_resolution/disambiguate.py`'s `disambiguate` was still
  building a `GeminiPool` (a leftover from the sister-prototype port),
  while the router's own relation escalation and the answer writer had
  already moved to `OpenRouterPool`. Switched so OCR is the only thing
  still spending Gemini's quota. No behavioural change — same prompt, same
  exact-match-or-NONE trust rule. See `docs/decisions.md` ADR-024.

## 2026-08-31 (earlier)

- **Question router built**: `graph/src/query/router.py` + entity-mention
  resolution in `graph/src/entity_resolution/disambiguate.py`. Matches a
  question to a bounded traversal deterministically — exact-match start
  entity, relation cues derived from `config/relations.yaml`, escalates to a
  model only when nothing matches (counted). Reuses `traverse.find_paths`
  and `trust.conflicts.find_relational_conflicts` as-is rather than
  reimplementing either. Two real bugs found and fixed while validating
  against the live corpus (a sibling-hub double-back, and "longest chain"
  silently preferring a bogus extra hop over the correct shorter answer) —
  see `docs/decisions.md` ADR-019. Reproduces `Architecture.md` §5's worked
  example exactly and `eval/answer_key.json`'s documented 14-answer `any_of`
  case for 1b_006 exactly. `graph/tests/test_router.py`, 15 tests.
- **Answer writer built**: `graph/src/answer/writer.py`. Phrases an
  already-verified, already-conflict-checked chain via OpenRouter
  (new `shared/clients/openrouter.py`, mirroring `gemini.py`'s
  rotation-plus-cache shape), falling back to a deterministic templated
  sentence — built from the identical verified chain — when no key is
  available or the rotation is exhausted. See ADR-020.
  `graph/tests/test_answer_writer.py`, 6 tests.
- **Known gap, recorded rather than hidden**: `build_graph` still only
  ingests `wiki/` evidence, so the router only ever answers from what the
  wiki tables state — `authority.py`'s cross-tier ranking has nothing from
  `extraction/` to arbitrate yet. See `docs/limitations.md`.
- Unblocks: the UI (`ui/`, built the same day on top of this) and a real
  end-to-end demo. Still open: merging `extraction/`'s output into the
  graph, and the AI-reading-assistant escalation path (extraction team's).

## 2026-08-30

- Folder scaffolded: `src/wiki_parser/`, `src/entity_resolution/`,
  `src/trust/`, `src/graph_store/`, `src/query/`, `src/answer/`, `tests/`,
  `requirements.txt` (placeholder deps), `README.md` (ownership + contract).
  No pipeline code written yet.
