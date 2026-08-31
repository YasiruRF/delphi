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

### The graph only holds `wiki/` evidence today

`graph/src/graph_store/build.py`'s `build_graph` filters ingestion to
`unit.collection == "wiki"`; whatever `extraction/` eventually writes to
`data/facts/` is not merged into the graph yet. Consequence: the question
router (`graph/src/query/router.py`) and `graph/src/trust/authority.py`'s
cross-tier ranking can only ever operate on facts the wiki tables state -
`graph/src/trust/conflicts.py`'s same-tier check still works fully, because
its one measured conflict is `wiki/` vs. `wiki/`, but a dated-attribute
conflict `extraction/src/extractor/claims.py` finds in the codex/chronicles/
ephemera never reaches a traversal or an answer today. Not a silent gap -
router/writer code and ADR-019 both say so - but worth stating here plainly:
answers are only as complete as the wiki corpus, until extraction output is
merged into the graph (a separate, larger piece of work, not started).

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
