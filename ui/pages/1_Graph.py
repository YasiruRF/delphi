"""The whole built graph - every node, every edge, arrows on. Force-directed,
colored by `Node.entity_type`, hoverable for each edge's source citation.
See `ui/graph_view.py` for how the HTML is built (pyvis/vis-network) - this
file only lays the page out around it.

A Streamlit "page" file: auto-discovered from `ui/pages/` because it sits
next to the main script (`ui/app.py`), per Streamlit's own multipage
convention - not wired up by hand anywhere.
"""

from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

from ui.graph_view import ENTITY_TYPE_COLORS, build_graph_html
from ui.state import get_graph

st.set_page_config(page_title="Delphi - Graph", page_icon="\U0001f578️", layout="wide")


@st.cache_data(show_spinner="Laying out the graph...")
def _graph_html(node_count: int, edge_count: int) -> str:
    # Cached on (node_count, edge_count) rather than the Graph object itself
    # (which is not hashable) - the graph is built once per process
    # (ui/state.py) and never mutated afterwards, so its size is a stable
    # enough cache key for this process's lifetime.
    return build_graph_html(get_graph())


graph = get_graph()
relation_count = len({edge.relation for edge in graph.edges})

st.title("Delphi — the knowledge graph")
st.caption(f"{len(graph.nodes)} entities, {len(graph.edges)} edges, {relation_count} relations.")

legend = "&nbsp;&nbsp;&nbsp;".join(
    f'<span style="display:inline-block;width:0.7rem;height:0.7rem;border-radius:50%;'
    f'background:{color};margin-right:0.35rem;"></span>{group}'
    for group, color in ENTITY_TYPE_COLORS.items()
)
st.markdown(
    f'<div style="font-size:0.82rem;color:#8a8172;margin-bottom:0.6rem;">{legend}</div>',
    unsafe_allow_html=True,
)

st.iframe(_graph_html(len(graph.nodes), len(graph.edges)), height=760)
