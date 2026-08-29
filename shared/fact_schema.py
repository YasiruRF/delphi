"""The Fact contract shared between the extraction team and the graph team.

See fact_schema.md in this same folder for the human-readable spec this
implements. This module is intentionally dependency-free (standard library
only) so neither team's environment is forced to install anything just to
read or write a Fact.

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
ExtractedBy = Literal["wiki_table_parser", "ai_reading_assistant"]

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

    def __post_init__(self) -> None:
        if self.object_type not in ("entity", "literal"):
            raise ValueError(f"object_type must be 'entity' or 'literal', got {self.object_type!r}")
        if self.extracted_by not in ("wiki_table_parser", "ai_reading_assistant"):
            raise ValueError(
                f"extracted_by must be 'wiki_table_parser' or 'ai_reading_assistant', got {self.extracted_by!r}"
            )
        if not (1 <= self.source_tier <= 4):
            raise ValueError(f"source_tier must be 1-4, got {self.source_tier!r}")
        if self.confidence is not None and not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be 0.0-1.0, got {self.confidence!r}")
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
