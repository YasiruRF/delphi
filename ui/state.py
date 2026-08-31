"""The one cached, process-wide graph build.

`st.cache_resource` caches per decorated-function-identity - two separately
defined `def get_graph(): return build_graph()` functions (one per page
file) would each get their own cache entry and the graph would be built
twice, once per page. Defining it once, here, and importing it from both
`ui/app.py` and `ui/pages/1_Graph.py` is what keeps the build to once per
process, same guarantee the retired Flask `get_graph()` gave via a plain
module-level global (Architecture.md SS3.6: 267 edges needs no precomputed
shortcut, and rebuilding per request/page would be pure waste on top of
that).
"""

from __future__ import annotations

import streamlit as st

from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Graph


@st.cache_resource(show_spinner="Building the knowledge graph...")
def get_graph() -> Graph:
    return build_graph()
