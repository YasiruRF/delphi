"""Deterministic near-miss entity reporting - a typo gets a numbered,
similarity-scored suggestion instead of either an automatic guess or an
immediate model call.

Ported from Mithil's ("Ashen Era Archive Assistant") `src/query/resolve.py`
fuzzy tier and `src/query/engine.py::_best_near_miss` (comparison dossier
"Two Routers, One Corpus" ss2). Before this module existed,
`graph/src/entity_resolution/disambiguate.py` escalated to an OpenRouter
call the moment an exact/alias match failed - no numeric near-miss was ever
shown to the person asking, and every typo cost a model call. This module
sits between exact matching and that escalation: it still never picks a
fuzzy winner (ADR-011's measurement - `caedmon_fellgard`/`ederon_fellgard`
at 0.839 similarity are genuinely different people - applies here exactly
as it does to graph-building), but a strong local candidate is now reported
for free, before any model is asked.

This is a deliberately smaller port than Mithil's own `_best_near_miss`:
the possessive/bare-trailing-"s" special cases and the pre-filter capitalised-
span regex are dropped in favour of one word-window scan that already
subsumes them (a possessive is stripped before scoring; a span that already
resolves exactly is skipped outright). The core mechanism - and the two
measured floors - are carried over unchanged.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from graph.src.graph_store.schema import Graph
from graph.src.wiki_parser.entities import canonical_key

#: Below this, a candidate is noise rather than a variant spelling. Kept
#: beneath ADR-011's own measured 0.839 Caedmon/Ederon Fellgard similarity
#: on purpose - this tier's job is only ever to produce candidates for a
#: person to read, never to pick a winner, the same rule ADR-011 already
#: states for automatic graph-building.
FUZZY_FLOOR = 0.72

#: Reporting floor: below this, a candidate is not shown at all. Mithil
#: measured real typos on this same corpus scoring 0.94-0.97 and the worst
#: overlap noise (a word-window swallowing a correctly-spelled name plus a
#: neighbouring word) topping out at 0.88 - 0.90 sits cleanly in that gap.
SUGGESTION_FLOOR = 0.90

#: How many fuzzy candidates to keep for the top-scoring span.
FUZZY_LIMIT = 5

_WORD_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*")

#: Longest entity name in this corpus is four words ("Cerys Sablewood the
#: Ashen"), so scanning past four buys nothing and costs comparisons.
_MAX_SPAN_WORDS = 4

#: Single words shorter than this are skipped - short strings score noisily
#: against a ~120-key pool and would suggest a name for a word like "lair".
_MIN_SINGLE_WORD = 5

#: Ordinary English a corpus name is never made only of. A window composed
#: entirely of these cannot be a misspelt entity, so it is skipped before
#: the fuzzy scan runs.
_NOT_A_NAME = frozenset(
    {
        "a", "about", "an", "and", "any", "are", "as", "at", "be", "been",
        "by", "can", "did", "do", "does", "for", "from", "had", "has",
        "have", "how", "in", "is", "it", "its", "of", "on", "one", "or",
        "own", "so", "tell", "that", "the", "their", "there", "they",
        "this", "to", "was", "were", "what", "when", "where", "which",
        "who", "whom", "whose", "why", "with", "ultimately", "also",
        "still", "some", "many", "much", "most",
    }
)


@dataclass(frozen=True)
class Candidate:
    """One fuzzy near-match, with the similarity that produced it."""

    key: str
    name: str
    similarity: float


def _strip_possessive(span: str) -> str:
    """Drop a trailing possessive so a correctly-spelled name is never
    reported as a typo. The corpus uses both the ASCII and the U+2019
    apostrophe."""
    for suffix in ("'s", "’s", "'", "’"):
        if span.endswith(suffix):
            return span[: -len(suffix)]
    return span


def _fuzzy_candidates(
    span_key: str, pool: tuple[tuple[str, str], ...]
) -> tuple[Candidate, ...]:
    scored = [
        (difflib.SequenceMatcher(None, span_key, key).ratio(), key, name)
        for key, name in pool
    ]
    scored = [s for s in scored if s[0] >= FUZZY_FLOOR]
    scored.sort(key=lambda s: -s[0])
    return tuple(
        Candidate(key, name, round(score, 3)) for score, key, name in scored[:FUZZY_LIMIT]
    )


def best_near_miss(question: str, graph: Graph) -> tuple[Candidate, ...]:
    """The best-scoring local near-miss span in `question`, or `()`.

    A word-window scan, not just capitalised spans - a lowercase typo like
    "halward crowhurst" has to be caught too, not only "Halward Crowhurst".
    In production this only runs once `find_entity_mentions` has already
    found nothing exact anywhere in the question, but this function is
    self-contained regardless: a first pass marks every token position that
    is part of an exact match at *any* window size, and no overlapping
    window is scored as a candidate. Without this, a window that merely
    *contains* a correctly-spelled name plus a stray neighbouring word
    ("Is Halvard Crowhurst?" around the real name "Halvard Crowhurst")
    scores high enough to be misreported as a typo of itself - measured
    directly (0.919), not assumed.
    """
    pool = tuple((node.key, node.name) for node in graph.nodes.values())
    known_keys = {key for key, _ in pool}
    text = question.replace("_", " ")
    tokens = _WORD_TOKEN_RE.findall(text)

    exact_covered: set[int] = set()
    for size in range(1, _MAX_SPAN_WORDS + 1):
        for start in range(len(tokens) - size + 1):
            span = _strip_possessive(" ".join(tokens[start : start + size]))
            if canonical_key(span) in known_keys:
                exact_covered.update(range(start, start + size))

    best: tuple[float, tuple[Candidate, ...]] | None = None
    for size in range(1, _MAX_SPAN_WORDS + 1):
        for start in range(len(tokens) - size + 1):
            if exact_covered & set(range(start, start + size)):
                continue
            window = tokens[start : start + size]
            if all(w.lower() in _NOT_A_NAME for w in window):
                continue
            span = _strip_possessive(" ".join(window))
            if size == 1 and len(span) < _MIN_SINGLE_WORD:
                continue
            candidates = _fuzzy_candidates(canonical_key(span), pool)
            if not candidates:
                continue
            top = candidates[0].similarity
            if top >= SUGGESTION_FLOOR and (best is None or top > best[0]):
                best = (top, candidates)

    return best[1] if best is not None else ()
