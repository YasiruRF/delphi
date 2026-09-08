"""Architectural + escaping tests for the render layer (comparison dossier
"Two Routers, One Corpus" ss4) - mirrors Mithil's own
`test_render_does_not_import_the_engine_at_all` and escaping discipline.
"""

from __future__ import annotations

import pathlib

from ui import render

_RENDER_SOURCE = (pathlib.Path(__file__).resolve().parent.parent / "render.py").read_text(
    encoding="utf-8"
)


def test_render_does_not_import_the_engine_at_all():
    assert "from graph" not in _RENDER_SOURCE
    assert "import graph" not in _RENDER_SOURCE


def _sample_view(**overrides) -> dict:
    base = {
        "question": "Who is X?",
        "status": "answered",
        "status_gloss": "Exactly one answer.",
        "answerable": True,
        "text": "The answer.",
        "phrasing": "template",
        "model": None,
        "hops": [],
        "conflicts": [],
        "candidates": [],
        "cued": [],
        "start_name": "X",
        "escalated": False,
        "escalation_model": None,
    }
    base.update(overrides)
    return base


def test_every_dynamic_value_is_escaped():
    hostile_question = "<script>alert(1)</script>"
    view = _sample_view(question=hostile_question, text=hostile_question)
    page = render.page_answer(hostile_question, view, [])
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_the_index_page_has_the_form_and_examples():
    page = render.page_index()
    assert "<form" in page
    assert 'action="/ask"' in page
    assert render.EXAMPLE_QUESTIONS[0] in page


def test_a_decline_gets_the_decline_badge_not_ok():
    view = _sample_view(status="not_found", answerable=False)
    page = render.page_answer("A question", view, [])
    assert 'class="badge decline"' in page
    assert 'class="badge ok"' not in page


def test_an_answer_gets_the_ok_badge():
    view = _sample_view()
    page = render.page_answer("A question", view, [])
    assert 'class="badge ok"' in page


def test_conflicts_render_only_when_present():
    assert "Conflicts found" not in render.page_answer("q", _sample_view(), [])
    with_conflict = _sample_view(
        conflicts=[
            {
                "entity": "The Iron-Ring Cartel",
                "relation": "victor_of",
                "excluded_target": "The Purge of Blackport",
                "status": "excluded",
                "denial_sentence": None,
                "home_document": "wiki/the_iron_ring_cartel.md",
            }
        ]
    )
    page = render.page_answer("q", with_conflict, [])
    assert "Conflicts found" in page
    assert "The Purge of Blackport" in page


def test_candidates_render_as_links_not_auto_picked():
    view = _sample_view(
        status="ambiguous_entity",
        answerable=False,
        candidates=[{"name": "Isolde Mournvale", "similarity": 0.938}],
    )
    page = render.page_answer("Who is Isolde Mournvail?", view, [])
    assert "Isolde Mournvale" in page
    assert "0.938" in page


def test_the_processing_trace_only_appears_when_there_are_log_lines():
    assert "Processing trace" not in render.page_answer("q", _sample_view(), [])
    page = render.page_answer("q", _sample_view(), ["graph.src.query.router: resolved X"])
    assert "Processing trace" in page
    assert "graph.src.query.router" in page


def test_the_graph_page_shows_live_counts():
    page = render.page_graph("<svg></svg>", "<div>legend</div>", 117, 267)
    assert "117 entities, 267 edges." in page
