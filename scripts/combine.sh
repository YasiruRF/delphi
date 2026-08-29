#!/usr/bin/env bash
# Combine step: build the graph from both teams' output.
#
# Placeholder — fill in as each team's pipeline gets built. The intended
# shape (see Architecture.md):
#
#   1. graph/src/wiki_parser  -- parse Ashen_Era_Archive/wiki/ directly into Facts
#   2. extraction/src/*       -- (already run, or run here) writes Facts to data/facts/
#   3. graph/src/graph_store  -- load every Fact from step 1 + step 2 into the graph database
#   4. graph/src/entity_resolution -- merge aliases across all loaded Facts
#   5. graph/src/trust        -- resolve conflicting Facts by source_tier
#
# Neither team needs this script to work on their own piece — it's only for
# running the full pipeline end to end once both sides have something to combine.

set -euo pipefail
cd "$(dirname "$0")/.."

echo "TODO: run graph/src/wiki_parser over Ashen_Era_Archive/wiki/"
echo "TODO: load data/facts/*.jsonl + wiki output into the graph database"
echo "TODO: run entity resolution + trust arbitration over the loaded graph"
