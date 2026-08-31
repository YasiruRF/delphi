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
import re
from dataclasses import dataclass

from graph.src.graph_store.schema import Graph

_LOGGER = logging.getLogger(__name__)

_NON_ALNUM = re.compile(r"[^a-z0-9\s]+")


def question_tokens(text: str) -> list[str]:
    """Lowercase, punctuation-folded tokens. No stopword dropped here.

    MEASURED BUG THIS FUNCTION USED TO HAVE
    -----------------------------------------
    An earlier version dropped every "the" token, reasoning that
    ``shared.entities.canonical_key`` strips a *leading* "the_" from node
    keys, so the question should drop it too to keep the two comparable.
    That reasoning does not hold: ``canonical_key`` only strips a leading
    article, never one in the middle of a name - and several corpus names
    carry "the" as a title, not an article ("Cerys Sablewood **the** Ashen",
    "Ignatz Ashgrove **the** Oathless", "Corvus Hollowmere **the** Pale").
    Dropping every "the" turned "cerys sablewood the ashen" into "cerys
    sablewood ashen", which no longer matches the node's own key tokens
    ``["cerys", "sablewood", "the", "ashen"]`` - a real, live miss, found by
    asking the running system an unscripted question, not by a unit test.

    Dropping "the" was never actually necessary for a *leading* article
    either: `find_entity_mentions` searches for a node's key-token sequence
    as a contiguous run starting at *any* position in the question, so "the
    Iron-Ring Cartel" already matches key tokens `["iron", "ring", "cartel"]`
    starting one token in, with no stopword handling required. So the fix is
    to stop dropping anything, not to special-case which "the" is which.
    """
    folded = _NON_ALNUM.sub(" ", text.lower())
    return folded.split()


@dataclass(frozen=True)
class EntityMention:
    key: str
    name: str
    #: How many key-tokens matched - longer mentions are more specific.
    token_count: int


def find_entity_mentions(graph: Graph, question: str) -> list[EntityMention]:
    """Every known node whose key appears as a contiguous run in the question.

    On overlapping spans, the longer match wins - this is what stops a node
    whose name happens to be a substring of another's from being reported
    twice for the same words. Returns matches longest-first.
    """
    tokens = question_tokens(question)
    candidates: list[tuple[EntityMention, int, int]] = []  # (mention, start, end)

    for node in graph.nodes.values():
        key_tokens = node.key.split("_")
        n = len(key_tokens)
        if n == 0:
            continue
        for start in range(len(tokens) - n + 1):
            if tokens[start : start + n] == key_tokens:
                candidates.append(
                    (EntityMention(node.key, node.name, n), start, start + n)
                )

    candidates.sort(key=lambda c: (-c[0].token_count, c[1]))
    kept: list[tuple[EntityMention, int, int]] = []
    covered: set[int] = set()
    for mention, start, end in candidates:
        span = set(range(start, end))
        if span & covered:
            continue
        covered |= span
        kept.append((mention, start, end))

    seen: dict[str, EntityMention] = {}
    for mention, _, _ in kept:
        seen.setdefault(mention.key, mention)
    return sorted(seen.values(), key=lambda m: -m.token_count)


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
