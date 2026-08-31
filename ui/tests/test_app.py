"""Flask test-client checks for the demo UI.

No browser, no network - `app.test_client()` drives requests in-process. The
graph is built once (module scope) against the real corpus, same as
`graph/tests/test_router.py`'s integration tests, and skipped if the corpus
is not present.
"""

from __future__ import annotations

import pytest

from shared.settings import get_settings


@pytest.fixture(scope="module")
def client():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")

    from ui.app import app

    app.config.update(TESTING=True)
    return app.test_client()


def test_index_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Delphi" in response.data
    assert b"<form" in response.data


def test_a_known_good_question_returns_the_evidence_trail(client):
    response = client.post(
        "/ask",
        data={
            "question": (
                "Which accord was ultimately won by the faction of which "
                "Ederon Fellgard is a member?"
            )
        },
    )
    assert response.status_code == 200
    page = response.data.decode("utf-8")
    assert "The Leaden Accord" in page
    assert "member_of" in page
    assert "victor_of" in page
    # Evidence trail must show where each hop came from, not just the answer.
    assert "wiki/ederon_fellgard.md" in page


def test_a_conflict_is_shown_when_the_answer_touches_one(client):
    response = client.post(
        "/ask",
        data={
            "question": (
                "Which accord was ultimately won by the faction of which "
                "Ederon Fellgard is a member?"
            )
        },
    )
    page = response.data.decode("utf-8")
    assert "Purge of Blackport" in page
    assert "denies" in page


def test_an_unanswerable_question_gets_an_honest_response_not_a_guess(client):
    response = client.post("/ask", data={"question": "What did nobody ever ask about?"})
    assert response.status_code == 200
    page = response.data.decode("utf-8")
    assert "unresolved entity" in page.lower() or "does not name an entity" in page.lower()


def test_an_empty_question_does_not_crash(client):
    response = client.post("/ask", data={"question": ""})
    assert response.status_code == 200
    assert b"<form" in response.data


def test_graph_page_loads(client):
    response = client.get("/graph")
    assert response.status_code == 200
    assert b"vis-network" in response.data
    assert b"character" in response.data  # the legend


def test_graph_data_matches_the_built_graph(client):
    response = client.get("/graph/data")
    assert response.status_code == 200
    payload = response.get_json()

    assert payload["node_count"] == 117
    assert payload["edge_count"] == 267
    assert len(payload["nodes"]) == payload["node_count"]
    assert len(payload["edges"]) == payload["edge_count"]

    node = payload["nodes"][0]
    assert {"id", "label", "group", "title"} <= node.keys()

    edge = payload["edges"][0]
    assert {"from", "to", "label", "title", "dashes"} <= edge.keys()
    # Every edge must reference nodes that are actually in the node set -
    # a dangling edge would silently break the visualisation.
    node_ids = {n["id"] for n in payload["nodes"]}
    assert all(e["from"] in node_ids and e["to"] in node_ids for e in payload["edges"])
