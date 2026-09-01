"""`Fact` -> `Edge`, so `extraction/`'s output becomes real graph edges.

Owned by the graph team - this is the graph-side half of the `data/facts/`
handoff `shared/fact_schema.md` describes. Resolution reuses the exact
same `canonical_key` space `build_graph()` already builds the wiki graph
against (ADR-011: exact match only, never a guess) - a `Fact` naming
something outside that keyspace produces no edge, not a fabricated node.
"""

from __future__ import annotations

import logging

from graph.src.graph_store.schema import Edge
from graph.src.wiki_parser.entities import canonical_key
from shared.fact_schema import Fact

_LOGGER = logging.getLogger(__name__)


def fact_to_edge(fact: Fact, known_names: dict[str, str]) -> Edge | None:
    """One `Fact` -> one `Edge`, or `None` if it cannot become one.

    Args:
        fact: A `Fact` read from `data/facts/*.jsonl`.
        known_names: canonical_key -> display name, the graph's *own*
            keyspace (every node already built, wiki and edge-only alike) -
            not a second, extraction-side notion of what exists.

    Returns:
        `None` in two cases, both logged rather than silently swallowed:
        the fact's object is a literal, not an entity (no attribute slot
        exists on `Node` yet - see docs/decisions.md ADR-026, an explicitly
        deferred follow-up, not an oversight); or either side does not
        resolve against `known_names` (the fact names something the graph
        does not otherwise know about - never fabricate a node for it).
    """
    if fact.object_type == "literal":
        _LOGGER.info(
            "Skipping literal-object fact (%s -[%s]-> %s): no attribute "
            "slot on Node yet (ADR-026)",
            fact.subject, fact.relation, fact.object,
        )
        return None

    subject_key = canonical_key(fact.subject)
    object_key = canonical_key(fact.object)
    if subject_key not in known_names or object_key not in known_names:
        _LOGGER.info(
            "Skipping fact (%s -[%s]-> %s) from %s: subject or object is "
            "not a known graph entity",
            fact.subject, fact.relation, fact.object, fact.source_file,
        )
        return None

    return Edge(
        source=subject_key,
        relation=fact.relation,
        target=object_key,
        document=fact.source_file,
        field_name=fact.field_name or fact.extracted_by,
        row=fact.row if fact.row is not None else 0,
        raw=fact.source_excerpt or fact.object,
        template=fact.template or fact.extracted_by,
        tier=fact.source_tier,
        assertion=fact.assertion,
        extraction=fact.extracted_by,
        year=fact.year,
        year_kind=fact.year_kind,
        qualifier=fact.qualifier,
    )
