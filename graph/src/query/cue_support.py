"""Relation-cue vocabulary, question-wording tie-break, and the shared
"resolve remaining ambiguity" tail - used by both routing tiers.

Split out from `graph/src/query/router.py` so the new template tier
(`graph/src/query/templates.py`) can share this logic without an import
cycle: `router.py` tries the template tier first (so it must import
`templates`), and `templates.py` needs the same relation vocabulary, the
same question-wording tie-break, and the same same-tier-conflict-then-
tie-break tail `router.py`'s cue-based fallback already had inline. Neither
`router.py` nor `templates.py` imports the other; both import this module.

`finalize()` in particular is not a convenience wrapper - it is the one
place both tiers now share the F-031 guard (comparison dossier "Two
Routers, One Corpus": Mithil measured this project's own cue-based router
answering 40% of the time it fired, with its dominant failure being
"stops one hop short and confidently cites the intermediate node"). Putting
the guard here means a template match and a cue match are checked exactly
the same way, rather than trusting two copies of the same logic to agree.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from graph.src.entity_resolution.disambiguate import EntityMention
from graph.src.entity_resolution.near_miss import Candidate
from graph.src.graph_store.build import RelationMap
from graph.src.graph_store.schema import Graph
from graph.src.query.traverse import Path
from graph.src.trust.conflicts import RelationalConflict, find_relational_conflicts
from shared.entities import tokenize as question_tokens

#: Prepositions/articles/auxiliaries that would otherwise pollute every
#: relation's cue set (nearly every field name contains "of" or "by").
CUE_STOPWORDS = frozenset(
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
#: `won_by`) - neither shares a strippable suffix with "win".
_IRREGULAR_VERBS = {"win": "won", "wins": "won", "winning": "won"}


def normalize_cue_word(word: str) -> str:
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
            if word not in CUE_STOPWORDS:
                out.add(normalize_cue_word(word))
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
    tokens = {normalize_cue_word(t) for t in question_tokens(question)}
    return {relation for relation, words in cues.items() if tokens & words}


def unique_relation_cues(relations: RelationMap) -> dict[str, str]:
    """Cue word -> the single relation it names, for words that name only one.

    Ported from Mithil's `src/query/route.py::unique_relation_cues`
    (comparison dossier's F-031 write-up). Checking `unconsumed_relations`
    against the *whole* cue vocabulary would false-decline a correct answer
    whenever a cue word is shared across relations - restricting the guard
    to words that name exactly one relation is the measured-safe version.
    """
    owners: dict[str, set[str]] = defaultdict(set)
    for relation, words in relation_cues(relations).items():
        for word in words:
            owners[word].add(relation)
    return {word: next(iter(rels)) for word, rels in owners.items() if len(rels) == 1}


def unconsumed_relations(
    question: str, chain: tuple[str, ...], relations: RelationMap
) -> set[str]:
    """Relations the question names unambiguously that `chain` never walks.

    The F-031 guard (comparison dossier "Two Routers, One Corpus"): the
    single measured fix for this project's own router's dominant failure on
    a blind 55-question set - stopping one hop short and confidently citing
    the intermediate node as the answer, because a relation the question
    named was never actually walked. An empty return means `chain` accounts
    for everything the question's own words uniquely name; a non-empty
    return means the candidate answer is narrower than the question asked
    and should be declined, not returned.
    """
    unique = unique_relation_cues(relations)
    tokens = {normalize_cue_word(t) for t in question_tokens(question)}
    named = {unique[t] for t in tokens if t in unique}
    return named - set(chain)


def tie_break_by_wording(graph: Graph, question: str, paths: list[Path]) -> list[Path]:
    """Break a tie between distinct end-nodes using the question's own wording.

    Extracted from `router.py`'s original inline tie-break (1b_007's
    "which accord" disambiguator - two candidates left, only one contains
    the word "accord") so a hard-coded template chain resolves a
    multi-valued cell (e.g. the Cartel's own several `victor_of` edges) the
    same way the cue tier already does, without a second copy of the
    scoring logic. Returns every path belonging to the single best-scoring
    end node, or every path across all tied end nodes if more than one is
    tied (a genuine `any_of`).
    """
    ends: dict[str, list[Path]] = defaultdict(list)
    for p in paths:
        ends[p.end].append(p)
    if len(ends) <= 1:
        return paths

    # MEASURED BUG (kept from the original inline version): question_tokens()
    # keeps "the" verbatim on purpose - several corpus names carry it as a
    # title, not an article ("Cerys Sablewood the Ashen"). But that same
    # "the" is grammatical scaffolding in most questions, and several
    # *different* people in this corpus carry a "the X" epithet of their
    # own ("Corvus Hollowmere the Pale", "Maelis Harrowick the Pale").
    # Filtered here, at the tie-break only, same list relation-cue matching
    # already excludes them with.
    q_tokens = {t for t in question_tokens(question) if t not in CUE_STOPWORDS}
    scored = []
    for end_key, ps in ends.items():
        name = graph.nodes[end_key].name if end_key in graph.nodes else end_key
        name_tokens = {t for t in question_tokens(name) if t not in CUE_STOPWORDS}
        overlap = len(name_tokens & q_tokens)
        scored.append((overlap, ps))

    max_overlap = max(score for score, _ in scored)
    winners = [ps for score, ps in scored if score == max_overlap]
    return [p for ps in winners for p in ps]


@dataclass(frozen=True)
class RouterResult:
    """Everything the answer writer needs, already verified.

    status:
        answered            - exactly one end-node survived, possibly reached
                               by more than one corroborating path.
        any_of               - more than one end-node survived the tie-break;
                               genuinely ambiguous, not a routing failure.
        not_found            - a start entity and relation(s) were identified,
                               but no path reaches an answer, every candidate
                               was excluded as a same-tier denial, or the
                               candidate chain left out a relation the
                               question names unambiguously (F-031).
        unresolved_entity    - no known entity could be matched, even after
                               escalation.
        ambiguous_entity     - no exact entity match, but a strong local
                               near-miss exists (`candidates`); reported,
                               never auto-picked, and never costs a model
                               call (`graph/src/entity_resolution/near_miss.py`).
        profile              - an entity resolved but no relation was named
                               or inferable ("Who is X?") - every fact
                               touching that entity, both directions, for
                               the answer writer to select from and phrase.
                               See `router.py::_profile_result` and ADR-023.
    """

    status: str
    start: EntityMention | None
    paths: tuple[Path, ...]
    conflicts: tuple[RelationalConflict, ...]
    cued: tuple[str, ...]
    escalated: bool = False
    escalation_model: str | None = None
    #: A strong local near-miss (never auto-picked), only set when
    #: status == "ambiguous_entity". Additive field - every existing
    #: positional RouterResult(...) construction is unaffected.
    candidates: tuple[Candidate, ...] = ()


def finalize(
    graph: Graph,
    corpus_root,
    question: str,
    relations: RelationMap,
    start: EntityMention,
    *,
    touched_paths: list[Path],
    candidates: list[Path],
    cued: tuple[str, ...],
    escalated: bool = False,
    escalation_model: str | None = None,
) -> RouterResult:
    """Given a start entity and a set of already relation-complete candidate
    paths, exclude same-tier denials, resolve remaining ambiguity with the
    question's own wording, and decline (F-031) rather than answer a
    narrower question than was asked.

    Shared tail for both the template tier (`templates.py`) and the
    cue-based fallback tier (`router.py`) - the same conflict-exclusion and
    tie-break has to apply identically to both, or a template match could
    skip a same-tier conflict tag the cue tier would have caught for the
    identical chain.

    Args:
        touched_paths: The broader search this candidate set was drawn from
            (the cue tier's unfiltered `find_paths` result; the template
            tier's own `candidates`, since a hard-coded chain has no wider
            search to draw from) - used only to scope which same-tier
            conflicts are relevant.
        candidates: The relation-complete paths actually being considered
            as the answer.
        cued: The relation(s) this candidate set was built to satisfy,
            recorded on the result for the answer writer / UI to show.
    """
    if not candidates:
        return RouterResult(
            "not_found", start, (), (), tuple(cued), escalated, escalation_model
        )

    touched = {start.key} | {n for p in touched_paths for n in p.nodes}
    all_conflicts = find_relational_conflicts(graph, corpus_root)
    conflicts = tuple(
        c for c in all_conflicts if c.entity in touched or c.excluded_target in touched
    )
    excluded_pairs = {
        (c.entity, c.excluded_target) for c in conflicts if c.status in ("excluded", "denies")
    }

    def is_excluded(path: Path) -> bool:
        return any((e.source, e.target) in excluded_pairs for e in path.edges)

    surviving = [p for p in candidates if not is_excluded(p)]
    if not surviving:
        return RouterResult(
            "not_found", start, tuple(candidates), conflicts, tuple(cued),
            escalated, escalation_model,
        )

    winners = tie_break_by_wording(graph, question, surviving)

    winning_chain = tuple(e.relation for e in winners[0].edges)
    if unconsumed_relations(question, winning_chain, relations):
        # The candidate answer is real and cited, but leaves out a relation
        # the question names unambiguously - the exact, measured failure
        # (comparison dossier) this whole function exists to catch.
        # Declining is the honest outcome, the same way an excluded denial
        # above is: a confidently wrong (here: confidently incomplete)
        # answer with a real citation trail is worse than an honest miss.
        return RouterResult(
            "not_found", start, tuple(surviving), conflicts, tuple(cued),
            escalated, escalation_model,
        )

    ends = {p.end for p in winners}
    status = "answered" if len(ends) == 1 else "any_of"
    return RouterResult(
        status, start, tuple(winners), conflicts, tuple(cued), escalated, escalation_model
    )
