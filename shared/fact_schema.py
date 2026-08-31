"""The Fact contract shared between the extraction team and the graph team.

See fact_schema.md in this same folder for the human-readable spec this
implements. This module is intentionally dependency-free (standard library
only) so neither team's environment is forced to install anything just to
read or write a Fact.

Revised 2026-08-31: the original schema was a flat (subject, relation, object)
triple. Measurement against the real corpus (docs/decisions.md ADR-009..016,
ported from the sister deterministic-graph prototype and re-verified against
this repo's own Ashen_Era_Archive/) found the archive routinely violates
that shape:

  - Two-argument clauses are ternary, not binary: "Fought in [[X]] for [[Y]]"
    is one fact about a conflict *and* a faction, not two facts about the
    conflict alone. `qualifier` carries the second argument.
  - "since 356 AS" qualifiers are load-bearing on their own (a dev question
    asks for the relic held "since 356 AS"), so they get typed fields
    (`year`, `year_kind`) rather than being glued into the object string.
  - Field names repeat within one source table (`the_ashen_vanguard.md` has
    three `Belligerent` rows) - a Fact keyed only on (subject, relation) loses
    two of three. `row` disambiguates.
  - A page can *deny* a relation as pointedly as it asserts one
    (`wiki/the_iron_ring_cartel.md` explicitly excludes the Purge of
    Blackport from its victor list and says so in prose) - collapsing that
    into "no fact" is indistinguishable from a page that never discusses
    victories at all. `assertion` keeps the two apart.

Every added field mirrors a field graph/src/graph_store/schema.py's `Edge`
already carries, on purpose: a Fact should convert to an Edge losslessly. See
graph/src/graph_store/build.py.

Usage:
    from shared.fact_schema import Fact, read_facts, write_facts

    facts = [Fact(subject="Ederon Fellgard", relation="member_of",
                  object="The Iron-Ring Cartel", object_type="entity",
                  source_file="wiki/ederon_fellgard.md", source_tier=2,
                  extracted_by="wiki_table_parser")]
    write_facts(facts, "data/facts/wiki__ederon_fellgard.jsonl")
    facts = list(read_facts("data/facts/wiki__ederon_fellgard.jsonl"))
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, Literal

ObjectType = Literal["entity", "literal"]

#: How a Fact was produced. "wiki_table_parser" and "exact_name_match" are
#: deterministic (an infobox cell, or a plain-text mention resolved by exact
#: match on a known entity name - never fuzzily, see docs/decisions.md
#: ADR-011). "claim_extractor" is also deterministic: subject-anchored,
#: emphasis-stripped prose extraction (ADR-012) - no LLM involved, and it is
#: what finds a *denial* like the Cartel's. "ai_reading_assistant" is the one
#: non-deterministic source, used only when the deterministic extractor finds
#: nothing to attribute a passage to (Architecture.md §3.3/§4.3).
ExtractedBy = Literal[
    "wiki_table_parser", "exact_name_match", "claim_extractor", "ai_reading_assistant"
]

#: Whether the source is asserting the relation, denying it, or recording it
#: as a clandestine one. "denies" is not "absent" - a page can be silent on a
#: relation (never discusses it) or can affirmatively exclude it while
#: discussing the relation type; only the second is a denial. See
#: graph/src/trust/conflicts.py, which is what tells the two apart, and
#: docs/failures.md F-014 for the failure mode of confusing them.
Assertion = Literal["asserts", "denies", "secret"]

# Archive folder -> trust tier, per Architecture.md §3.5.
TIER_BY_ARCHIVE_FOLDER = {
    "codex": 1,
    "wiki": 2,
    "chronicles": 3,
    "ephemera": 4,
}


@dataclass(frozen=True)
class Fact:
    subject: str
    relation: str
    object: str
    object_type: ObjectType
    source_file: str
    source_tier: int
    extracted_by: ExtractedBy
    source_excerpt: str | None = None
    confidence: float | None = None

    # -- provenance, mirroring graph/src/graph_store/schema.py's Edge -------
    #: The infobox field name, or a short label for the prose cue, this came
    #: from (e.g. "Victor of", or "claim_extractor:subject-anchored"). None
    #: only for facts with no single locatable field (rare).
    field_name: str | None = None
    #: 0-based row index within the source table, for source_files where the
    #: same field_name repeats (ADR-009 amendment / F-018). None when the
    #: source has no table structure to index into.
    row: int | None = None
    #: Which cell template produced this (see docs/decisions.md ADR-010),
    #: when the fact came from a table cell.
    template: str | None = None

    # -- qualifiers (ADR-010) ------------------------------------------------
    #: Second argument of a ternary fact - "Fought in [[X]] for [[Y]]" has
    #: object=X, qualifier=Y. Do not emit this as a second Fact from subject
    #: to Y; that asserts a relation the source never stated (ADR-010 #1).
    qualifier: str | None = None
    #: In-world year attached to the fact, e.g. 356 from ", since 356 AS".
    year: int | None = None
    #: "since" | "in" - how the year relates to the fact.
    year_kind: str | None = None

    #: asserts | denies | secret - see the Assertion docstring above.
    assertion: Assertion = "asserts"

    def __post_init__(self) -> None:
        if self.object_type not in ("entity", "literal"):
            raise ValueError(f"object_type must be 'entity' or 'literal', got {self.object_type!r}")
        if self.extracted_by not in (
            "wiki_table_parser",
            "exact_name_match",
            "claim_extractor",
            "ai_reading_assistant",
        ):
            raise ValueError(f"extracted_by is not a recognised source: {self.extracted_by!r}")
        if self.assertion not in ("asserts", "denies", "secret"):
            raise ValueError(f"assertion must be 'asserts', 'denies' or 'secret', got {self.assertion!r}")
        if not (1 <= self.source_tier <= 4):
            raise ValueError(f"source_tier must be 1-4, got {self.source_tier!r}")
        if self.confidence is not None and not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be 0.0-1.0, got {self.confidence!r}")
        if self.year_kind is not None and self.year_kind not in ("since", "in"):
            raise ValueError(f"year_kind must be 'since' or 'in', got {self.year_kind!r}")
        if self.source_file.startswith("Ashen_Era_Archive"):
            raise ValueError(
                "source_file must be relative to Ashen_Era_Archive/, e.g. 'wiki/x.md' — "
                f"got {self.source_file!r}"
            )


def tier_for_source_file(source_file: str) -> int:
    """Look up the trust tier from the top-level archive folder a source_file is under."""
    top_folder = source_file.split("/", 1)[0]
    try:
        return TIER_BY_ARCHIVE_FOLDER[top_folder]
    except KeyError as exc:
        raise ValueError(
            f"Unknown archive folder {top_folder!r} in source_file {source_file!r} — "
            f"expected one of {sorted(TIER_BY_ARCHIVE_FOLDER)}"
        ) from exc


def write_facts(facts: Iterable[Fact], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for fact in facts:
            f.write(json.dumps(asdict(fact), ensure_ascii=False))
            f.write("\n")


def read_facts(path: str | Path) -> Iterator[Fact]:
    path = Path(path)
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            yield Fact(**json.loads(line))
