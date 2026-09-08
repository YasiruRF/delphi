# Delphi

Knowledge engine for Track 1B ("Connecting Facts Across Thousands of Pages")
of the SLIIT Codefest 2026 AI competition. Full design: `Architecture.md`.
Standing rules for anyone/anything working in this repo: `AGENT.md` — read
that before touching anything, especially the rule that `Ashen_Era_Archive/`
is read-only, always.

**Revised 2026-08-31.** `Architecture.md` was rewritten to adopt a
deterministic-first design measured against this same corpus by a sister
prototype — no graph database, no fuzzy entity matching, no LLM
query-translation step; see its own revision note and `docs/decisions.md`
ADR-017/ADR-018 for what changed and why. The two-team split below is
unchanged.

## Layout

```
Ashen_Era_Archive/   the document corpus — READ-ONLY, never modify
Architecture.md      the system design (source of truth for how this works)
AGENT.md             standing rules for working in this repo
PROGRESS.md          running log of what's been built so far (whole-project milestones)
docs/                ADRs (decisions.md), failure log (failures.md), limitations.md, TODO.md
config/              authority.yaml, relations.yaml, corpus_manifest.sha256 — plain files a
                     judge can read and disagree with on one line, never buried in code
shared/              the Fact contract both teams build against, plus small cross-cutting
                     primitives both teams need to stay in sync on (entity-key
                     normalisation, negation-construction matching) — see each file's
                     own header for why it's here instead of inside one team's folder
extraction/          Team 1 — ingestion, OCR, deterministic prose extraction (raw docs -> Facts)
graph/               Team 2 — wiki parsing, graph storage, trust/conflicts, traversal, the
                     question router, and the answer writer (Facts -> a cited answer)
ui/                  the demo surface — one form, one result panel, over graph/'s router
                     and answer writer; see ui/README.md
Dockerfile, docker-compose.yml, .dockerignore
                     package the whole app (all three requirements files) into one image
launcher/            Delphi.bat / Delphi.sh double-click launchers, and the one-time
                     Windows build step for a standalone Delphi.exe; see launcher/README.md
eval/                deterministic scoring harness, answer key, corpus-shape probes,
                     the vector-RAG baseline this design is measured against
data/                where the two teams' work meets
scripts/             whole-pipeline glue, for once both sides exist
```

## The two-team split

- **`extraction/`** turns raw documents (`chronicles/`, `codex/`, `ephemera/`
  — PDFs, DOCX, scanned images) into `Fact`s and writes them to
  `data/facts/`. Most of this needs no AI: `.docx`/`.pdf` text layers are read
  directly, and two deterministic regex extractors find contested claims in
  prose. A model is used for OCR of the 17 scanned documents, and for the
  gap-filling AI reading assistant (`extraction/src/extractor/prose.py`,
  ADR-026) that escalates the non-wiki prose a regex can't structure — run
  once, cached, ahead of any question. As of 2026-09-02 (ADR-026(b)) it has
  produced facts for 70 of the 152 non-wiki canonical documents (the other
  82 either have nothing extractable per the deterministic prefilter, or hit
  a specific, documented model-output failure) — see `extraction/README.md`.
- **`graph/`** turns `Fact`s (its own wiki-table parsing, plus whatever
  `extraction/` writes to `data/facts/`) into a queryable graph, and answers
  questions from it. The graph is an in-memory dict — 117 entities, 812
  edges as of 2026-09-02 (was 267 when it only held `wiki/`) — with a
  same-tier relational conflict detector alongside the cross-tier authority
  ranker; see `graph/README.md`.

The two teams never need to read each other's code, and never need to run at
the same time to make progress — the only things that have to stay stable
between them are `shared/fact_schema.md`, `shared/entities.py` (canonical
name keys), and `shared/text.py` (negation matching). Each team has its own
`requirements.txt` so dependency choices don't collide; neither needs a graph
database, an embeddings library, or a general LLM SDK — see each
`requirements.txt`'s comments for the measurements that ruled those out.

## Getting started

```
# extraction team
cd extraction && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd .. && pytest extraction/tests/

# graph team
cd graph && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd .. && pytest graph/tests/

# shared contract and primitives — either team can check these any time
pytest shared/
```

Reproduce the real measured numbers against `Ashen_Era_Archive/` (no API key
needed — everything below is deterministic and reads the corpus directly):

```
python -m extraction.src.parsers.integrity   # corpus matches config/corpus_manifest.sha256?
python -m extraction.src.parsers.pipeline    # 317 canonical documents, ~30.5k evidence units
python -m graph.src.graph_store.build        # 117 entities, 812 edges, 15 relations
python -m eval.completeness                  # 0 recall defects across the 9 scoreable dev questions
```

Ask a real question, with a UI, once the graph/answer setup above is installed:

```
python -m ui.server --port 8000   # http://localhost:8000
```

`ui/` is stdlib `http.server` since 2026-09-08 (comparison dossier "Two
Routers, One Corpus", ported from a sister project's design) - no
framework, no third-party package, `ui/requirements.txt` is intentionally
empty.

No `OPENROUTER_API_KEY` required to try it — without one, answers fall back
to a deterministic templated sentence built from the same verified evidence
(see `docs/decisions.md` ADR-020, `ui/README.md`).

### Or: one double-click, in Docker

`Delphi.bat` (Windows) / `Delphi.sh` (Linux/Mac) build the image, start the
container, and open the browser automatically — needs Docker Desktop and
Python installed, nothing else. A standalone binary that needs neither
Python nor a manual `pip install` can be built from `launcher/launcher.py`:
`launcher/build_linux_binary.sh` on Linux (built and verified in this
project's own dev environment), `launcher/build_windows_exe.bat` on Windows
(one Windows-side step — PyInstaller does not cross-compile, so a real
`.exe` cannot be produced from this project's Linux dev environment). See
`launcher/README.md` for all of this, and `docs/decisions.md` ADR-021 for
why it's built this way.

`data/samples/` has a small, hand-verified example (traced by hand against
the real archive, including the one measured same-tier conflict) of what a
correct `Fact` file looks like — both teams can build against it before the
other team's pipeline exists.

## Status

Ingestion, OCR, wiki parsing, the graph store, cross-tier and same-tier
conflict detection, and traversal are ported from a sister prototype and
re-verified against this repo's own copy of the corpus (see
`docs/decisions.md` ADR-017/ADR-018). The question router
(`graph/src/query/router.py`), the answer writer (`graph/src/answer/writer.py`),
and a minimal UI (`ui/`) are built on top of that (ADR-019/ADR-020), and the
whole thing is packaged for a one-double-click launch in Docker
(`Dockerfile`, `docker-compose.yml`, `launcher/`, ADR-021) —
**verified against a real Docker build and a real live question** once
Docker was installed the same day (see ADR-021/ADR-022; that run also
caught and fixed a real crash bug in the OpenRouter client). The
AI-reading-assistant escalation path and the extraction→graph merge are
both built now too (ADR-026, ADR-026(b) — the graph merges `data/facts/`
alongside `wiki/`, and as of 2026-09-02 that covers 70 of the 152 non-wiki
canonical documents; see `docs/limitations.md` for exactly which ones
don't and why). See `docs/TODO.md` for what's still open (the remaining
uncovered documents, human review of the answer key, and building the
actual `Delphi.exe` on a Windows machine — still the one piece nothing
here can verify).
