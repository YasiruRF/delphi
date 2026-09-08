"""Tests for the tier-1 template router (comparison dossier "Two Routers,
One Corpus" ss1) - ported from Mithil's measured design, adapted to this
project's own relation vocabulary and real dev-question shapes.
"""

from __future__ import annotations

import pytest

from graph.src.graph_store.build import build_graph, load_relation_map
from graph.src.graph_store.schema import Edge, Graph, Node
from graph.src.query.router import route_question
from graph.src.query.templates import route_by_template
from shared.settings import get_settings


def _edge(source, relation, target, *, document, field="Field", row=0, tier=2) -> Edge:
    return Edge(
        source=source, relation=relation, target=target, document=document,
        field_name=field, row=row, raw=f"[[{target}]]", template="wiki link", tier=tier,
    )


@pytest.fixture()
def toy_graph() -> Graph:
    graph = Graph()
    for key, name, entity_type in [
        ("gravemaw_wyrm", "Gravemaw Wyrm", "creature"),
        ("marrowwell_abbey", "Marrowwell Abbey", "location"),
        ("the_bleeding_crown", "The Bleeding Crown", "faction"),
        ("cerys", "Cerys", "character"),
        ("the_aegis", "The Aegis", "artifact"),
        ("gloamreach", "Gloamreach", "location"),
        ("ederon", "Ederon", "character"),
        ("some_mentor", "Some Mentor", "character"),
        ("the_cartel", "The Cartel", "faction"),
        ("the_accord", "The Accord", "conflict"),
    ]:
        graph.add_node(Node(key=key, name=name, entity_type=entity_type, page=f"{key}.md"))

    graph.add_edge(_edge("gravemaw_wyrm", "lair_in", "marrowwell_abbey", document="gravemaw_wyrm.md", field="Lair"))
    graph.add_edge(_edge("the_bleeding_crown", "ruled_by", "marrowwell_abbey", document="marrowwell_abbey.md", field="Ruled by"))

    graph.add_edge(_edge("cerys", "wields", "the_aegis", document="cerys.md", field="Wields"))
    graph.add_edge(_edge("the_aegis", "housed_in", "gloamreach", document="the_aegis.md", field="Housed in"))

    graph.add_edge(_edge("ederon", "member_of", "the_cartel", document="ederon.md", field="Member of"))
    graph.add_edge(_edge("the_cartel", "victor_of", "the_accord", document="the_cartel.md", field="Victor of"))

    graph.add_edge(_edge("ederon", "mentor_of", "some_mentor", document="ederon.md", field="Mentor of"))

    return graph


# --------------------------------------------------------------------------
# Each template, on a synthetic fixture
# --------------------------------------------------------------------------


def test_lair_dominion_template_answers_directly(toy_graph):
    result = route_by_template(
        toy_graph, "Whose dominion encompasses the lair of the Gravemaw Wyrm?",
        corpus_root=None, relation_map=load_relation_map(),
    )
    assert result is not None
    assert result.status == "answered"
    assert {p.end for p in result.paths} == {"the_bleeding_crown"}


def test_relic_custody_template_answers_directly(toy_graph):
    result = route_by_template(
        toy_graph, "Where is the relic that Cerys wields housed?",
        corpus_root=None, relation_map=load_relation_map(),
    )
    assert result is not None
    assert result.status == "answered"
    assert {p.end for p in result.paths} == {"gloamreach"}


def test_victory_membership_template_answers_directly(toy_graph):
    result = route_by_template(
        toy_graph, "Which accord was won by the faction of which Ederon is a member?",
        corpus_root=None, relation_map=load_relation_map(),
    )
    assert result is not None
    assert result.status == "answered"
    assert {p.end for p in result.paths} == {"the_accord"}


def test_no_template_trigger_declines_to_none(toy_graph):
    """A question with none of the three trigger phrases must hand off to
    the cue-based fallback tier rather than guessing a chain."""
    result = route_by_template(
        toy_graph, "Who is Ederon?", corpus_root=None, relation_map=load_relation_map(),
    )
    assert result is None


# --------------------------------------------------------------------------
# F-031: a firing template that does not cover the whole question declines
# --------------------------------------------------------------------------


def test_covers_the_question_guard_declines_a_narrower_match(toy_graph):
    """The victory_membership trigger fires (member + won), but the
    question also names 'mentor' unambiguously - a relation the two-hop
    member_of/victor_of chain never walks. Answering with Ederon's own
    faction/war would be a confident answer to a different, narrower
    question than the one actually asked (the measured failure mode from
    the comparison dossier)."""
    question = (
        "Which accord was won by the faction of the mentor of which "
        "Ederon is a member?"
    )
    result = route_by_template(
        toy_graph, question, corpus_root=None, relation_map=load_relation_map(),
    )
    assert result is None

    # And the whole router must still answer *something* honest, not crash -
    # falling through to the cue tier, which also cannot walk "mentor" as
    # part of this chain, so the question is declined end to end.
    full = route_question(toy_graph, question)
    assert full.status in ("not_found", "unresolved_relation", "profile")


# --------------------------------------------------------------------------
# route_question actually tries templates first (real corpus sanity check)
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_graph():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    return build_graph()


def test_1b_013_shaped_question_is_answered_by_the_template_tier(real_graph):
    """Architecture.md's own cleanest two-hop smoke test - must now resolve
    via route_by_template directly, not just via route_question."""
    result = route_by_template(
        real_graph, "Whose dominion encompasses the lair of the Gravemaw Wyrm?",
        corpus_root=get_settings().require_corpus(), relation_map=load_relation_map(),
    )
    assert result is not None
    assert result.status == "answered"
    assert {real_graph.nodes[p.end].name for p in result.paths} == {"The Bleeding Crown"}


def test_route_question_still_reaches_the_leaden_accord_with_templates_first(real_graph):
    """Same worked example as test_router.py's own check - now answered by
    the template tier rather than the cue-based fallback, but the observable
    result (and the excluded Purge of Blackport) must be identical."""
    result = route_question(
        real_graph,
        "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status == "answered"
    assert {real_graph.nodes[p.end].name for p in result.paths} == {"The Leaden Accord"}
    assert all(
        real_graph.nodes[n].name != "The Purge of Blackport"
        for p in result.paths
        for n in p.nodes
    )
