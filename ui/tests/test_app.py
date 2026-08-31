"""Streamlit `AppTest` checks for the demo UI - no browser, no network.

`AppTest` runs the script in-process and gives back the rendered element
tree, the same boundary `ui.app.test_client()` gave the retired Flask
tests. The graph is built once per `AppTest.run()` against the real corpus
(`ui.state.get_graph` is `st.cache_resource`-cached, so repeated runs in one
process do not rebuild it), and every test here is skipped if the corpus is
not present, same as before.
"""

from __future__ import annotations

import pathlib

import pytest
from streamlit.testing.v1 import AppTest

from shared.settings import get_settings

#: AppTest.from_file resolves a relative path against the *calling test
#: file's* directory, not the repo root or cwd - absolute paths sidestep
#: that entirely and keep this file runnable via `pytest ui/tests/` from
#: anywhere.
_UI_DIR = pathlib.Path(__file__).resolve().parent.parent
APP_PATH = _UI_DIR / "app.py"
GRAPH_PAGE_PATH = _UI_DIR / "pages" / "1_Graph.py"


def _skip_if_no_corpus() -> None:
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")


def _ask(question: str):
    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    at.text_area(key="question").set_value(question)
    ask_button = next(b for b in at.button if b.label == "Ask")
    ask_button.click().run()
    return at


def test_index_page_loads():
    _skip_if_no_corpus()
    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    assert not at.exception
    assert any(t.value == "Delphi" for t in at.title)
    assert any(b.label == "Ask" for b in at.button)


def test_a_known_good_question_returns_the_evidence_trail():
    _skip_if_no_corpus()
    at = _ask(
        "Which accord was ultimately won by the faction of which "
        "Ederon Fellgard is a member?"
    )
    assert not at.exception
    page = "\n".join(m.value for m in at.markdown)
    assert "The Leaden Accord" in page
    assert "member_of" in page
    assert "victor_of" in page
    # Evidence trail must show where each hop came from, not just the answer.
    assert "wiki/ederon_fellgard.md" in page


def test_a_conflict_is_shown_when_the_answer_touches_one():
    _skip_if_no_corpus()
    at = _ask(
        "Which accord was ultimately won by the faction of which "
        "Ederon Fellgard is a member?"
    )
    page = "\n".join(m.value for m in at.markdown)
    warnings = "\n".join(w.value for w in at.warning)
    assert "Purge of Blackport" in (page + warnings)
    assert "denies" in (page + warnings)


def test_an_unanswerable_question_gets_an_honest_response_not_a_guess():
    _skip_if_no_corpus()
    at = _ask("What did nobody ever ask about?")
    assert not at.exception
    page = "\n".join(m.value for m in at.markdown).lower()
    assert "unresolved entity" in page or "does not name an entity" in page


def test_an_empty_question_does_not_crash():
    _skip_if_no_corpus()
    at = AppTest.from_file(APP_PATH, default_timeout=120)
    at.run()
    ask_button = next(b for b in at.button if b.label == "Ask")
    ask_button.click().run()
    assert not at.exception
    assert any("question first" in i.value for i in at.info)


def test_the_processing_terminal_shows_the_real_router_trace():
    """The whole point of the terminal (this session's UI request): it must
    be the actual `graph.src.query.router`/`graph.src.answer.writer` trace,
    not a narrative reconstructed after the fact - so the router's own
    module name has to appear in it, not just the final answer text."""
    _skip_if_no_corpus()
    at = _ask("Who is Ederon Fellgard?")
    assert not at.exception
    terminal_blocks = [m.value for m in at.markdown if "background:#1c1a17" in m.value]
    assert terminal_blocks
    terminal = terminal_blocks[-1]
    assert "graph.src.query.router" in terminal
    assert "Ederon Fellgard" in terminal


def test_graph_page_loads_with_the_full_built_graph():
    _skip_if_no_corpus()
    at = AppTest.from_file(GRAPH_PAGE_PATH, default_timeout=60)
    at.run()
    assert not at.exception
    assert any("knowledge graph" in t.value for t in at.title)
    caption = " ".join(c.value for c in at.caption)
    assert "117 entities" in caption
    assert "267 edges" in caption
