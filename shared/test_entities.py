"""`shared/entities.py`'s mention-matcher, moved here from
`graph/src/entity_resolution/disambiguate.py` (see that module's own
`find_entity_mentions`, now a thin wrapper) so `extraction/`'s
relation-candidate prefilter shares the exact same matcher.
"""

from __future__ import annotations

from shared.entities import find_known_mentions, tokenize


def test_tokenize_keeps_the_as_a_title_word():
    # ADR-023's measured bug: "the" is a title on some corpus names
    # ("Cerys Sablewood the Ashen"), not always an article.
    assert tokenize("Cerys Sablewood the Ashen") == [
        "cerys", "sablewood", "the", "ashen",
    ]


def test_find_known_mentions_matches_a_leading_article_mid_sentence():
    keys = {"iron_ring_cartel"}
    hits = find_known_mentions("members of the Iron-Ring Cartel gathered", keys)
    assert hits == [("iron_ring_cartel", 3)]


def test_longer_match_wins_on_overlapping_spans():
    keys = {"ederon_fellgard", "caedmon_fellgard"}
    hits = find_known_mentions("Ederon Fellgard walked alone", keys)
    assert hits == [("ederon_fellgard", 2)]


def test_two_distinct_entities_in_one_paragraph():
    keys = {"ederon_fellgard", "iron_ring_cartel", "the_leaden_accord"}
    text = "Ederon Fellgard reported to the Iron-Ring Cartel that night."
    hits = find_known_mentions(text, keys)
    assert {key for key, _ in hits} == {"ederon_fellgard", "iron_ring_cartel"}


def test_a_repeated_mention_is_reported_once():
    keys = {"ederon_fellgard"}
    text = "Ederon Fellgard spoke. Later, Ederon Fellgard left."
    hits = find_known_mentions(text, keys)
    assert hits == [("ederon_fellgard", 2)]


def test_no_mentions_returns_empty():
    assert find_known_mentions("nothing relevant here", {"ederon_fellgard"}) == []
