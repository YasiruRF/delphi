"""Tests for the question router.

Two layers, same split `test_conflicts.py` uses: synthetic fixtures for the
mechanisms that need to be exercised in isolation (entity resolution, the
same-relation-twice guard, coverage-then-shortest candidate selection,
conflict exclusion), and real-corpus checks for whether the whole thing
actually reaches the right answer - used as a sanity check per AGENT.md's
"no hardcoded per-question logic" rule, never as the target being fit.
"""

from __future__ import annotations

import pytest

from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Edge, Graph, Node
from graph.src.query.router import (
    _no_consecutive_repeat,
    _select_candidates,
    cued_relations,
    relation_cues,
    route_question,
)
from graph.src.graph_store.build import load_relation_map
from graph.src.query.traverse import find_paths
from shared.settings import get_settings


# --------------------------------------------------------------------------
# Synthetic fixture
# --------------------------------------------------------------------------
#
# alice --member_of--> red_brigade --victor_of--> storm_war
# bob   --member_of--> red_brigade --victor_of--> fire_war   (fire_war's own
#                                                              page names red
#                                                              brigade victor;
#                                                              red_brigade's
#                                                              own page does
#                                                              not - same-tier
#                                                              exclusion)


def _edge(source, relation, target, *, document, field="Field", row=0, tier=2, template="wiki link") -> Edge:
    return Edge(
        source=source,
        relation=relation,
        target=target,
        document=document,
        field_name=field,
        row=row,
        raw=f"[[{target}]]",
        template=template,
        tier=tier,
    )


@pytest.fixture()
def toy_graph() -> Graph:
    graph = Graph()
    for key, name, page in [
        ("alice", "Alice", "alice.md"),
        ("bob", "Bob", "bob.md"),
        ("carol", "Carol", "carol.md"),
        ("red_brigade", "Red Brigade", "red_brigade.md"),
        ("blue_league", "Blue League", "blue_league.md"),
        ("storm_war", "Storm War", "storm_war.md"),
        ("fire_war", "Fire War", "fire_war.md"),
        ("ice_war", "Ice War", "ice_war.md"),
    ]:
        graph.add_node(Node(key=key, name=name, page=page))

    graph.add_edge(_edge("alice", "member_of", "red_brigade", document="alice.md", field="Member of"))
    graph.add_edge(_edge("bob", "member_of", "red_brigade", document="bob.md", field="Member of"))
    # Red Brigade's own page only claims Storm War.
    graph.add_edge(_edge("red_brigade", "victor_of", "storm_war", document="red_brigade.md", field="Victor of"))
    # Fire War's own page names Red Brigade as victor (reverse field) - an
    # edge inferred from elsewhere, same tier, target absent from Red
    # Brigade's own victor list.
    graph.add_edge(_edge("red_brigade", "victor_of", "fire_war", document="fire_war.md", field="Victor", row=0))

    # Blue League: two genuinely tied, uncontested victories - both claimed
    # on Blue League's own page, so no same-tier conflict applies here.
    graph.add_edge(_edge("carol", "member_of", "blue_league", document="carol.md", field="Member of"))
    graph.add_edge(_edge("blue_league", "victor_of", "storm_war", document="blue_league.md", field="Victor of", row=0))
    graph.add_edge(_edge("blue_league", "victor_of", "ice_war", document="blue_league.md", field="Victor of", row=1))

    return graph


# --------------------------------------------------------------------------
# Relation cues, derived from the real config/relations.yaml
# --------------------------------------------------------------------------


def test_relation_cues_cover_member_of_and_victor_of_vocabulary():
    cues = relation_cues(load_relation_map())
    assert {"member", "membership", "affiliation", "allegiance"} <= cues["member_of"]
    assert {"victor", "won"} <= cues["victor_of"]


def test_cued_relations_reads_both_hop_words_regardless_of_sentence_order():
    """The 1b_007 shape: 'won' (victor_of) appears before 'member' (member_of)
    in the sentence even though member_of is hop one - cue matching must not
    depend on which comes first."""
    cues = relation_cues(load_relation_map())
    found = cued_relations(
        cues,
        "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
    )
    assert found == {"victor_of", "member_of"}


# --------------------------------------------------------------------------
# The same-relation-twice guard and coverage-then-shortest selection
# --------------------------------------------------------------------------


def test_no_consecutive_repeat_rejects_doubling_back_through_a_sibling(toy_graph):
    """alice -> member_of -> red_brigade -> member_of -> bob is a real path
    in the graph and must not be treated as a valid two-relation chain."""
    paths = find_paths(toy_graph, "alice", max_hops=2)
    sibling_paths = [p for p in paths if p.end == "bob"]
    assert sibling_paths, "fixture must actually contain the sibling path"
    assert not any(_no_consecutive_repeat(p) for p in sibling_paths)


def test_select_candidates_prefers_full_coverage_over_a_longer_partial_chain():
    """A 1-hop path using only one cued relation must lose to a 2-hop path
    that uses every cued relation, even though it is shorter."""
    from graph.src.query.traverse import Path

    edge_mo = _edge("alice", "member_of", "red_brigade", document="alice.md")
    edge_vo = _edge("red_brigade", "victor_of", "storm_war", document="red_brigade.md")

    one_hop = Path("alice", (edge_mo,))
    two_hop = Path("alice", (edge_mo, edge_vo))

    selected = _select_candidates([one_hop, two_hop])
    assert selected == [two_hop]


def test_select_candidates_prefers_shortest_among_equal_coverage():
    """A 3-hop path that revisits the same two relations must lose to the
    2-hop path once both cover the same relation set - the measured
    'Known participant' extension bug this guards against."""
    from graph.src.query.traverse import Path

    edge_mo = _edge("alice", "member_of", "red_brigade", document="alice.md")
    edge_vo = _edge("red_brigade", "victor_of", "storm_war", document="red_brigade.md")
    edge_mo2 = _edge("someone_else", "member_of", "storm_war", document="storm_war.md")

    two_hop = Path("alice", (edge_mo, edge_vo))
    three_hop = Path("alice", (edge_mo, edge_vo, edge_mo2))

    selected = _select_candidates([two_hop, three_hop])
    assert selected == [two_hop]


# --------------------------------------------------------------------------
# route_question, synthetic graph
# --------------------------------------------------------------------------


def test_route_question_finds_the_two_hop_answer(toy_graph):
    result = route_question(toy_graph, "Which war was won by the group Alice is a member of?")
    assert result.status == "answered"
    assert {p.end for p in result.paths} == {"storm_war"}


def test_route_question_excludes_the_same_tier_denied_candidate(toy_graph):
    """Structural pass only (no corpus_root) - Fire War's claim is not on Red
    Brigade's own page and must be excluded, leaving Storm War as the sole
    survivor rather than a tie."""
    result = route_question(toy_graph, "Which war was won by the group Alice is a member of?")
    assert result.status == "answered"
    assert all(p.end != "fire_war" for p in result.paths)
    assert any(c.excluded_target == "fire_war" for c in result.conflicts)


def test_route_question_is_any_of_when_genuinely_tied(toy_graph):
    """Blue League's two victories are both uncontested and same length - a
    question with no distinguishing word must report both, not guess one."""
    result = route_question(toy_graph, "Which war was won by the group Carol is a member of?")
    assert result.status == "any_of"
    assert {p.end for p in result.paths} == {"storm_war", "ice_war"}


def test_route_question_tie_breaks_on_the_question_s_own_words(toy_graph):
    """SS4.4: once a word in the question matches only one candidate's name,
    that candidate wins outright rather than staying an any_of."""
    result = route_question(
        toy_graph, "Which war was won by the group Carol is a member of, the one about ice?"
    )
    assert result.status == "answered"
    assert {p.end for p in result.paths} == {"ice_war"}


def test_route_question_unresolved_entity_for_an_unknown_name(toy_graph):
    result = route_question(toy_graph, "What did nobody ever ask about?")
    assert result.status == "unresolved_entity"
    assert result.start is None


def test_route_question_two_entity_shape(toy_graph):
    """Order between the two named entities is not semantically load-bearing
    here - `find_paths` is bidirectional - so only connectivity is checked."""
    result = route_question(toy_graph, "Is there a connection between Alice and Storm War?")
    assert result.status == "answered"
    assert {result.start.key} | {p.end for p in result.paths} == {"alice", "storm_war"}


# --------------------------------------------------------------------------
# Profile fallback: "Who is X?" - no relation named, not a routing failure
# --------------------------------------------------------------------------


def test_route_question_profile_for_a_question_naming_no_relation(toy_graph):
    """"Who is Alice?" names a known entity but no relation - must return
    every fact the graph has about her, not an unhelpful abstain."""
    result = route_question(toy_graph, "Who is Alice?")
    assert result.status == "profile"
    assert result.start.key == "alice"
    assert len(result.paths) == 1
    assert result.paths[0].edges[0].relation == "member_of"
    assert result.paths[0].end == "red_brigade"


def test_profile_excludes_a_same_tier_denied_fact(toy_graph):
    """A profile must apply the same same-tier exclusion a chained question
    does - reusing find_relational_conflicts, not a second mechanism."""
    result = route_question(toy_graph, "Tell me about Red Brigade.")
    assert result.status == "profile"
    assert all(p.end != "fire_war" for p in result.paths)
    assert any(c.excluded_target == "fire_war" for c in result.conflicts)


@pytest.fixture()
def epithet_graph() -> Graph:
    """Two people, both plausible "who won the war" answers, one of whom
    happens to carry an epithet containing "the" - regression fixture for
    the tie-break bug where a coincidental "the" match (question grammar vs.
    a candidate's own title) collapsed a genuine tie to a single winner."""
    graph = Graph()
    for key, name, page in [
        ("plain_person", "Plain Person", "plain_person.md"),
        ("titled_person", "Titled Person the Bold", "titled_person.md"),
        ("some_faction", "Some Faction", "some_faction.md"),
        ("some_war", "Some War", "some_war.md"),
    ]:
        graph.add_node(Node(key=key, name=name, page=page))
    graph.add_edge(_edge("plain_person", "member_of", "some_faction", document="plain_person.md", field="Member of"))
    graph.add_edge(_edge("titled_person", "member_of", "some_faction", document="titled_person.md", field="Member of"))
    graph.add_edge(_edge("some_faction", "victor_of", "some_war", document="some_faction.md", field="Victor of"))
    return graph


def test_tie_break_ignores_the_shared_with_a_candidates_own_title(epithet_graph):
    """A question containing grammatical "the" ("the faction that...") must
    not tip the tie-break toward a candidate whose own epithet happens to
    contain "the" too - both members are an equally valid any_of answer."""
    result = route_question(
        epithet_graph,
        "Which individual was a member of the faction that won Some War?",
    )
    assert result.status == "any_of"
    assert {p.end for p in result.paths} == {"plain_person", "titled_person"}


# --------------------------------------------------------------------------
# route_question, real corpus (sanity check only, per AGENT.md)
# --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_graph():
    if not get_settings().corpus_path.is_dir():
        pytest.skip("Corpus not present; see README.md")
    return build_graph()


def test_1b_007_shaped_question_reaches_the_leaden_accord(real_graph):
    """Architecture.md's own worked example, SS5."""
    result = route_question(
        real_graph,
        "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status == "answered"
    names = {real_graph.nodes[p.end].name for p in result.paths}
    assert names == {"The Leaden Accord"}
    # The Purge of Blackport must not appear - it is the denied candidate.
    assert all(
        real_graph.nodes[n].name != "The Purge of Blackport"
        for p in result.paths
        for n in p.nodes
    )


def test_1b_005_shaped_question_reaches_the_war_of_drowned_light(real_graph):
    result = route_question(
        real_graph,
        "Which war was won by the organization that included Isolde Mournvale as one of its members?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status == "answered"
    assert {real_graph.nodes[p.end].name for p in result.paths} == {"The War of Drowned Light"}


def test_1b_006_shaped_question_is_a_genuine_any_of(real_graph):
    """answer_key.json's own schema note: 1b_006 has fourteen valid answers.
    A router that resolves this to a single guess would be wrong even if the
    guess happened to be one of the fourteen."""
    result = route_question(
        real_graph,
        "Which individual was a member of the faction that ultimately won the War of Drowned Light?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status == "any_of"
    assert len({p.end for p in result.paths}) == 14


def test_who_is_question_returns_a_profile_not_an_abstain(real_graph):
    """No relation word appears in "Who is X?" - this must not fall through
    to unresolved_relation."""
    result = route_question(
        real_graph,
        "Who is Ederon Fellgard?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status == "profile"
    relations = {p.edges[0].relation for p in result.paths}
    assert "member_of" in relations
    assert all(len(p.edges) == 1 for p in result.paths)


def test_a_name_with_a_mid_name_the_resolves_and_answers(real_graph):
    """Regression, live-found: "Cerys Sablewood the Ashen" was not matching
    at all before the question_tokens fix."""
    result = route_question(
        real_graph,
        "Where is the relic that Cerys Sablewood the Ashen wields kept?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status in ("answered", "profile")
    assert result.start.key == "cerys_sablewood_the_ashen"


def test_unresolved_entity_for_a_question_naming_nobody(real_graph):
    result = route_question(
        real_graph,
        "What did nobody in the archive ever ask about?",
        corpus_root=get_settings().require_corpus(),
    )
    assert result.status == "unresolved_entity"
