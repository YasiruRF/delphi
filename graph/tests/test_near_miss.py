"""Tests for deterministic near-miss entity reporting (comparison dossier
"Two Routers, One Corpus" ss2) - ported from Mithil's `src/query/resolve.py`
fuzzy tier, adapted to this project's own entity_resolution package.
"""

from __future__ import annotations

import pytest

from graph.src.entity_resolution import near_miss
from graph.src.entity_resolution.disambiguate import find_entity_mentions
from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Graph, Node
from graph.src.query.router import route_question
from shared.settings import get_settings


@pytest.fixture()
def toy_graph() -> Graph:
    graph = Graph()
    graph.add_node(Node(key="halvard_crowhurst", name="Halvard Crowhurst", page="halvard_crowhurst.md"))
    graph.add_node(Node(key="gloamreach", name="Gloamreach", page="gloamreach.md"))
    return graph


def test_a_close_typo_is_reported_with_a_similarity_score(toy_graph):
    candidates = near_miss.best_near_miss("Who is Halvard Crowhurs?", toy_graph)
    assert candidates
    assert candidates[0].name == "Halvard Crowhurst"
    assert candidates[0].similarity >= near_miss.SUGGESTION_FLOOR


def test_a_lowercase_typo_is_still_caught(toy_graph):
    """Ported specifically because Mithil measured this gap: a naive
    capitalised-span scan misses a typo nobody capitalised."""
    candidates = near_miss.best_near_miss("who is halvard crowhurs", toy_graph)
    assert candidates
    assert candidates[0].name == "Halvard Crowhurst"


def test_an_exact_match_produces_no_near_miss(toy_graph):
    """Once a mention resolves exactly, this is not a spelling question -
    near_miss must not second-guess a correct name."""
    assert near_miss.best_near_miss("Who is Halvard Crowhurst?", toy_graph) == ()


def test_ordinary_prose_with_no_name_produces_nothing(toy_graph):
    assert near_miss.best_near_miss("What did nobody ever ask about?", toy_graph) == ()


def test_candidates_never_exceed_the_fuzzy_limit(toy_graph):
    candidates = near_miss.best_near_miss("Who is Halvard Crowhurs?", toy_graph)
    assert len(candidates) <= near_miss.FUZZY_LIMIT


# --------------------------------------------------------------------------
# Wired into the router: reported without spending a model call
# --------------------------------------------------------------------------


class _ExplodingPool:
    """A fake model pool that fails the test if it is ever called - proves
    the near-miss path short-circuits before any escalation."""

    def generate(self, *args, **kwargs):
        raise AssertionError("A model call was made; near-miss should have short-circuited it.")


def test_router_reports_a_near_miss_without_calling_the_model(toy_graph):
    result = route_question(toy_graph, "Who is Halvard Crowhurs?", pool=_ExplodingPool())
    assert result.status == "ambiguous_entity"
    assert result.candidates
    assert result.candidates[0].name == "Halvard Crowhurst"


@pytest.fixture(scope="module")
def real_graph():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    return build_graph()


def test_a_real_corpus_typo_is_reported(real_graph):
    """A one-letter typo of a real dev-question subject (Isolde Mournvale,
    1b_005) - reported deterministically, never auto-picked."""
    assert not find_entity_mentions(real_graph, "Who is Isolde Mournvail?")
    result = route_question(real_graph, "Who is Isolde Mournvail?", pool=_ExplodingPool())
    assert result.status == "ambiguous_entity"
    assert any(c.name == "Isolde Mournvale" for c in result.candidates)
