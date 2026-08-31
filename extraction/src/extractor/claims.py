"""The deterministic claim extractor: finds *dated attribute* claims in prose.

Ported from the sister deterministic-graph prototype's `eval/probes/corpus_shape.py`
(where it existed only inside a measurement probe) and promoted to a real,
importable extraction component, because docs/decisions.md ADR-012 is exactly
the shape of the "AI reading assistant" Architecture.md §3.3 describes -
except it needs no AI at all. Try this first; only escalate to an LLM
(`extraction/src/extractor/prose.py`, not yet built) for a passage this
extractor cannot attribute.

The problem this solves, measured against the real corpus (docs/decisions.md
ADR-012, docs/failures.md F-007/F-008/F-009):

    codex     : Gloamreach's founded is 246 AS.
    ephemera  : Gloamreach was founded in **286 AS**.

Every competing claim in the archive is wrapped in Markdown emphasis; every
authoritative one is bare. A proximity-window extractor manufactures false
conflicts (F-007); an extractor that does not strip emphasis finds zero real
ones and reports full confidence (F-008) - the worst failure this layer can
have, because nothing in the output tells you which zero you got. This module
is subject-anchored (a claim counts only where the entity is the grammatical
subject, or the nearest preceding *known* entity for an anaphoric subject -
"Its forged year is 360 AS") and strips emphasis before matching.

Scope, stated plainly: this extractor finds `founded`/`forged` year disputes
only - the two attributes the corpus is measured to contest (ADR-013). It
does not find relational conflicts (one page claims a victory, another denies
it) - that is `graph/src/trust/conflicts.py`, a different mechanism, because
a denial is not a second value for the same dated attribute; it is a
sentence about a relation the corpus already represents structurally.
Extending the regex here to new attributes without a matching measurement in
`eval/probes/corpus_shape.py` would repeat F-007's mistake.
"""

from __future__ import annotations

import collections
import re
from dataclasses import dataclass

from shared.entities import canonical_key

_ENT = r"[A-Z][\w'\-]*(?:[ \-](?:of|the|and|[A-Z][\w'\-]*))*[\w'\-]"

#: A claim is counted only when the entity is the grammatical *subject* of the
#: dated statement. Proximity windows manufacture conflicts (F-007): a
#: 140-character window attributed Hollowvale's founding year to Vharencrag
#: Fortress purely because both are named in one decree.
CLAIM_RE = re.compile(
    r"(?P<ent>" + _ENT + r")"
    r"(?:'s\s+(?P<a1>founded|forged)\s+(?:year\s+)?is"
    r"|\s*[-–]\s*(?P<a2>founded|forged):"
    r"|\s+(?:was|were)\s+(?P<a3>founded|forged)\s+in)"
    r"\s+(?P<year>\d{1,4})\s*AS"
)

#: The same claim with an anaphoric subject - "Its forged year is 360 AS".
#: Ephemera decoys overwhelmingly take this form.
ANAPHORIC_RE = re.compile(
    r"\b(?:Its|its)\s+(?P<attr>founded|forged|forging)\s+(?:year|date)?\s*is"
    r"\s+(?P<year>\d{1,4})\s*AS"
)

#: Ephemera wrap decoy values in Markdown emphasis; the codex writes its own
#: bare. Strip before matching or every competing claim is invisible (F-008).
EMPHASIS_RE = re.compile(r"\*{1,3}|_{2,3}|`")

#: A source announcing its own authority in prose - "the authoritative record
#: states plainly", "popular accounts wrongly claim otherwise". Recorded on
#: each claim rather than acted on here: ADR-013 measured that tier and
#: announcement agree on every dated conflict found so far, so this is kept
#: for auditability, not because resolution depends on it.
ANNOUNCE_RE = re.compile(
    r"popular accounts wrongly claim|authoritative record states plainly"
    r"|founding record is exact|such accounts are rejected"
    r"|correction is authoritative|authoritative founding record",
    re.I,
)


def strip_emphasis(text: str) -> str:
    return EMPHASIS_RE.sub("", text)


@dataclass(frozen=True)
class DatedClaim:
    """One dated attribute claim, attributed to one entity, from one document."""

    entity: str
    attribute: str  # "founded" | "forged"
    value: str  # e.g. "391 AS"
    document: str
    tier: int
    announced: bool


def extract_dated_claims(
    text: str,
    document: str,
    tier: int,
    known_entities: set[str],
) -> list[DatedClaim]:
    """Extract founded/forged claims from one document's text.

    `known_entities` must be normalised entity keys already in the graph
    (see graph/src/wiki_parser/entities.canonical_key) - anaphora resolves
    only against entities the graph already knows exist, never against the
    document's filename subject or the nearest capitalised phrase. Both of
    those were tried and both misfiled a real claim against the wrong entity
    (docs/failures.md F-009).
    """
    claims: list[DatedClaim] = []
    stripped = strip_emphasis(text)
    announced = bool(ANNOUNCE_RE.search(stripped))

    for match in CLAIM_RE.finditer(stripped):
        attr = match.group("a1") or match.group("a2") or match.group("a3")
        entity = canonical_key(match.group("ent"))
        if len(entity) < 5:
            continue
        claims.append(
            DatedClaim(
                entity=entity,
                attribute=attr,
                value=f"{match.group('year')} AS",
                document=document,
                tier=tier,
                announced=announced,
            )
        )

    for match in ANAPHORIC_RE.finditer(stripped):
        attr = "forged" if match.group("attr").startswith("forg") else "founded"
        preceding = [
            m.group(0)
            for m in re.finditer(_ENT, stripped[: match.start()])
            if canonical_key(m.group(0)) in known_entities
        ]
        if not preceding:
            continue
        entity = canonical_key(preceding[-1])
        if len(entity) < 5:
            continue
        claims.append(
            DatedClaim(
                entity=entity,
                attribute=attr,
                value=f"{match.group('year')} AS",
                document=document,
                tier=tier,
                announced=announced,
            )
        )
    return claims


def group_contested(claims: list[DatedClaim]) -> dict[tuple[str, str], list[DatedClaim]]:
    """Group by (entity, attribute) and keep only keys with more than one value."""
    grouped: dict[tuple[str, str], list[DatedClaim]] = collections.defaultdict(list)
    for claim in claims:
        grouped[(claim.entity, claim.attribute)].append(claim)
    return {k: v for k, v in grouped.items() if len({c.value for c in v}) > 1}


def resolve_by_tier(records: list[DatedClaim]) -> tuple[str | None, bool]:
    """Pick the value at the lowest (most authoritative) tier, if it is unique.

    Returns (winning_value_or_None, was_announced). None means the lowest
    tier is tied between two different values - tier cannot resolve it, and
    (per ADR-013 CORRECTION) that is exactly the case
    `graph/src/trust/conflicts.py` exists for.
    """
    by_value: dict[str, dict] = {}
    for record in records:
        slot = by_value.setdefault(record.value, {"tier": 99, "announced": False})
        slot["tier"] = min(slot["tier"], record.tier)
        if record.tier == 1 and record.announced:
            slot["announced"] = True
    best = min(slot["tier"] for slot in by_value.values())
    winners = [value for value, slot in by_value.items() if slot["tier"] == best]
    if len(winners) != 1:
        return None, False
    return winners[0], by_value[winners[0]]["announced"]
