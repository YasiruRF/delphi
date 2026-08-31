"""Tests for entity-mention resolution.

Pins a measured, live bug (found by asking the running system an unscripted
question, not by a unit test - see `question_tokens`'s own docstring):
dropping every "the" token broke matching names that carry "the" as a
title, not a leading article.
"""

from __future__ import annotations

import pytest

from graph.src.entity_resolution.disambiguate import find_entity_mentions, question_tokens
from graph.src.graph_store.schema import Graph, Node


@pytest.fixture()
def toy_graph() -> Graph:
    graph = Graph()
    for key, name, page in [
        ("cerys_sablewood_the_ashen", "Cerys Sablewood the Ashen", "cerys.md"),
        ("iron_ring_cartel", "The Iron-Ring Cartel", "cartel.md"),
        ("alice", "Alice", "alice.md"),
    ]:
        graph.add_node(Node(key=key, name=name, page=page))
    return graph


def test_question_tokens_no_longer_drops_the():
    """Regression: an earlier version dropped every 'the', which broke
    matching a name that carries it as a title rather than an article."""
    assert "the" in question_tokens("Cerys Sablewood the Ashen wields a relic")


def test_resolves_a_name_that_carries_the_as_a_title_not_an_article(toy_graph):
    mentions = find_entity_mentions(
        toy_graph, "Where is the relic that Cerys Sablewood the Ashen wields kept?"
    )
    assert [m.key for m in mentions] == ["cerys_sablewood_the_ashen"]


def test_a_leading_article_in_the_question_still_matches_a_key_with_none(toy_graph):
    """The node's own key has no leading 'the' (stripped by canonical_key at
    build time); a question that says "the Iron-Ring Cartel" must still
    match, since the sliding-window search finds the key's tokens starting
    one word in - no stopword dropping required for this case either."""
    mentions = find_entity_mentions(toy_graph, "Tell me about the Iron-Ring Cartel.")
    assert [m.key for m in mentions] == ["iron_ring_cartel"]


def test_no_mentions_for_a_question_naming_nobody_known(toy_graph):
    assert find_entity_mentions(toy_graph, "What did nobody ever ask about?") == []
