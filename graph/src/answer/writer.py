"""Turn an already-verified fact chain into a cited sentence.

Per Architecture.md SS4.5: by the time this runs, the reasoning is done.
`route_question` has already found the chain, excluded any same-tier denial,
and broken any tie using the question's own words. This module's only job is
phrasing, and the prompt says so explicitly - it is handed the verified
chain and forbidden from adding a fact that is not in it.

BACKEND: OPENROUTER, WITH A DETERMINISTIC FALLBACK
-----------------------------------------------------
Phrasing runs through `shared/clients/openrouter.py` (project decision,
2026-08-31) - Gemini stays the OCR client and is not used here. Free-tier
models are rate-limited the same as Gemini's, and this machine may have no
`OPENROUTER_API_KEY` at all (true of the dev environment this was built in),
so a missing key or an exhausted rotation falls back to a plain templated
sentence built from the same verified chain - not a guess, the literal
data, just without AI phrasing. `AnswerResult.phrasing` records which path
ran ("model" | "template" | "none") so the UI can show it; this is the same
provenance discipline the rest of the system applies to every fact.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from graph.src.graph_store.schema import Edge, Graph
from graph.src.query.router import RouterResult
from graph.src.query.traverse import Path
from graph.src.trust.conflicts import RelationalConflict

_LOGGER = logging.getLogger(__name__)

_STATUS_MESSAGE = {
    "not_found": (
        "The graph does not connect these entities within {max_hops} hops, or "
        "every candidate route was excluded as a denied claim. Not found, not guessed."
    ),
    "unresolved_entity": "This question does not name an entity the graph recognises.",
    "unresolved_relation": (
        "An entity was recognised, but this question does not name a relation "
        "the graph recognises."
    ),
}


@dataclass(frozen=True)
class AnswerResult:
    status: str
    text: str
    #: "model" | "template" | "none" - "none" for the not-found/unresolved cases,
    #: where nothing is phrased because nothing was found to phrase.
    phrasing: str
    model: str | None
    hops: tuple[dict, ...]
    conflicts: tuple[dict, ...]


def _hop_dict(edge: Edge, source_name: str, target_name: str) -> dict:
    return {
        "from": source_name,
        "relation": edge.relation,
        "to": target_name,
        "document": edge.document,
        "field": edge.field_name,
        "row": edge.row,
        "raw": edge.raw,
        "tier": edge.tier,
        "assertion": edge.assertion,
    }


def _path_hops(path: Path, names: dict[str, str]) -> list[dict]:
    current = path.start
    hops = []
    for edge in path.edges:
        nxt = edge.target if edge.source == current else edge.source
        hops.append(_hop_dict(edge, names.get(current, current), names.get(nxt, nxt)))
        current = nxt
    return hops


def _conflict_dict(conflict: RelationalConflict, names: dict[str, str]) -> dict:
    return {
        "entity": names.get(conflict.entity, conflict.entity),
        "relation": conflict.relation,
        "excluded_target": names.get(conflict.excluded_target, conflict.excluded_target),
        "status": conflict.status,
        "denial_sentence": conflict.denial_sentence,
        "home_document": conflict.home_document,
    }


def _template_sentence(path: Path, names: dict[str, str]) -> str:
    hops = _path_hops(path, names)
    if not hops:
        return names.get(path.start, path.start)
    chain = " -> ".join([hops[0]["from"]] + [h["to"] for h in hops])
    docs = ", ".join(dict.fromkeys(h["document"] for h in hops))
    return f"{hops[-1]['to']} - chain: {chain}. Sources: {docs}."


def _profile_template(paths: tuple[Path, ...], names: dict[str, str]) -> str:
    """Flat fact listing for the template fallback - a profile has no
    single "answer" node the way a resolved chain does, so `_template_sentence`'s
    "chain -> answer" framing does not apply; each edge is its own fact."""
    subject = names.get(paths[0].start, paths[0].start) if paths else ""
    facts = []
    for path in paths:
        for hop in _path_hops(path, names):
            facts.append(f"{hop['relation']}: {hop['to']} ({hop['document']})")
    return f"{subject} - known facts: " + "; ".join(dict.fromkeys(facts)) + "."


_PHRASING_INSTRUCTIONS = (
    "You are phrasing an already-verified answer. Do not add any fact not "
    "given below, do not resolve anything not already resolved here, and "
    "cite the source document for every hop. Write one or two plain "
    "sentences, citing sources inline."
)

_PROFILE_INSTRUCTIONS = (
    "You are answering a question about one entity using a verified profile "
    "of everything the graph knows about it - not a single pre-resolved chain. "
    "Read the facts below, pick out whichever ones actually answer the "
    "question (you do not need to mention every fact if only some are "
    "relevant), and write one or two plain sentences citing sources inline. "
    "Do not add any fact not given below, and do not invent a connection "
    "between two facts that is not itself one of the facts listed."
)


def _prompt(
    question: str,
    paths: tuple[Path, ...],
    names: dict[str, str],
    conflicts: tuple[RelationalConflict, ...],
    *,
    profile: bool = False,
) -> str:
    instructions = _PROFILE_INSTRUCTIONS if profile else _PHRASING_INSTRUCTIONS
    label = "Known facts:" if profile else "Verified chain(s):"
    lines = [instructions, "", f"Question: {question}", "", label]
    for path in paths:
        for hop in _path_hops(path, names):
            lines.append(
                f"- {hop['from']} --[{hop['relation']}]--> {hop['to']} "
                f"(source: {hop['document']}, field '{hop['field']}')"
            )
    if conflicts:
        lines.append("")
        lines.append("Conflicts to state plainly - do not silently pick a side:")
        for conflict in conflicts:
            entity = names.get(conflict.entity, conflict.entity)
            target = names.get(conflict.excluded_target, conflict.excluded_target)
            note = f': "{conflict.denial_sentence}"' if conflict.denial_sentence else ""
            lines.append(f"- {entity}'s own page {conflict.status} {conflict.relation} to {target}{note}")
    return "\n".join(lines)


def write_answer(
    result: RouterResult,
    question: str,
    graph: Graph,
    *,
    pool: object | None = None,
) -> AnswerResult:
    """Phrase a `RouterResult` into a cited answer.

    Args:
        pool: Injected `OpenRouterPool`-shaped client for tests. Built fresh
            when omitted, which requires `OPENROUTER_API_KEY`.
    """
    names = {key: node.name for key, node in graph.nodes.items()}

    if result.status == "ambiguous_entity":
        # A local, deterministic near-miss (graph/src/entity_resolution/
        # near_miss.py) - reported with its similarity score, never picked
        # automatically (ADR-011's rule applied here too), and phrased
        # without a model since there is no verified chain to guard a
        # prompt around.
        _LOGGER.info(
            "Router found a near-miss entity, not an exact match - "
            "phrasing the suggestion deterministically, no model call"
        )
        suggestions = ", ".join(
            f"{c.name} ({c.similarity:.3f})" for c in result.candidates
        )
        text = (
            f"That name is not in the archive. Closest match"
            f"{'es' if len(result.candidates) != 1 else ''}: {suggestions}. "
            "Resolution is exact-match only and never picks a winner - "
            "retry with the exact name."
        )
        return AnswerResult(result.status, text, "none", None, (), ())

    if result.status in _STATUS_MESSAGE:
        _LOGGER.info(
            "Router status %r has no chain to phrase - nothing to send to a model",
            result.status,
        )
        text = _STATUS_MESSAGE[result.status].format(max_hops=3)
        conflicts = tuple(_conflict_dict(c, names) for c in result.conflicts)
        return AnswerResult(result.status, text, "none", None, (), conflicts)

    hops = tuple(hop for path in result.paths for hop in _path_hops(path, names))
    conflicts = tuple(_conflict_dict(c, names) for c in result.conflicts)
    is_profile = result.status == "profile"

    try:
        if pool is None:
            from shared.clients.openrouter import OpenRouterPool

            pool = OpenRouterPool()
        prompt = _prompt(question, result.paths, names, result.conflicts, profile=is_profile)
        _LOGGER.info(
            "Verified chain assembled (%d hop(s), %d conflict(s)) - phrasing via OpenRouter",
            len(hops),
            len(conflicts),
        )
        text, model = pool.generate([prompt], description="answer phrasing")
        _LOGGER.info("Answer phrased by model %s", model)
        phrasing = "model"
    except RuntimeError as error:
        _LOGGER.info(
            "OpenRouter unavailable (%s) - falling back to the deterministic "
            "template built from the same verified chain",
            error,
        )
        if is_profile:
            text = _profile_template(result.paths, names)
        else:
            sentences = [_template_sentence(p, names) for p in result.paths]
            text = " | ".join(dict.fromkeys(sentences))
            if result.status == "any_of":
                text = "Multiple valid answers found. " + text
        phrasing = "template"
        model = None

    return AnswerResult(result.status, text, phrasing, model, hops, conflicts)
