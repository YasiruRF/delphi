"""Tests for `graph/src/graph_store/facts.py` and `build_graph()`'s
facts-merge pass (docs/decisions.md ADR-026).

`fact_to_edge` is a pure function - tested directly, no corpus needed.
`build_graph(facts_dir=...)` is exercised against the real corpus (skipped
if absent) to catch integration wiring, not just the pure conversion.
"""

from __future__ import annotations

import pytest

from graph.src.graph_store.build import build_graph
from graph.src.graph_store.facts import fact_to_edge
from shared.fact_schema import Fact, write_facts
from shared.settings import get_settings

KNOWN = {"ederon_fellgard": "Ederon Fellgard", "iron_ring_cartel": "The Iron-Ring Cartel"}


def _fact(**overrides) -> Fact:
    defaults = dict(
        subject="Ederon Fellgard",
        relation="member_of",
        object="The Iron-Ring Cartel",
        object_type="entity",
        source_file="chronicles/vol_i",
        source_tier=3,
        extracted_by="ai_reading_assistant",
        source_excerpt="Ederon Fellgard is loyal to the Iron-Ring Cartel.",
        confidence=0.6,
        field_name="ai_reading_assistant:para 3",
        assertion="asserts",
    )
    defaults.update(overrides)
    return Fact(**defaults)


# -- fact_to_edge, pure - no corpus needed -----------------------------------


def test_a_well_formed_fact_becomes_an_edge():
    edge = fact_to_edge(_fact(), KNOWN)
    assert edge is not None
    assert edge.source == "ederon_fellgard"
    assert edge.target == "iron_ring_cartel"
    assert edge.relation == "member_of"
    assert edge.tier == 3
    assert edge.extraction == "ai_reading_assistant"
    assert edge.assertion == "asserts"
    assert edge.raw == _fact().source_excerpt


def test_a_literal_object_fact_produces_no_edge():
    fact = _fact(object="391 AS", object_type="literal", relation="forged")
    assert fact_to_edge(fact, KNOWN) is None


def test_an_unknown_subject_produces_no_edge():
    fact = _fact(subject="Someone Not In The Graph")
    assert fact_to_edge(fact, KNOWN) is None


def test_an_unknown_object_produces_no_edge():
    fact = _fact(object="Somewhere Not In The Graph")
    assert fact_to_edge(fact, KNOWN) is None


def test_a_denial_stays_a_denial_on_the_edge():
    fact = _fact(assertion="denies", extracted_by="claim_extractor")
    edge = fact_to_edge(fact, KNOWN)
    assert edge.assertion == "denies"


def test_qualifier_and_year_carry_through():
    fact = _fact(qualifier="The Bleeding Crown", year=356, year_kind="since")
    edge = fact_to_edge(fact, KNOWN)
    assert edge.qualifier == "The Bleeding Crown"
    assert edge.year == 356
    assert edge.year_kind == "since"


# -- build_graph(facts_dir=...) integration, real corpus ---------------------


@pytest.fixture(scope="module")
def corpus_root():
    settings = get_settings()
    if not settings.corpus_path.is_dir():
        pytest.skip(f"Corpus not present at {settings.corpus_path}; see README.md")
    return settings.corpus_path


def test_build_graph_merges_a_facts_file(tmp_path, corpus_root):
    baseline = build_graph(facts_dir=None)
    assert "ederon_fellgard" in baseline.nodes

    write_facts(
        [_fact(relation="rival_of", object="The Leaden Accord")],
        tmp_path / "chronicles__example.jsonl",
    )
    merged = build_graph(facts_dir=tmp_path)

    new_edges = [
        e for e in merged.edges
        if e.extraction == "ai_reading_assistant" and e.relation == "rival_of"
    ]
    assert len(new_edges) == 1
    assert new_edges[0].source == "ederon_fellgard"
    assert new_edges[0].target == "leaden_accord"
    assert len(merged.edges) == len(baseline.edges) + 1
    assert len(merged.nodes) == len(baseline.nodes)  # both ends already existed


def test_build_graph_facts_merge_is_idempotent(tmp_path, corpus_root):
    write_facts(
        [_fact(relation="rival_of", object="The Leaden Accord")],
        tmp_path / "chronicles__example.jsonl",
    )
    first = build_graph(facts_dir=tmp_path)
    second = build_graph(facts_dir=tmp_path)
    assert len(first.edges) == len(second.edges)
    assert len(first.nodes) == len(second.nodes)


def test_an_unresolvable_fact_adds_no_node(tmp_path, corpus_root):
    write_facts(
        [_fact(subject="Totally Fictional Person Not In Corpus")],
        tmp_path / "chronicles__example2.jsonl",
    )
    baseline = build_graph(facts_dir=None)
    merged = build_graph(facts_dir=tmp_path)
    assert "totally_fictional_person_not_in_corpus" not in merged.nodes
    assert len(merged.nodes) == len(baseline.nodes)
    assert len(merged.edges) == len(baseline.edges)
