"""Tests for `extraction/src/extractor/prose.py`.

No network is touched: the "model" backend is a fake pool injected via
`extract_facts_from_batch(..., pool=...)`/`run_all(..., pool=...)`, same
boundary `graph/tests/test_answer_writer.py` uses for `OpenRouterPool`.
"""

from __future__ import annotations

from extraction.src.extractor.prose import (
    Candidate,
    ExtractionBatch,
    build_batches,
    extract_facts_from_batch,
    find_relation_candidates,
    run_all,
)
from extraction.src.parsers.pipeline import EvidenceUnit
from graph.src.graph_store.build import RelationMap

KNOWN_ENTITIES = {
    "ederon_fellgard": "Ederon Fellgard",
    "iron_ring_cartel": "The Iron-Ring Cartel",
    "the_leaden_accord": "The Leaden Accord",
}

RELATIONS = RelationMap(
    forward={"Member of": "member_of"},
    reverse={"Members": "member_of"},
    inverses={"member_of": "has_member", "victor_of": "won_by"},
    attributes=frozenset(),
)


def _unit(
    text: str,
    *,
    collection: str = "chronicles",
    kind: str = "paragraph",
    doc_id: str = "chronicles/vol_i",
    index: int = 0,
    tier: int = 3,
) -> EvidenceUnit:
    return EvidenceUnit(
        evidence_id=f"{doc_id}#{index}",
        canonical_doc_id=doc_id,
        collection=collection,
        locator=f"para {index}",
        kind=kind,
        text=text,
        tier=tier,
        subtier=1,
        doctype=None,
        subject_slug=None,
        display_asset=None,
    )


class _FakePool:
    def __init__(self, text: str, model: str = "fake/model") -> None:
        self._text = text
        self._model = model
        self.prompts: list[str] = []

    def generate(self, contents, **kwargs):
        self.prompts.append("\n".join(contents))
        return self._text, self._model


class _RaisingPool:
    def generate(self, *args, **kwargs):
        raise RuntimeError("OPENROUTER_API_KEY is not set.")


# -- find_relation_candidates ------------------------------------------------


def test_a_paragraph_with_two_known_entities_is_a_candidate():
    units = [_unit("Ederon Fellgard reported to the Iron-Ring Cartel.")]
    by_doc = find_relation_candidates(units, KNOWN_ENTITIES)
    assert list(by_doc) == ["chronicles/vol_i"]
    assert len(by_doc["chronicles/vol_i"]) == 1
    assert by_doc["chronicles/vol_i"][0].entity_keys == {
        "ederon_fellgard", "iron_ring_cartel",
    }


def test_a_paragraph_with_one_or_zero_known_entities_is_not_a_candidate():
    units = [
        _unit("Ederon Fellgard walked alone.", index=0),
        _unit("Nothing relevant here at all.", index=1),
    ]
    by_doc = find_relation_candidates(units, KNOWN_ENTITIES)
    assert by_doc == {}


def test_wiki_and_non_paragraph_units_are_excluded():
    units = [
        _unit(
            "Ederon Fellgard reported to the Iron-Ring Cartel.",
            collection="wiki", doc_id="wiki/ederon_fellgard.md",
        ),
        _unit(
            "Ederon Fellgard reported to the Iron-Ring Cartel.",
            kind="heading",
        ),
    ]
    assert find_relation_candidates(units, KNOWN_ENTITIES) == {}


# -- build_batches ------------------------------------------------------------


def test_build_batches_keeps_every_candidate_exactly_once():
    candidates = [
        Candidate(_unit("x", index=i), frozenset({"ederon_fellgard"}))
        for i in range(95)
    ]
    batches = build_batches({"doc": candidates}, max_paragraphs_per_batch=40)
    assert len(batches) == 3
    assert sum(len(b.candidates) for b in batches) == 95
    seen_ids = {id(c) for b in batches for c in b.candidates}
    assert len(seen_ids) == 95


# -- extract_facts_from_batch --------------------------------------------------


def _batch(text: str, doc_id: str = "chronicles/vol_i") -> ExtractionBatch:
    candidate = Candidate(
        _unit(text, doc_id=doc_id),
        frozenset({"ederon_fellgard", "iron_ring_cartel"}),
    )
    return ExtractionBatch(doc_id, (candidate,))


def test_a_well_formed_line_produces_a_fact():
    batch = _batch("Ederon Fellgard is loyal to the Iron-Ring Cartel above all else.")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Ederon Fellgard is loyal to the '
        'Iron-Ring Cartel above all else."}'
    )
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(line)
    )
    assert rejected == []
    assert len(facts) == 1
    fact = facts[0]
    assert fact.subject == "Ederon Fellgard"
    assert fact.object == "The Iron-Ring Cartel"
    assert fact.relation == "member_of"
    assert fact.extracted_by == "ai_reading_assistant"
    assert fact.assertion == "asserts"
    assert fact.confidence == 0.6
    assert fact.source_file == "chronicles/vol_i"


def test_an_unknown_entity_is_rejected():
    batch = _batch("Ederon Fellgard met a stranger.")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "Someone Not In The Graph", "excerpt": "Ederon Fellgard met a stranger."}'
    )
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(line)
    )
    assert facts == []
    assert "not a known entity" in rejected[0]


def test_an_unknown_relation_is_rejected():
    batch = _batch("Ederon Fellgard despises the Iron-Ring Cartel.")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "despises", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Ederon Fellgard despises the '
        'Iron-Ring Cartel."}'
    )
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(line)
    )
    assert facts == []
    assert "not a known relation" in rejected[0]


def test_a_fabricated_excerpt_is_rejected():
    batch = _batch("Ederon Fellgard is loyal to the Iron-Ring Cartel.")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "This sentence was never actually written."}'
    )
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(line)
    )
    assert facts == []
    assert "not a substring" in rejected[0]


def test_an_excerpt_missing_the_sources_markdown_emphasis_is_accepted():
    # Real corpus shape (2026-09-02): source prose wraps the fact-bearing
    # words in **bold**; the model quotes the words without the markdown.
    batch = _batch("Ederon Fellgard is loyal to **the Iron-Ring Cartel** above all else.")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Ederon Fellgard is loyal to the '
        'Iron-Ring Cartel above all else."}'
    )
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(line)
    )
    assert rejected == []
    assert len(facts) == 1


def test_an_excerpt_missing_the_sources_table_pipes_is_accepted():
    batch = _batch("| Subject | Ederon Fellgard |\n| Allegiance | member of the Iron-Ring Cartel |")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Allegiance member of the Iron-Ring Cartel"}'
    )
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(line)
    )
    assert rejected == []
    assert len(facts) == 1


def test_a_malformed_json_line_is_skipped_not_fatal():
    batch = _batch("Ederon Fellgard is loyal to the Iron-Ring Cartel.")
    good_line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Ederon Fellgard is loyal to the '
        'Iron-Ring Cartel."}'
    )
    text = "not json at all\n" + good_line
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(text)
    )
    assert len(facts) == 1
    assert any("not valid JSON" in r for r in rejected)


def test_markdown_fences_around_the_reply_do_not_break_parsing():
    batch = _batch("Ederon Fellgard is loyal to the Iron-Ring Cartel.")
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Ederon Fellgard is loyal to the '
        'Iron-Ring Cartel."}'
    )
    text = f"```json\n{line}\n```"
    facts, rejected = extract_facts_from_batch(
        batch, KNOWN_ENTITIES, RELATIONS, pool=_FakePool(text)
    )
    assert len(facts) == 1
    assert rejected == []


def test_only_the_closed_vocabulary_reaches_the_prompt():
    batch = _batch("Ederon Fellgard is loyal to the Iron-Ring Cartel.")
    pool = _FakePool("")
    extract_facts_from_batch(batch, KNOWN_ENTITIES, RELATIONS, pool=pool)
    prompt = pool.prompts[0]
    for name in KNOWN_ENTITIES.values():
        assert name in prompt
    for relation in RELATIONS.inverses:
        assert relation in prompt


# -- run_all ------------------------------------------------------------------


def test_run_all_stops_cleanly_when_every_model_is_exhausted():
    units = [_unit("Ederon Fellgard reported to the Iron-Ring Cartel.")]
    facts_by_doc = run_all(units, KNOWN_ENTITIES, RELATIONS, pool=_RaisingPool())
    assert facts_by_doc == {}


def test_run_all_calls_on_document_done_once_per_document_not_per_batch():
    units = [
        _unit("Ederon Fellgard reported to the Iron-Ring Cartel.", doc_id="chronicles/a", index=0),
        _unit("Ederon Fellgard reported to the Iron-Ring Cartel.", doc_id="chronicles/a", index=1),
        _unit("Ederon Fellgard reported to the Iron-Ring Cartel.", doc_id="chronicles/b", index=0),
    ]
    line = (
        '{"paragraph_id": "P1", "subject": "Ederon Fellgard", "relation": "member_of", '
        '"object": "The Iron-Ring Cartel", "excerpt": "Ederon Fellgard reported to the '
        'Iron-Ring Cartel."}'
    )
    calls: list[tuple[str, int]] = []
    run_all(
        units, KNOWN_ENTITIES, RELATIONS,
        max_paragraphs_per_batch=1,  # forces 2 batches for "a"'s 2 candidates
        pool=_FakePool(line),
        on_document_done=lambda doc_id, facts: calls.append((doc_id, len(facts))),
    )
    # "a" gets one call with both its batches' facts already combined, not
    # two separate calls - the whole point is per-document persistence.
    assert calls == [("chronicles/a", 2), ("chronicles/b", 1)]


def test_run_all_skips_docs_already_done():
    units = [
        _unit("Ederon Fellgard reported to the Iron-Ring Cartel.", doc_id="chronicles/a"),
        _unit("Ederon Fellgard reported to the Iron-Ring Cartel.", doc_id="chronicles/b"),
    ]
    facts_by_doc = run_all(
        units, KNOWN_ENTITIES, RELATIONS,
        pool=_FakePool(""), skip_docs=frozenset({"chronicles/a"}),
    )
    # Only "chronicles/b" should have been attempted at all.
    assert "chronicles/a" not in facts_by_doc
