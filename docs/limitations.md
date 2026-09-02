# Known limitations

Honest account of what the system does not do, and of defects in the source
material that we cannot fix from our side. Kept current as we find things.

> **Provenance note, added 2026-08-31.** Ported alongside the code and the
> rest of `docs/` from a sister prototype measured against this same corpus
> (see `docs/decisions.md` ADR-017). The query layer and UI section below was
> added the same day, once `graph/src/query/router.py`,
> `graph/src/answer/writer.py`, and `ui/` existed to measure.

---

## Corpus defects (not ours to fix)

### Scanned tables are clipped in the source images

Several of the 17 scanned ephemera render wide tables that run off the right
edge of the page image. For example, in
`muster_roll_concerning_hollowvale.scan.pdf` the title reads
`MUSTER ROLL OF HOLLOWVALE, HOLLOWREACH, AND THE SALT-BLIND LE` and the table
header ends `| Strength or Threat | Rem`, both cut mid-word by the page boundary.

We verified this is the source image, not our extraction or our OCR: the JPEG
embedded in the PDF is 1240x1754 and the text is physically absent from it. The
transcription is faithful to what is visible, which is the correct behaviour -
inventing the missing words would be worse.

**Impact: low.** In the cases we inspected, the figures also appear in the
surrounding prose, which is not clipped. The Hollowvale garrison, missing from
the clipped table row, is stated plainly in the warden's notes below it: *"The
7,594 troops recorded against it are its declared garrison."*

**Mitigation:** none attempted. A system that guessed at clipped text would
fabricate evidence, which is precisely the failure mode this project exists to
avoid.

---

## System limitations

### OCR output is model-dependent

Transcriptions were produced by three different Gemini models, because the
free-tier daily quota is per model and we rotate through them (see ADR-007).
One document was transcribed across two models. Output is committed to
`ocr_cache/` so results are pinned and reproducible, but a re-run with
`--force` on a different day could produce slightly different text.

`OCRResult.model` records every model that contributed to each document, rather
than claiming a single one.

### Ephemera scans are treated as independent documents

Two scans share a filename stem with a digital document
(`field_report_concerning_cerys_sablewood_the_ashen`,
`interrogation_record_concerning_hesper_wrenfield`). Because same-stem ephemera
are demonstrably different documents (ADR-003), we treat the scan as its own
document rather than as an image of the digital one. If the corpus intended them
as the same document, we double-count those two sources.

We judged this the safer error: treating two genuinely different documents as
one hides a competing claim from the conflict resolver, whereas treating one
document as two slightly over-weights it. Worth re-checking once the OCR text
can be compared against the digital twin.

### The graph now merges `extraction/` output too, but coverage of non-wiki prose is still partial

**Updated 2026-09-02 (ADR-026(b)).** This used to say the graph only held
`wiki/` evidence. That changed: `build_graph()` still filters its own pass
to `unit.collection == "wiki"`, but gained an additive `_merge_facts` step
(the actual `ADR-026`, cited elsewhere in this repo but never itself
written up here - see ADR-026(b)'s numbering note) that reads
`data/facts/*.jsonl` and merges `extraction/`'s facts into the same graph
afterward.

The remaining gap is upstream, in how much of the non-wiki corpus
`extraction/src/extractor/run_extraction.py` has actually turned into
`Fact`s: of 152 non-wiki canonical documents (chronicles/codex/ephemera),
only 74 ever contain a paragraph naming 2+ known entities (the deterministic
prefilter `find_relation_candidates` requires to consider a document at
all - the other 78 have nothing this pipeline could extract regardless of
effort). As of this update, 70 of those 74 candidate documents have
produced real facts (`data/facts/` has 70 files, 545 facts; the graph has
117 entities / 812 edges, up from the old wiki-only 267).

The remaining 4 candidate documents produce zero facts, and - traced back
to their actual candidate paragraphs, not just the rejection reason - all
4 are correct zeroes, not lost evidence:

- `ephemera/contract_concerning_pale_stag_of_omens.txt` names Maelis
  Wrenfield and the Pale Stag of Omens together, but the passage is a writ
  that explicitly *denies* any connection between them ("It creates no
  claim that Maelis Wrenfield has met, handled, named, or otherwise dealt
  with the creature"). Nothing should be extracted here; the model tried
  anyway and named Wrenfield's own job title (`Gaoler`) as the object,
  correctly rejected as not a graph entity.
- `ephemera/field_report_concerning_korvath_greyfen.docx`'s one candidate
  sentence is the report author's meta-commentary ("I was instructed to
  examine the surviving references to Korvath Greyfen, Hesper Wrenfield,
  and Ignatz Marrowgate...") - three names co-mentioned as the report's
  subjects, not related to one another. The model emitted a line with an
  empty `subject` instead of emitting nothing.
- `ephemera/interrogation_record_concerning_lantern_moth_swarm.txt`'s only
  candidate paragraph is its own title heading (three creature names in a
  heading, no sentence asserting anything about them).
- `ephemera/auction_catalogue_concerning_morwenna_vosgard.txt` lists all
  five known factions and says plainly "Whether any would claim this
  material is not recorded. Whether any would deny it is likewise not
  recorded." The model serving this batch
  (`nvidia/nemotron-3-super-120b-a12b:free`) reasoned its way to the
  correct answer (nothing to extract) but wrote that reasoning out as
  prose instead of emitting empty JSON Lines output.

In short: `find_relation_candidates`'s "2+ known entities in one
paragraph" prefilter cannot distinguish co-mention from an actual
relational claim, so it will keep escalating the odd zero-relation
paragraph to a model - harmless, since the closed-vocabulary/substring
checks correctly produce zero facts from it either way, just sometimes via
a rejected malformed line rather than a clean silent skip. The one
concrete, low-priority follow-up is dropping
`nvidia/nemotron-3-super-120b-a12b:free` from `MODEL_ROTATION` (or
tightening the prompt) purely to keep extraction logs free of
chain-of-thought noise - not because it is losing facts. See
`docs/decisions.md` ADR-026(b) for the full trace of each case.

Net: an answer today draws on all of `wiki/`, plus every non-wiki document
that both (a) contains extractable relational prose and (b) the model
successfully structured - which is no longer "wiki only," and, as far as
this session could measure, is not missing any real evidence either (the
78 non-candidate documents have nothing extractable by design, and the 4
zero-output candidates above have nothing extractable in fact). Re-run
`python -m extraction.src.extractor.run_extraction --force` after any
further fix to `extraction/src/extractor/prose.py` - it replays from the
OpenRouter response cache first, so a fix that only changes *validation*
(not the prompt) costs no quota to re-check corpus-wide.

### Literal attribute values are recognized but never stored - for wiki as much as extraction

**Added 2026-09-02.** A question shaped as "what number/date/value does X
have" - a founding year, a garrison size, an artifact's attunement cost, a
war's casualty count, a character's birth year - cannot be answered today,
for *any* source, wiki included. This is not a coverage gap in `extraction/`;
it is a `Node`/`Edge` schema gap that applies everywhere.

`config/relations.yaml`'s `attributes:` list names over 30 such field
names (`Founded`, `Garrison strength`, `Born`, `Died`, `Forged`,
`Attunement cost`, `Casualties`, `Casualty figure`, ...) - listed
explicitly so a field carrying a literal value is not mistaken for an
unmapped one, per the file's own comment. But `RelationMap.is_known()`
only ever answers "is this a relation, an attribute, or unknown" for
`extraction/src/parsers/pipeline.py`'s unmapped-field reporting; nothing
downstream keeps the *value* anywhere. Both `graph/src/wiki_parser/` (for
wiki infobox rows) and `extraction/src/extractor/prose.py`'s docstring
(for non-wiki prose - "No literal-attribute facts... the current
Node/Edge schema has nowhere to put a literal value anyway", ADR-026)
read past these fields and drop them.

Measured, live: "When was Marrowwatch founded?" resolves the entity, cues
no relation, and falls through to the `profile` fallback (ADR-023) -
every one of Marrowwatch's 13 known *relations* (`in_region`, `ruled_by`,
`serves_at`, ...), but never the year, even though it is sitting in two
places this system has already read:
- `Ashen_Era_Archive/wiki/marrowwatch.md` line 10: `| Founded | 280 AS |`,
  the wiki's own infobox table.
- `data/facts/ephemera__contract_concerning_morwenna_morvain_txt.jsonl`
  (this session's extraction run): `"source_excerpt": "Marrowwatch was
  founded in 280 AS in The Ash Wastes."`

**Not attempted.** Fixing this means a new fact shape (entity + attribute
name + literal value, not entity-to-entity), wired through both
`wiki_parser` and `claims.py`/`prose.py`, plus router cueing for
attribute-shaped questions and answer-writer phrasing for a bare value
instead of a chain. A real architecture extension across both teams, not
a bug fix - logged here per the project owner's own call to track it
rather than build it immediately.

### A tied `any_of` result can go unresolved even with a working chain

**Added 2026-09-02.** "What is Gareth Ironmere's place of service?" is a
question `router.py` resolves correctly as far as finding evidence -
`serves_at`/`housed_in`/`forged_at` all cue, traversal finds candidate
chains - but two distinct end nodes (Crookgate Keep, via one path; Emberdeep,
via another) survive the tie-break equally, and `route_question` returns
`any_of` rather than picking one. `write_answer` then produces "Multiple
valid answers found" followed by every tied chain concatenated, rather
than a single citable sentence. Not investigated further this session
(the tie-break's own logic in `router.py` around `_select_candidates` and
the two-end-node case would need tracing against this specific example to
say whether it's a genuinely ambiguous question or a tie-break gap) -
logged to fix later per the project owner's own call.

### The question router's relation vocabulary is exactly `config/relations.yaml`'s own words

`graph/src/query/router.py` cues a relation only when the question contains
one of that relation's field names, its own name, or its inverse's name (plus
a small, explicit suffix-stripper and one irregular-verb pair - "win"/"won" -
added after being measured missing; see ADR-019). A question using a
paraphrase the corpus's own vocabulary never uses - "dominion" for
`ruled_by`, say - will under-resolve: the router still answers, but only as
far as the relations it could actually cue, which may stop one hop short of
what a human reader would infer. This is a deliberate trade (extending the
cue list without a measured gap would risk exactly the false-positive
collisions ADR-019's "Winter Reckoning" check exists to avoid), not an
oversight - and it means the router will get some paraphrased dev/hidden
questions honestly wrong (returns a shorter, correct-as-far-as-it-goes chain)
rather than fabricating the missing hop.

**Update, 2026-08-31 (ADR-023):** this only applies when *some* relation is
cued but not the one that would complete the chain. When *no* relation is
cued at all - the question named an entity and nothing else, "Who is X?" -
the router now falls back to a `profile`: every fact the graph has about
that entity, handed to the answer writer's model to select from and phrase.
This does not fully close the gap above (a question that names one relation
imprecisely still stops at that one relation, it does not fall through to a
full profile), but it does mean a zero-cue question is no longer an
unhelpful abstain.

### The answer writer's model phrasing needs an `OPENROUTER_API_KEY`

Without one (this dev environment has none - see `.env.example`),
`graph/src/answer/writer.py` falls back to a deterministic templated
sentence built from the identical verified chain the model prompt would
have received (`AnswerResult.phrasing == "template"`) - correct and
citable, just less fluent prose. The UI shows which path produced an
answer. Not a defect to fix; a documented degradation path, per ADR-020.

### Index build is slow on a fresh Voyage account

Roughly two hours, throttled to the 3 requests / 10,000 tokens per minute that a
Voyage account without a payment method receives. Adding a card removes this
(the 200M free tokens still apply; the card is identity verification only) and
`VOYAGE_TIER=paid` disables the throttle. Embeddings are cached by content hash,
so this is a one-time cost.
