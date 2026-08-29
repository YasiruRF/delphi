# Delphi
### System Architecture: The Ashen Era Knowledge Engine
### How we answer questions that no single document can answer alone
### (Track 1B — Connecting Facts Across Thousands of Pages)

---

## 1. The problem, in plain terms

Imagine the entire archive — every wiki page, every novel, every letter, every scanned court transcript — laid out on a giant table. Somewhere on that table is a page that says *"Ederon Fellgard belongs to the Iron-Ring Cartel."* Somewhere else, hundreds of pages away, is a different page that says *"the Iron-Ring Cartel won the Leaden Accord."* Neither page mentions the other fact. Neither page, by itself, can answer the question **"which war did Ederon Fellgard's faction win?"**

A normal search tool — the kind that finds "the few pages that look most relevant" to your question — will find one of those two pages, maybe both if you're lucky, but it has no way of knowing it needs to *chain* them together. It hands you a page about Ederon Fellgard, or a page about the Leaden Accord, and stops. The answer was never sitting on one page to begin with — it only exists in the **connection between two pages**.

That is exactly the class of question this system is built to answer.

---

## 2. The core idea: stop treating the archive as a pile of pages, and turn it into a map

Instead of searching for pages, we build a **map of facts** — think of a detective's corkboard, with photos pinned up and red string connecting the ones that relate to each other. Every person, place, faction, war, and artifact in the archive becomes a pin on the board. Every fact that connects two of them ("member of," "ruled by," "won," "forged at," "lair is") becomes a piece of string between two pins.

Once the whole archive has been turned into this board, answering a question is no longer "search and hope." It becomes: *find the right starting pin, and follow the string.*

> **In plain English:** this map is what computer scientists call a **knowledge graph**. A "pin" is called a **node** (a person, place, or thing). A piece of "string" connecting two pins is called an **edge**, and it carries a label describing the relationship (e.g. *"member of"*). A single fact — "A is connected to B like this" — is called a **triple**, because it's always three parts: subject, relationship, object.

The system has two jobs:

1. **Build the map** once, ahead of time, from the whole archive (the "Indexing" phase).
2. **Walk the map** every time someone asks a question (the "Answering" phase).

---

## 3. Phase 1 — Building the map

### 3.1 The archive isn't one kind of document — and that matters

The archive has four folders, and they are not equally easy to read:

| Folder | What's in it | How easy to extract facts from it |
|---|---|---|
| `wiki/` | Short fan-wiki articles, each with a tidy fact-table at the top | **Easy.** Facts are already laid out in a table, and related pages are already hand-linked to each other. |
| `codex/`, `chronicles/` | Long official lore books and novels (PDF/DOCX) — this is where most of the actual page count lives | **Harder.** Facts are buried in flowing prose, with no table to read them off. |
| `ephemera/` | In-world letters, ledgers, interrogation transcripts — some are plain text, some are **scanned images of typed pages** | **Hardest.** Facts are buried in prose *and* the document itself has to be read like a photograph first (this is called **OCR** — Optical Character Recognition, the same technology that lets your phone scan a business card). It also comes with a warning label: these narrators are **not always reliable** — people in the story lie, boast, and misremember. |

So Phase 1 has to do two different kinds of work, one for the easy folder and one for everything else.

### 3.2 Step A — Read the wiki the cheap, precise way (no guessing needed)

Every wiki page already looks like this:

> | Field | Value |
> |---|---|
> | Membership | \[\[The Iron-Ring Cartel]] |
> | Victor of | \[\[The Winter Reckoning]]; \[\[The Leaden Accord]] |

That's already a set of facts, hand-written by the archive's authors, in a format a computer can read directly and perfectly — no AI judgment call required, no risk of a wrong guess. We simply walk every wiki page, read its table, and turn each row into a piece of string on the corkboard: *(this page) —"membership"→ (Iron-Ring Cartel)*, *(Iron-Ring Cartel) —"victor of"→ (The Leaden Accord)*, and so on. This gives us a small, extremely reliable skeleton of the map for free.

### 3.3 Step B — Read the rest of the archive only when the map turns out to need it

The novels, codexes, and ephemera don't have tables — they have paragraphs, and there are thousands of pages of them. Reading all of that with an AI extractor before a single question has even been asked would be slow, expensive, and — because AI reading is never perfect — the single biggest source of mistakes in the whole system. Most of those pages will never be relevant to any question that actually gets asked.

So instead of reading everything up front, the system reads **on demand**. A novel, codex entry, or letter only gets opened when Phase 2 (answering a question) actually walks into a gap — a pin on the board that needs a connection the wiki never gave it (see Section 4.3). At that point, and only then, an AI reading assistant is pointed at the specific documents likely to mention the missing person, place, or thing, and asked the same question a human researcher would ask: *does this page say anything that fills in the missing connection?* If it does, that fact gets pinned onto the board — permanently, so the next question that needs the same fact finds it already there and nothing has to be re-read.

For scanned pages specifically, there's a reading step *before* that: the scanned image first has to be converted into actual text (OCR — Optical Character Recognition), the same way a photo of a receipt gets turned into an itemized expense entry.

Every fact pulled out this way is stamped with **where it came from** — which file, which page — so the system never loses track of its sources. Nothing is taken on faith without a receipt attached.

> **Why this beats reading everything upfront:** it means the AI only ever has to get it right for the facts a question actually needs, instead of for every sentence in a corpus most of which will never be touched. Fewer AI reads means fewer chances for a misread fact to sneak into the map.

### 3.4 Step C — Merge the "who's who" (nicknames and aliases)

The archive frequently calls the same person by different names in different places — a formal name in the wiki, an epithet like "the Pale" in a courtroom transcript, a title in a ledger. If the system treated "Corvus Hollowmere" and "the Pale" as two different pins on the board, it would build two disconnected islands of facts about the same person and miss the connection entirely.

So before anything else is finalized, the system runs a **matching pass**: every name and nickname it encounters gets checked against the full cast of known people, places, and factions, and folded onto the *one* correct pin. This is the equivalent of a librarian noticing "oh, 'the Pale' and 'Corvus Hollowmere' are the same person" and merging their file folders together.

### 3.5 Step D — Decide whose word to trust

Because ephemera narrators aren't reliable, the map will sometimes end up holding two facts that disagree — one document says a settlement was founded one year, another says a different year. Rather than silently picking one and hiding the disagreement, every fact is tagged with a **trust tier** based on what kind of document it came from:

1. Official codexes and annals (the closest thing the setting has to a public record)
2. Wiki articles (curated, but secondary)
3. Novels/chronicles (narrative, some dramatization expected)
4. Ephemera (personal letters, transcripts, ledgers — explicitly flagged as unreliable)

When two facts conflict, the system prefers the higher tier — and, importantly, it can still **show its work** and mention that a lower-tier source claims something different, rather than quietly erasing the disagreement. This mirrors something the archive itself does: one article about a disputed town founding explicitly tells the reader *"consult the Annals, which serves as the authority for the matter"* — the archive is telling us, in plain language, which shelf to trust when two books disagree. Good design listens to that.

### 3.6 Step E — Pre-draw a few well-worn paths

Some chains of facts get asked about over and over (e.g. *person → their faction → that faction's wars*). Rather than re-walking those three pins every single time a question comes in, the system pre-computes the most common short chains once, at build time, and stores the shortcut directly. This is the same idea as a highway sign that already tells you the total distance to a city, instead of making you add up every mile marker along the way. It costs a little extra work up front and saves time on every question afterward.

---

## 4. Phase 2 — Answering a question

### 4.1 Step 1 — Figure out where to start on the board

The question is scanned for names it already recognizes as pins on the board — including nicknames, thanks to the merging done in Step C above. That gives one or more **starting pins**.

### 4.2 Step 2 — Ask the map to connect the dots, and let a real database do the walking

Following connections across a big board of pins and strings — including forks (a pin with several strings leaving it) and loops (strings that lead back where you started) — is not a new problem. It's exactly what **graph databases** are built for, and it's a solved, off-the-shelf capability: tell it "start here, follow a string labeled this, then a string labeled that," and it finds every matching path safely and quickly, without ever wandering in circles. There's no reason to hand-write our own searching code for this part — that would just be reinventing something that already exists and is already reliable.

So the map itself lives inside a real graph database, and answering a question means writing one short "connect the dots" instruction for it, in a query language built for exactly this (the graph-database equivalent of Cypher or SPARQL, for the technical names). The one genuinely hard, custom part is **translating the person's question into that instruction** — figuring out which pin to start at and which string labels to ask for. That translation is done by AI, because it has to understand what the question is actually asking for; but once the instruction is written, the database's own generic, battle-tested engine does the actual walking, not a hand-rolled search we'd have to maintain ourselves.

### 4.3 Step 3 — When the instruction comes back empty, that's the signal to go read more

Sometimes the "connect the dots" instruction comes back with nothing, or with an incomplete answer — not because the fact doesn't exist anywhere in the archive, but because it hasn't been read into the map yet (Section 3.3). This is the exact trigger for on-demand reading: the system notes which pin the trail went cold at, searches the untouched parts of the archive for documents likely to mention it, extracts whatever fact is there, adds it to the map, and re-runs the same instruction — now able to complete the walk. This loop is what lets the system stay lazy about reading the bulk of the archive while still being able to answer a question that needs something buried in a letter nobody's read yet.

### 4.4 Step 4 — When the trail forks, let the question's own wording break the tie

Sometimes a starting pin has more than one matching string leaving it. For example, the Iron-Ring Cartel is recorded as the victor of *three* separate conflicts. If the question asks *"which accord did they win,"* the word **"accord"** itself is the tiebreaker — only one of those three conflicts is actually named an "Accord." The system treats the question's own phrasing as a filter over the candidate answers, the same instinct a human researcher uses without even noticing they're doing it.

### 4.5 Step 5 — Only now, hand it to the AI to write the sentence

By the time we reach this step, the *reasoning is already done* — the chain of facts, complete with which document each fact came from, has already been assembled correctly by walking the map. The AI's only remaining job is to turn that already-verified chain into a normal, readable sentence, and to cite where each link in the chain came from. This ordering is the single most important design decision in the whole system: **the AI is never asked to do the multi-hop reasoning itself** — it is only asked to describe a chain of reasoning that a deterministic process has already verified. That is what prevents the single most common failure mode of AI-only answer systems: quietly dropping one link in the chain and answering confidently anyway.

---

## 5. A worked example, traced through the real archive

**Question:** *"Which accord was ultimately won by the faction of which Ederon Fellgard is a member?"*

1. **Find the starting pin.** The wiki page for Ederon Fellgard states: *"Ederon Fellgard... is a member of \[\[The Iron-Ring Cartel]]."* Starting pin: **Ederon Fellgard**. First hop, label "member of": **The Iron-Ring Cartel**.
2. **Follow the next string.** The Iron-Ring Cartel's own page lists: *"Victor of: \[\[The Winter Reckoning]]; \[\[The Leaden Accord]]."* That's two candidates already — and cross-checking the war pages themselves turns up a third: the Purge of Blackport's own article independently states *"The Iron-Ring Cartel emerged as the victor,"* even though the Cartel's own summary page doesn't repeat that credit. (This is exactly the kind of gap Step 3.5 is built for — the event's own record is treated as the authority on who won it, not just whichever faction page happens to mention it.)
3. **Break the tie using the question's own words.** Three candidates: *The Winter Reckoning*, *The Leaden Accord*, *The Purge of Blackport*. Only one contains the word the question asked for — **"accord."**
4. **Answer:** *The Leaden Accord* — with the full chain (Ederon Fellgard → member of → Iron-Ring Cartel → victor of → The Leaden Accord) and the exact source file for every link shown as supporting citations.

No single page in the archive contains that sentence. The system built it by walking two connected facts that live in two different documents — precisely the capability a passage-fetching search tool does not have.

**What would happen if the map didn't have it yet:** every fact used above happens to already sit in the wiki. If instead the only place the Cartel's link to one of those wars had ever been written down was a quartermaster's ledger or an interrogation transcript, the "victor of" instruction would come back short. That's the Section 4.3 trigger: the system would search the ephemera and codex documents for mentions of the Iron-Ring Cartel, have the AI reading assistant check them for a "victor of"-style statement, pin whatever it finds onto the map, and only then re-run the instruction to reach the same answer. The person asking never sees the difference between the two cases — they get an answer either way, with its source cited.

---

## 6. System diagrams

### 6.1 Building the map (Indexing) — eager for the wiki, lazy for everything else

```mermaid
graph TD
    A[Wiki pages<br/>already have fact-tables] --> B[Read tables directly<br/>no guessing needed]
    B --> F[Merge nicknames & aliases<br/>onto one identity]
    F --> G[Tag every fact with its<br/>source and trust level]
    G --> H[Pre-draw common<br/>fact-chain shortcuts]
    H --> I[(The Knowledge Map<br/>a real graph database)]

    C[Novels, codexes, letters,<br/>scanned transcripts<br/>— left unread for now] -.->|only when Phase 2<br/>hits a gap, Section 4.3| D[Scan images into text<br/>where needed - OCR]
    D --> E[AI reading assistant<br/>fills in just the missing fact]
    E --> F
```

### 6.2 Answering a question (Inference)

```mermaid
sequenceDiagram
    participant Person as Person asking
    participant System as Knowledge Engine
    participant DB as Graph Database (the Map)
    participant Archive as Unread Archive
    participant AI as AI writer

    Person->>System: "Which accord did Ederon Fellgard's faction win?"
    System->>DB: Connect-the-dots query starting at "Ederon Fellgard"
    DB-->>System: member of -> Iron-Ring Cartel
    System->>DB: Follow "victor of" from Iron-Ring Cartel
    alt Fact already on the map
        DB-->>System: Winter Reckoning, Leaden Accord, Purge of Blackport
    else Fact missing from the map (Section 4.3)
        System->>Archive: Search unread documents for Iron-Ring Cartel + "victor"
        Archive-->>System: Found in a source document
        System->>DB: Add this fact to the map, permanently
        DB-->>System: Winter Reckoning, Leaden Accord, Purge of Blackport
    end
    System->>System: Question says "accord" -> keep only Leaden Accord
    System->>AI: Write up this verified chain, with sources
    AI-->>Person: "The Leaden Accord — because Ederon Fellgard belongs to the Iron-Ring Cartel, who are recorded as its victor."
```

---

## 7. Other ways to build this, and why this design was chosen over them

| Approach | The idea in plain terms | Why it's not the primary design here |
|---|---|---|
| **Fetch-a-few-pages search** (plain search/RAG) | Find the handful of pages that sound most relevant, hand them to the AI | This is the exact approach the track description warns against — it has no way to *chain* facts across pages that never mention each other. |
| **Let the AI re-search on its own, back and forth** (agentic search) | AI reads a page, notices a name, searches for that name, repeats | Works without building anything ahead of time, but each individual search step can miss the one sentence that names the next link — no guarantee the full chain gets found. Since the wiki already hands us the links for free, building the map is strictly safer. |
| **Treat the archive like "if this breaks, that breaks" wiring** (cause-and-effect simulation) | Model the archive as a chain of triggers and consequences, like a fault diagram for machinery | Fits questions about *equipment failing and knock-on effects* — but this archive's questions are about *who is related to what* (membership, victory, ownership), not cascading failures. Using this approach here would mean force-fitting facts that aren't actually cause-and-effect into a cause-and-effect shape. |
| **Compress everything into a giant "compiled" lookup table** (compiler-style execution) | Treat the archive like source code, compiling it down to a highly compressed, ultra-fast lookup structure | The underlying idea — facts as connected triples, searched by walking connections — is the *same* map-and-walk idea used here. The "compilation" part is really just a performance trick (useful only once the archive is enormous) bolted onto that same idea, not a different way of solving the problem. We keep the useful pieces of it (pre-drawing common shortcuts, Step 3.6) without taking on the extra complexity of building a whole compiler for a few thousand documents. |
| **Summarize the whole archive into themes** (thematic/"big picture" summarization) | Group related pages into clusters and write a summary of each cluster | Good for broad questions like *"what are the major factions and their rivalries?"* — not suited to precise chain-following questions like *"which war did X's faction win,"* which need an exact, citable path, not a paraphrase. |
| **Write our own custom "follow the connections" search code** | Hand-roll the logic that walks pin to pin, decides which string to follow, and avoids looping forever | This exact problem — walk a board of pins and labeled strings, handle forks and loops safely — is already solved by graph databases and their query languages (Section 4.2). Writing bespoke search code would mean re-solving, and re-testing, something that already exists and is already reliable. We use the existing tool and save the custom engineering for the one part that *is* genuinely new here: translating a question into the instruction. |
| **Skip the map, dump the whole archive into one giant AI prompt** (long-context stuffing) | Rely on a model with a very large reading window to read everything at once and answer directly, no map required | Tempting since it needs no build step at all, but this is precisely where today's models are weakest: research on long-context reading consistently shows facts buried far apart in a huge block of text get connected unreliably ("lost in the middle"), which is the *exact* failure this whole design exists to avoid. It's also slow and costly to re-read the whole archive on every single question. |

---

## 8. Key components

| Component | What it does, in plain terms | Suggested technology |
|---|---|---|
| **The Knowledge Map** | Stores every pin (entity) and every piece of string (fact), with its source and trust level | Graph database (e.g. Neo4j) or an in-memory graph for a corpus this size |
| **Table Reader** | Reads wiki fact-tables directly into the map, no AI needed | Simple text/markdown parsing |
| **Reading Assistant** | Reads prose documents (novels, codexes, letters) and fills out the same kind of fact-table | LLM-based extraction |
| **Scan Reader** | Turns scanned document images into text before the Reading Assistant can work on them | OCR |
| **Name Matcher** | Notices when two different names refer to the same person/place/faction and merges them | AI-assisted alias resolution |
| **Trust Ranker** | Tags every fact with which "shelf" it came from, and arbitrates disagreements | Rule-based tiering by document type |
| **Map Walker** | Given a question translated into a "connect the dots" instruction, finds every matching path through the map | A real graph database with a declarative query language (e.g. Neo4j + Cypher) — the AI only writes the instruction, the database does the walking |
| **Gap Filler** | Notices when the map is missing a fact mid-query, triggers an on-demand read of the wider archive to find it, and adds the result to the map permanently | Same Reading Assistant as above, invoked on demand instead of upfront |
| **Answer Writer** | Turns an already-verified chain of facts into a normal, cited sentence | LLM, used only for phrasing — never for the reasoning itself |

---

## 9. Handling messy reality

- **A trail that leads nowhere:** if the walk reaches a pin with no further useful connections, it backs up to the last useful pin and tries a different string, rather than simply giving up.
- **A fact that exists somewhere in the archive but isn't on the map yet:** this is not treated as a dead end — it's the trigger described in Section 4.3: go read the specific documents likely to have it, add the fact once found, and continue. This is different from a true dead end (above), where the archive itself simply never records an answer.
- **Two pins that are secretly the same thing:** solved by the Name Matcher (Section 3.4) before the map is even finalized.
- **Two documents that disagree:** solved by the Trust Ranker (Section 3.5) — prefer the higher shelf, but don't hide the disagreement.
- **A question with more than one possible answer:** solved by letting the question's own wording act as a filter over the candidates (Section 4.4), as shown in the worked example.
- **An endless loop** (A connects to B, which connects back to A): the walker keeps a list of pins it has already visited and refuses to revisit one, the same way you wouldn't want a GPS route that sends you in circles.

---

## 10. Glossary (for non-technical readers)

- **Knowledge graph / "the map":** a structured web of facts, where things (people, places, factions) are pins and relationships between them are labeled strings connecting the pins.
- **Node:** one pin on the map — a single person, place, faction, war, or artifact.
- **Edge:** one piece of string on the map — a labeled relationship between two pins (e.g. "member of").
- **Triple:** the technical name for one fact in subject–relationship–object form, e.g. *(Ederon Fellgard, member of, Iron-Ring Cartel)*.
- **Multi-hop:** needing to follow more than one string to get from the question to the answer — the defining trait of the questions this system is built for.
- **Entity linking / alias resolution:** recognizing that two different names refer to the same underlying pin, and merging them.
- **OCR (Optical Character Recognition):** software that reads the text out of a scanned image, the same technology used to scan receipts or business cards.
- **Source tier / trust ranking:** a ranking of how much to trust a document type when two documents disagree (official record > curated wiki > narrative > personal/unreliable account).
- **Provenance:** a record of exactly which document (and where in it) a fact came from, kept alongside every fact so answers can always be traced back to their source.
- **Graph database:** software built specifically to store a map of connected facts and answer "follow these connections" instructions quickly and safely — the technology used to hold "the map" in this design, rather than a general-purpose file store.
- **Declarative query:** an instruction that says *what* connections to follow (e.g. "start here, follow 'member of', then follow 'victor of'") and leaves the database to work out *how* to do it efficiently — the graph-database equivalent of Cypher or SPARQL, if those names come up.
- **Lazy vs. eager:** two ways to build the map. *Eager* means reading a document and extracting its facts immediately, before anyone's asked a question. *Lazy* means leaving a document unread until a question's trail actually needs something in it. This system reads the wiki eagerly (cheap and reliable) and the rest of the archive lazily (expensive and error-prone to process in bulk, so only done where it's actually needed).
