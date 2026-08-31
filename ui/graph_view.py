"""Renders the whole built graph as a self-contained, interactive HTML
fragment (pyvis, wrapping vis-network) for embedding via
`st.components.v1.html`.

Owned entirely by ui/, not graph_store - serialising the graph for one
particular JS visualisation library is a rendering concern, not a graph
concern (ui/README.md's own stated boundary; unchanged by the Flask ->
Streamlit switch, ADR-025). This replaces the retired
`ui/templates/graph.html` Jinja/vis-network template - same colors, same
"freeze physics once the layout settles" behaviour, same hover citations
and directed arrows, same search-and-focus box - pyvis just generates the
vis-network JS instead of it being hand-written here.
"""

from __future__ import annotations

import json

from pyvis.network import Network

from graph.src.graph_store.schema import Graph

#: vis-network's built-in node coloring reads a "group" string per node -
#: these keys match Node.entity_type exactly (graph/src/graph_store/schema.py's
#: own comment: "character | faction | location | creature | conflict |
#: artifact | None"), plus "unknown" for the ~third of nodes that are
#: edge-only (mentioned as a link target, no wiki page of their own).
ENTITY_TYPE_COLORS = {
    "character": "#7a3b2e",
    "faction": "#3c6e47",
    "location": "#3b5a7a",
    "creature": "#a85b1f",
    "conflict": "#6a4c93",
    "artifact": "#2f7a6e",
    "unknown": "#8a8172",
}

#: pyvis names its network variable "network" in the generated JS,
#: unconditionally - not a public API, but stable enough across pyvis
#: releases to anchor two string edits: freezing physics once the layout
#: settles, and wiring up the search box below. If a future pyvis version
#: renames it, `test_graph_view.py`'s HTML-content assertions catch it.
_NETWORK_CTOR = "network = new vis.Network(container, data, options);"

_FREEZE_SNIPPET = (
    _NETWORK_CTOR
    + "\n                  "
    + "network.once('stabilizationIterationsDone', "
    + "function () { network.setOptions({ physics: false }); });"
)

_SEARCH_BAR_HTML = """
<div style="padding: 0.5rem 0.75rem; font-family: sans-serif;">
  <input id="delphi-search" type="text" placeholder="Find an entity by name..."
         autocomplete="off"
         style="font-size: 0.9rem; padding: 0.3rem 0.6rem; border: 1px solid #d8cfbe;
                border-radius: 4px; width: 16rem;">
</div>
"""

_SEARCH_JS = """
              var searchBox = document.getElementById('delphi-search');
              if (searchBox) {
                searchBox.addEventListener('input', function () {
                  var q = searchBox.value.trim().toLowerCase();
                  if (!q) { return; }
                  var hit = nodes.get().find(function (n) {
                    return n.label.toLowerCase().includes(q);
                  });
                  if (hit) {
                    network.selectNodes([hit.id]);
                    network.focus(hit.id, {scale: 1.3, animation: {duration: 400}});
                  }
                });
              }
"""

_VIS_OPTIONS = {
    "nodes": {"shape": "dot", "size": 12, "font": {"size": 12, "color": "#1c1a17"}},
    "edges": {
        "arrows": {"to": {"enabled": True, "scaleFactor": 0.5}},
        "font": {"size": 9, "color": "#8a8172", "strokeWidth": 0, "align": "middle"},
        "color": {"color": "#c9bfae", "highlight": "#7a3b2e"},
        "smooth": {"type": "continuous"},
    },
    "physics": {
        "solver": "forceAtlas2Based",
        "forceAtlas2Based": {
            "gravitationalConstant": -60,
            "springLength": 90,
            "avoidOverlap": 0.6,
        },
        "stabilization": {"iterations": 200},
    },
    "interaction": {"hover": True, "tooltipDelay": 120},
}


def _node_title(node) -> str:
    group = node.entity_type or "unknown"
    page_line = (
        f"\n{node.page}"
        if node.page
        else "\n(no wiki page of its own - mentioned as a link target)"
    )
    return f"{node.name} ({group}){page_line}"


def build_graph_html(graph: Graph, *, height: str = "720px") -> str:
    """The whole graph as a self-contained HTML fragment, all nodes and edges.

    No sampling, no "top N by degree" trimming - every node in `graph.nodes`
    and every edge in `graph.edges` is added. Edges are directed (arrows on),
    labeled by relation, hoverable for their source citation, and dashed
    whenever the edge's own assertion is not a plain "asserts" (the
    corpus's "Secretly sells intelligence to [[X]]" cells, in practice - a
    same-tier *denial* like the measured Cartel/Purge one is a structural
    finding `graph/src/trust/conflicts.py` layers on top of otherwise-
    asserted edges, not an edge attribute).
    """
    net = Network(
        height=height,
        width="100%",
        directed=True,
        cdn_resources="remote",
        bgcolor="#faf6ef",
        font_color="#1c1a17",
    )

    for node in graph.nodes.values():
        group = node.entity_type or "unknown"
        net.add_node(
            node.key,
            label=node.name,
            group=group,
            title=_node_title(node),
            color=ENTITY_TYPE_COLORS.get(group, ENTITY_TYPE_COLORS["unknown"]),
        )

    for edge in graph.edges:
        net.add_edge(
            edge.source,
            edge.target,
            label=edge.relation,
            title=f"{edge.document} - {edge.field_name} (row {edge.row}): {edge.raw}",
            dashes=edge.assertion != "asserts",
            arrows="to",
        )

    net.set_options(json.dumps(_VIS_OPTIONS))

    html = net.generate_html(notebook=False)
    if _NETWORK_CTOR not in html:
        raise RuntimeError(
            "pyvis's generated HTML no longer contains the expected "
            "network-construction line - the physics-freeze and search "
            "wiring below silently would not apply. See ui/graph_view.py."
        )
    html = html.replace(_NETWORK_CTOR, _FREEZE_SNIPPET, 1)
    html = html.replace(
        '<div id="mynetwork" class="card-body"></div>',
        _SEARCH_BAR_HTML + '<div id="mynetwork" class="card-body"></div>',
        1,
    )
    html = html.replace("drawGraph();", "drawGraph();\n" + _SEARCH_JS, 1)
    return html
