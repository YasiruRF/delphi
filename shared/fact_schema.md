# The Fact contract

This is the one interface between the two teams. The extraction team (`extraction/`)
produces facts in this shape. The graph team (`graph/`) consumes facts in this shape.
Neither team needs to read the other team's code — only this document and the
JSON Lines files that follow it.

Changing this schema is a joint decision, not a one-team decision — both teams
depend on it staying stable while they build in parallel. If a field needs to
change, agree on it across teams first, then update this file and `fact_schema.py`
together.

## Where facts live on disk

Extracted facts are written as **JSON Lines** (one JSON object per line) under
`data/facts/`. One file per source document is the convention, e.g.:

```
data/facts/wiki__ederon_fellgard.jsonl
data/facts/ephemera__letter_concerning_ashreach.jsonl
```

`data/samples/` holds a handful of committed, hand-checked example fact files
(real facts, verified against the archive) that both teams can use as test
fixtures without running the real pipeline. Don't put bulk generated output there —
that goes in `data/facts/`, which is git-ignored.

## Fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `subject` | string | yes | The entity the fact is about, as named in the source (e.g. `"Ederon Fellgard"`). |
| `relation` | string | yes | The relationship label, lowercase snake_case (e.g. `"member_of"`, `"victor_of"`, `"lair"`, `"ruled_by"`, `"seat"`, `"mentor_of"`). Reuse an existing relation name from another fact file where the meaning matches — don't invent a synonym for something that already has a name. |
| `object` | string | yes | The other side of the relation, as named in the source (e.g. `"The Iron-Ring Cartel"`), or a literal value (e.g. `"2598"`, `"319 AS"`). |
| `object_type` | `"entity"` \| `"literal"` | yes | `"entity"` if `object` names another node the graph should link to; `"literal"` if it's a plain value (a number, a date, free text) with nothing further to link. |
| `source_file` | string | yes | Path to the source document, relative to `Ashen_Era_Archive/` (e.g. `"wiki/ederon_fellgard.md"`, `"ephemera/letter_concerning_ashreach.docx"`). Never a path outside the archive. |
| `source_excerpt` | string | no | The exact sentence or snippet that supports this fact — what a citation would quote. Strongly recommended for anything not pulled from a wiki infobox row, since that's the only way a human can check an AI-extracted fact. |
| `source_tier` | integer, 1–4 | yes | Trust tier per `Architecture.md` §3.5: `1` = official codex/annals, `2` = wiki, `3` = chronicles/novels, `4` = ephemera. Determined by which archive folder `source_file` is under — `codex/` → 1, `wiki/` → 2, `chronicles/` → 3, `ephemera/` → 4. |
| `extracted_by` | string | yes | How this fact was produced: `"wiki_table_parser"` (deterministic, from an infobox row) or `"ai_reading_assistant"` (LLM-extracted from prose). Lets the graph team know which facts can be trusted without question and which carry extraction risk. |
| `confidence` | number, 0.0–1.0 | no | Only set for `"ai_reading_assistant"` facts. Omit (or `null`) for deterministic facts — they don't need one. |

## Example

```json
{"subject": "Ederon Fellgard", "relation": "member_of", "object": "The Iron-Ring Cartel", "object_type": "entity", "source_file": "wiki/ederon_fellgard.md", "source_excerpt": "Ederon Fellgard... is a member of [[The Iron-Ring Cartel]]", "source_tier": 2, "extracted_by": "wiki_table_parser"}
{"subject": "The Iron-Ring Cartel", "relation": "victor_of", "object": "The Leaden Accord", "object_type": "entity", "source_file": "wiki/the_iron_ring_cartel.md", "source_excerpt": "Victor of: [[The Winter Reckoning]]; [[The Leaden Accord]]", "source_tier": 2, "extracted_by": "wiki_table_parser"}
```

## What each team owns vs. what's shared

- **Not shared:** how extraction finds and OCRs a document, which LLM prompt it uses, what graph database the graph team picks, how the query engine ranks candidate paths. Those are internal to each team's folder — build them however works.
- **Shared, frozen unless both teams agree:** the fields above, the on-disk JSONL convention, and the trust-tier mapping (which archive folder → which tier).

See `fact_schema.py` in this same folder for a small, dependency-free Python
implementation of this contract (a `Fact` type plus JSONL read/write helpers) —
using it is optional, but both teams reading/writing exactly this shape is not.
