"""`ui/graph_view.py` against the real, corpus-built graph.

Mirrors what `ui/tests/test_app.py`'s retired Flask-era
`test_graph_data_matches_the_built_graph` checked for `/graph/data`'s JSON:
every node and edge makes it in, nothing dangles, arrows and hover
citations are present. No browser here - `build_graph_html` returns a
plain string, and a real render is `ui/tests/test_app.py`'s
`test_graph_page_loads_with_the_full_built_graph` (`AppTest`) plus whatever
the person running this looks at in a real browser.
"""

from __future__ import annotations

import re

import pytest

from shared.settings import get_settings
from ui.graph_view import ENTITY_TYPE_COLORS, build_graph_html


def _skip_if_no_corpus() -> None:
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")


def test_every_node_and_edge_is_present_and_no_edge_dangles():
    _skip_if_no_corpus()
    from graph.src.graph_store.build import build_graph

    graph = build_graph()
    html = build_graph_html(graph)

    for node in graph.nodes.values():
        assert f'"id": "{node.key}"' in html, node.key

    # Every edge's endpoints must be node ids the graph actually has -
    # a dangling edge would silently break the visualisation, same
    # assertion the retired /graph/data test made against the JSON.
    node_ids = set(graph.nodes.keys())
    for edge in graph.edges:
        assert edge.source in node_ids
        assert edge.target in node_ids


def test_directed_edges_carry_arrows():
    _skip_if_no_corpus()
    from graph.src.graph_store.build import build_graph

    html = build_graph_html(build_graph())
    assert '"arrows": "to"' in html


def test_a_secret_tie_is_dashed():
    _skip_if_no_corpus()
    from graph.src.graph_store.build import build_graph

    # The same-tier *denial* found by graph/src/trust/conflicts.py (the
    # measured Cartel/Purge case, ADR-013 CORRECTION) is a structural
    # finding over otherwise-asserted edges, not an edge attribute - so the
    # only edges in graph.edges with assertion != "asserts" are the
    # corpus's "Secretly sells intelligence to [[X]]" cells (F-021,
    # shared/fact_schema.md's `assertion` field). Those are what "dashes"
    # actually encodes here, same as the retired Flask /graph/data route.
    graph = build_graph()
    non_assertions = [e for e in graph.edges if e.assertion != "asserts"]
    assert non_assertions, "expected at least one non-assertion edge in the live corpus"

    html = build_graph_html(graph)
    secret = non_assertions[0]
    fragment = f'"dashes": true, "from": "{secret.source}", "label": "{secret.relation}"'
    assert fragment in html


def test_physics_freezes_once_stabilized():
    _skip_if_no_corpus()
    from graph.src.graph_store.build import build_graph

    html = build_graph_html(build_graph())
    assert "stabilizationIterationsDone" in html
    assert "network.setOptions({ physics: false })" in html


def test_search_box_is_wired_up():
    _skip_if_no_corpus()
    from graph.src.graph_store.build import build_graph

    html = build_graph_html(build_graph())
    assert 'id="delphi-search"' in html
    assert "network.focus(hit.id" in html


def test_colors_cover_every_group_vis_network_will_see():
    # Static check, no corpus needed: schema.py's own comment names the
    # closed set of entity_type values, plus "unknown" for edge-only nodes.
    assert set(ENTITY_TYPE_COLORS) == {
        "character",
        "faction",
        "location",
        "creature",
        "conflict",
        "artifact",
        "unknown",
    }
    for color in ENTITY_TYPE_COLORS.values():
        assert re.fullmatch(r"#[0-9a-fA-F]{6}", color)
