"""Regression tests for the dated-attribute claim extractor.

Pins docs/failures.md F-007 (proximity windows manufacture conflicts),
F-008 (unstripped emphasis finds zero real ones) and F-009 (anaphora must
resolve against known entities, not the filename subject or nearest
capitalised phrase).
"""

from __future__ import annotations

from extraction.src.extractor.claims import (
    extract_dated_claims,
    group_contested,
    resolve_by_tier,
    strip_emphasis,
)


def test_strip_emphasis_reveals_the_decoy_value():
    text = "Gloamreach was founded in **286 AS**."
    assert "**" not in strip_emphasis(text)


def test_subject_anchored_claim_is_found():
    claims = extract_dated_claims(
        "Gauntlet of Sorrowfell's forged is 391 AS.",
        document="codex/the_annals_of_the_ashen_era.md",
        tier=1,
        known_entities=set(),
    )
    assert len(claims) == 1
    assert claims[0].value == "391 AS"
    assert claims[0].attribute == "forged"


def test_anaphora_resolves_only_against_a_known_entity():
    text = "The Gauntlet of Sorrowfell is a relic. Its forged year is 360 AS."
    # F-009: without the entity in known_entities, this must not silently
    # attribute the claim to the wrong (or no) subject.
    assert extract_dated_claims(text, "d", 4, known_entities=set()) == []

    claims = extract_dated_claims(
        text, "d", 4, known_entities={"gauntlet_of_sorrowfell"}
    )
    assert len(claims) == 1
    assert claims[0].entity == "gauntlet_of_sorrowfell"


def test_tier_resolves_the_measured_sorrowfell_conflict():
    known = {"gauntlet_of_sorrowfell"}
    codex_claims = extract_dated_claims(
        "Gauntlet of Sorrowfell's forged is 391 AS, and the authoritative record states plainly "
        "that popular accounts wrongly claim otherwise.",
        document="codex/the_annals_of_the_ashen_era.md",
        tier=1,
        known_entities=known,
    )
    ephemera_claims = extract_dated_claims(
        "The Gauntlet of Sorrowfell is named in this sermon. Its forged year is **360 AS**.",
        document="ephemera/sermon_concerning_malchior_cindervale.txt",
        tier=4,
        known_entities=known,
    )
    contested = group_contested(codex_claims + ephemera_claims)
    assert ("gauntlet_of_sorrowfell", "forged") in contested
    winner, announced = resolve_by_tier(contested[("gauntlet_of_sorrowfell", "forged")])
    assert winner == "391 AS"
    assert announced is True
