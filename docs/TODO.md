# Task checklist

Updated 2026-09-08. Deadline: 9 Sep 2026, 11:30 PM (see the competition brief).

## Follow-ups from ADR-027 (ported from the Mithil comparison)

- [ ] Direction-override detection in `graph/src/graph_store/build.py` - a
      cell's own verb wording (`parse_cell`'s `cell.verb`) overruling the
      field name's declared direction. Deliberately not built alongside the
      self-reference fix (ADR-027): needs a measured verb-to-relation
      cross-check, not a guess. See the tracking GitHub issue.
- [ ] Re-measure the template tier + F-031 guard against a genuinely blind
      question set of this project's own, once one exists (per AGENT.md,
      never fabricated after the router has already been built against it).

## Must do

- [ ] Human-verify `eval/answer_key.json` (`verified_by` is still `null` on
      most entries) — two independent reviewers per entry, per
      `eval/verification/answer_key_review.md`. All scores are provisional
      until this is done. `eval/completeness.py` already gives an independent
      *recall* check (0 defects, corpus-wide) — human review is for
      *precision* and for the semantic disputes it can't automate.
- [x] Build `graph/src/query/` beyond `traverse.py` — the question router
      (match a question to a known shape; escalate only the unmatched
      remainder to a model, counted) and the type-word tie-break
      (`Architecture.md` §4.4). Done 2026-08-31: `graph/src/query/router.py`,
      escalation via `graph/src/entity_resolution/disambiguate.py` for a
      misspelled/unmatched entity. See ADR-019.
- [x] Build `graph/src/answer/` — turns an already-verified,
      already-conflict-checked fact chain into a cited sentence. Must surface
      a `graph/src/trust/conflicts.py` finding rather than silently pick a
      side (`Architecture.md` §4.5). Done 2026-08-31: `graph/src/answer/writer.py`,
      phrasing via OpenRouter (`shared/clients/openrouter.py`) with a
      deterministic template fallback. See ADR-020.
- [x] Build the AI-reading-assistant escalation path
      (`extraction/src/extractor/`, Architecture.md §3.3/§4.3): a genuine gap
      neither the wiki nor the two deterministic extractors
      (`claims.py`/`conflicts.py`) cover. Run once, ahead of the demo,
      cached — never live during an answer. Built: `extraction/src/extractor/
      prose.py` (ADR-026, not yet its own written-up entry — see
      `docs/decisions.md` ADR-026(b)'s numbering note), merged into the graph
      by `graph/src/graph_store/build.py`'s `_merge_facts`. As of 2026-09-02:
      70 of 152 non-wiki canonical documents produce facts (74 are
      candidates at all; traced the other 4 back to their actual candidate
      paragraphs and confirmed none of them assert a relation in the first
      place — correct zero output, not lost evidence — see
      `docs/decisions.md` ADR-026(b), `docs/limitations.md`). Re-run
      `python -m extraction.src.extractor.run_extraction` (no `--force`) to
      pick up any newly-fixable document — it only spends quota on documents
      without output yet.
- [ ] **New, 2026-09-02: literal attribute values are unanswerable.**
      "When was Marrowwatch founded?" resolves the entity, cues no
      relation, and falls through to a `profile` of every known
      *relation* — never the value, even though `wiki/marrowwatch.md`
      states `| Founded | 280 AS |` in its own infobox table and
      extraction independently recovered the same sentence in
      `data/facts/ephemera__contract_concerning_morwenna_morvain_txt.jsonl`.
      Not a coverage gap — `config/relations.yaml`'s `attributes:` list
      (30+ field names: `Founded`, `Garrison strength`, `Born`, `Forged`,
      `Attunement cost`, `Casualties`, ...) is recognized so these fields
      don't get flagged as unmapped, but the `Node`/`Edge` schema has
      nowhere to keep the value, so both `wiki_parser` and
      `extraction/src/extractor/prose.py` read past them and drop them.
      See `docs/limitations.md` for the measured example. Real
      architecture work across both teams (new fact shape, router
      cueing, answer phrasing) — logged, not started, per the project
      owner's call to track rather than build immediately.
- [ ] **New, 2026-09-02: a genuinely-tied `any_of` result isn't resolved
      to one answer.** "What is Gareth Ironmere's place of service?"
      finds real evidence (two chains, to Crookgate Keep and to
      Emberdeep, both survive the tie-break) but `route_question` returns
      `any_of` and the answer writer prints every tied chain concatenated
      rather than picking or otherwise clearly presenting one. Not traced
      into `router.py`'s `_select_candidates`/tie-break logic yet — logged
      per the project owner's call to fix later. See
      `docs/limitations.md`.
- [x] Build `src/ui/` or equivalent — not started. Must show the evidence
      path for every hop and any same-tier conflict found along the way, not
      just the final answer. Done 2026-08-31: `ui/` (Flask, one form + one
      result panel), see `ui/README.md`. Rebuilt on Streamlit the same day
      (ADR-025) — same requirement, still met; see `ui/README.md` for the
      current shape.
- [ ] Rotate all API keys before exporting chat logs — logs are a mandatory
      deliverable judges read.
- [ ] Export AI chat logs to `ai_usage/` as work happens, not at the end.
- [ ] Write the report and record the demo video, **against a warm cache**
      (never a cold one) — a live model call risks a stall or a quota wall
      (~20 requests/day/model) in front of judges.

## Ongoing / process (graded — check the competition rubric for the weight)

- [ ] Atomic commits, messages state *why* + the measurement behind it.
- [ ] Log new decisions in `docs/decisions.md` (ADR format) — see ADR-013 /
      ADR-013 CORRECTION for what "keep the original, add the correction
      beside it" looks like when a measurement overturns an earlier one.
- [ ] Log rejected approaches in `docs/failures.md`, especially anything that
      fails *silently* (a confident, well-formatted, wrong result with no
      error) — those are the ones a demo won't catch on its own.
- [ ] Run `python -m extraction.src.parsers.integrity` before trusting any
      measurement you didn't expect.

## Assign

- [x] Owner for the question router + answer writer (`graph/src/query/`,
      `graph/src/answer/`) — built 2026-08-31.
- [x] Owner for the AI-reading-assistant escalation path
      (`extraction/src/extractor/`) — built, see the "Must do" item above.
- [x] Owner for the UI — built 2026-08-31 (`ui/`).
- [ ] Two verifiers for the answer key

## Next up

- [x] Docker + a desktop launcher for `ui/app.py`. Done 2026-08-31:
      `Dockerfile`/`docker-compose.yml` at the repo root combine all three
      requirements files; `Delphi.bat`/`Delphi.sh`/`launcher/launcher.py`
      build/start the container and open the browser automatically. A
      standalone Linux binary was actually built and run here
      (`launcher/build_linux_binary.sh`) — same-OS build, no cross-compile
      problem — and confirmed to fail cleanly both with Docker absent and
      when run from the wrong folder. The Windows `Delphi.exe` needs one
      Windows-side build step (`launcher/build_windows_exe.bat`) instead —
      PyInstaller does not cross-compile, so it cannot be produced from this
      project's Linux dev environment; see `launcher/README.md`.
      **Verified for real, same day, once Docker was installed**: built the
      actual image, started the actual container (reported `healthy`), and
      posted a real question to it — correct answer, correctly cited, real
      OpenRouter model, conflict correctly surfaced. That live run also
      caught and fixed a real crash bug in `shared/clients/openrouter.py`
      (ADR-022) that no unit test had exercised — worth remembering next
      time something looks "done" after tests pass but before it's actually
      been run.
- [x] `OPENROUTER_API_KEY` needs a real key in `.env` before the answer
      writer's phrasing step can run for real — see `.env.example`. Without
      one, `write_answer` falls back to the deterministic template path
      (ADR-020), which is what this repo runs on out of the box. Confirmed
      working end to end 2026-08-31 with a real key, through the real Docker
      container. Still a per-person setup step for anyone else running this
      cold — `.env` is gitignored on purpose (never shared via the repo).
