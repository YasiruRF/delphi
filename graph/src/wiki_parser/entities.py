"""Re-exports `shared.entities` at the import path the rest of `graph/` uses.

Moved to `shared/` on 2026-08-31: entity-key normalisation (ADR-011) is not
graph-team-private the way `graph_store`/`query` are - `extraction`'s claim
extractor (`extraction/src/extractor/claims.py`) has to resolve anaphora
against the *same* key space the graph uses, or "gauntlet_of_sorrowfell" in
one module and "the_gauntlet_of_sorrowfell" in the other silently become two
different entities (exactly the class of bug ADR-011 exists to prevent).
Rather than duplicate `canonical_key` and risk the two drifting (F-017's
lesson: a duplicated number is a number that can silently stop matching the
thing it was copied from), the implementation lives in `shared/entities.py`
and this module re-exports it so `graph/`'s own code and tests do not need to
change their import path.
"""

from __future__ import annotations

from shared.entities import canonical_key, display_name, slugify

__all__ = ["canonical_key", "display_name", "slugify"]
