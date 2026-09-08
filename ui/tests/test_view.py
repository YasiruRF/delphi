"""Architectural + behavioural tests for the view layer (comparison dossier
"Two Routers, One Corpus" ss4) - mirrors Mithil's own import-boundary
discipline for `src/ui/view.py`.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from graph.src.answer.writer import write_answer
from graph.src.graph_store.build import build_graph
from graph.src.query.router import route_question
from shared.settings import get_settings
from ui.view import build_view

_VIEW_PATH = pathlib.Path(__file__).resolve().parent.parent / "view.py"


def _imported_modules() -> set[str]:
    tree = ast.parse(_VIEW_PATH.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_view_imports_only_the_response_contract():
    """view.py may only import the two result types it adapts - never the
    reasoning modules that produced them (traverse, trust, entity_resolution)."""
    assert _imported_modules() - {"__future__"} == {
        "graph.src.answer.writer", "graph.src.query.router",
    }


class _RaisingPool:
    """No network is touched: forces the deterministic template phrasing
    path, exactly as `OpenRouterPool` raises for a missing key or an
    exhausted rotation (mirrors `graph/tests/test_answer_writer.py`)."""

    def generate(self, *args, **kwargs):
        raise RuntimeError("OPENROUTER_API_KEY is not set.")


@pytest.fixture(scope="module")
def real_graph():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    return build_graph()


def _view_for(real_graph, question: str) -> dict:
    router_result = route_question(
        real_graph, question, corpus_root=get_settings().require_corpus()
    )
    answer = write_answer(router_result, question, real_graph, pool=_RaisingPool())
    return build_view(router_result, answer)


def test_a_known_good_question_returns_the_evidence_trail(real_graph):
    view = _view_for(
        real_graph,
        "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
    )
    assert view["answerable"]
    assert "The Leaden Accord" in view["text"]
    relations = {h["relation"] for h in view["hops"]}
    assert {"member_of", "victor_of"} <= relations
    documents = {h["document"] for h in view["hops"]}
    assert "wiki/ederon_fellgard.md" in documents


def test_a_conflict_is_surfaced_when_the_answer_touches_one(real_graph):
    view = _view_for(
        real_graph,
        "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
    )
    assert view["conflicts"]
    assert any(c["excluded_target"] == "The Purge of Blackport" for c in view["conflicts"])


def test_an_unanswerable_question_is_marked_not_answerable(real_graph):
    view = _view_for(real_graph, "What did nobody in the archive ever ask about?")
    assert not view["answerable"]
    assert view["status"] == "unresolved_entity"


def test_view_returns_plain_json_serialisable_data(real_graph):
    import json

    view = _view_for(real_graph, "Who is Ederon Fellgard?")
    json.dumps(view)  # must not raise
