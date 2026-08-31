"""Regression tests for the same-tier relational conflict detector.

Pins the one measured case in the corpus (docs/decisions.md ADR-013
CORRECTION, docs/failures.md F-014) and the negative case that an earlier,
wrong version of this test class flagged by mistake.
"""

from __future__ import annotations

import pytest

from graph.src.graph_store.build import build_graph
from graph.src.trust.conflicts import find_relational_conflicts
from shared.settings import get_settings


@pytest.fixture(scope="module")
def graph():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    return build_graph()


def test_finds_the_one_measured_same_tier_conflict(graph):
    """1b_009: the Cartel's own page excludes the Purge from its victor list
    and says so in prose. Both pages are wiki/, tier 2 - authority.py cannot
    separate them, so this module must.
    """
    findings = find_relational_conflicts(graph, corpus_root=get_settings().require_corpus())
    matches = [
        f
        for f in findings
        if f.entity == "iron_ring_cartel" and f.excluded_target == "purge_of_blackport"
    ]
    assert len(matches) == 1
    finding = matches[0]
    assert finding.tier == 2
    assert finding.status == "denies"
    assert finding.denial_sentence is not None
    assert "victor" in finding.denial_sentence


def test_does_not_flag_a_faction_that_is_merely_silent(graph):
    """F-014's second bug: The Silent Choir has no victor row at all and
    states outcomes are not detailed - that is silence, not denial, and an
    earlier version of the underlying analysis mislabelled it as a conflict.
    1b_005/1b_022 depend on this staying a clean two-hop question.
    """
    findings = find_relational_conflicts(graph, corpus_root=get_settings().require_corpus())
    assert not any(f.entity == "the_silent_choir" for f in findings)


def test_structural_pass_without_corpus_root_still_finds_the_conflict(graph):
    """corpus_root is optional - omitting it should degrade to `excluded`
    rather than losing the finding entirely."""
    findings = find_relational_conflicts(graph, corpus_root=None)
    matches = [
        f
        for f in findings
        if f.entity == "iron_ring_cartel" and f.excluded_target == "purge_of_blackport"
    ]
    assert len(matches) == 1
    assert matches[0].status == "excluded"
    assert matches[0].denial_sentence is None


def test_reports_exactly_one_conflict_corpus_wide():
    """ADR-013 CORRECTION's own re-measurement: of six victor edges checked
    bidirectionally, four agree, one is contradicted, one is faction-silent.
    Only the contradicted one should surface here.
    """
    settings = get_settings()
    if not settings.corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    g = build_graph()
    findings = find_relational_conflicts(g, corpus_root=settings.require_corpus())
    assert len(findings) == 1
