"""Tests for the answer writer's deterministic paths.

No network is touched: the "model" backend is a fake pool injected via
`write_answer(..., pool=...)`, and the "no backend available" case is
exercised with a fake that raises RuntimeError - exactly what
`OpenRouterPool` raises for a missing key or an exhausted rotation
(`shared/clients/openrouter.py`).
"""

from __future__ import annotations

import pytest

from graph.src.answer.writer import write_answer
from graph.src.graph_store.schema import Edge, Graph, Node
from graph.src.query.router import RouterResult
from graph.src.query.traverse import Path
from graph.src.trust.conflicts import RelationalConflict


def _edge(source, relation, target, *, document, field="Field", row=0, tier=2) -> Edge:
    return Edge(
        source=source,
        relation=relation,
        target=target,
        document=document,
        field_name=field,
        row=row,
        raw=f"[[{target}]]",
        template="wiki link",
        tier=tier,
    )


@pytest.fixture()
def small_graph() -> Graph:
    graph = Graph()
    for key, name, page in [
        ("alice", "Alice", "alice.md"),
        ("red_brigade", "Red Brigade", "red_brigade.md"),
        ("storm_war", "Storm War", "storm_war.md"),
    ]:
        graph.add_node(Node(key=key, name=name, page=page))
    return graph


@pytest.fixture()
def two_hop_result() -> RouterResult:
    edge_mo = _edge("alice", "member_of", "red_brigade", document="alice.md", field="Member of")
    edge_vo = _edge("red_brigade", "victor_of", "storm_war", document="red_brigade.md", field="Victor of")
    path = Path("alice", (edge_mo, edge_vo))
    return RouterResult("answered", None, (path,), (), ("member_of", "victor_of"))


class _RaisingPool:
    def generate(self, *args, **kwargs):
        raise RuntimeError("OPENROUTER_API_KEY is not set.")


class _FakePool:
    def __init__(self, text: str, model: str = "fake/model") -> None:
        self._text = text
        self._model = model
        self.prompts: list[str] = []

    def generate(self, contents, **kwargs):
        self.prompts.append("\n".join(contents))
        return self._text, self._model


def test_not_found_produces_no_model_call_and_an_honest_message(small_graph):
    result = RouterResult("not_found", None, (), (), ())
    answer = write_answer(result, "Which war did nobody win?", small_graph, pool=_RaisingPool())

    assert answer.phrasing == "none"
    assert answer.model is None
    assert "not found" in answer.text.lower() or "does not" in answer.text.lower()
    assert answer.hops == ()


def test_unresolved_entity_is_honest_about_not_recognising_the_question(small_graph):
    result = RouterResult("unresolved_entity", None, (), (), ())
    answer = write_answer(result, "What?", small_graph, pool=_RaisingPool())

    assert answer.status == "unresolved_entity"
    assert answer.phrasing == "none"


def test_template_fallback_when_no_backend_is_available(small_graph, two_hop_result):
    answer = write_answer(
        two_hop_result, "Which war did Alice's faction win?", small_graph, pool=_RaisingPool()
    )

    assert answer.phrasing == "template"
    assert answer.model is None
    assert "Storm War" in answer.text
    assert "alice.md" in answer.text
    assert "red_brigade.md" in answer.text
    assert len(answer.hops) == 2
    assert answer.hops[0]["relation"] == "member_of"
    assert answer.hops[1]["relation"] == "victor_of"


def test_model_backend_is_used_when_available_and_receives_the_verified_chain(
    small_graph, two_hop_result
):
    pool = _FakePool("Storm War, per the Cartel's own victory record [red_brigade.md].")
    answer = write_answer(two_hop_result, "Which war did Alice's faction win?", small_graph, pool=pool)

    assert answer.phrasing == "model"
    assert answer.model == "fake/model"
    assert answer.text == "Storm War, per the Cartel's own victory record [red_brigade.md]."

    # The model must be handed the already-verified chain, not asked to
    # derive it - this is what makes SS4.5's "phrasing only" rule checkable.
    prompt = pool.prompts[0]
    assert "alice --[member_of]--> red_brigade" in prompt.replace("Alice", "alice").replace(
        "Red Brigade", "red_brigade"
    ) or "Alice --[member_of]--> Red Brigade" in prompt
    assert "red_brigade.md" in prompt


def test_conflicts_are_surfaced_to_the_prompt_and_the_result(small_graph, two_hop_result):
    conflict = RelationalConflict(
        relation="victor_of",
        entity="red_brigade",
        excluded_target="fire_war",
        asserting_edge=_edge("red_brigade", "victor_of", "fire_war", document="fire_war.md"),
        home_document="red_brigade.md",
        tier=2,
        status="denies",
        denial_sentence="red brigade s claim to fire war is not accompanied by a victor designation",
    )
    result = RouterResult(
        "answered", None, two_hop_result.paths, (conflict,), two_hop_result.cued
    )

    pool = _FakePool("Storm War, and Fire War's claim is contested.")
    answer = write_answer(result, "Which war did Alice's faction win?", small_graph, pool=pool)

    assert len(answer.conflicts) == 1
    assert answer.conflicts[0]["excluded_target"] == "fire_war"  # not in the graph -> key echoed
    assert "fire_war" in pool.prompts[0] or "denies" in pool.prompts[0]


def test_any_of_status_is_labelled_in_the_template_fallback(small_graph):
    edge_mo = _edge("alice", "member_of", "red_brigade", document="alice.md")
    edge_vo1 = _edge("red_brigade", "victor_of", "storm_war", document="red_brigade.md")
    path1 = Path("alice", (edge_mo, edge_vo1))
    result = RouterResult("any_of", None, (path1,), (), ("member_of", "victor_of"))

    answer = write_answer(result, "Which war?", small_graph, pool=_RaisingPool())
    assert answer.phrasing == "template"
    assert answer.text.startswith("Multiple valid answers found.")


@pytest.fixture()
def profile_result() -> RouterResult:
    """"Who is Alice?" - two unrelated one-hop facts, not a chain."""
    edge_mo = _edge("alice", "member_of", "red_brigade", document="alice.md", field="Member of")
    edge_serves = _edge(
        "alice", "serves_at", "greyfell_citadel", document="alice.md", field="Service"
    )
    return RouterResult(
        "profile",
        None,
        (Path("alice", (edge_mo,)), Path("alice", (edge_serves,))),
        (),
        (),
    )


def test_profile_template_fallback_lists_every_fact(small_graph, profile_result):
    answer = write_answer(profile_result, "Who is Alice?", small_graph, pool=_RaisingPool())

    assert answer.phrasing == "template"
    assert "member_of" in answer.text
    assert "serves_at" in answer.text
    assert "alice.md" in answer.text
    assert len(answer.hops) == 2


def test_profile_prompt_tells_the_model_it_may_select_among_facts(small_graph, profile_result):
    """Architecture.md SS4.5: the model must never be asked to reason a
    chain, but a profile has no chain - it is explicitly told it may choose
    which of several independent facts answers the question, and forbidden
    from inventing a connection between them that is not itself a fact."""
    pool = _FakePool("Alice is a member of Red Brigade and serves at Greyfell Citadel.")
    answer = write_answer(profile_result, "Who is Alice?", small_graph, pool=pool)

    assert answer.phrasing == "model"
    prompt = pool.prompts[0]
    assert "pick out whichever" in prompt or "profile" in prompt.lower()
    assert "member_of" in prompt
    assert "serves_at" in prompt
