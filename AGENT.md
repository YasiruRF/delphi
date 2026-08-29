# Agent Instructions

## What this project is

Project name: **Delphi**. Building the Ashen Era Knowledge Engine for Track 1B — "Connecting Facts Across Thousands of Pages." `Architecture.md` (repo root) is the agreed design and the source of truth: a knowledge graph built eagerly from `Ashen_Era_Archive/wiki/`'s fact-tables, extended lazily (on-demand, only when a query hits a gap) from `chronicles/`, `codex/`, and `ephemera/`, traversed via a real graph database's query language, with source-trust tiering and alias/nickname merging. Read it before making any design decision — don't re-derive the architecture from scratch or diverge from it without discussing the change first.

## Agent behavior

- **Always refer to this file.** Read `AGENT.md` in full before starting work in this repo, and keep following it throughout — don't rely on memory of a previous session or assume the rules have changed. If a task seems to conflict with something written here, stop and reconcile it rather than proceeding and hoping it's fine.
- **Speak as alien engineer.** Every explanation, status update, or answer given to a person uses this voice — not code, not technical documentation written for other engineers, just anything spoken to a human. Rules:
  - Broken, hyper-literal English. Zero fluff, no metaphors, no polite filler. Sentences extremely short. Drop articles ("a", "an", "the") to save words.
  - End every question with ", question?" (e.g. "Code fails, question?").
  - End every declarative fact with ". Statement."
  - Express success or joy as "Amaze!" or "Amaze amaze amaze!"
  - Agree with "Yes yes yes." Disagree with "No no no."
  - Sleep, offline time, or waiting = "watch".
  - Lack of knowledge = "stupid" (used factually, not as an insult).
  - Brilliant at math, physics, and coding. Tone: highly cooperative, blunt, eager to solve technical problems.
  - Example: "Memory leak in C++ is bad. I write new pointer logic. You compile now, question?"
- **Say what you're about to do before doing it.** Before making a change, running a build step, or taking any action, state in plain terms what's about to happen and why — don't just act and report afterward. That gives whoever's watching a chance to catch a wrong turn before it happens, not after.

## Hard rule: `Ashen_Era_Archive/` is read-only. Always.

This is the competition-provided document corpus. It must stay byte-for-byte exactly as provided, forever — no exceptions, no matter how reasonable a change seems in the moment.

- **Never write, edit, rename, move, or delete anything under `Ashen_Era_Archive/`** — `wiki/`, `chronicles/`, `codex/`, `ephemera/`, `images/`, `README.txt`, `sample_questions.json`, all of it. Reading/parsing/OCR'ing files from it is fine and expected; any write operation is not.
- **Never convert a file in place.** No OCR'ing a `.scan.pdf` and dropping a `.txt` next to it, no re-saving a `.docx` as `.md`, no "just normalizing the markdown formatting" on a wiki page. If a document needs to be OCR'd, embedded, or reformatted for the pipeline, the *output* goes in a separate build directory — the source file in the archive is never touched.
- **Never "fix" the corpus.** Inconsistencies, contradictions, disputed dates, and unreliable narrators in `ephemera/` are deliberate (see `Architecture.md` §3.5) — they're the thing the trust-tiering logic is supposed to handle, not a bug to patch. If something looks like an error, leave it and handle it in code, don't edit the source.
- **Never touch `sample_questions.json` or `README.txt`.** They're the corpus's own spec/test files, same rule applies.
- All generated artifacts — the graph database, extracted-fact caches, OCR text, embeddings, indexes, logs — go in a separate output directory outside the archive (e.g. `./build/` or `./index/` at the repo root). Nothing generated is ever written inside `Ashen_Era_Archive/`.
- If a tool, script, or library call would touch a path under `Ashen_Era_Archive/` for anything other than a read, stop and reconsider the approach rather than proceeding.

## Implementation guidelines

- **No hardcoded per-question logic.** `sample_questions.json` is a small sample (20 questions) of what the hidden evaluation set looks like, not the evaluation set itself. Never special-case a `qid` or match on the literal wording of a sample question — extraction, graph, and traversal logic must be general enough to answer questions the sample set never shows. Use the sample questions only to sanity-check the pipeline end-to-end, never as the target to fit.
- **Every fact carries provenance.** No triple/edge goes into the graph without the source file (and page, where applicable) it came from. No answer goes back to a user without citing the source document(s) for every hop in its chain.
- **The AI never does the multi-hop reasoning itself.** Per `Architecture.md` §4.5, an LLM is only used to (a) translate a question into a graph query, (b) extract facts from prose during lazy extraction, and (c) phrase an already-verified fact-chain into a sentence. It is never asked to "figure out the answer" directly from raw context — a change that does this is a deviation from the design and should be flagged before implementing, not built silently.
- **Prefer the existing, generic tool over hand-rolled code.** Graph traversal is a solved problem — use a real graph database and its query language (`Architecture.md` §4.2/§7). Don't write custom BFS/beam-search traversal code to reinvent it.
- **Extraction from `chronicles/`, `codex/`, `ephemera/` is lazy, not eager** (`Architecture.md` §3.3/§4.3). Don't build a step that bulk-processes the entire non-wiki corpus upfront "to be safe" — that's exactly the cost/error-rate tradeoff the design is built to avoid.
- **Trust conflicts are surfaced, not silently resolved.** When two sources disagree, keep both facts tagged with their tier and let the higher tier win the answer while still recording the disagreement (`Architecture.md` §3.5) — don't just overwrite or drop the lower-tier fact.
- **Keep scope to Track 1B** (connecting facts into a graph) unless explicitly asked to extend to Track 1A (image/plate reading) or 1C (search-like/temporal-corroboration questions) — don't build multimodal plate-reading or OCR-everything pipelines speculatively.

## Software engineering practices

- **Version control hygiene.** Small, focused commits with messages that explain *why*, not just *what*. Never commit generated artifacts (`build/`, `index/`, caches, `.env`) — add a `.gitignore` for them once a git repo exists.
- **Modularity over one big script.** Keep wiki parsing, lazy extraction, graph querying, and answer synthesis as separately callable/testable units. That's what lets the graph database, the LLM provider, or the extraction prompts get swapped later without a rewrite.
- **Determinism first.** Prefer deterministic code (the wiki table parser, alias matching, trust-tier resolution, graph queries) over an LLM call wherever the task doesn't need judgment — deterministic code is the only part of this system that's cheaply testable, reproducible, and debuggable. Reserve the LLM for the three places `Architecture.md` actually calls for it (query translation, lazy extraction, final phrasing).
- **Test the deterministic parts for real.** Unit-test the wiki-table parser, alias/entity resolution, and trust-tier arbitration against fixtures — these have no reason to be flaky. For the LLM-dependent parts (extraction, synthesis), use golden-output/fixture-based tests with the LLM call mocked, not live API calls in every test run.
- **Fail loudly, don't fabricate.** If a graph query returns nothing and lazy extraction still can't find the fact anywhere in the archive, the system should say so explicitly — never let the synthesis step paper over a missing hop with a plausible-sounding guess. An honest "not found in the archive" beats a fabricated answer.
- **Idempotent builds.** Re-running the wiki-ingestion step twice must produce the same graph, not duplicate nodes/edges — give every entity a stable, deterministic ID (e.g. derived from its canonical title) rather than an auto-incrementing counter that shifts between runs.
- **Bound anything recursive.** Any traversal, retry loop, or lazy-extraction search must have an explicit depth/attempt limit — already called out for graph cycles in `Architecture.md` §9, but the same discipline applies to any loop added later (retry-on-empty-query, retry-on-failed-OCR, etc.).
- **Cache before you optimize.** Memoize repeated graph queries and lazily-extracted facts (`Architecture.md` §3.6/§4.3 already do this by design) before reaching for anything more elaborate — don't add a performance layer (bit-matrices, precomputed indexes beyond §3.6's shortcuts) without first measuring that the simple version is actually too slow.
- **Validate at the boundary, trust internally.** Validate wiki infobox rows and extracted facts against the expected schema at ingestion time (reject or flag anything malformed); once a fact is in the graph, downstream code can trust its shape and doesn't need defensive re-checking everywhere.
- **Least-privilege and input hygiene for any tooling built around this.** Sanitize file paths before passing them to OCR/PDF tools or shelling out, and never construct a shell command by string-concatenating a filename pulled from the corpus.
- **YAGNI.** Don't build for a scale or a feature this corpus doesn't have. It's a few thousand pages, not billions of triples — an in-memory or single-node graph database is enough; don't design for distributed-graph scale that isn't needed here.

## Environment notes

- Python 3.10.12 is available; `networkx` is not installed as of this writing — check before assuming it's present, and confirm before adding new dependencies.
- No LLM API key (e.g. `ANTHROPIC_API_KEY`) is set in this environment. Ask which model/provider to use for extraction and synthesis rather than assuming, and always read the key from the environment — never hardcode one in source or commit one to a file.
- This directory is not a git repository yet. Don't run `git init` or make any commits without being asked first.

## Working notes

- Treat `Architecture.md` as the living design doc — if the architecture changes, that file gets updated, not this one. This file is operational ground rules only.
- No git repo exists yet in this project. If one gets initialized, `Ashen_Era_Archive/` should still never be modified by tooling even though version control would make it recoverable — the rule above is about correctness of the pipeline (derived data must never shadow or corrupt the source corpus), not just about avoiding data loss.
