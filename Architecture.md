# Delphi
### System Architecture: The Ashen Era Knowledge Engine
### How we answer questions that no single document can answer alone
### (Track 1B — Connecting Facts Across Thousands of Pages)

> **Revised 2026-08-31.** This document originally specified a real graph
> database, sentence-transformer fuzzy matching, and an LLM that translates
> each question into a database query. All three were measured out — see
> `docs/decisions.md` and `docs/failures.md`, ported into this repo from a
> sister prototype built against the same corpus and re-verified here. The
> plain-English framing below (the corkboard, the pins and strings) still
> holds; what changed is what actually walks the board. Where this revision
> corrects something the original text got wrong on the *same* worked
> example, that correction is called out rather than silently edited away —
> being wrong and finding out cheaply is the process working, not a defect
> in it.

---

## 1. The problem, in plain terms

Imagine the entire archive — every wiki page, every novel, every letter, every scanned court transcript — laid out on a giant table. Somewhere on that table is a page that says *"Ederon Fellgard belongs to the Iron-Ring Cartel."* Somewhere else, hundreds of pages away, is a different page that says *"the Iron-Ring Cartel won the Leaden Accord."* Neither page mentions the other fact. Neither page, by itself, can answer the question **"which war did Ederon Fellgard's faction win?"**

A normal search tool — the kind that finds "the few pages that look most relevant" to your question — will find one of those two pages, maybe both if you're lucky, but it has no way of knowing it needs to *chain* them together. We measured this directly rather than assuming it: a competent embedding-based search (Voyage embeddings, cosine similarity, no database — see `eval/baseline/`) retrieved **complete evidence for 0 of 7** dev questions in this track. Three of the seven never even reached both documents the answer needs, so the chain was never attempted. Raising how many pages it retrieves cannot fix this — it is a structural gap, not a tuning problem.

That is exactly the class of question this system is built to answer.

---

## 2. The core idea: stop treating the archive as a pile of pages, and turn it into a map

Instead of searching for pages, we build a **map of facts** — think of a detective's corkboard, with photos pinned up and red string connecting the ones that relate to each other. Every person, place, faction, war, and artifact in the archive becomes a pin on the board. Every fact that connects two of them ("member of," "ruled by," "won," "forged at," "lair is") becomes a piece of string between two pins.

Once the whole archive has been turned into this board, answering a question is no longer "search and hope." It becomes: *find the right starting pin, and follow the string.*

> **In plain English:** this map is what computer scientists call a **knowledge graph**. A "pin" is called a **node** (a person, place, or thing). A piece of "string" connecting two pins is called an **edge**, and it carries a label describing the relationship (e.g. *"member of"*). A single fact — "A is connected to B like this" — is called a **triple**, because it's usually three parts: subject, relationship, object — "usually", because §3.2 below covers the corpus's own exceptions to that shape.

The system has two jobs:

1. **Build the map** once, ahead of time, from the whole archive (the "Indexing" phase).
2. **Walk the map** every time someone asks a question (the "Answering" phase).

### 2.1 How big is the board, actually?

Measured, not assumed, because the size of the board decides almost everything below: **117 entities, 267 edges, across 15 relations.** That is a corkboard you could tack to a wall, not a data-center problem. Section 7 explains why that number rules out several tempting designs.

---

## 3. Phase 1 — Building the map

### 3.1 The archive isn't one kind of document — and that matters

The archive has four folders, and they are not equally easy to read:

| Folder | What's in it | How easy to extract facts from it |
|---|---|---|
| `wiki/` | Short fan-wiki articles, each with a tidy fact-table at the top | **Easy.** Facts are already laid out in a table, and related pages are already hand-linked to each other. 95 pages. |
| `codex/`, `chronicles/` | Long official lore books and novels (PDF/DOCX) | **Harder.** Facts are buried in flowing prose, no table to read them off. But there are only **7 of these documents total** (3 codex + 4 chronicle volumes) — measured, not a "thousands of pages" scale problem. |
| `ephemera/` | In-world letters, ledgers, interrogation transcripts — some plain text, some **scanned images of typed pages** | **Hardest.** Facts are buried in prose *and* some documents have to be read like a photograph first (OCR). 145 documents, mostly short. It also comes with a warning label: these narrators are **not always reliable** — people in the story lie, boast, and misremember. |

So Phase 1 has to do two different kinds of work, one for the easy folder and one for everything else.

### 3.2 Step A — Read the wiki the cheap, precise way (no guessing needed)

Every wiki page has a fact-table near the top. We read every one — deterministically, no AI, using the twelve cell-shapes actually measured in the corpus (`eval/probes/corpus_shape.py`, `graph/src/wiki_parser/cells.py`), because "a table cell holds an entity, a literal, or a semicolon-list of those" turned out to be four templates short of what the corpus actually does:

- **Multi-valued cells split on `;`.** `Victor of | The Winter Reckoning; The Leaden Accord` is two facts.
- **Some cells are ternary, not binary.** `Fought in [[The Purge of Blackport]] for [[House Morvain]]` is *one* fact with two objects — a conflict and a faction. Reading it as two separate facts asserts a third thing that is false ("this person was belligerent in House Morvain"). Both word orders occur (`Fought for X in Y` and `Fought in X for Y`), so the two arguments are told apart by type, never by position.
- **Qualifiers are part of the fact, not the object.** `[[The Cinder-Wrought Aegis]], since 356 AS` — one dev question asks specifically for the relic held *since 356 AS*, so the year is stored as an attribute of the edge, not glued into a node name.
- **A field name can repeat within one page.** `the_ashen_vanguard.md` has three separate `Belligerent` rows and records its only victory claim in an `Outcome` row instead of a `Victor of` row — a parser that stores `fields[name] = value` silently keeps the last row and drops two of three, with no error. Rows are read as an ordered sequence, never as a dictionary.
- **A cell can be plain text instead of a `[[wiki link]]`**, and the corpus is inconsistent about which it uses — one page's three belligerents are all unlinked text. Read only against *known* entity names, exact match, never a guess.

That's already a set of facts, hand-written by the archive's authors, in a format a computer can read directly — no AI judgment call required, no risk of a wrong guess.

### 3.3 Step B — Read the rest of the archive, and try the deterministic way first here too

The novels, codexes, and ephemera don't have tables — they have paragraphs. Reading all of it with an AI extractor before a single question has been asked would be slow, would cost quota we don't have much of, and — because AI reading is never perfect — would be a source of mistakes we cannot check as easily as a table cell.

**Original plan, revised by measurement:** this document originally said prose extraction should happen *lazily* — only when a live query hits a gap, mid-answer, in front of whoever is asking. That is the wrong place to put it for this corpus specifically, for a reason that has nothing to do with the *idea* being bad: the whole non-wiki archive is 7 book-length documents plus 145 short ephemera files, not "thousands of pages." There is no volume problem here that lazy reading is solving. What there *is* a problem with is **free-tier LLM quota — roughly 20 requests/day/model** — and putting a live model call inside the answer path means a graded demo can hit that wall, or a multi-second delay, live, in front of judges.

So the AI reading assistant still runs on-demand rather than over the whole archive blindly — that part of the original idea is right, and worth keeping — but "on-demand" here means **run once per gap, ahead of the demo, and cache the result**, not "run during someone's live question." Two consequences:

1. **Deterministic passes run first,** and only what they cannot attribute escalates to the model at all. Two deterministic extractors exist before any LLM is reached:
   - `extraction/src/extractor/claims.py` finds *dated-attribute* disagreements (a founding year, a forging year) with no model call — subject-anchored regex, with two measured traps handled explicitly: every competing value in the corpus is wrapped in Markdown emphasis and every authoritative one is bare (an extractor that does not strip `**` finds zero conflicts and reports full confidence — the worst failure this layer can have), and the decoys are anaphoric ("Its forged year is 360 AS") and must resolve against a *known* entity, never the document's filename subject or the nearest capitalised phrase — both were tried and both filed a real claim against the wrong entity.
   - `graph/src/trust/conflicts.py` finds *relational* disagreements the wiki tables already represent structurally on both sides (§3.5 covers what it catches and why).
2. **Only a genuine gap — an entity or relation neither deterministic pass and no wiki table covers — escalates to the model**, and that run happens as part of building the map, its result cached, before the map is considered built. Every escalation is counted, so the report can say *"the deterministic passes resolved N% of the archive's contested facts; the model handled the rest."*

For scanned pages specifically, there's a reading step *before* any of this: the scanned image first has to be converted into text (OCR — the same technology that turns a photo of a receipt into an itemised expense entry). This one **is** a real model call, made once per scan and cached (`extraction/src/ocr/`), because a scanned page has no text layer to read deterministically at all.

Every fact pulled out this way is stamped with **where it came from** — which file, which field or sentence, which extraction method — so the system never loses track of its sources, and so a human reviewer can tell a `[[wiki link]]` (certain) from a plain-text name match (still exact, but worth being able to filter on) from a model's reading (the only genuinely uncertain source, and the only one that carries a confidence score).

> **Why this beats reading everything upfront, and why it beats reading it live:** the deterministic-first passes mean the model is only ever asked to get right the sliver of the corpus that two cheaper checks already couldn't resolve — and running that sliver ahead of time, once, cached, means the live demo runs against an already-built map with zero risk of a quota wall or a multi-second stall while someone is watching.

### 3.4 Step C — Merge the "who's who" (nicknames and aliases)

The archive frequently calls the same person or place by more than one form — a definite article some pages use and others drop (`the_purge_of_blackport.md` writes `[[Iron-Ring Cartel]]`; every other page writes `[[The Iron-Ring Cartel]]`), or genuinely different names for the same thing.

**Original plan, revised by measurement:** this document originally proposed embedding-similarity matching for this step. We measured what that does across the corpus's 125 entity names first: **20 given names are shared by more than one entity** (`ignatz` ×5, `morwenna` ×4), **19 surnames are shared** (`fellgard` ×5, `ashgrove` ×5), and **six pairs of genuinely distinct entities sit above 0.80 string similarity** — `caedmon_fellgard` and `ederon_fellgard` at 0.839, and `ederon_fellgard` is the subject of a dev question. Any similarity threshold loose enough to catch real aliases also merges those two into one person. A threshold tight enough to keep them apart is tight enough that exact matching would have worked anyway.

So merging here is **exact-match only**, on a name normalised by lowercasing, collapsing punctuation, and dropping a leading "the" — verified, not assumed, to merge exactly five genuine pairs corpus-wide and nothing else. A mention that does not exactly match a known entity is not silently guessed at; it escalates to disambiguation against the candidate list, and if that fails too, the system says so rather than picking a plausible-looking wrong answer. This trade is deliberate: the system will abstain on a misspelled question a fuzzy matcher would have guessed right, and an honest abstention is recoverable in a way a confidently wrong, fully-cited answer is not.

### 3.5 Step D — Decide whose word to trust, and know when that's not enough

Because ephemera narrators aren't reliable, the map will sometimes hold two facts that disagree. Rather than silently picking one and hiding the disagreement, every fact is tagged with a **trust tier** based on what kind of document it came from — codex/annals (1), wiki (2), chronicles/novels (3), ephemera (4) — declared in `config/authority.yaml`, a plain file a judge can read and disagree with on a specific line, rather than a ranking buried in code.

**Measured, not assumed:** every one of the archive's seven dated-attribute conflicts (a founding year, a forging year) is codex vs. ephemera, and the codex announces its own authority in prose in all seven — *"the authoritative record states plainly... popular accounts wrongly claim otherwise."* Tier and the corpus's own announced authority agree everywhere this kind of conflict was found. That is a real, checked result, not an assumption carried over from the original design — and it means the tier ranking above is validated where it applies, not merely plausible.

**Where tier is not enough — the case this document's original worked example got wrong.** `wiki/the_purge_of_blackport.md` names the Iron-Ring Cartel as victor. `wiki/the_iron_ring_cartel.md` keeps its own victor list, puts two *other* conflicts on it, leaves this one off, and says so in prose: *"This record establishes participation without assigning the Cartel the status of victor."* Both pages are `wiki/`, same tier — authority ranks by collection and cannot separate two pages from the same collection, by construction. The original version of this document read the Cartel's page as merely *"not repeating the credit"* — that is the *silence* reading, and it is wrong: a page that keeps a victor list, excludes an entry, and comments on the exclusion is denying the claim, not staying quiet about it. Treating that as silence would have produced a confident, cited, wrong answer, silently.

`graph/src/trust/conflicts.py` is the check that tells the two apart, generalised rather than hard-coded to this one pair: for any relation the corpus is known to record from both ends, if an entity's own page makes *no* claims of that relation at all, it is silent (not a conflict — this is what keeps `The Silent Choir`, which has no victor row and says outcomes aren't detailed, from being mislabelled); if it makes claims and excludes a specific one, that is a structural exclusion, confirmed as an actual denial only when the entity's own text contains a negated sentence naming the excluded party. Both the structural finding and the confirmed denial are reported to whatever answers the question — never silently resolved, per the rule below.

This mirrors something the archive itself does elsewhere: one article about a disputed town founding explicitly tells the reader *"consult the Annals, which serves as the authority for the matter."* Good design listens to that — and knows the limit of it.

### 3.6 Step E — Pre-draw a few well-worn paths

Some chains of facts get asked about over and over (e.g. *person → their faction → that faction's wars*). At this scale (267 edges), a bounded search from any starting pin runs in milliseconds without precomputing anything — so this step is *not* implemented as a separate cache. It is named here because the original plan called for it and the reason it is not built is itself informative: a precomputed shortcut is worth its complexity only once "walking the board" is measurably too slow, and at 267 edges it measurably is not. If the corpus grows by an order of magnitude, this is the first thing to reconsider, with a fresh measurement, not a prediction.

---

## 4. Phase 2 — Answering a question

### 4.1 Step 1 — Figure out where to start on the board

The question is scanned for names it already recognises as pins on the board — including the merged forms from §3.4. That gives one or more **starting pins**. A name the system does not recognise at all triggers disambiguation against near-matches, and failing that, an honest "I can't identify who/what this question is about" rather than a guess.

### 4.2 Step 2 — Walk the map, with plain code, and reach for a model only when a question's shape doesn't fit a template

**Original plan, revised by measurement.** This document originally proposed an LLM that translates each question into a query for a real graph database (a "graph-database equivalent of Cypher or SPARQL"). Two things changed that:

- **The board is 117 pins and 267 strings.** Walking it — including forks and loops, safely, without wandering in circles — does not need a query-planning database; it needs a bounded breadth-first search over a Python dictionary, which is what `graph/src/query/traverse.py` is. It returns *every* alternate route to a target, not just the first one found, because two routes of equal length can carry different evidence — a real, measured failure (an early bidirectional-BFS attempt marked a node "visited" and discarded an alternate route that happened to be the one carrying the contested claim's actual source; same length, same endpoints, half the evidence). A graph database here would be a dependency a teammate has to defend to a judge for zero benefit at this size.
- **Translating a question into a query is itself the least reliable part of the original design**, and it is exactly the kind of step this project's other layers exist to be suspicious of: a mistranslated query returns a structurally perfect, confidently wrong path with real-looking citations attached, and there would be no signal in the output that anything went wrong. So question-handling here is **deterministic-first, same as everything else**: match the question against a small set of question *shapes* (who is entity X connected to via relation R; which of entity X's outgoing R-edges satisfies a type word in the question; is there a same-tier conflict on this claim) with plain string/keyword matching, and only escalate the *unmatched remainder* to a model, counted, the same way every other stage in this system does. The model is never asked to walk the graph itself or to invent the answer from raw context — only, when a template doesn't fit, to help identify which starting pin and which relation the question is actually asking for; the walk itself always stays in `traverse.py`.

### 4.3 Step 3 — When a fact isn't on the map yet, that's the signal to have already gone and read more

Section 3.3 covers where this actually happens now: ahead of the demo, as part of building the map, not mid-query. What stays true from the original design is the *trigger* — a gap the wiki tables and the two deterministic extractors couldn't fill is what justifies spending a model call at all, rather than reading the whole non-wiki archive indiscriminately. The difference is *when* that call happens, not *whether* one can.

### 4.4 Step 4 — When the trail forks, let the question's own wording break the tie

Sometimes a starting pin has more than one matching string leaving it. The Iron-Ring Cartel is recorded as the victor of *three* separate conflicts (one of them via §3.5's same-tier check, which is exactly why that check has to run *before* this tie-break — an excluded/denied candidate should not even reach the tie-break as if it were an agreed fact). If the question asks *"which accord did they win,"* the word **"accord"** is the tiebreaker — only one of the remaining candidates is actually named an "Accord." This is ordinary keyword filtering over the candidate set the walk already produced, not a model call.

### 4.5 Step 5 — Only now, hand it to the model to write the sentence

By the time this step runs, the *reasoning is already done* — the chain of facts, complete with which document each fact came from, has already been assembled and checked by deterministic code. The model's only remaining job is to turn that already-verified chain into a normal, readable sentence, citing where each link came from, and — where §3.5 found a same-tier conflict on the way — to say so plainly rather than silently picking a side. This ordering is the single most important design decision carried over unchanged from the original document: **the model is never asked to do the multi-hop reasoning itself.** That is what prevents the most common failure mode of model-only answer systems: quietly dropping one link in the chain and answering confidently anyway.

---

## 5. A worked example, traced through the real archive

**Question:** *"Which accord was ultimately won by the faction of which Ederon Fellgard is a member?"*

1. **Find the starting pin.** `wiki/ederon_fellgard.md` states he is a member of `[[The Iron-Ring Cartel]]`. Starting pin: **Ederon Fellgard**. First hop, relation `member_of`: **The Iron-Ring Cartel**.
2. **Follow the next relation, in every direction it's recorded.** `wiki/the_iron_ring_cartel.md`'s own table lists `Victor of: The Winter Reckoning; The Leaden Accord`. Separately, `wiki/the_purge_of_blackport.md`'s own `Victor` row names the Iron-Ring Cartel, which the graph builder represents as a third `victor_of` edge from the Cartel's side (an *inferred* edge — it comes from the conflict's own page, not the Cartel's). Three candidates so far: Winter Reckoning, Leaden Accord, Purge of Blackport.
3. **Check for a same-tier conflict before treating all three as agreed facts — this is the step the original version of this example skipped.** The Cartel's own page has a real `Victor of` list (Winter Reckoning, Leaden Accord) and the Purge is not on it; the same page states in prose that participation is recorded *"without assigning the Cartel the status of victor."* `graph/src/trust/conflicts.py` catches exactly this, mechanically, and this is verified against the live corpus, not asserted: it reports one conflict, corpus-wide, and it is this one. The Purge of Blackport is therefore **excluded** from the candidate set as a denied claim, not merely down-weighted — and the system, if asked directly about the Purge's victor, must say the sources disagree rather than pick the conflict page's answer just because it was reached first.
4. **Break the remaining tie using the question's own words.** Two candidates left: *The Winter Reckoning* and *The Leaden Accord*. Only one contains the word the question asked for — **"accord."**
5. **Answer:** *The Leaden Accord* — with the full chain (Ederon Fellgard → member of → Iron-Ring Cartel → victor of → The Leaden Accord) and the exact source file for every link shown as supporting citations.

No single page in the archive contains that sentence, and reaching it correctly *required* catching a disagreement between two pages the naive version of this same example would have missed.

---

## 6. System diagrams

### 6.1 Building the map (Indexing) — deterministic-first throughout, model calls counted and run ahead of time

```mermaid
graph TD
    A[Wiki pages] --> B[Read fact-tables directly<br/>12 measured cell templates, no AI]
    C[Codex, chronicles, ephemera] --> D[Deterministic dated-claim<br/>extractor - regex, no AI]
    C --> E[Deterministic relational<br/>conflict check - graph/src/trust]
    C -.->|scanned pages only| F[OCR - the one required<br/>model call, cached]
    D --> G{Contested and<br/>tier cannot decide?}
    E --> G
    G -->|yes, and no deterministic pass<br/>resolved it - counted| H[AI reading assistant,<br/>run once, cached]
    G -->|no| I
    F --> I[Merge aliases<br/>exact match only]
    H --> I
    B --> I
    I --> J[Tag every fact with<br/>source + trust tier]
    J --> K[(The Knowledge Map<br/>a Python dict of lists)]
```

### 6.2 Answering a question (Inference)

```mermaid
sequenceDiagram
    participant Person as Person asking
    participant System as Knowledge Engine
    participant Map as The Map (in-memory)
    participant AI as AI writer

    Person->>System: "Which accord did Ederon Fellgard's faction win?"
    System->>System: Match starting entity, exact name match only
    System->>Map: Bounded traversal from Ederon Fellgard,<br/>all alternate routes, not just the first found
    Map-->>System: Iron-Ring Cartel -> victor_of -> {Winter Reckoning, Leaden Accord, Purge of Blackport}
    System->>System: Same-tier conflict check: Purge of Blackport<br/>is denied by the Cartel's own page - excluded
    System->>System: Question says "accord" -> Leaden Accord
    System->>AI: Write up this verified, already-resolved chain, with sources
    AI-->>Person: "The Leaden Accord — because Ederon Fellgard belongs to the Iron-Ring Cartel, recorded as its victor. (The Cartel is also named victor of the Purge of Blackport by that conflict's own page, but the Cartel's page explicitly denies this — noted, not silently picked.)"
```

---

## 7. Other ways to build this, and why this design was chosen over them

| Approach | The idea in plain terms | Why it's not the primary design here |
|---|---|---|
| **Fetch-a-few-pages search** (plain search/RAG) | Find the handful of pages that sound most relevant, hand them to the model | Measured directly against this corpus: 0 of 7 dev questions retrieved complete evidence. It has no mechanism to *chain* facts across pages that never mention each other. |
| **A real graph database (Neo4j/Kuzu) with a query-planning language** | Store the map in dedicated graph-database software, translate each question into its query language | Was the original design. Measured out at this scale: 117 entities and 267 edges is a dict, and a query-translation step adds a new, less-checkable failure mode (a mistranslated query looks exactly like a correct one) in exchange for capacity this corpus doesn't need. Revisit only if the corpus grows by an order of magnitude and a measurement — not a guess — says the dict is now too slow. |
| **Embedding-similarity entity/alias matching** | Merge names that embed close together | Was also the original design for §3.4. Measured out: it merges `caedmon_fellgard` and `ederon_fellgard` at any threshold loose enough to catch real aliases, and `ederon_fellgard` is the subject of a dev question. Exact match only; fuzzy matching may generate candidates for a human to pick from, never pick a winner itself. |
| **Live, on-demand LLM extraction during the answer path** | Read a prose document with a model exactly when a live query hits a gap | Was also the original design for §3.3. Kept the *trigger* (a genuine gap, not the whole archive), moved the *timing*: ahead of the demo, cached, because free-tier quota (~20 requests/day/model) makes a live model call during a graded, largely-unedited demo an unacceptable risk, and because this corpus's non-wiki portion (7 books, 145 short files) was never actually a volume problem lazy reading needed to solve. |
| **Let the model re-search on its own, back and forth** (agentic search) | Model reads a page, notices a name, searches for that name, repeats | Works without building anything ahead of time, but each search step can miss the one sentence naming the next link, with no guarantee the full chain gets found. The wiki already hands us the links for free; building the map once is strictly safer. |
| **Skip the map, dump the whole archive into one long-context prompt** | Rely on a model with a large context window to read everything and answer directly | This is precisely where models are weakest — facts buried far apart in one large block of text get connected unreliably ("lost in the middle"), which is the exact failure this design exists to avoid. Also slow and costly to re-read on every question. |
| **Cause-and-effect / fault-diagram modelling** | Model the archive as a chain of triggers and consequences | Fits *equipment failing and knock-on effects*, not *who is related to what* (membership, victory, ownership). Force-fitting facts that aren't cause-and-effect into that shape would manufacture structure the corpus doesn't have. |
| **Summarise the archive into themes** | Cluster related pages, summarise each cluster | Good for *"what are the major factions and their rivalries?"*, not for a precise, citable chain-following question like *"which war did X's faction win."* |

---

## 8. Key components

| Component | What it does, in plain terms | Where it lives |
|---|---|---|
| **The Knowledge Map** | Every pin (entity) and every piece of string (fact), with its source and trust level | `graph/src/graph_store/` — `Node`/`Edge`/`Graph`, a dict of lists |
| **Table Reader** | Reads wiki fact-tables directly, no AI needed | `graph/src/wiki_parser/` |
| **Name Matcher** | Merges the handful of genuine alias forms the corpus uses, exact match only | `shared/entities.py` (shared with extraction — see its own docstring for why) |
| **Dated-Claim Extractor** | Finds founding/forging-year disputes in prose, deterministically | `extraction/src/extractor/claims.py` |
| **Relational Conflict Detector** | Finds same-tier disagreements the wiki tables already state on both sides (e.g. a faction denying a victory a conflict page credits it with) | `graph/src/trust/conflicts.py` |
| **Trust Ranker** | Tags every fact with which "shelf" it came from; arbitrates cross-tier disagreements | `graph/src/trust/authority.py`, driven by `config/authority.yaml` |
| **Scan Reader** | Turns the 17 scanned document images into text | `extraction/src/ocr/`, Gemini vision, cached |
| **AI Reading Assistant** | Fills a genuine gap the deterministic passes and the wiki couldn't - run once, ahead of time, cached; not yet built | `extraction/src/extractor/` (escalation path) |
| **Map Walker** | Bounded traversal from a starting pin, every alternate route enumerated, no query language | `graph/src/query/traverse.py` |
| **Question Router** | Matches a question against known shapes; escalates only the unmatched remainder to a model, counted | `graph/src/query/` (not yet built — see root `docs/TODO.md`) |
| **Answer Writer** | Turns an already-verified, already-conflict-checked chain into a cited sentence | `graph/src/answer/` (not yet built) |

---

## 9. Handling messy reality

- **A trail that leads nowhere:** the walk enumerates every route from the starting pin up to a bounded number of hops; if none reaches a valid answer entity, the system says so rather than guessing.
- **A fact that exists in the archive but isn't on the map yet:** not a dead end — the trigger described in §3.3/§4.3. The difference from a true dead end (above) is that the archive genuinely never records an answer versus the map simply not having read it yet.
- **Two pins that are secretly the same thing:** solved by exact-match alias merging (§3.4), never by a fuzzy guess.
- **Two documents that disagree at different tiers:** solved by the Trust Ranker (§3.5, `authority.py`) — prefer the higher shelf, but keep the disagreement visible.
- **Two documents that disagree at the *same* tier:** solved by the Relational Conflict Detector (§3.5, `conflicts.py`) — reported, never silently resolved, and never confused with a page that simply never discusses the relation at all.
- **A question with more than one possible answer:** the question's own wording filters the candidate set (§4.4) — after same-tier conflicts have already been excluded from it, not before.
- **An endless loop:** the walker enumerates paths up to a bounded number of hops and never revisits a node *within one path*, but does enumerate every alternate route to the same node, because two equal-length routes can carry different evidence (§4.2).

---

## 10. Glossary (for non-technical readers)

- **Knowledge graph / "the map":** a structured web of facts, where things (people, places, factions) are pins and relationships between them are labeled strings connecting the pins.
- **Node:** one pin on the map — a single person, place, faction, war, or artifact.
- **Edge:** one piece of string on the map — a labeled relationship between two pins (e.g. "member of"), carrying its own source document, field, and trust tier so it can explain itself.
- **Triple:** the usual shape of one fact — subject, relationship, object. Some of this corpus's facts are *ternary* (two objects, one relationship) — see §3.2.
- **Multi-hop:** needing to follow more than one string to get from the question to the answer — the defining trait of the questions this system is built for.
- **Entity linking / alias resolution:** recognising that two different name forms refer to the same underlying pin, and merging them — here, by exact match only, after measurement showed fuzzy matching merges the wrong people (§3.4).
- **OCR (Optical Character Recognition):** software (here, a vision model) that reads the text out of a scanned image.
- **Source tier / trust ranking:** a ranking of how much to trust a document type when two documents disagree, declared in a plain config file, not code.
- **Same-tier conflict:** two sources at the *same* trust tier disagreeing about a relation — tier ranking cannot resolve this by construction, and it needs its own check (§3.5).
- **Provenance:** a record of exactly which document, field, and extraction method a fact came from, kept alongside every fact so answers can always be traced back to their source.
- **Deterministic-first:** try plain code before a model call at every stage, and escalate to a model only on an explicit, testable failure condition — with every escalation counted, so the report can say what fraction of the work the model actually did.
