"""The Trust Ranker's second branch: relational conflicts tier cannot resolve.

`authority.py` handles the case ADR-005 was written for - two *different*
tiers disagree, and the higher one wins. Measured against the real corpus
(docs/decisions.md ADR-013), tier alone resolves every one of the archive's
seven *dated-attribute* conflicts, and the codex announces itself in all
seven - see `extraction/src/extractor/claims.py`.

It does not resolve everything. `wiki/the_purge_of_blackport.md` (tier 2)
names the Iron-Ring Cartel as victor; `wiki/the_iron_ring_cartel.md` (also
tier 2) keeps a victor list, puts two other conflicts on it, leaves this one
off, and says in prose: "This record establishes participation without
assigning the Cartel the status of victor." Same tier, both wiki. Authority
ranks by collection (ADR-005) and cannot separate two pages from the same
collection, by construction. This is docs/decisions.md's ADR-013 CORRECTION,
and it is a *relational* conflict, not a dated-attribute one.

WHY THIS READS `inferred_inverse` EDGES, SPECIFICALLY
-------------------------------------------------------
`the_purge_of_blackport.md`'s own `Victor` row produces an edge whose
*source* is the Cartel and whose document is the Purge's page
(`graph/src/graph_store/build.py` infers the reverse direction so the graph
is queryable from the faction's side too - see `Edge.inferred_inverse`).
`the_iron_ring_cartel.md`'s own `Victor of` row produces a *second*,
independent edge with the same source and relation, document the Cartel's
own page, target a different conflict. Both edges have `source=iron_ring_cartel,
relation=victor_of` - they disagree on `target`, not on `source`. So the
check below groups an entity's outgoing edges of a relation by *which
document produced them* - the entity's own page vs. an edge inferred from
someone else's page - rather than comparing two entities' edge lists
directly.

THE CHECK, AND WHY IT IS NOT "faction page is silent -> conflict"
------------------------------------------------------------------
docs/failures.md F-014 measured an earlier version of this test failing: "is
the conflict in the faction's belligerent list and absent from its victor
list" cannot distinguish a page that never claims victories (The Silent
Choir - no victor row at all, prose says outcomes are not detailed) from a
page that claims victories and excludes one (the Cartel - has a victor list,
leaves this entry off, and comments on the exclusion). The first is
silence; the second is denial. Under F-014/ADR-015, silence is not denial,
and mislabelling it would have flagged `1b_005`/`1b_022` as conflicts they
are not.

The corrected test, implemented here:

  1. A relation is only checked where the corpus is known to record it from
     both ends (CLAUDE.md/AGENT.md corpus fact 3 - a conflict page names its
     victor, and a faction page separately lists what it has won).
  2. For an entity E with a home page, split E's outgoing edges of that
     relation into "from E's own page" and "inferred from elsewhere".
  3. If E's own page has **zero** edges of this relation, E is silent - not
     a conflict, regardless of what the other page says.
  4. If E's own page has edges and an inferred edge's target is not among
     them, that is a structural exclusion, reported as `excluded`.
  5. Only same-tier exclusions are reported - a different-tier exclusion is
     ordinary authority resolution (`authority.py`'s job), not this.
  6. `excluded` is upgraded to a confirmed `denies` only when E's own page
     text contains a sentence naming the excluded entity, or the sentence
     immediately after one that does, with a negation construction
     (`shared/text.is_negated`). The one-sentence lookahead exists because
     the measured real case is anaphoric across a sentence boundary: "The
     Cartel was also a belligerent in The Purge of Blackport. This record
     establishes participation without assigning the Cartel the status of
     victor." - the name and the negation are in adjacent sentences. This is
     a bounded, adjacency-only allowance, not a character-count proximity
     window (docs/failures.md F-007 measured why an unbounded window
     manufactures false conflicts); a real denial not found this way is
     still reported as `excluded` rather than guessed at.

This generalises the one measured case (`1b_009`) to any relation flagged
bidirectional, without inventing resolution machinery for conflict shapes
that have not been measured. This module is the *detector*; per
Architecture.md's rule that trust conflicts are surfaced, not silently
resolved, it never picks a winner - `excluded` and `denies` are both
reported to the answer layer, never collapsed into a single value.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from graph.src.graph_store.schema import Edge, Graph
from shared.text import is_negated, sentences

#: Relations the corpus is measured to record from both endpoints. Extend
#: this only alongside a corpus measurement (eval/probes/corpus_shape.py) -
#: adding a relation here with no supporting measurement repeats F-007's
#: mistake of asserting a corpus shape instead of checking it.
BIDIRECTIONAL_RELATIONS = frozenset({"victor_of"})

Status = str  # "excluded" | "denies"


@dataclass(frozen=True)
class RelationalConflict:
    """A same-tier disagreement about whether `entity` stands in `relation`
    to `excluded_target`."""

    relation: str
    entity: str
    excluded_target: str
    asserting_edge: Edge  # the edge (inferred from elsewhere) making the claim
    home_document: str  # entity's own page, which excludes/denies the claim
    tier: int
    status: Status
    denial_sentence: str | None = None


def _read_document(corpus_root: Path, document: str) -> str | None:
    """Best-effort read of a canonical document's raw text.

    Returns None when the file cannot be read (e.g. a .docx/.pdf pair
    collapsed to one canonical id whose text_source is not this path) -
    callers treat that as "cannot confirm", downgrading to `excluded` rather
    than raising over one unreadable file.
    """
    candidate = corpus_root / document
    if candidate.suffix == ".md" and candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return None


def _confirms_denial(text: str, mentioned_name: str) -> str | None:
    """Return the negated sentence if one names `mentioned_name` (directly,
    or via the immediately following sentence - see module docstring §6),
    else None.
    """
    needle = mentioned_name.lower()
    all_sentences = sentences(text)
    for i, sentence in enumerate(all_sentences):
        if needle not in sentence:
            continue
        if is_negated(sentence):
            return sentence
        if i + 1 < len(all_sentences) and is_negated(all_sentences[i + 1]):
            return all_sentences[i + 1]
    return None


def find_relational_conflicts(
    graph: Graph,
    corpus_root: Path | None = None,
    relations: frozenset[str] = BIDIRECTIONAL_RELATIONS,
) -> list[RelationalConflict]:
    """Scan the graph for same-tier relational conflicts authority cannot resolve.

    `corpus_root` enables prose confirmation (step 6 above); pass None for a
    structural-only pass, where every finding is reported as `excluded`.
    """
    findings: list[RelationalConflict] = []

    for relation in relations:
        for node in graph.page_backed:
            edges = [e for e in graph.out_edges(node.key, relation) if e.assertion == "asserts"]
            if not edges:
                continue

            own_edges = [e for e in edges if e.document == node.page]
            if not own_edges:
                continue  # entity's own page is silent on this relation - not a conflict

            own_targets = {e.target for e in own_edges}
            reference_tier = own_edges[0].tier

            for edge in edges:
                if edge.document == node.page or edge.target in own_targets:
                    continue
                if edge.tier != reference_tier:
                    continue  # a different-tier exclusion is authority.py's job

                status: Status = "excluded"
                denial_sentence: str | None = None
                if corpus_root is not None:
                    text = _read_document(corpus_root, node.page)
                    if text is not None:
                        target_name = graph.nodes[edge.target].name if edge.target in graph.nodes else edge.target.replace("_", " ")
                        denial_sentence = _confirms_denial(text, target_name.lower())
                        if denial_sentence is not None:
                            status = "denies"

                findings.append(
                    RelationalConflict(
                        relation=relation,
                        entity=node.key,
                        excluded_target=edge.target,
                        asserting_edge=edge,
                        home_document=node.page,
                        tier=reference_tier,
                        status=status,
                        denial_sentence=denial_sentence,
                    )
                )

    return findings
