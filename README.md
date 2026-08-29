# Delphi

Knowledge engine for Track 1B ("Connecting Facts Across Thousands of Pages")
of the SLIIT Codefest 2026 AI competition. Full design: `Architecture.md`.
Standing rules for anyone/anything working in this repo: `AGENT.md` — read
that before touching anything, especially the rule that `Ashen_Era_Archive/`
is read-only, always.

## Layout

```
Ashen_Era_Archive/   the document corpus — READ-ONLY, never modify
Architecture.md      the system design (source of truth for how this works)
AGENT.md             standing rules for working in this repo
PROGRESS.md          running log of what's been built so far (whole-project milestones)
shared/              the Fact contract both teams build against
extraction/          Team 1 — OCR + prose extraction (raw docs -> Facts)
graph/               Team 2 — wiki parsing, embeddings, graph DB, querying (Facts -> answers)
data/                where the two teams' work meets
scripts/             whole-pipeline glue, for once both sides exist
```

## The two-team split

- **`extraction/`** turns raw documents (`chronicles/`, `codex/`, `ephemera/`
  — PDFs, DOCX, scanned images) into `Fact`s and writes them to
  `data/facts/`.
- **`graph/`** turns `Fact`s (its own wiki-table parsing, plus whatever
  `extraction/` writes to `data/facts/`) into a queryable graph, and answers
  questions from it.

The two teams never need to read each other's code, and never need to run at
the same time to make progress — the only thing that has to stay stable
between them is `shared/fact_schema.md`. Each team's own `README.md` has the
detail; each has its own `requirements.txt` so dependency choices don't
collide.

Recommended: give each team its own virtualenv (`python -m venv .venv` inside
`extraction/` and inside `graph/`) rather than sharing one — keeps dependency
conflicts from ever becoming a shared problem, and matches how independently
the two folders are meant to be developed.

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

# shared contract — either team can check this any time
pytest shared/test_fact_schema.py
```

`data/samples/` has a small, hand-verified example (traced by hand against
the real archive) of what a correct `Fact` file looks like — both teams can
build against it before the other team's pipeline exists.
