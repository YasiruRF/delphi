"""Round-trip and validation tests for the shared Fact contract.

Run from the repo root: pytest shared/test_fact_schema.py
Both teams can run this to confirm their environment reads/writes the
contract correctly, without needing anything from extraction/ or graph/.
"""

import pytest

from shared.fact_schema import Fact, read_facts, tier_for_source_file, write_facts


def make_fact(**overrides):
    defaults = dict(
        subject="Ederon Fellgard",
        relation="member_of",
        object="The Iron-Ring Cartel",
        object_type="entity",
        source_file="wiki/ederon_fellgard.md",
        source_tier=2,
        extracted_by="wiki_table_parser",
    )
    defaults.update(overrides)
    return Fact(**defaults)


def test_round_trip(tmp_path):
    facts = [
        make_fact(),
        make_fact(
            subject="The Iron-Ring Cartel",
            relation="victor_of",
            object="The Leaden Accord",
            source_file="wiki/the_iron_ring_cartel.md",
        ),
    ]
    out_path = tmp_path / "facts.jsonl"
    write_facts(facts, out_path)
    loaded = list(read_facts(out_path))
    assert loaded == facts


def test_tier_for_source_file():
    assert tier_for_source_file("codex/the_annals_of_the_ashen_era.pdf") == 1
    assert tier_for_source_file("wiki/ederon_fellgard.md") == 2
    assert tier_for_source_file("chronicles/volume_i.pdf") == 3
    assert tier_for_source_file("ephemera/letter_concerning_ashreach.docx") == 4


def test_tier_for_unknown_folder_raises():
    with pytest.raises(ValueError):
        tier_for_source_file("images/plate_00.png")


def test_rejects_bad_object_type():
    with pytest.raises(ValueError):
        make_fact(object_type="not_a_real_type")


def test_rejects_path_that_includes_archive_root():
    with pytest.raises(ValueError):
        make_fact(source_file="Ashen_Era_Archive/wiki/ederon_fellgard.md")
