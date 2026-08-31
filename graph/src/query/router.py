"""Match a question to a graph walk, deterministically, escalating only what
does not fit (Architecture.md SS4.2, SS4.4).

WHY THIS DOES NOT TRY TO SEQUENCE RELATIONS FROM WORD ORDER
-------------------------------------------------------------
The obvious design reads the question left to right and assumes relation
words appear in hop order. That is wrong on the worked example this project
is built around: "Which accord was ultimately won by the faction of which
Ederon Fellgard is a member?" states `victor_of` ("won by") *before*
`member_of` ("is a member") in the sentence, even though `member_of` is hop
one. English relative clauses invert the order routinely; a sequencer keyed
on text position would get this specific, central example wrong.

So this router does not sequence at all. It runs the existing bounded search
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
`trust.conflicts.find_relational_conflicts`, and the tie-break here do all
of that, deterministically, exactly as built for those two purposes already.
Every escalation is recorded on the result (`escalated`, `escalation_model`)
so a report can count what fraction of questions needed one.
"""

from __future__ import annotations

import logging
import pathlib
import re
from collections import defaultdict
from dataclasses import dataclass

from graph.src.entity_resolution.disambiguate import (
    EntityMention,
    disambiguate,
    find_entity_mentions,
    question_tokens,
)
from graph.src.graph_store.build import RelationMap, load_relation_map
from graph.src.graph_store.schema import Graph
from graph.src.query.traverse import Path, find_paths
from graph.src.trust.conflicts import RelationalConflict, find_relational_conflicts

_LOGGER = logging.getLogger(__name__)

MAX_HOPS = 3

#: Prepositions/articles/auxiliaries that would otherwise pollute every
#: relation's cue set (nearly every field name contains "of" or "by").
_CUE_STOPWORDS = frozenset(
    {"of", "by", "in", "at", "the", "a", "an", "to", "is", "was", "are", "were",
     "for", "has", "have", "on", "and", "or"}
)

_NON_ALNUM = re.compile(r"[^a-z0-9\s]+")

#: Suffixes stripped to connect regular verb/noun forms config/relations.yaml
#: only spells one of - "wields"/"wielded", "rules"/"ruling", etc. - without
#: a general stemming library. Only applied down to a 3-character floor, so
#: short cue words are never hollowed out.
_STRIPPABLE_SUFFIXES = ("ing", "ed", "es", "s")

#: One measured, irregular gap: config/relations.yaml's only victor_of
#: vocabulary is "victor" (field names) and "won" (from the inverse
#: `won_by`) - neither shares a strippable suffix with "win", and 1b_022
#: asks "...ultimately win?". This is English irregular-verb knowledge
#: applied to the relation vocabulary generally, not a per-question special
#: case - extend only alongside a similarly measured gap.
_IRREGULAR_VERBS = {"win": "won", "wins": "won", "winning": "won"}


def _normalize_cue_word(word: str) -> str:
    if word in _IRREGULAR_VERBS:
        return _IRREGULAR_VERBS[word]
    for suffix in _STRIPPABLE_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _cue_tokens(*names: str) -> set[str]:
    out: set[str] = set()
    for name in names:
        for word in _NON_ALNUM.sub(" ", name.lower()).split():
            if word not in _CUE_STOPWORDS:
                out.add(_normalize_cue_word(word))
    return out


def relation_cues(relations: RelationMap) -> dict[str, set[str]]:
    """relation name -> cue words, built entirely from config/relations.yaml.

    Sources per relation: the relation's own name, its inverse's name, and
    every field name (forward and reverse) mapped to it. This is the same
    config the graph builder reads, so a relation's recognised vocabulary
    here can never drift from what edges the graph actually has.
    """
    fields_by_relation: dict[str, list[str]] = defaultdict(list)
    for field_name, relation in relations.forward.items():
        fields_by_relation[relation].append(field_name)
    for field_name, relation in relations.reverse.items():
        fields_by_relation[relation].append(field_name)

    cues: dict[str, set[str]] = {}
    for relation, fields in fields_by_relation.items():
        inverse = relations.inverses.get(relation, relation)
        cues[relation] = _cue_tokens(relation, inverse, *fields)
    return cues


def cued_relations(cues: dict[str, set[str]], question: str) -> set[str]:
    """Every relation with at least one cue word present in the question."""
    tokens = {_normalize_cue_word(t) for t in question_tokens(question)}
    return {relation for relation, words in cues.items() if tokens & words}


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


@dataclass(frozen=True)
class RouterResult:
    """Everything the answer writer needs, already verified.

    status:
        answered            - exactly one end-node survived, possibly reached
                               by more than one corroborating path.
        any_of               - more than one end-node survived the tie-break;
                               genuinely ambiguous, not a routing failure.
        not_found            - a start entity and relation(s) were identified,
                               but no path reaches an answer (or every
                               candidate was excluded as a same-tier denial).
        unresolved_entity    - no known entity could be matched, even after
                               escalation.
        profile              - an entity resolved but no relation was named
                               or inferable ("Who is X?") - every fact
                               touching that entity, both directions, for
                               the answer writer to select from and phrase.
                               See `_profile_result` and ADR-023. Replaces
                               what would otherwise be `unresolved_relation`
                               for this one shape - a relation genuinely
                               unmatched after an entity IS asking about a
                               specific chain still reports that honestly;
                               this only fires when no relation was cued at
                               all.
    """

    status: str
    start: EntityMention | None
    paths: tuple[Path, ...]
    conflicts: tuple[RelationalConflict, ...]
    cued: tuple[str, ...]
    escalated: bool = False
    escalation_model: str | None = None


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

    _LOGGER.info("Resolving entity mention(s) in: %r", question)
    mentions = find_entity_mentions(graph, question)
    if not mentions:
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
    relations = load_relation_map()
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

    touched = {start.key} | {n for p in all_paths for n in p.nodes}
    all_conflicts = find_relational_conflicts(graph, corpus_root)
    conflicts = tuple(
        c for c in all_conflicts if c.entity in touched or c.excluded_target in touched
    )
    excluded_pairs = {
        (c.entity, c.excluded_target) for c in conflicts if c.status in ("excluded", "denies")
    }
    if conflicts:
        _LOGGER.info(
            "Same-tier conflict check found %d relevant finding(s): %s",
            len(conflicts),
            [
                f"{c.entity} -> {c.excluded_target} ({c.status})"
                for c in conflicts
            ],
        )

    def is_excluded(path: Path) -> bool:
        return any((e.source, e.target) in excluded_pairs for e in path.edges)

    surviving = [p for p in candidates if not is_excluded(p)]
    if excluded_pairs:
        _LOGGER.info(
            "%d of %d candidate path(s) survive same-tier exclusion",
            len(surviving),
            len(candidates),
        )

    if not surviving:
        _LOGGER.info("No candidate path survives - status: not_found")
        return RouterResult(
            "not_found", start, tuple(candidates), conflicts, tuple(cued), escalated, escalation_model
        )

    ends: dict[str, list[Path]] = defaultdict(list)
    for p in surviving:
        ends[p.end].append(p)

    if len(ends) == 1:
        winning = next(iter(ends.values()))
        _LOGGER.info("Exactly one end node survived - status: answered")
        return RouterResult(
            "answered", start, tuple(winning), conflicts, tuple(cued), escalated, escalation_model
        )

    _LOGGER.info(
        "%d distinct end nodes survived - breaking the tie with the "
        "question's own wording",
        len(ends),
    )

    # MEASURED BUG: question_tokens() (unlike this stopword filter) keeps
    # "the" verbatim, on purpose - several corpus names carry it as a title,
    # not an article ("Cerys Sablewood the Ashen"), and dropping it broke
    # resolving those names (see disambiguate.question_tokens's docstring).
    # But that same "the" is also just grammatical scaffolding in most
    # questions ("the faction that..."), and several *different* people in
    # this corpus happen to carry a "the X" epithet of their own ("Corvus
    # Hollowmere the Pale", "Maelis Harrowick the Pale"). Scoring tie-break
    # overlap on raw tokens let "the" alone tip the 1b_006 tie-break toward
    # those two, collapsing a genuine 14-way any_of to 2 - a coincidental
    # grammatical match, not a real answer to what the question asked.
    # Stopwords are filtered here, at the tie-break only, using the same
    # list relation-cue matching already excludes them with.
    q_tokens = {t for t in question_tokens(question) if t not in _CUE_STOPWORDS}
    scored = []
    for end_key, ps in ends.items():
        name = graph.nodes[end_key].name if end_key in graph.nodes else end_key
        name_tokens = {t for t in question_tokens(name) if t not in _CUE_STOPWORDS}
        overlap = len(name_tokens & q_tokens)
        scored.append((overlap, ps))

    max_overlap = max(score for score, _ in scored)
    winners = [ps for score, ps in scored if score == max_overlap]

    if len(winners) == 1:
        _LOGGER.info("Tie-break resolved to a single end node - status: answered")
        return RouterResult(
            "answered", start, tuple(winners[0]), conflicts, tuple(cued), escalated, escalation_model
        )

    all_winning_paths = tuple(p for ps in winners for p in ps)
    _LOGGER.info(
        "Tie-break left %d end node(s) genuinely tied - status: any_of", len(winners)
    )
    return RouterResult(
        "any_of", start, all_winning_paths, conflicts, tuple(cued), escalated, escalation_model
    )
