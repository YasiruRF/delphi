"""The one cached, process-wide graph build.

**Rewritten 2026-09-08** (comparison dossier "Two Routers, One Corpus" ss4):
was `st.cache_resource` under Streamlit; `ui/server.py` now builds one
`Engine` per process and holds the graph as a plain attribute, so this
module is just the shared entry point both the server and any script/test
that wants the same graph without rebuilding it should call. A plain
module-level cache (not a class attribute) keeps that guarantee even if
something outside `Engine` calls `get_graph()` directly.
"""

from __future__ import annotations

from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Graph

_graph: Graph | None = None


def get_graph() -> Graph:
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph
