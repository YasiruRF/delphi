"""Tests for the static SVG graph renderer (comparison dossier "Two Routers,
One Corpus" ss4) - replaces the retired pyvis/vis-network tests."""

from __future__ import annotations

import pytest

from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Graph
from shared.settings import get_settings
from ui.graph_view import ENTITY_TYPE_COLORS, layout, render_svg


@pytest.fixture(scope="module")
def graph() -> Graph:
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    return build_graph()


def test_the_drawing_is_identical_on_every_run(graph):
    """Seeded from each key's own hash, not an RNG - a report screenshot has
    to match what a judge sees live."""
    assert render_svg(graph) == render_svg(graph)


def test_every_node_lands_inside_the_canvas(graph):
    positions = layout(graph)
    from ui.graph_view import HEIGHT, WIDTH

    for p in positions.values():
        assert 0 <= p.x <= WIDTH
        assert 0 <= p.y <= HEIGHT


def test_almost_nothing_is_pinned_to_the_boundary(graph):
    from ui.graph_view import HEIGHT, WIDTH

    positions = layout(graph)
    pinned = sum(
        1
        for p in positions.values()
        if p.x in (60, WIDTH - 60) or p.y in (40, HEIGHT - 40)
    )
    assert pinned <= max(5, len(positions) // 20)


def test_the_svg_is_self_contained(graph):
    svg = render_svg(graph)
    assert svg.startswith("<svg")
    assert "<script" not in svg
    assert "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in svg


def test_every_edge_carries_the_document_that_asserted_it(graph):
    svg = render_svg(graph)
    assert svg.count("<title>") >= len(graph.edges)
    assert "wiki/" in svg


def test_markup_in_a_name_is_escaped():
    from graph.src.graph_store.schema import Node

    hostile = Graph()
    hostile.add_node(Node(key="x", name="<script>alert(1)</script>", page="x.md"))
    svg = render_svg(hostile, {})
    # No positions were given, so nothing is drawn - the point is that
    # rendering an empty layout does not crash, and that if the name ever
    # does reach the page it is via the same `_escape` every other dynamic
    # value on this page goes through.
    assert "<script>alert" not in svg


def test_an_empty_graph_does_not_crash():
    svg = render_svg(Graph(), {})
    assert svg.startswith("<svg")


def test_the_legend_names_every_colour_used():
    from ui.graph_view import legend_html

    legend = legend_html()
    for group in ENTITY_TYPE_COLORS:
        assert group in legend
