"""Resolve entity mentions in a question against the graph's known names.

Exact match only (ADR-011): a node's key is already
``slugify + strip-leading-"the_"`` (``shared/entities.py``). Normalizing the
question the same way and looking for a node's key-token-sequence as a
contiguous run means an entity mention resolves if and only if the same name
would also have resolved as a wiki-link target during graph building - no
separate fuzzy step to drift from that rule.

A question naming nothing the graph knows escalates to a model, once,
counted - and the model's answer is only trusted if it exact-matches a known
name. A model that names something not on the list is treated the same as a
model that found nothing: an honest "cannot identify", never a guess dressed
up as a resolution (the same principle ``shared/entities.py`` states for
fuzzy matching applies here to the model's output).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from graph.src.graph_store.schema import Graph
from shared.entities import find_known_mentions
from shared.entities import tokenize as question_tokens

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class EntityMention:
    key: str
    name: str
    #: How many key-tokens matched - longer mentions are more specific.
    token_count: int


def find_entity_mentions(graph: Graph, question: str) -> list[EntityMention]:
    """Every known node whose key appears as a contiguous run in the question.

    Thin wrapper over `shared.entities.find_known_mentions` (moved there so
    `extraction/`'s relation-candidate prefilter resolves mentions against
    the exact same matcher, not a second copy - see that function's own
    docstring). Returns matches longest-first, as before.
    """
    keys = {node.key for node in graph.nodes.values()}
    return [
        EntityMention(key, graph.nodes[key].name, token_count)
        for key, token_count in find_known_mentions(question, keys)
    ]


@dataclass(frozen=True)
class DisambiguationResult:
    mention: EntityMention | None
    escalated: bool
    model: str | None = None


_DISAMBIGUATION_PROMPT = """Which of these known entity names, if any, does the question below refer to?
Reply with the exact name from the list, character for character, or the single word NONE if none apply.
Do not explain your answer. Do not invent a name that is not on the list.

Known names:
{known}

Question: {question}"""


def disambiguate(
    graph: Graph, question: str, *, pool: object | None = None
) -> DisambiguationResult:
    """Escalate to a model only when no entity resolved deterministically.

    Args:
        pool: A ``shared.clients.openrouter.OpenRouterPool``, injected so
            tests can pass a fake without a network call. Built fresh (which
            requires ``OPENROUTER_API_KEY``) when omitted.

    Raises:
        RuntimeError: If no pool is given and none can be built (no API key)
            or every model's quota is exhausted - callers that want a
            graceful "could not escalate" outcome should catch this.
    """
    _LOGGER.info(
        "No entity matched deterministically - escalating to a model to "
        "identify the entity this question is about"
    )
    if pool is None:
        from shared.clients.openrouter import OpenRouterPool

        pool = OpenRouterPool()

    known = sorted({node.name for node in graph.nodes.values()})
    prompt = _DISAMBIGUATION_PROMPT.format(known="\n".join(known), question=question)
    text, model = pool.generate([prompt], description="entity disambiguation")
    answer = text.strip()

    for node in graph.nodes.values():
        if node.name == answer:
            _LOGGER.info("Model %s named a known entity: %s", model, node.name)
            return DisambiguationResult(
                EntityMention(node.key, node.name, len(node.key.split("_"))),
                True,
                model,
            )
    _LOGGER.info(
        "Model %s answered %r, which matches no known entity - treating as unresolved",
        model,
        answer,
    )
    return DisambiguationResult(None, True, model)
