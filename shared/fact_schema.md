# The Fact contract

This is the one interface between the two teams. The extraction team (`extraction/`)
produces facts in this shape. The graph team (`graph/`) consumes facts in this shape.
Neither team needs to read the other team's code — only this document and the
JSON Lines files that follow it.

Changing this schema is a joint decision, not a one-team decision — both teams
depend on it staying stable while they build in parallel. If a field needs to
change, agree on it across teams first, then update this file and `fact_schema.py`
together.

**Revised 2026-08-31.** The original schema was a flat (subject, relation,
object) triple. Measurement against the real corpus (`docs/decisions.md`
ADR-009 through ADR-016, ported from a sister prototype and re-verified here)
found the archive routinely does not fit that shape — a two-argument clause
("Fought in X for Y"), a `since <year>` qualifier that is part of what a dev
question asks about, a field name that repeats within one page, and a page
that denies a relation rather than merely staying quiet about it, all lose
information under a flat triple. The fields below were extended to carry all
four, mirroring `graph/src/graph_store/schema.py`'s `Edge` on purpose — a
`Fact` should convert to an `Edge` losslessly.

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
that goes in `data/facts/`, which is *also* committed (ADR-026, unlike most
generated output in this repo) so a judge with no `OPENROUTER_API_KEY` still
gets a graph built from real facts rather than a silently wiki-only one.

**Wiki facts are the one exception to the JSONL handoff.** `graph/src/wiki_parser/`
reads `Ashen_Era_Archive/wiki/*.md` directly and constructs `Fact`/`Edge` objects
in-memory — see `graph/README.md` "What this owns". The JSONL boundary exists for
what `extraction/` produces from `chronicles/`, `codex/`, and `ephemera/`.

## Fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `subject` | string | yes | The entity the fact is about, as named in the source (e.g. `"Ederon Fellgard"`). |
| `relation` | string | yes | The relationship label, lowercase snake_case (e.g. `"member_of"`, `"victor_of"`, `"lair"`, `"ruled_by"`, `"seat"`, `"mentor_of"`). Reuse an existing relation name from `config/relations.yaml` where the meaning matches — don't invent a synonym for something that already has a name; 109 measured field names collapse to 15 relations, and inventing a sixteenth for a variant spelling undoes that. |
| `object` | string | yes | The other side of the relation, as named in the source (e.g. `"The Iron-Ring Cartel"`), or a literal value. |
| `object_type` | `"entity"` \| `"literal"` | yes | `"entity"` if `object` names another node the graph should link to; `"literal"` if it's a plain value with nothing further to link. |
| `source_file` | string | yes | Path to the source document, relative to `Ashen_Era_Archive/` (e.g. `"wiki/ederon_fellgard.md"`). Never a path outside the archive. |
| `source_tier` | integer, 1–4 | yes | Trust tier per `Architecture.md` §3.5 / `config/authority.yaml`: `1` = codex/annals, `2` = wiki, `3` = chronicles/novels, `4` = ephemera. Determined by which archive folder `source_file` is under. |
| `extracted_by` | `"wiki_table_parser"` \| `"exact_name_match"` \| `"claim_extractor"` \| `"ai_reading_assistant"` | yes | How this fact was produced. The first three are deterministic — a table cell, a plain-text mention resolved by exact match on a known entity name (never fuzzily, ADR-011), or `extraction/src/extractor/claims.py`'s subject-anchored prose extraction. `"ai_reading_assistant"` is the one non-deterministic source, used only when a genuine gap survives the other three. |
| `source_excerpt` | string \| null | no | The exact sentence or snippet that supports this fact. Strongly recommended for anything not pulled from a wiki infobox row, since that's the only way a human can check an extracted fact. |
| `confidence` | number, 0.0–1.0 \| null | no | Only meaningful for `"ai_reading_assistant"` facts. Omit (or `null`) for deterministic facts — they don't need one. |
| `field_name` | string \| null | no | The infobox field name, or a short label for the prose cue (e.g. `"claim_extractor:subject-anchored"`), this came from. |
| `row` | integer \| null | no | 0-based row index within the source table, for pages where the same `field_name` repeats — `the_ashen_vanguard.md` has three `Belligerent` rows, and a Fact keyed only on `(subject, relation)` loses two of three (ADR-009 amendment, F-018). |
| `template` | string \| null | no | Which of the twelve cell templates produced this (ADR-010), when the fact came from a table cell. |
| `qualifier` | string \| null | no | The second argument of a **ternary** fact. `"Fought in [[X]] for [[Y]]"` is one fact with `object=X` (the conflict) and `qualifier=Y` (the faction) — do not emit a second Fact from `subject` to `Y`; that asserts a relation the source never stated (ADR-010 #1). Both word orders occur in the corpus, so the two arguments are told apart by type, never by position. |
| `year` | integer \| null | no | An in-world year attached to the fact, e.g. `356` from `", since 356 AS"`. Dev question `1b_003` asks specifically for the relic held *since* a given year — the qualifier is load-bearing and must not be glued into `object`. |
| `year_kind` | `"since"` \| `"in"` \| null | no | How `year` relates to the fact. |
| `assertion` | `"asserts"` \| `"denies"` \| `"secret"` | no, defaults to `"asserts"` | Whether the source is asserting the relation, denying it, or recording it as clandestine (the corpus's "Secretly sells intelligence to [[X]]" template). **A page can be silent on a relation (never discusses it) or can affirmatively exclude one while discussing the relation type — only the second is `"denies"`.** Conflating the two is a measured failure (`docs/failures.md` F-014): `wiki/the_iron_ring_cartel.md` keeps a `victor_of` list, excludes the Purge of Blackport from it, and says so in prose — that is a denial and must be recorded as one, not dropped as if the page never mentioned victories at all. See `graph/src/trust/conflicts.py` for how this is used. |

## Example

The measured same-tier conflict (`docs/decisions.md` ADR-013 CORRECTION),
as `Fact`s — see `data/samples/wiki_chain_ederon_fellgard.jsonl` for the full,
executable version of this:

```json
{"subject": "The Iron-Ring Cartel", "relation": "victor_of", "object": "The Winter Reckoning", "object_type": "entity", "source_file": "wiki/the_iron_ring_cartel.md", "source_tier": 2, "extracted_by": "wiki_table_parser", "field_name": "Victor of", "row": 4, "template": "link_list", "assertion": "asserts"}
{"subject": "The Purge of Blackport", "relation": "victor", "object": "The Iron-Ring Cartel", "object_type": "entity", "source_file": "wiki/the_purge_of_blackport.md", "source_tier": 2, "extracted_by": "wiki_table_parser", "field_name": "Victor", "row": 5, "template": "bare_link", "assertion": "asserts"}
{"subject": "The Iron-Ring Cartel", "relation": "victor_of", "object": "The Purge of Blackport", "object_type": "entity", "source_file": "wiki/the_iron_ring_cartel.md", "source_excerpt": "This record establishes participation without assigning the Cartel the status of victor.", "source_tier": 2, "extracted_by": "claim_extractor", "assertion": "denies"}
```

Note the third row: the Cartel's own page is the `source_file` for a **denial**,
not for silence. Dropping this row (as the pre-2026-08-31 version of this
fixture did — see `docs/failures.md` F-021) makes the Purge's `victor` claim
look uncontested, which it is not.

A ternary fact, showing `qualifier`:

```json
{"subject": "Brannoc Ironmere", "relation": "fought_in", "object": "The Accord of Mournthrone", "object_type": "entity", "qualifier": "The Bleeding Crown", "source_file": "wiki/brannoc_ironmere_the_red_handed.md", "source_tier": 2, "extracted_by": "wiki_table_parser", "field_name": "Military action", "template": "two_argument_clause", "assertion": "asserts"}
```

## What each team owns vs. what's shared

- **Not shared:** how extraction finds and OCRs a document, which LLM prompt it uses (`extraction/`); how the graph traverses, routes a question, or writes the final sentence (`graph/`). Those are internal to each team's folder — build them however works.
- **Shared, frozen unless both teams agree:** the fields above, the on-disk JSONL convention, and the trust-tier mapping. Also shared, but for a narrower reason (see each module's own docstring): `shared/entities.py` (canonical-key normalisation — extraction's claim extractor and graph's wiki parser must resolve names against the *same* key space or they silently diverge) and `shared/text.py` (the negation-construction guard both the eval scorer and the conflict detector use to tell a denial from an assertion).

See `fact_schema.py` in this same folder for a small, dependency-free Python
implementation of this contract (a `Fact` type plus JSONL read/write helpers) —
using it is optional, but both teams reading/writing exactly this shape is not.
