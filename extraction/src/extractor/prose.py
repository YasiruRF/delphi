"""The AI reading assistant (Architecture.md SS3.3/SS4.3): extracts
relational `Fact`s from `chronicles/`/`codex/`/`ephemera/` prose - the one
piece Architecture.md calls for that was not yet built (docs/TODO.md).

WHY THIS RUNS OVER THE WHOLE CORPUS, NOT PER-QUESTION
------------------------------------------------------
Architecture.md's original framing was a *lazy* escalation - triggered by
a genuine gap a specific question hits. AGENT.md's "no hardcoded
per-question logic" rule and "never live during an answer, only ahead of
time and cached" rule make that literally impossible to build without
either special-casing the hidden question set (forbidden) or calling a
model live inside a question's answer path (forbidden, and this project's
own demo-risk reasoning in ADR-007/ADR-020). So this runs proactively,
once, ahead of time - but stays bounded and cheap the same way every other
stage in this system is: a deterministic prefilter first, and the model is
only ever handed a closed list of entities and relations it may use,
never asked to invent one. See docs/decisions.md ADR-026.

THE PREFILTER, MEASURED NOT GUESSED
-------------------------------------
A paragraph is a candidate only if it names 2+ *distinct* known graph
entities (`shared.entities.find_known_mentions`, the same exact-match-only
matcher the router's own entity resolution uses - ADR-011, no fuzzy step
anywhere in this pipeline). Measured against this repo's own corpus: of
28,234 non-wiki evidence units, 975 clear this bar, concentrated in 96
distinct documents. Batching one LLM call per document (per
`build_batches`) turns that into roughly 96 calls total, not 975 - what
makes "read the whole non-wiki archive" tractable on a free-tier rotation
instead of reckless.

WHAT THE MODEL IS TRUSTED TO DO, AND WHAT IT IS NOT
------------------------------------------------------
Same discipline as `graph/src/entity_resolution/disambiguate.py` and
`graph/src/query/router.py`'s escalations: the model's answer is only
ever trusted where it exact-matches something already known (a known
entity name, a known relation from `config/relations.yaml`). A named
entity or relation outside those closed lists is discarded, never
guessed at. On top of that, every fact's `source_excerpt` is mechanically
checked to actually appear in the paragraph it claims to come from - the
one cheap defence available against a fabricated citation, which is the
single worst failure mode this whole project exists to avoid.

WHAT THIS DOES NOT DO
-------------------------
- No ternary facts (Fought in X for Y) - that shape is hard to extract
  reliably from free prose and the prompt tells the model not to try;
  revisit only with a measured gap, per ADR-010's own caution against
  extending shapes speculatively.
- No literal-attribute facts (a founding/forging year). Those are
  `extraction/src/extractor/claims.py`'s job, deterministically, and the
  current `Node`/`Edge` schema has nowhere to put a literal value anyway
  (ADR-026 records this as an explicitly deferred follow-up, not an
  oversight).
- Never asserts a denial. `assertion` is always "asserts" here - telling
  a denial apart from silence is `graph/src/trust/conflicts.py`'s
  mechanical job (F-014), not something asked of a model's free-text
  reading of a paragraph.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from extraction.src.parsers.pipeline import EvidenceUnit
from graph.src.graph_store.build import RelationMap
from shared.entities import canonical_key, find_known_mentions
from shared.fact_schema import Fact

_LOGGER = logging.getLogger(__name__)

#: A paragraph is a candidate only once it names this many *distinct* known
#: entities. Measured: 975 of 28,234 non-wiki evidence units clear this bar.
MIN_ENTITIES_FOR_CANDIDATE = 2

NON_WIKI_COLLECTIONS = frozenset({"chronicles", "codex", "ephemera"})

#: Fixed rather than model-reported: nothing calibrates a free-tier model's
#: own confidence number, so a self-reported value would be theatre. See
#: docs/decisions.md ADR-026.
FIXED_CONFIDENCE = 0.6

#: Batches larger than this get split, so one document's prompt does not
#: blow a free-tier model's context window. A starting assumption
#: (~40 paragraphs at ~180 chars average keeps a prompt in the low
#: thousands of tokens) - re-measure against `MODEL_ROTATION`'s actual
#: models before trusting it for a document much larger than the ones
#: measured this session (the largest, codex/the_annals_of_the_ashen_era,
#: has 155 candidates -> 4 batches at this default).
DEFAULT_MAX_PARAGRAPHS_PER_BATCH = 40


@dataclass(frozen=True)
class Candidate:
    """One paragraph worth sending to a model, plus what it mentions."""

    unit: EvidenceUnit
    entity_keys: frozenset[str]


def find_relation_candidates(
    evidence: list[EvidenceUnit],
    known_entities: dict[str, str],
) -> dict[str, list[Candidate]]:
    """canonical_doc_id -> candidate paragraphs, chronicles/codex/ephemera only.

    Args:
        evidence: Ingested evidence units (any collection - wiki and
            non-paragraph units are filtered out here).
        known_entities: canonical_key -> display name, from the graph's own
            `Node.name` values (`build_graph().nodes`) - the prefilter must
            resolve against the *same* keyspace the graph already has, or a
            "known" entity here could be one the graph itself has no page
            for.
    """
    known_keys = set(known_entities)
    by_doc: dict[str, list[Candidate]] = {}

    for unit in evidence:
        if unit.collection not in NON_WIKI_COLLECTIONS or unit.kind != "paragraph":
            continue
        hits = find_known_mentions(unit.text, known_keys)
        if len(hits) < MIN_ENTITIES_FOR_CANDIDATE:
            continue
        by_doc.setdefault(unit.canonical_doc_id, []).append(
            Candidate(unit=unit, entity_keys=frozenset(key for key, _ in hits))
        )

    return by_doc


@dataclass(frozen=True)
class ExtractionBatch:
    canonical_doc_id: str
    candidates: tuple[Candidate, ...]


def build_batches(
    by_doc: dict[str, list[Candidate]],
    *,
    max_paragraphs_per_batch: int = DEFAULT_MAX_PARAGRAPHS_PER_BATCH,
) -> list[ExtractionBatch]:
    """One batch per document normally; split only once a document's
    candidate count crosses the threshold, so a large outlier (measured:
    codex/the_annals_of_the_ashen_era at 155) does not blow one prompt's
    budget. Every candidate appears in exactly one batch."""
    batches: list[ExtractionBatch] = []
    for doc_id, candidates in sorted(by_doc.items()):
        for start in range(0, len(candidates), max_paragraphs_per_batch):
            chunk = tuple(candidates[start : start + max_paragraphs_per_batch])
            batches.append(ExtractionBatch(doc_id, chunk))
    return batches


_RELATION_EXTRACTION_PROMPT = """You are extracting facts from passages of a fantasy in-world archive, for a knowledge graph that already knows about specific entities and relations. Follow these rules exactly:

- Only report a fact between two entities that BOTH appear, character for character, in the "Known entities" list below.
- Only use a relation name from the "Known relations" list below - never invent one, never use a synonym or a variant spelling.
- Never report a fact between an entity and itself.
- Quote the exact sentence (verbatim, unmodified, no paraphrasing) from the passage that supports each fact, as "excerpt".
- If a passage does not clearly state a fact matching a known relation between two known entities, say nothing about that passage - do not force an answer.
- Do not extract facts with more than two entities (a "fought in X for Y" shape) - skip those.
- Reply with one JSON object per line (JSON Lines) and nothing else - no markdown fences, no explanation, no numbering. Fields: paragraph_id, subject, relation, object, excerpt.

Known entities:
{entities}

Known relations:
{relations}

Passages:
{passages}"""


def _relation_descriptions(relations: RelationMap) -> str:
    """relation name -> a couple of its corpus field names, as a hint.

    Built from the same `RelationMap` the router's own cue-word matching
    reads (`config/relations.yaml`), never a second vocabulary.
    """
    fields_by_relation: dict[str, list[str]] = {}
    for field_name, relation in relations.forward.items():
        fields_by_relation.setdefault(relation, []).append(field_name)
    for field_name, relation in relations.reverse.items():
        fields_by_relation.setdefault(relation, []).append(field_name)

    lines = []
    for relation in sorted(relations.inverses):
        examples = ", ".join(sorted(fields_by_relation.get(relation, []))[:3])
        lines.append(f"- {relation} (e.g. {examples})" if examples else f"- {relation}")
    return "\n".join(lines)


def _format_passages(batch: ExtractionBatch) -> str:
    return "\n".join(
        f"[P{i}] {candidate.unit.text}"
        for i, candidate in enumerate(batch.candidates, start=1)
    )


_PARAGRAPH_ID_RE = re.compile(r"(\d+)")
_WS_RE = re.compile(r"\s+")
_FENCE_RE = re.compile(r"^```\w*$")
_MD_BLOCK_PREFIX_RE = re.compile(r"^\s*(?:>+|#+)\s*", re.MULTILINE)
_MD_EMPHASIS_RE = re.compile(r"\*{1,3}|_{1,3}")


def _normalise_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _strip_markdown(text: str) -> str:
    """Drop markdown decoration the source corpus uses for emphasis and
    structure - `**bold**`, blockquote `>`/heading `#` line prefixes, and
    table-cell `|` pipes - so the substring check below compares wording,
    not formatting.

    Measured against the real corpus (2026-09-02): every "excerpt is not a
    substring of its paragraph" rejection among the candidate documents
    inspected turned out to be this, not paraphrasing - the model quotes
    `founded in 71 AS` for a source paragraph that reads
    `founded in **71 AS**`, correctly reproducing the words while dropping
    formatting it has no reason to preserve. Stripped from both sides
    (source and excerpt) before comparison, so this only ever makes the
    check more permissive, never less - a genuinely fabricated excerpt
    (docs/decisions.md's own worked case, `test_a_fabricated_excerpt_is_rejected`)
    still fails to match.
    """
    text = _MD_BLOCK_PREFIX_RE.sub("", text)
    text = _MD_EMPHASIS_RE.sub("", text)
    return text.replace("|", " ")


def _parse_paragraph_index(raw: object) -> int | None:
    match = _PARAGRAPH_ID_RE.search(str(raw))
    return int(match.group(1)) if match else None


def _validate_record(
    record: dict,
    by_index: dict[int, Candidate],
    known_entities: dict[str, str],
    relations: RelationMap,
) -> tuple[Fact | None, str]:
    index = _parse_paragraph_index(record.get("paragraph_id"))
    if index is None or index not in by_index:
        return None, f"unrecognised paragraph_id {record.get('paragraph_id')!r}"
    candidate = by_index[index]

    subject = str(record.get("subject", "")).strip()
    obj = str(record.get("object", "")).strip()
    relation = str(record.get("relation", "")).strip()
    excerpt = str(record.get("excerpt", "")).strip()

    subject_key = canonical_key(subject)
    object_key = canonical_key(obj)
    if subject_key not in known_entities:
        return None, f"subject {subject!r} is not a known entity"
    if object_key not in known_entities:
        return None, f"object {obj!r} is not a known entity"
    if subject_key == object_key:
        return None, f"subject and object are the same entity ({subject!r})"
    if relation not in relations.inverses:
        return None, f"relation {relation!r} is not a known relation"
    if not excerpt:
        return None, "no excerpt given"

    source_text = _normalise_ws(_strip_markdown(candidate.unit.text)).lower()
    if _normalise_ws(_strip_markdown(excerpt)).lower() not in source_text:
        return None, f"excerpt {excerpt!r} is not a substring of its paragraph"

    fact = Fact(
        subject=known_entities[subject_key],
        relation=relation,
        object=known_entities[object_key],
        object_type="entity",
        source_file=candidate.unit.canonical_doc_id,
        source_tier=candidate.unit.tier,
        extracted_by="ai_reading_assistant",
        source_excerpt=excerpt,
        confidence=FIXED_CONFIDENCE,
        field_name=f"ai_reading_assistant:{candidate.unit.locator}",
        assertion="asserts",
    )
    return fact, ""


def extract_facts_from_batch(
    batch: ExtractionBatch,
    known_entities: dict[str, str],
    relations: RelationMap,
    *,
    pool: object | None = None,
) -> tuple[list[Fact], list[str]]:
    """One model call for one batch. Returns (facts, rejection reasons).

    Raises:
        RuntimeError: If no pool is given and none can be built (no API
            key), or every model's quota is exhausted - same contract as
            `disambiguate.disambiguate`/`router._escalate_relation`, so
            callers already know to treat it as "could not extract here".
    """
    if pool is None:
        from shared.clients.openrouter import OpenRouterPool

        pool = OpenRouterPool()

    prompt = _RELATION_EXTRACTION_PROMPT.format(
        entities="\n".join(sorted(known_entities.values())),
        relations=_relation_descriptions(relations),
        passages=_format_passages(batch),
    )
    text, model = pool.generate(
        [prompt], description=f"relation extraction: {batch.canonical_doc_id}"
    )

    by_index = {i: c for i, c in enumerate(batch.candidates, start=1)}
    facts: list[Fact] = []
    rejected: list[str] = []

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or _FENCE_RE.match(line):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            rejected.append(f"line {line_no}: not valid JSON: {line[:100]!r}")
            continue
        if not isinstance(record, dict):
            rejected.append(f"line {line_no}: JSON was not an object")
            continue

        fact, reason = _validate_record(record, by_index, known_entities, relations)
        if fact is None:
            rejected.append(f"line {line_no}: {reason}")
            continue
        facts.append(fact)

    _LOGGER.info(
        "%s: %d fact(s) extracted by %s, %d line(s) rejected",
        batch.canonical_doc_id,
        len(facts),
        model,
        len(rejected),
    )
    if rejected:
        _LOGGER.info("%s: rejections: %s", batch.canonical_doc_id, rejected[:5])

    return facts, rejected


def run_all(
    evidence: list[EvidenceUnit],
    known_entities: dict[str, str],
    relations: RelationMap,
    *,
    max_paragraphs_per_batch: int = DEFAULT_MAX_PARAGRAPHS_PER_BATCH,
    pool: object | None = None,
    only_doc: str | None = None,
    skip_docs: frozenset[str] = frozenset(),
    on_document_done: Callable[[str, list[Fact]], None] | None = None,
) -> dict[str, list[Fact]]:
    """Prefilter, batch, and extract over the whole corpus (or one document).

    `skip_docs` lets a caller resume a partial run without re-spending
    quota on documents `data/facts/` already has output for (the runner
    script, `run_extraction.py`, is what actually checks the filesystem
    for that - this function just needs the resulting set of doc ids).

    `on_document_done`, if given, is called once a document's *last* batch
    completes (`build_batches` keeps one document's batches contiguous, so
    this is detectable without a second pass). This is what lets the
    runner script persist `data/facts/` incrementally, per document,
    rather than only at the very end - a real gap found by actually
    running this against the full corpus (docs/decisions.md ADR-026): a
    run covering ~90 documents holding everything in memory until the last
    one finishes would lose every already-completed document's real,
    spent-quota work if the process were interrupted partway through.

    Stops (rather than repeating the same failure on every remaining
    batch) if every model's quota is exhausted mid-run - already-collected
    facts for completed batches are returned, same "stop cleanly, resume
    later" shape as `extraction/src/ocr/ocr.py`'s `transcribe_all`.
    """
    by_doc = find_relation_candidates(evidence, known_entities)
    if only_doc is not None:
        by_doc = {k: v for k, v in by_doc.items() if k == only_doc}
    by_doc = {k: v for k, v in by_doc.items() if k not in skip_docs}
    batches = build_batches(by_doc, max_paragraphs_per_batch=max_paragraphs_per_batch)

    facts_by_doc: dict[str, list[Fact]] = {}
    for index, batch in enumerate(batches, start=1):
        _LOGGER.info(
            "[%d/%d] %s (%d paragraph(s))",
            index,
            len(batches),
            batch.canonical_doc_id,
            len(batch.candidates),
        )
        try:
            facts, _rejected = extract_facts_from_batch(
                batch, known_entities, relations, pool=pool
            )
        except RuntimeError as error:
            remaining = len(batches) - index + 1
            _LOGGER.info(
                "Stopping: %s. %d batch(es) not processed - re-run to resume, "
                "completed documents are cached.",
                error,
                remaining,
            )
            break
        facts_by_doc.setdefault(batch.canonical_doc_id, []).extend(facts)

        is_last_batch_for_doc = (
            index == len(batches)
            or batches[index].canonical_doc_id != batch.canonical_doc_id
        )
        if is_last_batch_for_doc and on_document_done is not None:
            on_document_done(batch.canonical_doc_id, facts_by_doc[batch.canonical_doc_id])

    return facts_by_doc
