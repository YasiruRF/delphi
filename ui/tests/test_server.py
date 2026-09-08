"""End-to-end smoke tests for the stdlib http.server (comparison dossier
"Two Routers, One Corpus" ss4) - a real server on an ephemeral port, real
HTTP requests, no mocking of the request/response cycle."""

from __future__ import annotations

import threading
import urllib.parse
import urllib.request

import pytest

from shared.settings import get_settings
from ui.server import Engine, make_handler
from http.server import ThreadingHTTPServer


class _RaisingPool:
    """No network is touched: forces the deterministic template phrasing
    path (mirrors `graph/tests/test_answer_writer.py`'s own fake)."""

    def generate(self, *args, **kwargs):
        raise RuntimeError("OPENROUTER_API_KEY is not set.")


@pytest.fixture(scope="module")
def running_server():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    engine = Engine(pool=_RaisingPool())
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


def test_index_page_serves(running_server):
    status, body = _get(running_server + "/")
    assert status == 200
    assert "Delphi" in body
    assert "<form" in body


def test_graph_page_serves_a_self_contained_svg(running_server):
    status, body = _get(running_server + "/graph")
    assert status == 200
    assert "<svg" in body
    assert "<script" not in body


def test_a_real_question_answers_end_to_end(running_server):
    q = urllib.parse.quote(
        "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?"
    )
    status, body = _get(f"{running_server}/ask?q={q}")
    assert status == 200
    assert "The Leaden Accord" in body
    assert "member_of" in body


def test_an_unknown_path_is_a_404(running_server):
    status, _ = _get(running_server + "/nonexistent")
    assert status == 404


def test_an_empty_question_reshows_the_form(running_server):
    status, body = _get(running_server + "/ask?q=")
    assert status == 200
    assert "<form" in body
