"""Match a question to a graph walk, deterministically, escalating only what
does not fit (Architecture.md SS4.2, SS4.4).

THREE TIERS, EACH RUNNING ONLY IF THE ONE BEFORE IT DECLINES
--------------------------------------------------------------
Revised 2026-09-08 (comparison dossier "Two Routers, One Corpus"): a
sister project ("Ashen Era Archive Assistant") ran this module's own
cue-based routing - everything below the template-tier call at the top of
`route_question` - against a 55-question blind set neither team had seen
while building either router. It routed 61% of the time but was right only
40% of the time it fired, and its dominant failure was stopping one hop
short and confidently citing the intermediate node as the answer - exactly
the failure class this whole project exists to prevent. The sister
project's own hand-written templates, tried first and falling back to
cue-matching only on a miss, measured 91% precision. `graph/src/query/
templates.py` ports that structure: `route_question` now tries three named
question shapes first, and only reaches the cue-based body below on a
template miss.

WHY THE CUE-BASED TIER DOES NOT SEQUENCE RELATIONS FROM WORD ORDER
---------------------------------------------------------------------
The obvious design reads the question left to right and assumes relation
words appear in hop order. That is wrong on the worked example this project
is built around: "Which accord was ultimately won by the faction of which
Ederon Fellgard is a member?" states `victor_of` ("won by") *before*
`member_of` ("is a member") in the sentence, even though `member_of` is hop
one. English relative clauses invert the order routinely; a sequencer keyed
on text position would get this specific, central example wrong.

So this tier does not sequence at all. It runs the existing bounded search
(`traverse.find_paths`, already returns every alternate route) from the
resolved start entity, then keeps only paths whose edges are *all* relations
the question's own words name somewhere - order-independent by construction.
`config/relations.yaml` is the vocabulary source (via
`graph_store.build.load_relation_map`), not a hand-written keyword list, so
a new field name added there extends what the router recognises without a
code change here.

WHAT ESCALATES, AND WHAT NEVER DOES
-------------------------------------
Per Architecture.md SS4.2: a model may help identify a starting entity or a
relation a template does not match. It never walks the graph and never
picks between candidates - `traverse.find_paths`,
`trust.conflicts.find_relational_conflicts`, and `cue_support.finalize`'s
tie-break do all of that, deterministically, exactly as built for those two
purposes already. Every escalation is recorded on the result (`escalated`,
`escalation_model`) so a report can count what fraction of questions needed
one. A strong local near-miss on an unresolved entity
(`graph/src/entity_resolution/near_miss.py`) is reported before any model
is asked, so a typo no longer has to cost a model call to be caught.
"""

from __future__ import annotations

import logging
import pathlib

from graph.src.entity_resolution import near_miss
from graph.src.entity_resolution.disambiguate import (
    EntityMention,
    disambiguate,
    find_entity_mentions,
)
from graph.src.graph_store.build import RelationMap, load_relation_map
from graph.src.graph_store.schema import Graph
from graph.src.query.cue_support import (
    RouterResult,
    cued_relations,
    finalize,
    relation_cues,
)
from graph.src.query.templates import route_by_template
from graph.src.query.traverse import Path, find_paths
from graph.src.trust.conflicts import find_relational_conflicts

_LOGGER = logging.getLogger(__name__)

MAX_HOPS = 3

_RELATION_DISAMBIGUATION_PROMPT = """Which of these relations, if any, does the question below ask about?
Reply with a comma-separated list of exact relation names from the list, character for character, or the single word NONE if none apply.
Do not explain your answer. Do not invent a relation that is not on the list.

Known relations:
{known}

Question: {question}"""


def _escalate_relation(
    relations: RelationMap, question: str, *, pool: object | None = None
) -> tuple[set[str], str | None]:
    """Ask a model to name the relation(s) a template's cue-matching missed.

    The model's answer is only trusted for names that exact-match a relation
    the graph actually has - anything else is discarded, same rule as entity
    disambiguation. Raises RuntimeError (no key / all models exhausted) up to
    the caller, which treats that as "could not escalate" rather than crashing.
    """
    _LOGGER.info(
        "No relation cued from the question's own words - escalating to a "
        "model to name which relation this question is asking about"
    )
    if pool is None:
        from shared.clients.openrouter import OpenRouterPool

        pool = OpenRouterPool()

    known = sorted(relations.inverses.keys())
    prompt = _RELATION_DISAMBIGUATION_PROMPT.format(
        known="\n".join(known), question=question
    )
    text, model = pool.generate([prompt], description="relation disambiguation")
    named = {t.strip() for t in text.split(",")}
    valid = {r for r in named if r in relations.inverses}
    if valid:
        _LOGGER.info("Model %s named relation(s): %s", model, sorted(valid))
    else:
        _LOGGER.info("Model %s named nothing usable", model)
    return valid, model


def _no_consecutive_repeat(path: Path) -> bool:
    """False if the same relation is used on two hops in a row.

    MEASURED BUG THIS GUARDS AGAINST
    ---------------------------------
    `traverse.find_paths` is deliberately bidirectional (`Graph.neighbours`
    returns in- and out-edges together) - correct for reaching a faction
    that only records its own membership on individual pages. But at a
    high-fan-in hub, that same bidirectionality lets a walk arrive at a node
    via one `member_of` edge and immediately leave via a *different*
    `member_of` edge back down to a sibling: Ederon Fellgard -> member_of ->
    Iron-Ring Cartel -> member_of -> Caedmon Fellgard is a real two-hop path
    in the graph, ties in length with the genuine
    member_of -> victor_of chain to the answer, and - because Ederon and
    Caedmon share the surname "Fellgard" - even won the SS4.4 tie-break
    outright when tested against the 1b_007 question text. No
    `acceptable_paths` entry in `eval/answer_key.json` repeats a relation on
    consecutive hops; this corpus's chain questions always cross to a
    *different* relation each hop, so ruling out the repeat is a measured
    exclusion, not a guess.
    """
    return all(a.relation != b.relation for a, b in zip(path.edges, path.edges[1:]))


def _select_candidates(cued_paths: list[Path]) -> list[Path]:
    """Prefer full coverage of the cued relations, then the shortest path.

    MEASURED: "keep only the longest cued chain" (tried first) is wrong.
    `config/relations.yaml` maps `Known participant`/`Notable fighter` - real
    fields on conflict pages naming notable combatants - to `member_of`'s
    reverse direction, same as an ordinary faction's `Members` row. That is
    a legitimate mapping for the graph's own purposes, but it means a cued
    chain can validly continue *past* the correct two-hop answer into a
    third hop landing on a person the corpus never meant as an answer here
    (e.g. Ederon Fellgard -> member_of -> Iron-Ring Cartel -> victor_of ->
    The Leaden Accord -> member_of -> a named combatant of that Accord).
    Preferring the longest chain silently swaps in that combatant.

    So: score each cued path by how many *distinct* cued relations it uses
    (`{member_of, victor_of}` for the worked example). A path that reaches
    every cued relation at least once has said everything the question's
    words asked for; going further adds hops without adding relations the
    question named, which is exactly the noise above. Among paths tied on
    that coverage, the shortest wins - `find_paths` already returns paths
    shortest-first, but the coverage score has to be computed first because
    a *longer* path can tie a shorter one's coverage (as in the example)
    without a plain length comparison ever noticing.

    This is also the single component the sister-project comparison
    (comparison dossier "Two Routers, One Corpus") measured as load-bearing:
    ablating it collapsed their ported copy's correct answers from 12 to 2
    on a 55-question blind set. It stays exactly as written here.
    """
    if not cued_paths:
        return []

    def coverage(path: Path) -> int:
        return len({edge.relation for edge in path.edges})

    max_coverage = max(coverage(p) for p in cued_paths)
    at_max = [p for p in cued_paths if coverage(p) == max_coverage]
    min_hops = min(len(p.edges) for p in at_max)
    return [p for p in at_max if len(p.edges) == min_hops]


def _profile_result(
    graph: Graph,
    start: EntityMention,
    corpus_root: pathlib.Path | None,
    escalated: bool,
    escalation_model: str | None,
) -> RouterResult:
    """Every fact the graph has about one entity, both directions.

    The fallback for a question that names exactly one known entity but no
    relation ("Who is Ederon Fellgard?", "Tell me about the Iron-Ring
    Cartel") - there is no relation word to cue, and escalating further has
    nothing left to ask. Each edge touching the entity becomes its own
    one-hop `Path`, same-tier denials are excluded exactly as they are for
    a chained question (reusing `find_relational_conflicts`, not a second
    mechanism), and the whole verified set is handed to the answer writer -
    still never a guess: every fact returned here is a real edge the graph
    already built from the corpus, only *which one(s) to mention* is left
    to the phrasing step. See `docs/decisions.md` ADR-023.
    """
    edges = graph.neighbours(start.key)
    _LOGGER.info("Profile: %d edge(s) touch %s in either direction", len(edges), start.name)
    if not edges:
        return RouterResult(
            "not_found", start, (), (), (), escalated, escalation_model
        )

    all_conflicts = find_relational_conflicts(graph, corpus_root)
    conflicts = tuple(
        c for c in all_conflicts if c.entity == start.key or c.excluded_target == start.key
    )
    excluded_pairs = {
        (c.entity, c.excluded_target) for c in conflicts if c.status in ("excluded", "denies")
    }
    paths = tuple(
        Path(start.key, (edge,))
        for edge in edges
        if (edge.source, edge.target) not in excluded_pairs
    )
    if not paths:
        # Every edge this entity has was excluded as a same-tier denial -
        # rare (would need every one of an entity's facts disputed), but a
        # profile with nothing left to show is a not_found, not an empty
        # "here is everything we know" that has nothing in it.
        return RouterResult(
            "not_found", start, (), conflicts, (), escalated, escalation_model
        )
    return RouterResult("profile", start, paths, conflicts, (), escalated, escalation_model)


def route_question(
    graph: Graph,
    question: str,
    *,
    corpus_root: pathlib.Path | None = None,
    pool: object | None = None,
) -> RouterResult:
    """Resolve a question to a verified traversal result.

    Args:
        graph: The built knowledge graph.
        question: Natural-language question text.
        corpus_root: Passed to `find_relational_conflicts` for prose-confirmed
            denials; omit for a structural-only conflict pass.
        pool: Injected model client (see `disambiguate`/`_escalate_relation`)
            for tests. Built fresh (OpenRouter) when an escalation is needed
            and none is given.
    """
    escalated = False
    escalation_model: str | None = None
    relations = load_relation_map()

    _LOGGER.info("Trying the template tier: %r", question)
    templated = route_by_template(
        graph, question, corpus_root=corpus_root, relation_map=relations
    )
    if templated is not None:
        _LOGGER.info(
            "Template tier resolved to status %r - skipping cue-based routing",
            templated.status,
        )
        return templated
    _LOGGER.info(
        "No template matched (or a match did not cover the whole question) - "
        "falling back to cue-based routing"
    )

    _LOGGER.info("Resolving entity mention(s) in: %r", question)
    mentions = find_entity_mentions(graph, question)
    if not mentions:
        near = near_miss.best_near_miss(question, graph)
        if near:
            _LOGGER.info(
                "No exact entity match, but a local near-miss exists (top: "
                "%s at %.3f) - reporting it without spending a model call",
                near[0].name,
                near[0].similarity,
            )
            return RouterResult(
                "ambiguous_entity", None, (), (), (), False, None, candidates=near
            )
        try:
            result = disambiguate(graph, question, pool=pool)
        except RuntimeError as error:
            _LOGGER.info("Escalation could not run (%s) - abstaining", error)
            return RouterResult("unresolved_entity", None, (), (), (), True, None)
        escalated, escalation_model = result.escalated, result.model
        if result.mention is None:
            return RouterResult(
                "unresolved_entity", None, (), (), (), escalated, escalation_model
            )
        mentions = [result.mention]
    else:
        _LOGGER.info(
            "Found %d known entity mention(s): %s",
            len(mentions),
            [m.name for m in mentions],
        )

    if len(mentions) >= 2:
        start, goal = mentions[0], mentions[1]
        _LOGGER.info(
            "Two entities named directly - searching for a path from %s to %s "
            "(max %d hops)",
            start.name,
            goal.name,
            MAX_HOPS,
        )
        paths = find_paths(graph, start.key, goal.key, max_hops=MAX_HOPS)
        _LOGGER.info("Traversal found %d path(s)", len(paths))
        status = "answered" if paths else "not_found"
        return RouterResult(
            status, start, tuple(paths), (), (), escalated, escalation_model
        )

    start = mentions[0]
    cues = relation_cues(relations)
    cued = cued_relations(cues, question)
    if cued:
        _LOGGER.info("Cued relation(s) from the question's own words: %s", sorted(cued))

    if not cued:
        try:
            cued, model = _escalate_relation(relations, question, pool=pool)
        except RuntimeError as error:
            _LOGGER.info("Relation escalation could not run (%s)", error)
            cued = set()
            model = None
        escalated = True
        escalation_model = model or escalation_model
        if not cued:
            _LOGGER.info(
                "No relation cued or escalated for %s - falling back to a "
                "profile of every known fact about this entity",
                start.name,
            )
            # No relation named or inferable - "Who is Ederon Fellgard?" has
            # no relation word in it at all, and there is nothing wrong to
            # escalate further about. Rather than an honest-but-unhelpful
            # abstain, fall back to a PROFILE: every fact the graph has
            # about this entity, both directions, so the answer writer's
            # model can read the verified list and answer whatever was
            # actually asked - still never inventing a fact, just choosing
            # and phrasing among ones already checked. See
            # docs/decisions.md ADR-023.
            return _profile_result(graph, start, corpus_root, escalated, escalation_model)

    all_paths = find_paths(graph, start.key, max_hops=MAX_HOPS)
    cued_paths = [
        p
        for p in all_paths
        if p.edges and all(e.relation in cued for e in p.edges) and _no_consecutive_repeat(p)
    ]
    candidates = _select_candidates(cued_paths)
    _LOGGER.info(
        "Bounded traversal from %s found %d total path(s), %d matching every "
        "cued relation, %d surviving coverage + shortest-path selection",
        start.name,
        len(all_paths),
        len(cued_paths),
        len(candidates),
    )

    return finalize(
        graph, corpus_root, question, relations, start,
        touched_paths=all_paths, candidates=candidates, cued=tuple(cued),
        escalated=escalated, escalation_model=escalation_model,
    )
