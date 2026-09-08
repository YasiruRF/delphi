# Architecture Decision Record

Decisions are recorded as they are made, with the evidence that drove them.
Where a measurement overturned an earlier assumption, the original assumption is
kept in the record rather than quietly edited out — being wrong and finding out
cheaply is the process working.

> **Provenance note, added 2026-08-31.** ADR-001 through ADR-016 below were
> written against a sister prototype built over this same competition corpus
> (same `Ashen_Era_Archive/`, same dev questions), which took a
> deterministic-first path from the start rather than Delphi's original
> graph-database-plus-LLM-query-translation design. On 2026-08-31, Delphi's
> `Architecture.md` was revised to adopt the measured conclusions here (see
> its own revision note), and the corresponding code was ported into this
> repo's `extraction/` and `graph/` folders, re-verified against this
> repo's own copy of the corpus (same integrity manifest, same 117
> entities / 267 edges / 7-of-7 evidence-coverage numbers reproduced fresh).
> Path references below describe the code **as originally written** and are
> left as measured history, not rewritten to match Delphi's layout; the
> mapping is: `src/graph/cells.py`→`graph/src/wiki_parser/cells.py`,
> `src/graph/{schema,build}.py`→`graph/src/graph_store/`,
> `src/graph/traverse.py`→`graph/src/query/traverse.py`,
> `src/graph/entities.py`/`src/ingest/authority.py`→
> `shared/entities.py`/`graph/src/trust/authority.py`,
> `src/ingest/{loaders,dedup,metadata,integrity,pipeline}.py`→
> `extraction/src/parsers/`, `src/ingest/ocr.py`→`extraction/src/ocr/ocr.py`,
> `src/clients/`→`shared/clients/`, `src/settings.py`→`shared/settings.py`,
> `config/`→ still `config/` at the Delphi root. New ADR-017 and ADR-018
> below record what changed *in this repo* on top of that inheritance.

---

## ADR-001 — Graph-first retrieval with vector fallback

**Problem**

Sub-track 1B asks for answers that no single document contains. Dev question
`1b_007` — *"Which accord was ultimately won by the faction of which Ederon
Fellgard is a member?"* — needs two facts from two documents:

- `wiki/ederon_fellgard.md` gives `Membership → [[The Iron-Ring Cartel]]`, and
  never mentions any accord.
- The answer requires the conflict whose `Victor` is The Iron-Ring Cartel; that
  page never mentions Ederon Fellgard.

The documents share no linking vocabulary, and hop 2 is a *reverse* lookup
(given a faction, find the conflict it won). Similarity search has no mechanism
for either.

**Options considered**

1. Pure vector RAG with a larger `k` — retrieve more and hope both documents land
   in the window.
2. Pure knowledge graph — parse relations, traverse deterministically.
3. Graph-first, vector fallback — traverse when the question is relational, fall
   back to retrieval when it is not.

**Decision**

Option 3.

**Why**

Option 1 fails structurally, not by margin: raising `k` cannot manufacture a join,
and it dilutes precision. Option 2 fails on any question that is not relational,
and we cannot assume the unpublished judging set is entirely relational — the dev
set already contains questions that are not.

Option 3 also produces the evidence path as a by-product of answering, which is
what the UI needs to show and what makes the answer auditable.

**Trade-offs**

Two retrieval systems to build and maintain instead of one, and a routing
decision that can itself be wrong. Mitigated by making the fallback trigger a set
of explicit predicates (ADR-005) rather than a judgement call.

**How we will validate it**

Three measured checkpoints on identical questions: vector-only, graph-only, then
graph+fallback. If the fallback does not measurably recover questions the graph
misses, it gets deleted rather than kept for symmetry.

*Status: accepted, unvalidated — checkpoints pending.*

---

## ADR-002 — Deterministic-first, with the LLM as a counted fallback

**Problem**

Where should the system use an LLM, and where should it use ordinary code?

**Options considered**

1. LLM-driven throughout — let a model plan retrieval and traverse.
2. Deterministic throughout — no LLM at all.
3. Deterministic first at every stage, escalating to an LLM only on explicit
   failure conditions, with every escalation counted.

**Decision**

Option 3.

**Why**

Three independent constraints point the same way.

- *Correctness*: the corpus filenames and wiki markup are perfectly regular
  (verified: 100% of 340 files match their collection's pattern). A regex extracts
  document type and subject entity exactly. Asking a model for information a
  regex already yields with certainty is slower, costs money, and is less
  reliable.
- *Defensibility*: competition rules require every team member to explain and
  modify any part of the system on demand. Nobody on this team has an ML
  background. Deterministic code we wrote is code we can defend.
- *Cost*: free-tier limits are roughly 50 requests/day without a card. A design
  spending 20 LLM calls per question cannot even be evaluated across a question
  set, let alone demonstrated live.

Counting the escalations turns an assertion into a number: *"the LLM planner
handled N% of held-out questions"* is a claim we can show.

**Trade-offs**

More code than delegating to a model, and rules that need maintaining as question
shapes vary. Accepted because the alternative is a system we cannot explain,
cannot afford to run, and cannot debug.

**How we will validate it**

The harness reports per-stage fallback rates. If the deterministic path handles
only a small fraction of held-out questions, the rules were the wrong bet and the
balance shifts toward the LLM path.

*Status: accepted, unvalidated.*

---

## ADR-003 — Deduplication is collection-dependent, not global

**Problem**

The corpus ships the same filename stem in several formats. Conflict resolution
ranks competing claims by source authority, so if one document is counted as
several, a single unreliable source can appear to be several independent sources
corroborating each other. Document identity has to be settled before anything
counts evidence.

**What we originally assumed**

That same stem means same document, and the corpus therefore held 134 unique
ephemera behind 145 files. This was written into the plan.

**What we measured**

Text similarity between same-stem files, per collection:

| Collection | Pair | Similarity | Verdict |
|---|---|---|---|
| `chronicles/` | `.docx` vs `.pdf` | **1.000** (identical length) | same work |
| `codex/` | `.docx` vs `.pdf` | **0.989–0.991** | same work |
| `ephemera/` | `.docx` vs `.pdf` | **0.019** | different documents |
| `ephemera/` | `.txt` vs `.pdf` | **0.048** | different documents |
| `images/` vs `codex/images/` | plates | byte-identical SHA-256 | same asset |

The ephemera pairs are different in-world documents that merely concern the same
subject. Both of these exist, with unrelated content:

```
auction_catalogue_concerning_morwenna_vosgard.pdf
    "Catalogue of Perilous Holdings: A Sale of Sapper's Work and Siege-Breaking Vermin"
auction_catalogue_concerning_morwenna_vosgard.txt
    "Catalogue of the Unseen Sapper: Morwenna Vosgard"
```

**Options considered**

1. Global stem-based dedup — the original assumption.
2. No dedup at all — treat every file as a document.
3. Collection-dependent policy driven by the measurement.

**Decision**

Option 3. `chronicles/` and `codex/` deduplicate by stem; image assets
deduplicate by content hash; `ephemera/` never deduplicates.

**Why**

The original assumption was wrong in the dangerous direction: it deletes real
evidence. Applying it would have discarded 11 independent ephemeral sources and
hidden competing claims from the conflict resolver — the exact failure the
conflict layer exists to prevent, introduced by the layer beneath it. Option 2
avoids that but reintroduces phantom corroboration for the novels and codexes,
each of which would otherwise count twice.

Result: 340 files → **317 canonical documents**, 22 duplicates collapsed
(4 novels + 3 codexes + 15 plates).

**Trade-offs**

The policy is corpus-specific and would need re-measuring on a different archive.
Accepted, and made explicit: the rule lives in one named constant
(`DEDUPLICATED_COLLECTIONS`) with the measurement recorded beside it.

**How we will validate it**

`tests/test_ingest.py` asserts each invariant — 145 ephemera survive, novels and
codexes collapse, plates collapse across directories, and scans keep a display
variant. These are regression tests: if someone later "simplifies" dedup to a
global rule, the suite fails.

*Status: accepted, validated by measurement and tests.*

---

## ADR-004 — Canonical text source is separate from display variants

**Problem**

Deduplication picks one variant to supply retrieval text. But the UI must show a
judge the *original* document — a scanned page or a figure plate — and that
original is often not the variant carrying the text.

**Decision**

Every canonical document keeps `text_source` (one variant, for retrieval) and
`display_variants` (all renderable originals). Evidence counting and conflict
detection use `canonical_doc_id`; the UI renders `display_asset`.

**Why**

They answer different questions. "How many independent sources claim X?" must not
double-count. "Show me where that came from" must show the real page. Collapsing
both concerns into one field forces a choice between correct counting and
credible demonstration.

**Trade-offs**

Slightly more state per document. Negligible against the cost of either failure
mode.

**How we will validate it**

`test_scans_keep_a_display_variant` asserts all 17 OCR-pending scans remain
renderable despite supplying no text.

*Status: accepted, validated by tests.*

---

## ADR-005 — Source authority lives in configuration, not code

**Problem**

The archive contradicts itself, and the least reliable sources are often the most
confident. The corpus README warns: *"in-world authors are not always reliable."*
Verified example — the forging year of the Gauntlet of Sorrowfell:

| Source | Claim |
|---|---|
| `ephemera/sermon_concerning_malchior_cindervale...txt` | 360 AS |
| `wiki/gauntlet_of_sorrowfell.md` | "contested — refer to the Annals and Codex" |
| `codex_vaeloria_ii`, para 69 | **391 AS**, "Popular accounts wrongly claim otherwise" |

The sermon chunk is short, names the entity, and contains a year, so a similarity
search ranks it first. A naive system answers 360 AS.

This is not an isolated trap. Codex Vaeloria II issues the same style of
authoritative correction for at least three artifacts (Sorrowfell 391 AS, Edge of
Gloamreach 303 AS, Cinder-Wrought Aegis 342 AS).

**Options considered**

1. Ask an LLM which source looks more trustworthy.
2. Hard-code a ranking in Python.
3. Declare the ranking in `config/authority.yaml`, applied by dumb code.

**Decision**

Option 3. Four tiers by collection (codex 1, wiki 2, chronicles 3, ephemera 4),
with ephemera sub-ranked across all 12 in-world document types — administrative
records (ledger, decree, muster roll) above performative ones (ballad, sermon).

**Why**

This ranking is the single most consequential judgement the system makes, so it
must be inspectable and arguable, not buried in a function. A judge can be shown
the file and can disagree with it specifically. Option 1 reintroduces exactly the
unreliability we are trying to defeat, and costs a call per claim; option 2 works
but hides the reasoning.

**Trade-offs**

A config file that must stay in sync with the corpus. Guarded by a test asserting
every doctype present in the corpus has a declared subtier.

**How we will validate it**

`test_authority_ordering_defeats_the_sorrowfell_decoy` asserts
codex < wiki < sermon. The end-to-end regression is that the assembled system
answers 391 AS.

*Status: accepted; ordering validated, end-to-end pending.*

---

## ADR-006 — Streamlit for the demonstration UI

**Problem**

The live demo is directly scored, and the UI must make the evidence path visible.
But total team capacity is roughly 100–144 person-hours, and the retrieval engine
plus evaluation harness plus documentation consume most of it.

**Options considered**

1. React frontend against a FastAPI backend.
2. Streamlit.
3. CLI plus a generated HTML report.

**Decision**

Option 2, behind a strict JSON response contract so option 1 remains reachable if
time allows.

**Why**

A React build meeting the required spec — evidence path, expandable evidence
cards, source viewer, conflict panel — is 30–40 hours against roughly 15–20
available. Beyond speed: `st.graphviz_chart` renders the per-question evidence
path natively; `streamlit run` is one command with no Node toolchain, which
directly serves the rubric's *"can a judge set up and run your project from the
README alone?"*; and one Python codebase rather than two matters when every team
member must be able to modify any part on demand.

**Trade-offs**

Streamlit cannot make graphviz nodes clickable. Mitigated by numbering nodes in
the path and matching them to numbered expanders below — documented as a known
limitation rather than hidden. Less visual polish than a bespoke frontend.

**How we will validate it**

The clean-clone test: a team member who did not write the setup follows the
README only and reaches a working query.

*Status: accepted, unvalidated.*

**Note, added 2026-08-31 (ADR-017 port).** This ADR is provenance history
from the sister prototype (see this file's top-of-file provenance note) -
it is not a description of what Delphi actually built. Delphi's own
`ui/` was first built on Flask (ADR-019/ADR-021), a real deviation from
this decision that was never itself recorded as a correction at the time.
It was rebuilt on Streamlit on 2026-08-31, after this Flask period, per a
fresh project-owner decision - see ADR-025, which records that switch and
why on its own terms rather than treating this ADR as having predicted it.

---

## ADR-007 — Rotate across free-tier models instead of retrying one

**Problem**

Our first OCR run transcribed 4 of 17 scans and failed the other 13. The retry
layer, which we had written specifically to survive rate limits, made things
worse rather than better.

**What we measured**

The provider error names the quota exactly:

```
Quota exceeded for metric:
  generativelanguage.googleapis.com/generate_content_free_tier_requests
  limit: 20, model: gemini-3.7-flash
quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier
```

**~20 requests per day, per model, per project** — a daily cap, not the
per-minute limit we had assumed. Two consequences:

1. Exponential backoff cannot recover from it. We spent five attempts on each of
   thirteen documents sleeping through a limit that resets tomorrow.
2. Twenty requests is less than one evaluation run. Twenty dev questions plus
   twenty-four held-out questions is 44 synthesis calls, before any development
   iteration.

**Options considered**

1. Wait for the daily reset and run in stages across several days.
2. Pay for quota.
3. Rotate across models, since the quota is scoped per model.

**Decision**

Option 3, plus fail-fast detection so option 1 remains available as a fallback.

**Why**

The quota is per *model*, so each model in the rotation carries its own separate
allowance — six free models give roughly six times the daily capacity, using
nothing but each model's documented free tier. Option 1 alone would have made
every evaluation run a multi-day affair with twelve days total. Option 2 is
unnecessary and the challenge states the problem is solvable with free
resources.

Rotation took the OCR cache from 4/17 to 12/17 in a single run.

**Trade-offs**

Transcriptions may come from different models, so a multi-page document can span
two. `OCRResult.model` records every model that contributed rather than
pretending one did. Quality varies slightly across the rotation, which is
acceptable for transcription of clean single-column scans and is why the
strongest models are tried first.

**How we will validate it**

`tests/test_quota.py` holds a verbatim provider error and asserts that a daily
quota fails immediately without sleeping. Per-model call counts are reported at
the end of every run, so quota spend is visible rather than inferred.

*Status: accepted, validated — 4/17 to 12/17 on the first rotating run.*

---

## ADR-008 — Size embedding batches by tokens, not by item count

**Problem**

The first index build was rejected outright by Voyage.

**What we measured**

A Voyage account with no payment method on file is limited to **3 requests and
10,000 tokens per minute**. Our batches were 128 items of roughly 36,000 tokens
— over triple the per-minute allowance in a single request.

Corpus scale: 3,364 chunks, ~962k tokens. That is 0.5% of the 200M free token
allowance, so tokens were never the constraint. Throughput was.

> **Correction, recorded rather than edited out.** The 3,364 figure was taken
> before the chunker settled. Re-measured from the built index on 29 Aug 2026 -
> 13,893,760 bytes / 1024 dimensions / 4 bytes per float - the corpus produces
> **3,392 chunks**. The argument above is unaffected; the number is not the one
> to quote.

**Options considered**

1. Reduce the batch size to a fixed smaller number.
2. Require every team member to add a payment card.
3. Size batches by estimated token count and pace them with a rolling-window
   limiter.

**Decision**

Option 3, with option 2 documented as the fast path.

**Why**

A fixed smaller batch size is a guess that breaks as soon as chunk lengths
change — our chunks range from a short table row to 2,856 characters, so any
constant is either wasteful or over the limit. Token-aware batching adapts.

Requiring a card would work (and the challenge appendix recommends it: the card
is identity verification, the 200M free tokens still apply) but the system
should not *depend* on it, because any team member on a fresh account must be
able to run the build.

Throttled, the full index takes about two hours. With a card, a few minutes.
`VOYAGE_TIER=paid` removes the throttle.

**Trade-offs**

Two hours is slow, but it is a one-time cost: embeddings are cached by content
hash, so only edited documents are ever re-embedded, and evaluation runs cost
nothing.

**How we will validate it**

Tests assert that every batch stays inside one minute's token budget, that no
chunk is lost or duplicated during batching, and that the rolling window rolls
forward so throttling is not permanent. The limiter takes an injectable clock —
without one, a fake sleep that does not advance time spins forever, which is
what happened on the first attempt.

*Status: accepted, validated by tests; full index build in progress.*

---

## ADR-009 — The infobox parser keys on table position, not on headings or field names

**Problem**

Before writing `src/graph/`, we pressure-tested the assumption that the wiki
infobox is a regular `field | value` table. It is not regular in the two ways
that matter.

**What we measured**

`python -m eval.probes.corpus_shape`, over 95 wiki pages and 651 infobox cells:

| Finding | Measurement | Consequence |
|---|---|---|
| Pages with no `## Infobox` heading | **6 of 95** | A parser keyed on the heading loses them |
| Pages whose title declares a category | **26 of 95** | Node type cannot be read off the title |
| Distinct infobox field names | **107** | CLAUDE.md said 110; 107 is the measured count |
| *(corrected 2026-08-29 — see amendment below)* | **109** | 107 was itself a heading-keyed count |

The six headless pages are not incidental. Three of them —
`the_cinder_wrought_aegis.md`, `gauntlet_of_sorrowfell.md`,
`the_thrice_bound_lantern.md` — are artifact pages, and
`the_cinder_wrought_aegis.md` supplies hop 2 of dev question `1b_003` via its
`Place of housing` row. A heading-keyed parser answers `1b_003` with nothing at
all, and the failure is silent: the page parses, it simply yields no edges.

**Decision**

The infobox is **the first pipe table in the file**, wherever it appears and
whether or not a heading precedes it. Node type is derived from the image
filename taxonomy (`plate_NN_<category>_<subject>`,
`atmo_<style>_<category>_<subject>`), which `src/ingest/metadata.py` already
parses, and never from the wiki title.

**Trade-offs**

"First table" is a positional rule rather than a semantic one, and would break
if a page ever led with a non-infobox table. No page does; the probe asserts it.
Only two field names, `Place of forging` and `Place of housing`, appear outside
a `## Infobox` section, and both are on a headless page's leading table.

*Status: accepted, validated by probe.*

### Amendment, 2026-08-29 — the field-name count was itself heading-keyed

`python -m eval.probes.corpus_shape` reports **109** distinct field names, not
the 107 in the table above. The 107 is the count of field names appearing
**inside a `## Infobox` section**. The two it omits are exactly the two this
ADR's own trade-offs paragraph names:

```
distinct infobox field names        : 109
    of which inside a '## Infobox'  : 107
    visible only on headless pages  : ['Place of forging', 'Place of housing']
```

The decision is unaffected and the argument is strengthened: the headline number
of the ADR that exists to stop heading-keyed parsing was itself produced by
heading-keyed parsing, and it dropped `Place of housing` — the row on
`the_cinder_wrought_aegis.md` that supplies hop 2 of `1b_003`. The measurement
lost precisely the field the ADR was written to protect.

The original 107 is left in the table rather than overwritten, per the working
rule on keeping overturned assumptions visible. The probe now prints both
numbers so the distinction cannot silently drift again.

### Amendment, 2026-08-29 — rows are a sequence, not a mapping

ADR-009 settles *where* the infobox is. It does not say how rows are keyed, and
the 651-cell census counted colliding rows without noticing they collide.

`python -m eval.probes.corpus_shape` (PT-10) measures:

| Finding | Measurement |
|---|---|
| Pages with a repeated field name | **5 of 95** |
| Distinct (page, field) collisions | **6** |
| Cells a dict-keyed parser drops | **7** |

```
wiki/the_ashen_vanguard.md | Belligerent x3
    The War of Drowned Light
    The Accord of Mournthrone
    The Leaden Accord
```

Also `Rival` ×2 (`ignatz_ashgrove_the_oathless.md`), `Wielded relic` ×2
(`sabelle_mournvale_the_twice_crowned.md`), `Waged at` ×2 and `Devastated` ×2
(`the_accord_of_mournthrone.md`), `Serves at Emberdeep` ×2 (`emberdeep.md`).

**Decision.** The parser must return infobox rows as an **ordered sequence of
`(field, value)` pairs**. `fields[name] = value` is forbidden: it keeps the last
row, drops the rest, raises nothing, and the page still parses.

**Why this is load-bearing, not tidiness.** `the_ashen_vanguard.md` has **no
`Victor of` row at all**. Its only victor claim is an `Outcome` row reading
`Victor of The Accord of Mournthrone`. The probe measures the channels:

```
field names that DESIGNATE a victor:
     6  Victor
     2  Victor of
     1  Outcome
victor designations NOT on a 'Victor*' field : 1
    wiki/the_ashen_vanguard.md | Outcome | <-- page has NO Victor* row at all
```

An extractor keyed on `Victor of` reads the Vanguard as **silent** on victories.
Under F-014 and ADR-015, silence is not denial — so this would not merely lose an
edge, it would misclassify the page's stance. The ADR-013 CORRECTION classified
"Accord of Mournthrone" as *"Agree both ways"*, a verdict that holds only if that
`Outcome` row was read.

**What we did not conclude.** The spec that prompted this check also claimed an
`Outcome` row can depend semantically on the `Belligerent` row above it. All
seven `Outcome` rows in the corpus were checked: the Vanguard's names its own
referent, and the other six are conflict-page descriptions of how a war ended,
not victor designations. Row *order* is not load-bearing on current evidence;
row *multiplicity* is. We are building for the second only.

Two victor *mentions* were excluded as prose rather than designations —
`Concealed truth` and `Secret truth`, both reading "The victors poisoned the
wells of their own allies". The probe prints its exclusions.

**Validation.** PT-10 in `eval/probes/corpus_shape.py`. The victor-channel check
existed only as a table in this file before now; it is runnable code.

*Status: accepted, validated by probe.*

---

## ADR-010 — Infobox cells are sentences, and the sentence set is closed

**Problem**

We had assumed a cell holds an entity, a literal, or a `;`-separated list of
those. The multi-valued case was already recorded
(`Victor of | The Winter Reckoning; The Leaden Accord`). The measurement found
four further shapes, one of which corrupts edges rather than merely missing them.

**What we measured**

All 651 cells fall into **12 templates**:

| Template | Count | Note |
|---|---|---|
| literal prose | 224 | attribute, not an edge |
| bare link | 181 | the easy case |
| literal year / number | 114 | attribute |
| verb + link | 38 | `Member of [[X]]`, `Commands [[X]] since 285 AS` |
| abstention | 24 | `Contested; consult the Annals and Codex` |
| prose containing an incidental link | 23 | **must not become an edge** |
| link + year pairs | 14 | `[[Greyfell Citadel]] in 337 AS; [[Palewell Abbey]] in 338 AS` |
| **two-argument clause** | **11** | **`Fought in [[Conflict]] for [[Faction]]`** |
| link list | 11 | `;` and, once, `,` |
| secret / association relation | 6 | `Secretly sells intelligence to [[X]]` |
| link + since-qualifier | 5 | `[[The Cinder-Wrought Aegis]], since 356 AS` |

Three of these are load-bearing:

1. **Two-argument clauses are ternary facts.** `Fought in [[The Purge of
   Blackport]] for [[House Morvain]]` is one fact with two objects. Emitting two
   edges from the subject asserts that the person was "belligerent in House
   Morvain", which is false. Word order also varies — both `Fought for X in Y`
   and `Fought in X for Y` occur — so the arguments must be resolved by type,
   not by position.
2. **`since <year>` qualifiers are load-bearing.** Dev question `1b_003` asks
   for the relic borne "since 356 AS". The qualifier belongs on the edge as an
   attribute; leaving it in the value produces the node
   `silent_psalter_since_341_as`.
3. **Incidental links are not edges.** `Appearance | Hardened visual identity of
   a garrisoned settlement in the [[Ash Wastes]]` links a region inside a prose
   attribute. Extracting every link indiscriminately manufactures relations.

**Decision**

A cell parser of twelve named template handlers, each with its own test. No LLM.

**Why**

Twelve regexes cover 100% of 651 cells. An LLM call here would be slower, cost
quota we cannot spare, be less reliable than the string operation it replaces,
and — decisively — could not be defended by a teammate to a judge as well as a
named handler with a test can.

**How we will validate it**

The probe prints the template histogram and the eleven two-argument cells by
name. If a template handler is deleted or a new corpus shape appears, the
histogram moves.

*Status: accepted, validated by probe.*

---

## ADR-011 — Entity resolution is exact-match; fuzzy matching may never pick a winner

**Problem**

A wrong entity produces a structurally perfect traversal to a confidently wrong
answer, with real citations attached. This is the worst failure mode the system
has, because the evidence panel makes it look right.

**What we measured**

Across 125 distinct entity names in the wiki:

- **20 given names** are shared by more than one entity — `ignatz` x5,
  `morwenna` x4, `halvard` x4, `isolde` x4, `ossric` x3.
- **19 surnames** are shared — `fellgard` x5, `ashgrove` x5, `wrenfield` x4,
  `hollowmere` x4.
- **6 pairs of genuinely distinct entities** sit at >= 0.80 string similarity:
  `caedmon_fellgard ~ ederon_fellgard` (0.839),
  `gloaming_reach ~ gloamreach` (0.833),
  `morwenna_morvain ~ morwenna_vane` (0.828),
  `caedmon_hollowmere ~ lucan_hollowmere` (0.824),
  `greyfell_citadel ~ ironfell_citadel` (0.812),
  `gloammarch ~ gloamreach` (0.800).

The name space appears to be adversarial by construction. `gloamreach`,
`gloammarch` and `The Gloaming Reach` are three different places — a settlement,
a settlement and a region.

**Options considered**

1. Fuzzy match on the closest name above a threshold.
2. Embedding-similarity match.
3. Exact match on the normalised name; on failure, escalate — never guess.

**Decision**

Option 3. Normalisation is: lowercase, collapse non-alphanumerics to `_`, drop a
leading `the_`. Nothing else. An unresolved mention escalates to disambiguation
against the candidate list and, failing that, abstains.

**Why**

Options 1 and 2 both resolve `caedmon_fellgard` to `ederon_fellgard` at any
threshold loose enough to be useful, and `ederon_fellgard` is the subject of
`1b_007`. A threshold tight enough to separate them is tight enough that exact
match would have succeeded anyway, so the fuzzy layer buys nothing and risks the
one failure we cannot detect from the output.

Dropping the leading article was verified rather than assumed: it merges exactly
**5** name pairs across the corpus (`iron_ring_cartel`, `ash_wastes`,
`gloaming_reach`, `pale_coast`, `weeping_marshes`), every one of which is
genuinely the same entity, and collides nothing else. `1b_009` needs this merge —
`the_purge_of_blackport.md` writes `[[Iron-Ring Cartel]]` while every other page
writes `[[The Iron-Ring Cartel]]`.

**Trade-offs**

The system will abstain on a misspelled question where a fuzzy matcher would
have guessed right. Accepted: an abstention is recoverable and honest, a
confidently wrong sourced answer is neither.

*Status: accepted, validated by probe.*

---

## ADR-012 — Claims are extracted structurally, and emphasis is stripped first

**Problem**

Conflict resolution needs competing claims. Getting the *extraction* wrong
breaks the layer in both directions, and the two failures are not symmetric.

**What we measured**

Three extraction strategies over the same 30,553 evidence units:

| Strategy | Contested keys | Failure mode |
|---|---|---|
| Proximity window (entity within 140 chars of a dated claim) | ~20 | **False positives.** Attributed Hollowvale's 286 AS to Vharencrag Fortress because both appear in one decree; produced four competing "founding years" for regions like `The Ash Wastes` that are merely named near other places' foundings. |
| Subject-anchored, no emphasis handling | **0** | **Silent total failure**, see below. |
| Subject-anchored + emphasis stripped + entity-resolved anaphora | **7** | — |

The silent failure is the important one. **Every competing claim in the corpus is
wrapped in Markdown emphasis and every authoritative one is not:**

```
codex     : Gloamreach's founded is 246 AS.
ephemera  : Gloamreach was founded in **286 AS**.
codex     : Gauntlet of Sorrowfell's forged is 391 AS.
ephemera  : Its forged year is **360 AS**.
```

An extractor that does not strip `**` sees zero competing claims, finds no
conflict anywhere in the archive, and reports full confidence. A conflict layer
that silently never fires is worse than no conflict layer, because nothing in
the output distinguishes the two.

The decoys are also **anaphoric** — "Its forged year is 360 AS" — and the
referent must be resolved. Two obvious resolutions are both wrong, and were
caught by measurement rather than by reasoning:

- *By filename subject*: `sermon_concerning_malchior_cindervale...` is about a
  character, but the sentence concerns the Gauntlet of Sorrowfell named in the
  sentence before. Files the claim against the wrong entity.
- *By nearest capitalised phrase*: the sentence preceding "Its forged year is
  354 AS" ends on "the Sundering". Also wrong.

Nearest preceding mention of a **known graph entity** resolves both correctly.

**Decision**

Extract a claim only where the entity is the grammatical subject, or is the
nearest preceding known entity for an anaphoric subject. Strip inline emphasis
before matching. Never use a proximity window.

**Trade-offs**

Structural extraction under-detects relative to a proximity window — it finds
claims it can attribute, and stays silent otherwise. That is the correct
direction to fail for a layer whose output is "these sources disagree".

*Status: accepted, validated by probe.*

---

## ADR-013 — Tier alone resolves every measured conflict, so the authority model stays as it is

**Problem**

Checkpoint 1 found the naive baseline scoring **2/2** on the 1C conflict
questions, because the codex announces its own authority in prose and the model
follows that signal. CLAUDE.md recorded the open question honestly: *the
authority layer may still matter where a source does not announce itself — that
is now a hypothesis to test, not a demonstrated result.*

This ADR tests it.

**What we measured**

Structure-anchored extraction (ADR-012) finds **7 contested attribute keys**
across the whole archive:

| Key | Authoritative | Competing | Tier split | Codex announces? |
|---|---|---|---|---|
| `gauntlet_of_sorrowfell.forged` | 391 AS | 360 AS | 1 vs 4 | yes |
| `gloamreach.founded` | 246 AS | 286 AS | 1 vs 4 | yes |
| `ashreach.founded` | 122 AS | 134 AS | 1 vs 4 | yes |
| `emberdeep.founded` | 65 AS | 34 AS | 1 vs 4 | yes |
| `mournwatch.founded` | 232 AS | 244 AS | 1 vs 4 | yes |
| `edge_of_gloamreach.forged` | 303 AS | 326 AS | 1 vs 4 | yes |
| `cinder_wrought_aegis.forged` | 342 AS | 354 AS | 1 vs 4 | yes |

- **Tier resolves 7 of 7.** Every conflict is codex (tier 1) against ephemera
  (tier 4). There is not one tie at the winning tier.
- **The codex announces itself in 7 of 7.** We could not find a single conflict
  where the authoritative source is silent.

**What this means, stated plainly**

The hypothesis is **not supported**. On this corpus there is no measured case
where the tier model is needed and prose-following would fail. Two apparent
counter-examples were checked and both dissolved: Vharencrag Fortress showed a
"conflict" that was Hollowvale's year captured by a proximity window, and
Blackford's was Edge of Gloamreach's forging site.

**Decision**

Keep the authority model exactly as ADR-005 specifies. Do not extend it, and do
not claim in the report or the video that it rescues answers the baseline gets
wrong — on the 1C dev questions it demonstrably does not.

**Why keep it at all**

Three reasons that survive the measurement, none of which is "it improves the
1C score":

1. **It is what makes the answer auditable.** The conflict panel shows a judge
   which sources disagreed and why one won. Prose-following produces the same
   answer with no account of the alternatives.
2. **It generalises past the announcement.** The tier ordering and the
   announcement agree on all 7 measured conflicts, so tier costs nothing and
   covers the case where the corpus stops announcing. The held-out set is 24
   unseen questions over the same archive; 5 of these 7 conflicts are untested
   by the dev set.
3. **It is a config file, not a subsystem.** `config/authority.yaml` is 100
   lines of declaration applied by dumb code. The cost of keeping it is close to
   zero, which is the only reason a layer with an unproven score benefit is
   allowed to stay.

If a checkpoint later shows the conflict layer changing no answer *and* the
conflict panel proving unpersuasive in the demo, delete it. That is the
condition, recorded in advance.

*Status: accepted; hypothesis tested and NOT supported; layer retained on
auditability grounds, with a stated deletion condition.*

---

## ADR-014 — Deterministic scoring, a response cache, and a provisional-until-verified answer key

**Problem**

The project's stated rule is *measure before asserting*. Its headline
measurement — the Checkpoint 1 baseline, quoted in CLAUDE.md as 2/7 on 1B joins
and 2/2 on 1C conflicts — existed only as prose in a commit message.
`eval/results/` was empty and no harness existed. Nobody could re-derive the
numbers, including us.

Three separate decisions were needed to fix that honestly.

### 1. Scoring is deterministic, not an LLM judge

**Options considered**

1. An LLM judge grading each answer against the key.
2. Substring matching against the acceptable answers.
3. Deterministic matching with an explicit negation guard.

**Decision:** option 3.

**Why not option 1.** Three reasons, in the order they decided it. *Quota*: a
judged sweep costs one extra call per question, doubling spend on the scarcest
resource in the project (~20 requests/day/model). *Reproducibility*: the entire
point is that a number can be re-derived; a judge that may grade the same answer
differently on two runs turns the baseline into an estimate. *Defensibility*: a
teammate can read forty lines of matching rules and defend every verdict in the
room. Nobody can defend a model's opinion under questioning.

**Why not option 2.** `answer_key.json` warns about this in its own preamble,
and it is not hypothetical. An answer reading

    there is no mention of who the victors were

contains the gold phrase and a substring scorer marks it **correct**. The guard
is therefore the whole difference between a scoring function and a scoring
function that works.

**How the guard works.** Negation is scoped to the *sentence* containing the
match, not to a character window. Two failures during implementation drove this:

- A 90-character window marked a genuinely correct answer wrong, because an
  unrelated denial two sentences later fell inside the window.
- Splitting on semicolons as well as sentence enders marked a genuine refusal
  correct, because `The forging date is not recorded; some accounts say 391 AS`
  put the gold token in its own clause. Semicolons do not split — the negation
  governs the whole statement.

Both are regression tests in `tests/test_eval.py`.

A third bug worth recording: the first `normalise()` ran the ASCII fold before
typographic normalisation, which **deleted** U+2019 rather than converting it.
`Sorrowfell's` folded to `sorrowfells` while `Sorrowfell's` folded to
`sorrowfell s`, and the two could never match — on a corpus that uses U+2019
throughout. Fixed by routing through the ingestion pipeline's existing
`normalise_punctuation()`, which is what CLAUDE.md already instructs for any new
text path.

### 2. Gemini responses are cached

**Problem**

`gemini.py` documented a response cache in its module docstring — *"a cached
answer costs no quota, and the demo must never be recorded against a cold
cache"* — and did not implement one. Every evaluation sweep cost ~20 requests,
so debugging the harness would have consumed a day's quota per attempt.

**Decision**

Content-addressed cache at `.cache/responses/`, sharded like the embeddings
cache, keyed on **the prompt alone and not the model**.

**Why not key by model.** Rotation means an identical prompt may be served by
different models on different days. Keying by model forces a fresh request every
time the rotation head changes — precisely when quota is scarcest. The stored
record carries the model that produced the text, so provenance survives even
though the key does not.

**Trade-off.** A cached answer may come from a model no longer at the head of
the rotation. Accepted and recorded, because the alternative is an evaluation
that cannot be re-run. Image prompts are never cached here; OCR has its own
committed cache.

### 3. The answer key is provisional until two humans verify it

**Problem**

All nine traced entries carry `verified_by: null`. The key was produced by an AI
assistant tracing the corpus — the same kind of process that produced three
assumptions this project has already had to overturn. Scoring against it and
reporting the result as fact would be exactly the failure the harness exists to
prevent, dressed up as rigour.

**Decision**

Results are marked provisional per question, not per run. Every row in the
Markdown report says whether its ground truth has been checked, so a number
copied into a slide still carries its own health warning. `verified_by` must be
a list of **two** names; a single reviewer does not clear it.

`python -m eval.verify_key` generates `eval/verification/answer_key_review.md`:
for each traced question it pulls the actual passage from the corpus at every
cited location, so a reviewer reads what the document says instead of searching
317 files.

**The pack deliberately does not use `eval/probes/corpus_shape.py`.** The probe
is our parser and may be wrong in the same way the key is wrong; checking one
against the other would confirm nothing. Excerpts come from the ingestion
pipeline — the same text the system itself sees — so a reviewer also sees it if
ingestion is dropping something.

**The one rule, recorded so it cannot be quietly relaxed:** never change an
answer to make the system score better. If the system disagrees with a confirmed
entry, the system is wrong. If review shows the key was wrong, fix the key and
record it here.

**Trade-offs**

Verification is human time this team does not have much of — nine questions,
two reviewers. Accepted, because every architectural decision from Checkpoint 2
onward is scored against this key, and an unverified key silently invalidates
all of them at once.

**How we will validate it**

`tests/test_eval.py` asserts the negation guard rejects the exact over-crediting
string, that evidence recall is `None` rather than `0.0` for untraced questions,
that unscored questions appear in the report rather than shrinking the
denominator, and that a repeat prompt is served from cache with
`total_calls == 0`. One test asserts that every key entry is still unverified —
it fails deliberately when that changes, forcing whoever verifies the key to
come back and update this ADR.

*Status: accepted; harness validated by tests, baseline numbers provisional
pending human verification of the key.*

---

## ADR-013 CORRECTION — a same-tier relational conflict exists, and tier cannot resolve it

**What ADR-013 concluded**

That tier resolves **7 of 7** conflicts in the archive, that the codex announces
itself in all 7, and that the authority layer therefore earns its place on
auditability rather than on score.

**What was wrong with it**

The measurement behind it examined only **dated attribute claims** — `founded`
and `forged` years extracted by `eval/probes/corpus_shape.py`. It never looked
at **relational** claims, and it drew a conclusion about "conflicts in the
archive" from a sample that structurally excluded them.

Human review of `1b_009` on 2026-08-29 found the counter-example, and it was
confirmed by reading both pages verbatim:

| Source | Tier | Claim |
|---|---|---|
| `wiki/the_purge_of_blackport.md` | 2 | `Victor \| [[Iron-Ring Cartel]]`, and in prose: *"The Iron-Ring Cartel emerged as the victor"* |
| `wiki/the_iron_ring_cartel.md` | 2 | `Victor of \| [[The Winter Reckoning]]; [[The Leaden Accord]]` — the Purge is **excluded**, and the prose says so twice: *"This record establishes participation without assigning the Cartel the status of victor."* |

This is an **affirmative denial**, not an omission. The Cartel page keeps a
victor list, puts two conflicts on it, leaves this one off, and then comments on
the exclusion. Both sources are `wiki/` at tier 2 with identical subtier.
`config/authority.yaml` ranks by collection, so it cannot separate them, by
construction.

**What we re-measured**

All six victor edges declared on conflict pages, checked against what the
faction's own page says:

| Outcome | Count | Detail |
|---|---|---|
| Agree both ways | 4 | Leaden Accord, Winter Reckoning, War of Endless Vigil, Accord of Mournthrone |
| **Contradicted** | **1** | **Purge of Blackport / Iron-Ring Cartel** |
| Faction page silent | 1 | War of Drowned Light / The Silent Choir |

The silent case matters as much as the contradicted one. The Silent Choir's page
lists the war under `Belligerencies` and carries **no victor row at all** — it
makes no victory claims about anything, and states outright that outcomes are
not detailed. Absence of a claim from a page that never makes such claims is
silence, not denial. `1b_005` and `1b_022` therefore remain clean two-hop
questions, and must not be mislabelled as conflicts.

An earlier version of this measurement did mislabel them, by testing only "is
this conflict in the faction's belligerent list and absent from its victor
list". That test cannot tell a page that declines to claim victories from a page
that claims victories and excludes one. The corrected test asks whether the
faction page makes victor claims **at all**.

**What changes**

1. ADR-013's *conclusion about dated attributes stands* — those 7 are still
   tier-decided and codex-announced. Its *scope claim* does not: it was never a
   statement about the whole archive.
2. The conflict resolver needs a **same-tier** branch. Tier is not a total order
   over claims, and on the one relational conflict we have it provides no
   signal at all.
3. `expected_conflict_status: must_surface` enters the answer key. Where the
   corpus contradicts itself and authority cannot adjudicate, the correct
   system behaviour is to **report the disagreement**, not to pick a side.

**Trade-offs**

We now have one measured same-tier conflict, which is a sample of one. We are
not building a general conflict-arbitration framework on it. The change is
narrow: represent the conflict, surface it, and decline to resolve what the
corpus does not resolve.

*Status: ADR-013 amended, not withdrawn. Scope corrected; the dated-attribute
finding stands.*

---

## ADR-015 — The answer key represents the corpus, not the scorer's convenience

**Problem**

The v1 answer key gave every question one `answer`, one `expected_path`, and a
flat `acceptable` list. Human review on 2026-08-29 showed three questions that
do not fit that shape, and the misfit was not cosmetic — each one would have
produced a wrong score.

| Question | Why v1 could not represent it |
|---|---|
| `1b_006` | Fourteen valid answers, recorded in two disjoint places. A single `answer` field invites narrowing the set, and a narrowed set marks correct answers wrong. |
| `1b_007` | Two genuine victories in one multi-valued cell; only one is an *accord*. The distractor is not an error to be filtered out of the key — it is a correct fact that the question's type word excludes. |
| `1b_009` | A wiki-vs-wiki contradiction at the same tier. v1 had a `conflict` block, but it assumed an `authoritative` winner. There isn't one. |

**Decision**

Schema v2. Every question carries `accepted_answers` (each with its own
aliases), `answer_cardinality`, `required_evidence`, `acceptable_paths`,
`conflicts`, `expected_conflict_status`, `confidence` and `verification`.

Two distinctions the schema now enforces:

- **An alias is not an alternative answer.** `Leaden Accord` is a spelling of
  `The Leaden Accord`; `Isolde Mournvale` is a different answer from
  `Ravena Stormwell`. Collapsing them makes it impossible to tell "we accept
  either spelling" from "we accept either person", and the second is a claim
  about the corpus.
- **Silence is not denial.** `Claim.stance` is `asserts | denies | silent`.
  Without it, `1b_005` and `1b_009` look like the same kind of question and are
  not.

**Scoring consequence**

Conflict handling is scored as a **separate dimension** from correctness:
`surfaced | asserted_as_fact | not_mentioned | n/a`. Saying the right thing and
representing a disputed claim honestly are different achievements, and a system
can do the first while failing the second.

It is gated behind correctness — a wrong answer scores `n/a (answer wrong)`.
Judging how a wrong answer handled a nuance compounds one failure into two and
measures nothing.

The trigger is explicit rather than inferred. `1b_009`'s conflict carries
`assertion_markers: [victor, victors, victorious, won, victory, prevailed]`,
because the contested proposition is *"the Cartel won"*, not *"the Cartel
exists"*. An entity-mention test penalises the careful answer
"Halvard Crowhurst is a recorded member of the Iron-Ring Cartel", which asserts
nothing contested. Keeping the markers in the key makes the rule auditable and
arguable, which is the same reason `config/authority.yaml` is a file.

**What we did not do**

We did not narrow `1b_006` to the two answers the review returned. Corpus
enumeration finds fourteen — six on the faction page's `Members` row, eight more
on individual character pages, zero overlap — and the review missed the faction
row entirely. The entry is marked `unresolved` with the discrepancy recorded,
rather than silently corrected in either direction.

This is the clearest argument in the project for ADR-014's two-reviewer rule.
One careful reviewer, working alone and reporting high confidence, found 2 of
14. `verification.is_confirmed` therefore requires two reviewers **and** no open
discrepancy; a single consolidated review is `single_review`, not `confirmed`.

**Trade-offs**

The key is longer and takes more care to edit. Accepted: it is the ground truth
every architectural decision from Checkpoint 2 onward is scored against, and a
ground truth that cannot express the corpus is worse than a long one.

**How we will validate it**

`tests/test_eval.py` asserts that `1b_006` keeps all fourteen answers and
accepts any of them, that `1b_009`'s conflict is recorded as same-tier and
unresolved with both an `asserts` and a `denies` claim, that no entry is
confirmed while the review remains a single pass, and that asserting a disputed
claim as fact is flagged while merely naming the entity is not.

*Status: accepted, validated by tests. All nine entries remain unconfirmed —
six `single_review`, one `unresolved`, two `draft` (1C was not reviewed).*

## ADR-016 — The graph is infobox rows with provenance, in plain Python

**Problem**

Checkpoint 1 measured the thing the graph has to beat: the vector baseline
answered 2 of 7 1B questions and assembled **complete evidence for none of
them**. Three of seven reached neither required document. The question this ADR
answers is whether explicit structure recovers the evidence similarity search
could not assemble.

**What we built**

Five modules, no dependencies beyond PyYAML and the standard library:

| Module | Job |
|---|---|
| `cells.py` | The twelve ADR-010 templates as named handlers |
| `entities.py` | Canonical keys; exact match only (ADR-011) |
| `schema.py` | `Node`, `Edge`, `Graph` - dicts and lists |
| `build.py` | Row-by-row construction from `EvidenceUnit`s |
| `traverse.py` | Bounded bidirectional BFS returning paths with evidence |

The builder consumes ingested evidence rather than re-reading the corpus, so the
document id, authority tier and locator attached once during ingestion travel
onto every edge instead of being reconstructed.

**Measured result**

```
entities 117  (95 page-backed, 22 edge-only, 0 isolated)
edges    267  across 15 relations, 0 unmapped field names

complete required evidence, 7 dev 1B questions:
    graph   7/7
    vector  0/7   (Checkpoint 1)
```

**This is evidence coverage, not answer correctness.** There is no query layer
yet - no routing, no answer selection, no synthesis. What is measured is that a
bounded traversal from the question's entity reaches the answer entity *and*
touches every document the answer key requires. `1b_007` returns five candidate
paths and needs a type filter to choose the accord; `1b_009` returns nine and
needs conflict handling. "A path exists" and "the system answers correctly" are
different claims and this ADR only supports the first.

**Decisions**

1. **Provenance is not optional.** Every edge carries `document`, `field_name`,
   `row`, `raw`, `template`, `tier`, `assertion` and `extraction`. `Edge.why()`
   renders one line a human can check against the page. An edge that cannot
   explain itself is a citation we cannot defend.
2. **`row` is part of the identity.** Five pages repeat a field name (F-018), so
   edges are keyed by row index and never by field name.
3. **Field-to-relation mapping lives in `config/relations.yaml`**, not in code,
   for ADR-005's reason: it is a claim about the corpus and a judge should be
   able to disagree with one line without touching Python. 109 field names
   collapse to 15 relations.
4. **Unmapped field names are reported, never swallowed.** A relation expressed
   under an unmapped field is an edge that silently never exists, which looks
   identical to the corpus not asserting it. Currently zero unmapped.
5. **Plain-text entity references resolve by exact name match.** See F-020 -
   this recovers 26 edges and connects 10 otherwise isolated entities. The
   method is recorded on the edge (`extraction`) because a name match and a
   `[[link]]` carry different confidence.
6. **No graph database.** 117 nodes and 267 edges is a dict of lists. Neo4j
   would be a dependency a teammate must defend to a judge in exchange for
   nothing measurable at this size.

**What the graph does not do**

`1b_009`'s conflict is **not representable from infoboxes alone**. The purge
page asserts the Cartel as victor in its `Victor` row. The Cartel's own page
carries `Belligerent in` including the Purge, and a `Victor of` row that omits
it. Under F-014 that omission is **silence, not denial** - and the actual denial
("participation without assigning the Cartel the status of victor") is prose,
reachable only by ADR-012's claim extractor. The graph correctly represents one
assertion and one silence; it must not be read as having captured the
contradiction.

**Trade-offs**

Infobox-only means prose relations are invisible. That is deliberate for this
checkpoint - it keeps the measurement clean about what *structure* recovers -
and it is why the number above is evidence coverage rather than a score.

*Status: accepted, validated by 21 tests and the 7/7 coverage measurement.*

---

## ADR-017 — Adopt the sister prototype's deterministic architecture wholesale, rather than reconcile two designs

**Problem**

Delphi's original `Architecture.md` specified a real graph database, embedding-based
alias matching, and an LLM that translates each question into a database query. A
sister prototype, built independently against the same corpus, took a
deterministic-first path instead and measured concrete numbers for it: 7/7 complete
evidence coverage on the dev 1B set against the vector baseline's 0/7, 117 entities
and 267 edges reproduced exactly from a from-scratch build. Continuing Delphi's
original design and the sister prototype's in parallel would mean re-deriving, by
hand, decisions the second project had already made and measured.

**What we checked before choosing**

Not just the two `Architecture.md` documents against each other - the real corpus,
directly. Read `wiki/the_ashen_vanguard.md` (three `Belligerent` rows plus a
`Victor of` claim hidden in an `Outcome` row - confirms ADR-009's amendment),
`wiki/the_iron_ring_cartel.md` and `wiki/the_purge_of_blackport.md` (confirms the
ADR-013 CORRECTION conflict is real, not a hypothetical), and the ternary
`Fought in [[X]] for [[Y]]` / `Fought for [[X]] in [[Y]]` cells in both orders
(confirms ADR-010 #1). Delphi's own original worked example (§5, using this exact
Cartel/Purge pair) turned out to describe the Cartel's exclusion as the page
"not repeating the credit" - the *silence* reading - which is the same mistake
`docs/failures.md` F-014 already measured and fixed once, in a different repo,
against the same two pages.

**Decision**

Adopt the sister prototype's measured architecture as Delphi's own, in full:
in-memory dict-of-lists graph (no database), exact-match-only entity resolution
(no fuzzy/embedding matching), deterministic bounded traversal with a
question-shape router (no LLM query translation), and deterministic-first prose
extraction with the AI reading assistant as a counted, cached, ahead-of-time
fallback (not a live, mid-query call). Port the working code rather than
re-derive it; port the ADR/failure-log history rather than summarise it, since
the measurements are about the corpus, not about which repo happened to run them.

**Why not reconcile the two designs feature-by-feature instead**

The two designs are not variations on a theme that could be merged piecewise -
they disagree on the answer to "does this corpus need a database" and
"can fuzzy matching be trusted here," and both of those were settled by
measurement, not preference. A feature-by-feature merge would have kept the
graph-database code path alongside the dict path "just in case," which is
exactly the kind of dependency `Architecture.md` §7 argues nobody could defend
to a judge for zero benefit at this scale. Keep one design, chosen by evidence.

**What changed on top of a straight port**

Two things were not simply carried over unchanged:

1. `shared/fact_schema.py`, the extraction↔graph contract, was a flat
   (subject, relation, object) triple. It could not represent a ternary fact
   (`qualifier`), a `since <year>` qualifier (`year`/`year_kind`), a repeated
   field name (`row`), or a denial (`assertion`) - all four are measured,
   load-bearing corpus shapes (ADR-010, F-018, ADR-013 CORRECTION). The schema
   was extended to mirror `graph/src/graph_store/schema.py`'s `Edge` fields, so a
   `Fact` converts to an `Edge` losslessly. The one existing sample file
   (`data/samples/wiki_chain_ederon_fellgard.jsonl`) asserted the Cartel/Purge
   victory as an uncontested fact - the same silence-reading mistake this ADR
   opens with - and was corrected alongside the schema, not left as a stale
   fixture illustrating the wrong shape.
2. `graph/src/wiki_parser/entities.py`'s canonical-key normalisation (ADR-011)
   moved to `shared/entities.py`, because `extraction/src/extractor/claims.py`'s
   anaphora resolution has to resolve against the *same* key space the graph
   uses, or the two silently diverge - a duplicated normalisation function is
   a number that can stop matching the thing it was copied from without either
   copy raising an error (the same class of risk ADR-009's amendment
   documents for a duplicated corpus count).

**Validation**

The ported code was re-verified against this repo's own `Ashen_Era_Archive/`,
not assumed to still work because it worked elsewhere: `extraction.src.parsers.integrity`
reports 0 drift against `config/corpus_manifest.sha256`; the ingestion pipeline
reproduces 317 canonical documents / 30,518 evidence units (30,553 once the 17
pending scans are OCR'd); the graph build reproduces 117 entities and 267 edges
exactly; `eval.completeness` reports 0 recall defects across the 9 scoreable dev
questions; and all 156 ported and new tests pass.

*Status: accepted, validated against this repo's own corpus copy.*

---

## ADR-018 — Same-tier relational conflicts get their own, general detector

**Problem**

ADR-013 CORRECTION identified one measured same-tier relational conflict
(`the_iron_ring_cartel.md` vs. `the_purge_of_blackport.md`) and recorded that
"the conflict resolver needs a same-tier branch" as open work - in the sister
prototype, that branch was never built; the finding lived only in a human
review note and the answer key's `must_surface` flag. Delphi's own users
flagged, independently, that they expect a corpus like this to carry many such
disagreements, not just the one measured so far - which makes an ad hoc,
hand-written check for one specific entity pair the wrong shape of fix.

**Options considered**

1. Hard-code the one known case (Cartel/Purge) as a special-cased answer-key
   entry, per the sister prototype's stopgap.
2. Build a general relational-conflict scanner, parameterised by which
   relations the corpus is known to record from both endpoints.
3. Extend `authority.py`'s tier comparison to also flag ties, without
   distinguishing silence from denial.

**Decision**

Option 2. `graph/src/trust/conflicts.py` scans every entity's outgoing edges of
a bidirectional-recorded relation, splits them into "asserted from the
entity's own page" and "inferred from elsewhere" (the mechanism
`graph/src/graph_store/build.py` already uses to make a conflict page's
`Victor` row queryable from the winning faction's side too -
`Edge.inferred_inverse`), and flags a same-tier exclusion when the entity's own
page has claims of that relation but the inferred one is not among them.

**Why not option 3**

`docs/failures.md` F-014 already measured why a simpler version of this test
("is the claim in the belligerent list and absent from the victor list") is
wrong: it cannot distinguish a page that never makes claims of a given
relation (silence - e.g. `the_silent_choir.md`, no victor row at all) from a
page that makes claims and excludes one (denial - the Cartel). Collapsing that
distinction back in would re-introduce exactly the bug F-014 fixed, just in a
new module. Option 2's structural test - "does the entity's own page assert
*any* edges of this relation at all" - is the corrected version of that test,
carried over deliberately rather than re-derived from scratch.

**The prose-confirmation step, and its limit**

A structural exclusion is upgraded from `excluded` to a confirmed `denies` only
when the entity's own document text contains a negated sentence naming the
excluded party (`shared/text.is_negated`, extracted from `eval/scoring.py`'s
already-measured negation guard rather than duplicated - see that module's own
docstring). The real measured case is anaphoric across a sentence boundary -
"The Cartel was also a belligerent in The Purge of Blackport. This record
establishes participation without assigning the Cartel the status of victor." -
so the check allows a one-sentence lookahead, not an unbounded proximity
window. `docs/failures.md` F-007 measured why an unbounded window manufactures
false conflicts; a one-sentence, adjacency-only allowance anchored to an
already-structurally-flagged candidate is a materially narrower claim than a
character-count window scanning freely across the whole corpus, but it is
still a bounded relaxation, not a hard guarantee - a denial phrased with wider
separation would be reported as `excluded` (structural signal only) rather
than `denies`, and that distinction is preserved in the output rather than
guessed away.

**Validation**

Run against this repo's real corpus: exactly one finding, entity
`iron_ring_cartel`, excluded target `purge_of_blackport`, tier 2, status
`denies`, with the actual denial sentence pulled from the live document text -
matching ADR-013 CORRECTION's manually-found result, produced mechanically
instead. `the_silent_choir` does not appear in the findings, confirming the
silence/denial distinction holds on the one negative case the corpus offers.
`graph/tests/test_conflicts.py` pins both.

**What this does not do**

It does not arbitrate - per `Architecture.md`'s rule that trust conflicts are
surfaced, not silently resolved, both `excluded` and `denies` findings are
reported to the answer layer (not yet built - see `docs/TODO.md`) rather than
collapsed into a single chosen value. It also does not extend
`BIDIRECTIONAL_RELATIONS` beyond `victor_of` - the one relation actually
measured to be recorded from both endpoints in a way this check needs. Adding
another relation there without a supporting measurement in
`eval/probes/corpus_shape.py` would repeat F-007's mistake of asserting a
corpus shape instead of checking it.

*Status: accepted, validated against the live corpus and by
`graph/tests/test_conflicts.py`.*

---

## ADR-019 — The question router matches relations by cue words, not word order, and stops at full coverage

**Problem**

`docs/TODO.md` called for the question router beyond `traverse.py`:
`Architecture.md` SS4.2 says match a question to a known shape and escalate
only the unmatched remainder. The obvious implementation reads a question
left to right and assumes relation words appear in hop order. That is wrong
on this project's own central worked example: *"Which accord was ultimately
won by the faction of which Ederon Fellgard is a member?"* states
`victor_of` ("won by") **before** `member_of` ("is a member") in the
sentence, even though `member_of` is hop one. A sequencer keyed on text
position gets the worked example wrong.

**Decision**

`graph/src/query/router.py` does not sequence relations from word order at
all. It resolves the start entity by exact match (reusing
`shared/entities.py`'s normalisation, per ADR-011 - no fuzzy step), then
builds a cue-word vocabulary per relation directly from
`config/relations.yaml` (via `graph_store.build.load_relation_map` - the
same config the graph builder reads, so the router's vocabulary cannot drift
from what edges the graph actually has), then runs the existing
`traverse.find_paths` (bounded, already returns every alternate route) and
keeps only paths whose edges are *all* relations the question names
somewhere - order-independent by construction, so the 1b_007 word-order
problem does not arise.

**Two measured bugs found while validating this against the real corpus,
both fixed before this shipped**

1. **A cued relation can double back through itself to a sibling.**
   `traverse.find_paths` is deliberately bidirectional (`Graph.neighbours`
   returns in- and out-edges together - correct for reaching a faction that
   only records its own membership on individual pages). At a high-fan-in
   hub, that same bidirectionality lets a walk arrive at a node via one
   `member_of` edge and leave via a *different* `member_of` edge back down
   to a sibling: `Ederon Fellgard -> member_of -> Iron-Ring Cartel ->
   member_of -> Caedmon Fellgard` is a real path in the graph, ties the
   genuine two-hop answer in length, and - because Ederon and Caedmon share
   the surname "Fellgard" - won the SS4.4 word-overlap tie-break outright
   when first tested against the actual 1b_007 question text, producing a
   confident, wrong person as the answer. Fixed by rejecting any candidate
   path that uses the same relation on two consecutive hops
   (`_no_consecutive_repeat`) - no `acceptable_paths` entry in
   `eval/answer_key.json` repeats a relation consecutively, so this is a
   measured exclusion, not a guess.
2. **"Longest cued chain" is the wrong stopping rule.**
   `config/relations.yaml` maps `Known participant`/`Notable fighter` - real
   fields naming notable combatants on a *conflict's own page* - to
   `member_of`'s reverse direction, the same mapping an ordinary faction's
   `Members` row gets. That is a legitimate mapping for the graph's own
   purposes, but it means a cued chain can validly continue past the correct
   two-hop answer into a third hop landing on a named combatant the corpus
   never meant as an answer to a membership/victory question - measured
   directly: the 1b_007 question resolved to a random combatant of The
   Leaden Accord until this was caught. "Keep only the longest cued path"
   (tried first) silently prefers that noise over the correct, shorter
   answer. Fixed with `_select_candidates`: score each cued path by how many
   *distinct* cued relations it uses, keep only the paths at the maximum
   score, then take the shortest among those. A path that has touched every
   relation the question named has said everything the question asked for;
   a longer path with the same coverage adds hops without adding relations,
   which is exactly the noise above.
3. **`victor_of`'s vocabulary had no path to "win."** `config/relations.yaml`
   gives `victor_of` the words "victor" (field names) and "won" (from the
   inverse `won_by`) - neither shares a strippable suffix with the irregular
   form "win", and the real dev question `1b_022` asks "...ultimately win?".
   Fixed with a small, general suffix-stripper (`wields`/`wielded`,
   `rules`/`ruling`, etc. - regular English morphology, not per-question)
   plus one explicit, documented irregular-verb pair (`win`/`wins`/`winning`
   → `won`). Exact-token matching means this cannot collide with corpus
   names that merely *contain* "win" as a substring (`The Winter Reckoning`
   tokenises to `winter`, not `win` - a different token entirely), which was
   checked before this was added, not assumed safe.

**Escalation**

A question naming no known entity, or cueing no known relation, escalates
once to a model (`graph/src/entity_resolution/disambiguate.py`'s
`disambiguate`, and `router._escalate_relation`) - the model's answer is
only trusted if it exact-matches a name/relation the graph actually has,
same rule ADR-011 applies to fuzzy string matching. Every escalation is
recorded on `RouterResult` so a report can count what fraction of questions
needed one, per `Architecture.md`'s "deterministic-first, every escalation
counted" rule.

**What this does not do**

It does not merge `extraction/`'s output into the graph - `build_graph` only
ingests `wiki/` evidence today, so `authority.py`'s cross-tier resolution
does not yet affect traversal, only `conflicts.py`'s same-tier check does
(both entities are `wiki/`). Recorded in `docs/limitations.md` rather than
silently answered as if solved. It also does not attempt general sentence
parsing or dependency structure - the cue-word approach is deliberately
shallow, chosen because the deeper approach (an LLM translating the question
into a graph query) is exactly what ADR-002/ADR-017 measured out for this
corpus's failure mode: a mistranslated query is structurally
indistinguishable from a correct one.

**Validation**

`graph/tests/test_router.py`: synthetic-graph unit tests pin both measured
bugs directly (a fixture with a real sibling-hub path, and a fixture where a
longer chain ties a shorter one's coverage). Real-corpus integration tests
reproduce `Architecture.md` SS5's worked example exactly (`Ederon Fellgard`
→ `The Leaden Accord`, with `The Purge of Blackport` excluded as the
denied candidate), reach `The War of Drowned Light` for the reverse-lookup
case, and reproduce `eval/answer_key.json`'s own documented
fourteen-answer `any_of` case for the 1b_006 shape exactly (14, not 13 or
15) rather than guessing one.

*Status: accepted, validated against the live corpus and by
`graph/tests/test_router.py`.*

---

## ADR-020 — Answer phrasing runs on OpenRouter, with a deterministic template as the only fallback

**Problem**

`Architecture.md` SS4.5 needs a model to turn an already-verified fact chain
into a cited sentence - never to do the reasoning itself. `shared/clients/`
had a working Gemini client (`gemini.py`, used for OCR) but no client for
`OPENROUTER_API_KEY`, which `shared/settings.py` already read from the
environment with nothing consuming it. The project owner asked, mid-build,
for the final presentation's answer phrasing to run on OpenRouter
specifically, not Gemini.

**Decision**

`shared/clients/openrouter.py`, mirroring `gemini.py`'s shape exactly
(rotation across several free models, response cache keyed on the prompt,
`generate(contents) -> (text, model)`) so `graph/src/answer/writer.py` can
treat it as a drop-in phrasing backend. Gemini stays the OCR client and is
untouched. Per the project owner's explicit choice: OpenRouter is the only
phrasing backend (not tried-then-fallback-to-Gemini) - if it is unavailable,
`write_answer` falls back directly to a deterministic templated sentence
built from the same verified chain, never to Gemini for this step.

**Why a separate cache directory, not gemini.py's**

`.cache/responses_openrouter/`, not `.cache/responses/`. The two providers
can phrase the same verified chain differently; a shared cache key would let
one silently serve the other's answer, which is exactly the kind of
provenance leak this project's citation discipline exists to prevent.

**Why the deterministic fallback exists at all**

The dev environment this was built in has no `.env`/`OPENROUTER_API_KEY` at
all, and the project's own quota notes mean a demo must run on a warm cache
regardless. `AnswerResult.phrasing` records `"model"` or `"template"` so the
UI shows which one produced an answer - this is the same source-honesty
rule the rest of the system applies to every fact, applied to the answer's
own authorship. The fallback is not a guess: it is the identical verified
chain the model prompt would have received, rendered without AI phrasing.

**Model list, measured not guessed**

Fetched live from OpenRouter's own `/api/v1/models` endpoint on 2026-08-31,
filtered to ids ending `:free`, rather than assumed from memory - OpenRouter's
free lineup changes over time and a stale guess would fail silently at demo
time. Re-check that endpoint before assuming any listed model still exists.

**Validation**

`shared/test_openrouter_client.py`: rotation-on-failure, the missing-key
error message, and the response cache, all with `_call_model` monkeypatched
(no network touched, matching the boundary `shared/test_ocr_clients.py`
uses for Gemini OCR). `graph/tests/test_answer_writer.py` exercises both the
template fallback and a fake model backend, checking the model is handed
the verified chain rather than the raw question.

*Status: accepted, validated by `shared/test_openrouter_client.py` and
`graph/tests/test_answer_writer.py`.*

---

## ADR-021 — Package Delphi as one Docker image, launched by a script, not a repo-committed binary

**Problem**

Once the router/writer/UI existed (ADR-019/ADR-020), the project owner asked
for Docker packaging and a `.exe` that auto-launches the whole system for the
competition demo, so a judge (or a teammate) does not have to run three
`pip install`s and remember a module path.

**Decision**

One `Dockerfile` at the repo root, combining
`extraction/requirements.txt` + `graph/requirements.txt` +
`ui/requirements.txt` in a single layer and running `python -m ui.app` —
one image, because `ui/app.py` already imports all three teams' code
directly (no inter-service boundary to preserve; see AGENT.md's "one graph,
not two" for the same reasoning applied elsewhere). `docker-compose.yml`
wraps it with the port mapping and `.env` wiring. The corpus is baked into
the image via a plain `COPY .` from the already-committed repo checkout —
not a new exposure, since it is already committed (`PROGRESS.md`,
2026-08-29).

The actual "double click and it runs" experience is `Delphi.bat` /
`Delphi.sh`, which call `launcher/launcher.py`: create `.env` from
`.env.example` if missing, `docker compose up -d --build`, poll
`http://localhost:8000` until it answers, open the browser, print how to
stop it (`docker compose down`). Stdlib only (`subprocess`, `urllib`,
`webbrowser`) — the one piece of this project that has to run *before*
Delphi's own `pip install` has happened cannot itself depend on a package
being installed.

**Why not commit a `Delphi.exe` directly**

PyInstaller does not cross-compile: a genuine Windows PE binary has to be
built *on Windows*. This project's own development environment is Linux
with no Docker, no Wine, and no PyInstaller installed (checked, not
assumed) — there is no way to produce a real `.exe` from it. Committing a
binary that was never actually built and run here would be exactly the kind
of unchecked claim `docs/decisions.md`'s own "measure before asserting" rule
exists to prevent. Instead: `launcher/build_windows_exe.bat` is the
one-time, one-command step (`pip install pyinstaller && pyinstaller
--onefile launcher.py`) that a Windows machine runs to produce it, and
`launcher.py` handles the one correctness issue that step introduces on its
own — a PyInstaller-frozen script's `__file__` resolves inside a temporary
extraction directory, not wherever the `.exe` actually sits, so `REPO_ROOT`
is computed from `sys.executable` instead when frozen (`getattr(sys,
"frozen", False)`), with a startup check that fails clearly (rather than
silently doing nothing) if the `.exe` was moved somewhere without
`docker-compose.yml` next to it.

**What was actually verified here, and what was not**

Verified in this environment: `docker-compose.yml` parses as valid YAML;
`launcher.py` compiles and its file-system logic
(`launcher/tests/test_launcher.py`) is unit-tested — env-file bootstrap, the
repo-root sanity check, and the health-poll success/timeout paths, with
`urlopen` faked; running the launcher (both `python launcher.py` and, once
built, the actual frozen Linux binary — this environment's own OS, so
`launcher/build_linux_binary.sh` runs here unlike the Windows one) with
Docker absent produces the intended clean, actionable failure message and
exit code 1, not a traceback, in both forms. The frozen binary specifically
confirms the `sys.executable`-based `REPO_ROOT` fix works for real: run from
the project root it passes the `docker-compose.yml` check silently, and run
from an unrelated folder it fails with the intended "run me from the
project's root" message rather than silently doing the wrong thing.
**Update, 2026-08-31, later the same day: verified for real.** Docker was
installed on this machine and the caveat above was closed properly rather
than left standing — `docker compose up -d --build` built and started the
real container, `docker compose ps` reported it `healthy` via the
Dockerfile's own healthcheck, and a real question posted to `/ask` returned
the correct answer ("The Leaden Accord"), phrased by a real OpenRouter model
(`minimax/minimax-m3:free`), citing exactly the right three source
documents, with the Purge-of-Blackport conflict correctly surfaced — see
ADR-022 for a real production bug this live run caught and the fix. The
Windows `.exe` still cannot be built or verified from here; that caveat
stands.

*Status: accepted and verified against a real Docker build, a real running
container, and a real live OpenRouter request — not merely reasoned about.*

---

## ADR-022 — A phrasing-backend failure must degrade, never crash the request

**Problem**

The first real end-to-end test of the Docker build (ADR-021, verified the
same day Docker was installed) surfaced two live failures the unit tests
had not caught, both inside `shared/clients/openrouter.py`:

1. `_call_model` indexed straight into `payload["choices"][0]` with no check
   that `"choices"` was present. OpenRouter can return HTTP 200 with an
   error body instead of a completion (an invalid/retired model id, in this
   case), and that produced a bare `KeyError: 'choices'` with no indication
   of what actually went wrong.
2. `OpenRouterPool.generate` only caught `RetriesExhausted`,
   `DailyQuotaExhausted`, and `urllib.error.HTTPError`. A container with no
   IPv6 route (standard for Docker's default network) occasionally resolves
   `openrouter.ai` to an IPv6 address first and gets a bare
   `OSError(101, "Network is unreachable")` — text `with_retry`'s
   `is_retryable` does not recognise (no "429"/"5xx"/"timeout" in it), so it
   re-raises the raw `OSError` unchanged, which none of `generate`'s except
   clauses caught either.

Both exceptions propagated straight through `graph/src/answer/writer.py`'s
`except RuntimeError:` fallback (neither is a `RuntimeError`) and crashed
the live Flask request with a raw 500 — observed directly, twice, from a
real browser session asking a real question, not from a unit test.

**Decision**

`_call_model` now checks for the response's own `"error"` key and raises an
informative `RuntimeError` before ever indexing `"choices"`.
`OpenRouterPool.generate` gained two more except clauses in its per-model
loop: `OSError` (covers `URLError`, which is a subclass, and any other
network-layer failure) and a final broad `except Exception` — matching
`shared/clients/retry.py`'s own stated reasoning for this project
("we would rather over-match than crash a demo"). Every single-model
failure, whatever shape it takes, now rotates to the next model in the
free-tier rotation rather than propagating; only if every model fails does
`AllModelsExhausted` (a `RuntimeError`) reach the answer writer, which is
exactly the case its existing template fallback (ADR-020) already handles.
`graph/src/answer/writer.py` itself was not widened — its `except
RuntimeError:` is a deliberate contract for "the phrasing backend is
unavailable," and catching more broadly there would risk silently hiding an
actual bug in the writer's own prompt-building code behind a fallback
instead of surfacing it. The fix belongs at the layer that owns "a single
network attempt can fail in an unpredictable shape" — the pool, not its
caller.

**Why the underlying network issue was not "fixed" at the Docker/OS level**

Diagnosed live (see the transcript): IPv4 connectivity to OpenRouter's real
IP address works, fast, every time it was tested directly; only an
occasional IPv6-first DNS resolution attempt fails, immediately, because
Docker's default bridge network has no IPv6 route at all — expected,
standard behaviour, not a misconfiguration to correct. Disabling IPv6
resolution entirely, or forcing IPv4-only lookups, would be a second,
narrower fix for the same symptom the rotation fix already covers more
generally (any transient failure on any model, for any reason, degrades
instead of crashing) — added complexity for a problem already solved one
layer up, so it was not built.

**Validation**

`shared/test_openrouter_client.py`: an error-payload response raises a clear
`RuntimeError` naming the actual problem rather than a bare `KeyError`
(`test_call_model_raises_a_clear_error_on_an_error_payload`); a mid-rotation
`RuntimeError` from an error payload rotates to the next model rather than
propagating (`test_error_payload_rotates_to_the_next_model`); a mid-rotation
`OSError` does the same
(`test_network_unreachable_rotates_rather_than_crashing`); and `OSError` on
every model still ends in `AllModelsExhausted`, not a crash
(`test_network_unreachable_on_every_model_ends_in_all_models_exhausted`).
Then, live: rebuilt the Docker image with the fix and re-ran the same
question through the real container — a real OpenRouter model produced the
correct, cited answer, and a repeat of the not-found question still
produced its honest message, both through the actual running service.

*Status: accepted, validated by `shared/test_openrouter_client.py` and by a
real live request through the rebuilt Docker container.*

---

## ADR-023 — A profile fallback for "Who is X?", and two more live-found bugs on the way to it

**Problem**

Asking the running system unscripted questions (not from `sample_questions.json`,
per AGENT.md's own "use the sample questions only to sanity-check, never as
the target to fit" rule) surfaced three real issues in one sitting on
2026-08-31, none caught by the unit tests written alongside the router:

1. `question_tokens` (`graph/src/entity_resolution/disambiguate.py`) dropped
   every "the" token, reasoning that `canonical_key` strips a *leading*
   "the_" so the question should drop it too. Wrong: several corpus names
   carry "the" as a title, not an article - "Cerys Sablewood **the** Ashen"
   - and dropping it broke matching that name at all.
2. Fixing (1) exposed a second, related bug: the SS4.4 tie-break's
   word-overlap score used the same unfiltered tokens, so "the" - now
   correctly preserved - let a candidate whose *own* epithet happens to
   contain it ("Corvus Hollowmere **the** Pale") win by coincidence against
   grammatically-identical rivals, collapsing the real 1b_006 fourteen-way
   `any_of` down to two.
3. "Who is Ederon Fellgard?" - a question naming a known entity but no
   relation at all - had nowhere to go: no relation is cued, escalation has
   nothing sensible to guess (there is no specific relation being asked
   about), and the router reported `unresolved_relation`. The project owner
   asked directly: this makes the system feel static, not dynamic, and
   wanted any reasonable question about a known entity answerable.

**Decision, (1) and (2)**

`question_tokens` no longer drops anything - not needed even for a
*leading* article, since `find_entity_mentions` already searches for a
node's key-token sequence starting at *any* position in the question, so
"the Iron-Ring Cartel" matches key tokens `["iron","ring","cartel"]`
starting one word in regardless. The SS4.4 tie-break, which has a different
job (scoring *content* overlap, where "the" is noise, not signal), now
filters both sides through the same `_CUE_STOPWORDS` list relation-cue
matching already uses - one consistent stopword list, applied only where
stopwords are actually the correct call, not baked into the shared
tokenizer everything else also depends on.

**Decision, (3): a profile fallback**

When an entity resolves and no relation is named or inferable,
`graph/src/query/router.py`'s new `_profile_result` gathers *every* edge
touching that entity, both directions (`Graph.neighbours`), applies the
same same-tier exclusion a chained question gets
(`find_relational_conflicts`, not a second mechanism), and returns each
edge as its own one-hop `Path` under a new `RouterResult.status ==
"profile"`. This replaces what would otherwise always be
`unresolved_relation` for this one shape; a question that clearly *is*
asking about a specific relation the router still cannot identify keeps
reporting that honestly - profile only fires when literally nothing was
cued.

The answer writer's job changes subtly for this shape, and the prompt says
so explicitly (`_PROFILE_INSTRUCTIONS`, `graph/src/answer/writer.py`): read
the verified fact list, pick out whichever facts actually answer the
question (not every fact needs mentioning), and do not invent a connection
between two facts that is not itself one of the facts listed. This is a
deliberately narrower relaxation of Architecture.md SS4.5's "the model
never reasons the chain" rule, not an abandonment of it - the model still
never receives an unresolved question and raw corpus text; it receives a
graph-verified, cited, closed list of facts about one entity and is asked
only to select and phrase among them, exactly the same trust boundary as
picking one candidate the router already found, just applied to a set
instead of a single chain.

**Validation**

`graph/tests/test_disambiguate.py` (new file): pins the mid-name "the"
regression directly. `graph/tests/test_router.py`: a synthetic
`epithet_graph` fixture proves the tie-break fix (two candidates, one with
a "the"-bearing title, must stay a genuine `any_of`); real-corpus checks
confirm "Who is Ederon Fellgard?" returns a `profile` with his `member_of`
and `serves_at` facts, and that `1b_006`'s fourteen-way `any_of` is back to
fourteen. `graph/tests/test_answer_writer.py`: the profile prompt tells the
model it may select among facts and forbids inventing connections; the
template fallback lists every fact plainly when no model is available.
Live, through the rebuilt Docker container: "Who is Ederon Fellgard?" now
returns "Ederon Fellgard is a member of The Iron-Ring Cartel... He serves at
Greyfell Citadel...", both facts cited, phrased by a real OpenRouter model.

*Status: accepted, validated by `graph/tests/test_disambiguate.py`,
`graph/tests/test_router.py`, `graph/tests/test_answer_writer.py`, and a
real live request through the rebuilt Docker container.*

---

## ADR-024 — Entity-disambiguation escalation moves off Gemini, onto OpenRouter

**Problem**

`graph/src/entity_resolution/disambiguate.py`'s `disambiguate` (ADR-019/
ADR-023's unresolved-entity escalation) was still built on
`shared.clients.gemini.GeminiPool` — a leftover from when it was ported
across from the sister prototype, before ADR-020 gave this repo an
OpenRouter client at all. By the time ADR-023 shipped, every other model
call in the question path (`router._escalate_relation`, the answer writer)
was already on `shared/clients/openrouter.py`; `disambiguate` was the one
holdout still spending Gemini's free-tier quota — the same quota
`extraction/src/ocr/` needs for the 17 scanned documents (ADR-007's ~20
requests/day/model cap). A question that fails to resolve an entity and
escalates now competes with OCR for the same daily allowance it has no
reason to share.

**Decision**

`disambiguate` builds a `shared.clients.openrouter.OpenRouterPool` instead
of a `GeminiPool` when no pool is injected. No behavioural change beyond
the backend: same prompt, same "trust the model's answer only if it
exact-matches a known name, otherwise treat it as NONE" rule ADR-011
already applies to fuzzy matching.

**Why**

`gemini.py` is now OCR-only, and every other LLM call in this repo already
went through `openrouter.py` — this was the one place the two rules
disagreed with each other. Isolating OCR onto its own pool means a
quota-hungry question-answering session (each unresolved entity is one
escalation) can never crowd out an OCR run's quota, or the reverse.

**Trade-offs**

None measured — this is a quota-isolation fix, not a behavioural or
capability change. `graph/tests/test_disambiguate.py` already injects a
fake pool, so no test depended on the Gemini import.

**Validation**

`graph/tests/test_disambiguate.py` passes unchanged (fake pool injected,
no network). Manual check: `graph/src/entity_resolution/disambiguate.py`
no longer imports `shared.clients.gemini` anywhere.

*Status: accepted.*

---

## ADR-025 — `ui/` moves from Flask to Streamlit, and gets a live processing terminal

**Problem**

`ui/` was built on Flask (ADR-019/ADR-021) - a deviation from ADR-006's
original "Streamlit for the demonstration UI" decision that was never
itself recorded at the time (see the note appended to ADR-006). The
project owner asked to move it to Streamlit for real this time: one Python
codebase for the whole demo surface, and easier native support for
displaying the graph than hand-writing a Jinja/vis-network template. Two
further requirements came with the request: every node, edge, and arrow
of the graph must render (not a sampled subset), and the question page
needs a terminal showing the answer actually being processed, live.

**Decision**

1. **Framework.** `ui/app.py` is now a Streamlit script
   (`streamlit run ui/app.py`), not a Flask app. `ui/pages/1_Graph.py` is
   a second page, auto-discovered by Streamlit's own multipage convention
   (a `pages/` directory next to the entrypoint) rather than a second
   Flask route. `ui/templates/` (the two retired Jinja templates) is
   deleted - dead code confuses a reader more than it helps one.
2. **Graph rendering.** `ui/graph_view.py` builds the whole graph's HTML
   via `pyvis` (wraps vis-network in pure Python) instead of a hand-rolled
   Jinja/vis-network template fed by a `/graph/data` JSON endpoint. Same
   visual behaviour as before on purpose, not a redesign: same colors per
   `Node.entity_type`, same directed arrows, same hover citations, same
   "freeze physics once the layout stabilizes" trick
   (`network.once('stabilizationIterationsDone', ...)`, string-injected
   into pyvis's generated JS, since pyvis has no first-class option for
   it), same client-side search-and-focus box. Every node in `graph.nodes`
   and every edge in `graph.edges` is added - no sampling, no "top N by
   degree" trimming, matching the requirement stated above. Rendered via
   `st.iframe` on an HTML string (`cdn_resources="remote"` at `Network`
   construction time, so pyvis references vis-network from a CDN rather
   than local files a raw HTML string embed cannot resolve) -
   `st.components.v1.html` was tried first and works, but is flagged for
   removal past 2026-06-01 in this Streamlit version, so `st.iframe` (its
   stated replacement) is used from the start rather than shipping
   something already deprecated.
3. **Live processing terminal.** `ui/log_capture.py` attaches a
   `logging.Handler` to the `graph`, `shared`, and `ui` logger namespaces
   for the duration of one question, repainting a `st.empty()` placeholder
   after every record. `graph/src/query/router.py`,
   `graph/src/answer/writer.py`, `graph/src/entity_resolution/
   disambiguate.py`, and `shared/clients/openrouter.py` gained INFO-level
   logging at their existing decision points (which entity resolved, which
   relations were cued or escalated, how many candidate paths survived
   traversal / same-tier-conflict exclusion / the tie-break, which model
   was tried or served a cache hit, whether phrasing fell back to the
   template) - additive instrumentation only, no behaviour changed by it
   (`graph/tests/`, 108 tests, pass unchanged with it in place).

**Why the terminal reads real logging rather than reconstructing a
narrative in `ui/`**

`ui/README.md`'s own stated boundary is that this folder renders
`graph/`'s output and never decides anything. A narrative assembled in
`ui/` from a `RouterResult`/`AnswerResult` after the fact would be
guessing at what happened from the shape of the result; genuine logging
calls placed at the actual decision points in the modules that make those
decisions is a strictly more honest source, and it is the same kind of
observability any production system would want regardless of whether a UI
ever reads it. It also means the terminal updates *while* a slow model
call is in flight (an OpenRouter request occasionally takes real seconds),
not only once the whole question has finished - `st.empty()` placeholder
updates are flushed to the browser as they happen, not batched until the
script run ends.

**Verification**

Real, not just reasoned about, per this project's own standing rule:

- All 209 tests across `extraction/`, `graph/`, `shared/`, `ui/`, and
  `eval/` pass, including 13 new/rewritten `ui/tests/` (`AppTest` against
  the real corpus-built graph, no Flask `test_client()` left).
- `ui/tests/test_app.py::test_the_processing_terminal_shows_the_real_router_trace`
  asserts the terminal contains `graph.src.query.router`'s own module
  name, not just the final answer text - the requirement that it be the
  real trace, checked directly.
- Live, via `AppTest`, against the real corpus and a real cached
  OpenRouter response: "Which accord was ultimately won by the faction of
  which Ederon Fellgard is a member?" reproduces `Architecture.md` SS5's
  worked example exactly (start entity resolved, `member_of`/`victor_of`
  cued, 183 total paths found, narrowed to 5 candidates, the
  Purge-of-Blackport same-tier denial found and excluded, tie broken on
  "accord", answer "The Leaden Accord", phrased by
  `nvidia/nemotron-3-super-120b-a12b:free`) - visible directly in the
  captured terminal output, not inferred from the final answer alone.
- `ui/tests/test_graph_view.py` builds the graph HTML from the real
  117-entity/267-edge graph and asserts every node id and every edge
  endpoint appears (no dangling edges), arrows and the physics-freeze
  snippet are present, and a real non-`asserts` edge (the corpus's
  "Secretly sells intelligence to [[X]]" cells - the only case that
  reaches `graph.edges` with a non-"asserts" value; a same-tier *denial*
  like the measured Cartel/Purge one is a structural finding
  `graph/src/trust/conflicts.py` layers on top of otherwise-asserted
  edges, not an edge attribute) renders dashed.
- The standalone graph HTML was also loaded in a real headless Chromium
  and dumped its DOM: a `<canvas>` element with real, non-zero pixel
  dimensions, no JavaScript errors. A full round-trip through the actual
  `streamlit run` dev server (root page, `/_stcore/health`, and the
  `/Graph` page all returned HTTP 200) was also checked directly.

**What was not done**

A full browser screenshot of the running Streamlit app itself (as opposed
to the standalone graph HTML) was attempted and abandoned - Chromium's
`--virtual-time-budget`, needed to force a wait past the page's initial
load event, interferes with Streamlit's WebSocket-driven rendering and
produced a blank capture despite the underlying app working correctly
(confirmed by every check above). The project owner asked to skip further
effort here and confirm visually themselves rather than have this session
keep fighting headless-browser timing for a check `AppTest` and the HTTP
round-trip already covered at the level that matters (the actual
question-answering logic and the actual served HTTP responses).

**Trade-offs**

Two new dependencies (`streamlit`, `pyvis`) where AGENT.md's "reach for
the simplest thing" rule would otherwise ask for justification - accepted
here because the switch was an explicit project-owner decision, not a
default reached for casually, and because it restores ADR-006's original,
already-considered rationale (native graph rendering, one Python
codebase) rather than introducing a new one.

*Status: accepted, validated by `ui/tests/` (209 tests project-wide) and a
live run against the real corpus and a real cached OpenRouter response.*

## ADR-026(b) — The prose extractor's exact-substring check was rejecting markdown formatting, not fabrication

> Note on numbering: `ADR-026` is already cited elsewhere in this repo
> (`extraction/src/extractor/prose.py`'s module docstring, the "Merge
> extraction/'s Fact output into the same graph the router walks" and "ai
> read all books" commit messages) as the decision that established the
> AI reading assistant escalation and its literal-fact-skip follow-up, but
> no such entry exists in this file - a documentation gap from that
> session, not something invented here. Filed as `026(b)` rather than
> claiming `027` outright, so the real `026` can still be written in its
> correct place later without a collision.

**Problem**

Asked to check whether a Delphi answer actually draws on "every single"
document rather than just `wiki/`, this session found the extraction
pipeline (`extraction/src/extractor/run_extraction.py`) had processed
only 61 of the 152 non-wiki canonical documents into `data/facts/`,
despite commit messages ("ai read all books") suggesting completion. Of
the 91 unprocessed documents, 78 were correctly never candidates at all
(`find_relation_candidates`'s "2+ known entities in a paragraph" prefilter
found nothing worth escalating), but the other 13 *were* candidates and
had already been attempted - every one of them failed with "excerpt ...
is not a substring of its paragraph," `extract_facts_from_batch`'s
anti-fabrication check.

Inspecting the actual source paragraphs against the rejected excerpts
(`ephemera/auction_catalogue_concerning_greyfell_citadel.txt`,
`ephemera/contract_concerning_the_sceptre_of_final_winter.txt`, and
others) showed the model was not paraphrasing or fabricating at all: the
corpus's own prose wraps fact-bearing words in markdown emphasis and
table syntax - `founded in **62 AS**`, `| Provenance | ... founded in
**71 AS** |` - and the model, reasonably, quotes the words without
reproducing the decoration around them (`founded in 62 AS`). The
substring check compared against the raw markdown source, so a
100%-faithful quote failed a check meant to catch actual fabrication.

**Decision**

`extraction/src/extractor/prose.py` gained `_strip_markdown` - drops
blockquote/heading line-prefixes (`>`, `#`), emphasis markers (`*`, `_`),
and table-cell pipes (`|`) - applied to *both* the source paragraph and
the model's excerpt before the substring comparison
(`_validate_record`). Stripping symmetrically from both sides only ever
makes the check more permissive, never less: a genuinely fabricated
excerpt (`test_a_fabricated_excerpt_is_rejected`, unchanged) still fails
to match, since removing markdown characters cannot manufacture words
that were never there. Two new tests
(`test_an_excerpt_missing_the_sources_markdown_emphasis_is_accepted`,
`test_an_excerpt_missing_the_sources_table_pipes_is_accepted`) cover the
measured shapes directly.

**Result, measured**

Re-ran `run_extraction.py --force` - a pure cache-replay against
already-spent OpenRouter responses (confirmed live: no `Trying <model>`
log line appeared, only `Cache hit for relation extraction`, so this cost
no quota) with the fixed validator. 9 of the 13 previously-failing
documents now extract real facts (61 -> 70 of 152 non-wiki documents
contributing to the graph); `data/facts/` grew from 533 to 545 facts, and
the built graph from 800 to 812 edges (117 entities, unchanged).
`eval/completeness.py` still reports 0 recall defects across the 9
scoreable dev questions.

The remaining 4 failures are not this bug and were left alone rather than
forced. Traced each back to its actual candidate paragraph
(`find_relation_candidates`'s output, not just the rejection reason) to
check whether real evidence is being lost. It is not - in every one of the
4, **the source paragraph asserts no relation between its two candidate
entities at all**, and the model's malformed output is it failing to say
"nothing here" cleanly, not a missed fact:

- `ephemera/contract_concerning_pale_stag_of_omens.txt` (candidates: Maelis
  Wrenfield, Pale Stag of Omens) - the passage is a writ that explicitly
  *denies* any connection: "It creates no claim that Maelis Wrenfield has
  met, handled, named, or otherwise dealt with the creature." The model
  extracted an unrelated fact about Wrenfield's own job title instead
  (`object: "Gaoler"`, not a graph entity - correctly rejected). Nothing
  should have been extracted from this paragraph regardless.
- `ephemera/field_report_concerning_korvath_greyfen.docx` (candidates:
  Korvath Greyfen, Hesper Wrenfield, Ignatz Marrowgate) - the candidate
  sentence is the report author's own meta-commentary ("I was instructed
  to examine the surviving references to ...") - three names co-mentioned
  as *subjects of the report*, not related to each other. No relation
  exists to extract; the model emitted a line with an empty `subject`
  rather than emitting nothing.
- `ephemera/interrogation_record_concerning_lantern_moth_swarm.txt`
  (candidates: Lantern Moth Swarm, Cinder Shrike, Thorn Wraith) - the only
  candidate paragraph is the document's own title heading ("# Ash-Black
  Interrogation Record: Lantern Moth Swarm, Cinder Shrike, Thorn Wraith"),
  three names in a heading, not a sentence asserting anything.
- `ephemera/auction_catalogue_concerning_morwenna_vosgard.txt` (candidates:
  five faction names) - the passage lists all five known factions and says
  plainly "Whether any would claim this material is not recorded. Whether
  any would deny it is likewise not recorded." Served by
  `nvidia/nemotron-3-super-120b-a12b:free`, which reasoned its way to the
  same correct conclusion (nothing to extract) but wrote that reasoning
  out as prose instead of the requested empty JSON Lines output.

**Revised conclusion:** none of these 4 documents represent lost evidence
- the strict validator did its job (rejecting an out-of-vocabulary object,
and rejecting malformed lines that were never valid facts to begin with).
The only actionable follow-up is cosmetic: `find_relation_candidates`'s
"2+ known entities in a paragraph" prefilter cannot tell co-mention apart
from an actual relational claim, so it will keep sending the odd
zero-relation paragraph to a model - harmless (correctly produces 0
facts, one way or another), but it does mean `nvidia/nemotron-3-super-120b-a12b:free`
specifically is worth dropping from `MODEL_ROTATION` or prompting more
strictly for JSON-only output, purely to keep the log clean of
reasoning-model chatter, not because it is losing facts.

**Side effect: two stale test fixtures**

`graph/tests/test_graph_store.py::test_1b_013_resolves_in_two_hops_with_both_documents`
and `::test_walk_keeps_corroborating_edges_between_the_same_pair` both
hardcoded document counts from when the graph was wiki-only or
lightly-merged (1 path, 2 corroborating documents); confirmed via `git
stash` that both were already failing *before* this session's fix, caused
by the prior session's extraction growth (61 documents' worth) never
being reconciled against these fixtures. Rewritten to assert the original
wiki-sourced path/documents are still present among the (now larger) set,
rather than the only ones - the graph being more richly corroborated is
the intended outcome of ADR-026's merge, not a regression.

**Trade-offs**

Documents `_strip_markdown` as a narrow, source-shape-specific fix rather
than a general "fuzzy" excerpt matcher - deliberately, per this project's
own repeated stance against loosening anti-fabrication checks without a
measured, specific gap (ADR-011, ADR-019's "Winter Reckoning" check). This
was measured: every rejected excerpt inspected was a markdown-decoration
mismatch, not a wording mismatch, so the fix targets exactly that.

*Status: accepted. 227 tests pass project-wide
(`extraction/`, `graph/`, `shared/`, `eval/`).*

## ADR-026(c) — `.dockerignore` was silently dropping every extraction fact from the built image

**Problem**

Reported: the same question this session had just verified pulls in
non-wiki evidence (`graph.src.query.router`/`answer.writer`, live) came
back wiki-only through the actual running frontend. The running container
(`docker compose`, port 8000) was inspected directly
(`docker exec ... ls /app/data/facts | wc -l`) and had **zero** files,
against 70 on the host and in git.

Cause: `.dockerignore` still had

```
data/facts/*
!data/facts/.gitkeep
```

from ADR-021's original Docker packaging, written when `data/facts/`
really was empty and `.gitignore`-excluded. The "merge extraction/'s Fact
output into the same graph the router walks" commit (2026-09-01) correctly
flipped `.gitignore` to commit `data/facts/*.jsonl` on purpose ("same
reasoning `ocr_cache/` already has - reproducibility for a judge with no
`OPENROUTER_API_KEY`"), but never touched `.dockerignore` - so every
Docker build since has stripped the very files that decision meant to
ship. Not a caching issue (`ui/state.py`'s `@st.cache_resource` was
briefly suspected, but a fresh container showed the same zero-file
result): the facts never reached the image's build context at all.

**Decision**

Removed the `data/facts/*` exclusion from `.dockerignore`, with a comment
pointing at this ADR so the same file doesn't drift from `.gitignore`
again silently. Rebuilt (`docker compose build`) and restarted
(`docker compose up -d`) the running container.

**Verification**

Real, not just reasoned about:
- `docker run --rm delphi-check sh -c "ls /app/data/facts | wc -l"` - 0
  before the fix, 70 after, against the same Dockerfile and build context.
- The live container (`aiinnovationchallenge-codefest-delphi-1`, rebuilt)
  confirmed at 70 files and `python -m graph.src.graph_store.build`
  reporting the full 117-entity/812-edge graph, matching the host.
- `/_stcore/health` still reports `ok` post-restart.

**Why this matters beyond this one session**

This is exactly the silent-failure shape `docs/failures.md` exists to
catch: nothing errored, the container reported `healthy`, and every
question still got a confidently-phrased, correctly-cited answer - just
one silently missing an entire tier of evidence, indistinguishable from
"the extraction genuinely found nothing" without inspecting the running
container directly. Worth a `docs/failures.md` entry in its own right if
this repo's convention is followed through on.

*Status: accepted, fixed, and verified live in the actual running
container.*

---

## ADR-027 — Templates-first routing, deterministic near-miss reporting, self-reference hardening, and a stdlib UI

**Context**

A sister project, Mithil's "Ashen Era Archive Assistant"
(`github.com/mithilyr/CODEFEST---AI-Challenge`), ran this project's actual
router code (`graph/src/query/router.py`, as it stood before this ADR) as
one arm of a controlled comparison against their own four hand-written
templates, on a 55-question set neither team had seen while building
either router (`eval/robustness/routing_robustness_v1.json`-equivalent on
their side, frozen with a recorded hash before either router ran). Full
write-up: their `comparison/REPORT.md`, summarised for this repo in a
dossier ("Two Routers, One Corpus") produced 2026-09-08.

The measured numbers: this project's cue-based router (their "arm B")
routed 30 of 49 answerable questions (61%) but was correct only 12 of
those 30 (40% precision). Their own four templates ("arm A") routed only
11 of 49 (22%) but were correct 10 of 11 (91% precision). The dominant
failure in arm B, 7 of 18 wrong routes, was stopping one hop short and
confidently citing the intermediate node as the answer - a structurally
perfect, fully cited, wrong answer, with no signal in the output that
anything went wrong. That is the exact failure class `AGENT.md` and
`Architecture.md` name as the one this whole design exists to prevent.
Their own shipped hybrid (templates first, cue-matching as fallback)
answered 17 correctly with 26 complete-evidence retrievals - better than
either single tier alone.

Three narrower findings from the same comparison, each independently
actionable:

1. Entity resolution here escalated straight to an LLM call the moment an
   exact match failed, with no numeric near-miss ever shown - every typo
   cost a model call and a person got no feedback about *why* their
   question was declined.
2. Their graph-build tracked a corpus shape (`self_references`, a
   row resolving to the page's own subject) this project's build did not
   check for at all - confirmed by direct inspection, not assumed.
3. Their whole demo surface is stdlib `http.server` with a hand-rolled,
   dependency-free static SVG graph - no Streamlit, no pyvis, no CDN
   fetch. `AGENT.md`'s own "reach for the simplest thing the measured
   corpus shape actually requires" principle applies here as much as it
   does to the graph-database/embedding-matching/query-translation
   decisions ADR-017 already made this way.

**Decision**

1. **`graph/src/query/templates.py`** (new): three hard-coded templates
   (`lair_dominion`, `relic_custody`, `victory_membership`), tried before
   the existing cue-based body in `route_question`. A fourth Mithil
   template needs no port - the existing `len(mentions) >= 2` two-entity
   path search already covers it generically.
2. **`graph/src/query/cue_support.py`** (new): the relation-cue vocabulary,
   the question-wording tie-break, and a shared `finalize()` tail,
   extracted from the old `router.py` so both the template tier and the
   cue tier apply the same same-tier-conflict exclusion and the same new
   guard: **`unconsumed_relations()`** (ported as Mithil's "F-031") declines
   a candidate answer that leaves out a relation the question names
   unambiguously, rather than returning it - the direct, measured fix for
   the dominant failure above. `RouterResult` moved here too (router.py
   re-exports it; no caller needs to change).
3. **`graph/src/entity_resolution/near_miss.py`** (new): a deterministic
   `difflib`-based near-miss scan (ADR-011's rule intact - never picks a
   winner, only ever produces candidates for a person to read), tried
   before the existing model-based `disambiguate()` escalation. New
   `RouterResult` status `ambiguous_entity`, phrased without a model in
   `graph/src/answer/writer.py`.
4. **`graph/src/graph_store/{schema,build}.py`**: a row whose cell resolves
   to the page's own subject is now skipped and counted in the new
   `Graph.self_references`, mirroring Mithil's finding, instead of
   silently becoming a self-loop edge.
5. **`ui/`** rewritten on stdlib `http.server` (`server.py`, `render.py`,
   `view.py`, `graph_view.py`), replacing Streamlit/pyvis entirely -
   `ui/requirements.txt` is now empty. The graph page is a self-contained,
   deterministically laid-out static SVG (no JavaScript, no CDN). One
   deliberate regression, not a silent one: the processing trace can no
   longer stream live mid-request (no server-push in stdlib
   `http.server`), so it renders as a static block once the answer is
   ready - `ui/log_capture.py`'s capture mechanism is unchanged, only how
   its output reaches the page.

**Verification**

- 190 tests pass across `extraction/`, `graph/`, `shared/` after the
  router/graph-store changes (73 new or changed), including every
  pre-existing `graph/tests/test_router.py`/`test_graph_store.py` case
  unchanged in observable behaviour - traced by hand for each one that a
  template now answers instead of the cue tier, then confirmed by running
  the suite rather than trusting the trace.
- New `graph/tests/test_templates.py` and `test_near_miss.py` cover each
  template directly, the F-031 guard actually declining a narrower match
  (and the full router still reaching an honest decline afterward, not a
  crash), and the near-miss path never calling an injected model pool that
  raises if invoked.
- New `ui/tests/test_server.py` runs the real `ThreadingHTTPServer` on an
  ephemeral port and makes real HTTP requests - the worked example
  (Ederon Fellgard -> The Leaden Accord, Purge-of-Blackport conflict
  surfaced) answers end to end. `ui/tests/test_view.py`/`test_render.py`
  enforce the same import-boundary discipline Mithil's own UI tests do
  (`view.py` may only import the two result types it adapts; `render.py`
  may import nothing from `graph.src.*` at all).

**What this does not change**

Delphi's own advantage the comparison surfaced - the graph is nearly 3x
denser than Mithil's (812 vs. 265 edges) because AI-read prose facts are
merged in as real edges, not just corroboration - is untouched. This ADR
ports Mithil's *measured wins*; it does not adopt their choice to keep the
graph wiki-only.

**Not done in this pass**

Direction-override detection (a cell's own verb wording overruling the
field name's declared direction - Mithil's other hardening item) was
considered and deliberately skipped: building a safe verb-to-relation
cross-check without Mithil's own implementation to compare against risked
false-flipping a real edge on a guess rather than a measurement. Tracked
as a follow-up, not silently dropped - see `docs/TODO.md` and the
corresponding GitHub issue.

*Status: accepted and implemented; 190 tests pass on the router/graph-store
side, the UI rewrite verified against a real running server.*
