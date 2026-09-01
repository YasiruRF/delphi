"""Run the AI reading assistant over the whole corpus, once, ahead of time.

    python -m extraction.src.extractor.run_extraction [--force] [--doc <canonical_doc_id>]

Writes one `Fact`-per-line JSONL file per source document to `data/facts/`,
naming convention per `shared/fact_schema.md`:
`data/facts/<archive-folder>__<source-filename-without-ext>.jsonl`.

Operator entry point only - never imported by `graph/`'s router or answer
writer. Same shape as `extraction/src/ocr/ocr.py`'s `__main__` block: run
by a human, ahead of the demo, spending real (then-cached) quota once.
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Iterable
from pathlib import Path

from extraction.src.extractor.prose import DEFAULT_MAX_PARAGRAPHS_PER_BATCH, run_all
from extraction.src.parsers.pipeline import ingest_cached
from graph.src.graph_store.build import build_graph, load_relation_map
from shared.fact_schema import write_facts
from shared.settings import PROJECT_ROOT

FACTS_DIR = PROJECT_ROOT / "data" / "facts"


def facts_path(canonical_doc_id: str) -> Path:
    """`data/facts/<archive-folder>__<name>.jsonl` for one canonical document.

    `chronicles/`'s and `codex/`'s canonical ids never carry an extension
    (deduplicated collections - see `extraction/src/parsers/dedup.py`), but
    `ephemera/`'s do, because same-stem files there are genuinely different
    documents rather than format variants of one work. Stripping the
    extension with `.stem` collapsed those pairs onto one output filename -
    e.g. both `ephemera/auction_catalogue_concerning_morwenna_vosgard.pdf`
    and its unrelated `.txt` sibling wrote
    `ephemera__auction_catalogue_concerning_morwenna_vosgard.jsonl`, and
    `write_facts`'s truncating write silently dropped whichever ran first.
    Keeping the extension (dot swapped for underscore, so it stays a valid
    filename) keeps every canonical document's output distinct.
    """
    collection, _, name = canonical_doc_id.partition("/")
    stem = name.replace(".", "_")
    return FACTS_DIR / f"{collection}__{stem}.jsonl"


def already_done_docs(doc_ids: Iterable[str]) -> frozenset[str]:
    """Of `doc_ids`, the ones `facts_path()` already has output for.

    Checks the filesystem directly rather than inverting `facts_path` from
    existing filenames - an inversion cannot tell "ephemera/decree.docx"
    apart from an unrelated "ephemera/decree.txt" once the extension is
    baked into the filename, so it needs the real candidate ids anyway.
    Good enough to skip re-spending quota on a resumed run; `--force`
    bypasses this entirely.
    """
    return frozenset(doc_id for doc_id in doc_ids if facts_path(doc_id).is_file())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force", action="store_true",
        help="Re-extract even for documents data/facts/ already has output for.",
    )
    parser.add_argument(
        "--doc", default=None,
        help="Only process this one canonical_doc_id, e.g. codex/the_annals_of_the_ashen_era.",
    )
    parser.add_argument(
        "--max-paragraphs-per-batch", type=int, default=DEFAULT_MAX_PARAGRAPHS_PER_BATCH,
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")

    print("Building the graph for its known-entity/relation vocabulary...")
    graph = build_graph()
    known_entities = {node.key: node.name for node in graph.nodes.values()}
    relations = load_relation_map()
    print(f"{len(known_entities)} known entities, {len(relations.inverses)} known relations.\n")

    print("Ingesting corpus evidence (cached)...")
    evidence = ingest_cached().evidence

    doc_ids = {unit.canonical_doc_id for unit in evidence}
    skip = frozenset() if args.force else already_done_docs(doc_ids)
    if skip and not args.doc:
        print(f"{len(skip)} document(s) already have output - skipping (use --force to redo).\n")

    def _persist(doc_id: str, facts: list) -> None:
        # Written the moment this document's last batch finishes, not
        # batched up for one write at the very end of the whole run - a
        # ~90-document run holding everything in memory until the last
        # document completes would lose every already-completed
        # document's real, spent-quota work if interrupted partway
        # through (found by actually running this, not reasoned about).
        if not facts:
            print(f"  {doc_id}: 0 fact(s) (nothing to write)")
            return
        path = facts_path(doc_id)
        write_facts(facts, path)
        print(f"  {doc_id}: {len(facts)} fact(s) -> {path.relative_to(PROJECT_ROOT)}")

    facts_by_doc = run_all(
        evidence,
        known_entities,
        relations,
        max_paragraphs_per_batch=args.max_paragraphs_per_batch,
        only_doc=args.doc,
        skip_docs=skip,
        on_document_done=_persist,
    )

    total_facts = sum(len(f) for f in facts_by_doc.values())
    done_docs = sum(1 for f in facts_by_doc.values() if f)
    print(f"\n{total_facts} fact(s) written across {done_docs} document(s).")
    return 0


if __name__ == "__main__":  # pragma: no cover - operator entry point
    raise SystemExit(main())
