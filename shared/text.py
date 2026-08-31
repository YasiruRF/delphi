"""Text-normalisation primitives shared by the eval scorer and the conflict
resolver - both need the same answer to "does this sentence deny X?", and
duplicating it would let the two drift (a bug fixed in the scorer would stay
broken in the graph, or vice versa).

Extracted from eval/scoring.py (see docs/decisions.md ADR-014 for how the
negation guard was built and the two production bugs that shaped it) rather
than written fresh, because it is already measured: `NEGATION_PATTERNS` is a
set of *constructions* rather than a phrase list specifically because a
phrase list under-detects in a direction nobody notices until it is graded -
"does not identify" was missing from an early list and it turned a refusal
into a scored-correct answer (docs/failures.md F-012).
"""

from __future__ import annotations

import re
import unicodedata

#: Negation, matched against the *normalised* form of a sentence (lowercase,
#: punctuation folded to spaces - so "doesn't" arrives as "doesn t").
#:
#: Constructions, not a phrase list: a phrase list has to anticipate every verb
#: a writer might reach for, and F-012 measured that no list is complete.
NEGATION_PATTERNS = (
    # auxiliary + not: "does not identify", "is not established", "were not"
    r"\b(?:does|do|did|is|are|was|were|has|have|had|would|could|should|can|will)\s+not\b",
    # contractions, post-normalisation
    r"\b(?:cannot|can\s+t|isn\s+t|aren\s+t|wasn\s+t|doesn\s+t|don\s+t|didn\s+t|couldn\s+t)\b",
    # "no <evidence-noun>"
    r"\bno\s+(?:mention|record|records|evidence|information|connection|indication"
    r"|reference|references|account|accounts|basis|data|details|detail|year|source"
    r"|sources|statement|way\s+to)\b",
    # "not <evidence-participle>"
    r"\bnot\s+(?:mentioned|stated|recorded|established|identified|specified|provided"
    r"|found|given|listed|named|possible|determinable|clear|available|attested)\b",
    r"\bnothing\s+(?:is|in|about|to)\b",
    r"\bunable\s+to\b",
    r"\bimpossible\s+to\b",
    r"\binsufficient\b",
    r"\bunrecorded\b",
    r"\bsilent\s+on\b",
)

_NEGATION_RE = re.compile("|".join(NEGATION_PATTERNS))

#: Sentence boundaries. Negation is scoped to the sentence containing a match:
#: a denial in a *different* sentence is about something else, and a character
#: window cannot tell the difference. Semicolons deliberately do not split -
#: "The forging date is not recorded; some accounts say 391 AS" is one claim,
#: and the negation governs the whole of it.
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def normalise(text: str) -> str:
    """Fold text to a comparable form.

    Typographic punctuation goes through the ingestion pipeline's own
    ``normalise_punctuation`` first, so U+2019 becomes a plain apostrophe rather
    than being deleted by the ASCII fold. Deleting it would make "Sorrowfell's"
    fold to "sorrowfells" while "Sorrowfell's" folds to "sorrowfell s", and the
    two would never match - which is exactly the bug this ordering prevents
    (docs/decisions.md ADR-014).

    Punctuation then becomes spaces rather than vanishing, so "391AS" does not
    match "391 AS" by accident of deletion.
    """
    from extraction.src.parsers.loaders import normalise_punctuation

    folded = unicodedata.normalize("NFKD", normalise_punctuation(text))
    folded = folded.encode("ascii", "ignore").decode("ascii").lower()
    folded = re.sub(r"[^a-z0-9]+", " ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def sentences(text: str) -> list[str]:
    """Split into sentences, each normalised for comparison."""
    parts = SENTENCE_SPLIT_RE.split(text)
    return [normalise(part) for part in parts if normalise(part)]


def is_negated(sentence: str) -> bool:
    """Does this sentence deny rather than assert? Sentence must be normalised."""
    return bool(_NEGATION_RE.search(sentence))
