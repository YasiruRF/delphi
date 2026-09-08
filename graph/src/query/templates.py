"""Hard-coded, high-precision question templates - tier 1 of the router.

Ported from Mithil's ("Ashen Era Archive Assistant") `src/query/route.py`
(comparison dossier "Two Routers, One Corpus" ss1): Delphi's own 7 scoreable
dev questions (`eval/answer_key.json`) reduce to three recurring two-hop
shapes once ternary/reverse-lookup fields are set aside:

| Template               | Chain                          | Covers                          |
|-------------------------|--------------------------------|----------------------------------|
| `lair_dominion`          | `lair_in -> ruled_by`           | 1b_013                          |
| `relic_custody`          | `wields -> housed_in`           | 1b_003                          |
| `victory_membership`     | `member_of <-> victor_of`       | 1b_005, 1b_006, 1b_007, 1b_009, |
|                          | (direction by resolved entity's | 1b_022                          |
|                          | type: a character starts       |                                  |
|                          | `member_of`; a conflict starts  |                                  |
|                          | `victor_of`)                    |                                  |

A fourth Mithil template (a fixed two-entity "connection" shape,
`victor_of -> member_of` with the goal named directly in the question)
needs no port here - `router.py`'s existing `len(mentions) >= 2` branch
already covers it generically for any two named entities, not just a
conflict plus a goal.

Measured reason this tier exists at all: Mithil ran Delphi's actual cue-
based router (what is now this project's tier-2 fallback,
`router.py`'s cue-matching body) against a 55-question blind set neither
team had seen while building either router. It routed 61% of the time but
was right only 40% of the time it fired - its dominant failure was
stopping one hop short and confidently citing the intermediate node. A
template that fires is precise (Mithil measured 91%) precisely because it
is narrow; running templates first and falling back to cue-matching only
on a miss is the single highest-leverage structural change that
measurement supports.

WHY THIS DOES NOT REIMPLEMENT CANDIDATE SELECTION
--------------------------------------------------
Each template names an exact, ordered relation chain, so
`graph/src/query/traverse.py::walk_relations` - built for exactly this
("follow one specific relation per hop"), but unused before this module -
does the walk. Ambiguity from a multi-valued cell (the Iron-Ring Cartel's
own several `victor_of` edges) is resolved by `cue_support.finalize`, the
same tail the cue-based fallback tier uses, so a same-tier conflict or a
tie-break can never behave differently depending on which tier found the
chain.
"""

from __future__ import annotations

from graph.src.entity_resolution.disambiguate import find_entity_mentions
from graph.src.graph_store.build import RelationMap
from graph.src.graph_store.schema import Graph
from graph.src.query.cue_support import RouterResult, finalize, unconsumed_relations
from graph.src.query.traverse import walk_relations


def _lair_trigger(lower: str) -> bool:
    return "lair" in lower and any(w in lower for w in ("dominion", "rule", "whose"))


def _relic_trigger(lower: str) -> bool:
    has_relic = any(w in lower for w in ("relic", "wields", "wielded", "borne by", "borne"))
    has_place = any(w in lower for w in ("journey", "examine", "redoubt", "housed"))
    return has_relic and has_place


def _victory_membership_trigger(lower: str) -> bool:
    has_group = any(w in lower for w in ("member", "faction", "organization", "organisation"))
    has_victory = any(w in lower for w in ("won", "win", "victor"))
    return has_group and has_victory


def _chain_for(lower: str, graph: Graph, start_key: str) -> tuple[str, ...] | None:
    if _lair_trigger(lower):
        return ("lair_in", "ruled_by")
    if _relic_trigger(lower):
        return ("wields", "housed_in")
    if _victory_membership_trigger(lower):
        node = graph.nodes.get(start_key)
        if node is not None and node.entity_type == "conflict":
            return ("victor_of", "member_of")
        return ("member_of", "victor_of")
    return None


def route_by_template(
    graph: Graph,
    question: str,
    *,
    corpus_root,
    relation_map: RelationMap,
) -> RouterResult | None:
    """Try the three hard templates, in priority order.

    Returns `None` when no template's trigger phrase fired, when a firing
    template found no resolvable start entity, or when a firing template's
    chain does not cover a relation the question names uniquely (F-031,
    checked *before* walking so a doomed template never spends a traversal)
    - in every case the caller (`router.py::route_question`) falls through
    to the cue-based fallback tier rather than guessing.
    """
    lower = question.lower()
    mentions = find_entity_mentions(graph, question)
    if not mentions:
        return None
    start = mentions[0]

    chain = _chain_for(lower, graph, start.key)
    if chain is None:
        return None

    if unconsumed_relations(question, chain, relation_map):
        return None

    paths = walk_relations(graph, start.key, list(chain))
    if not paths:
        return None

    return finalize(
        graph, corpus_root, question, relation_map, start,
        touched_paths=paths, candidates=paths, cued=chain,
    )
