"""`RouterResult` + `AnswerResult` -> a plain, JSON-serialisable view dict.

The one seam between the reasoning layer (`graph/`) and the presentation
layer (`ui/render.py`), mirroring Mithil's ("Ashen Era Archive Assistant")
`src/ui/view.py` boundary discipline: this module may *read, group and
label* fields the engine already produced, and nothing else - it never
derives a new fact, re-ranks a candidate, or composes prose. `render.py`
must not import anything from `graph.src.query`/`graph.src.answer` at all;
if a rendering bug looks like a wrong answer, the bug is in `graph/`, not
here (see `ui/README.md`).
"""

from __future__ import annotations

from graph.src.answer.writer import AnswerResult
from graph.src.query.router import RouterResult

#: Router/answer statuses that represent a real (possibly ambiguous) answer,
#: as opposed to a decline. Mirrors the retired `ui/app.py::_OK_STATUSES`.
_ANSWERABLE = {"answered", "any_of", "profile"}

STATUS_GLOSS: dict[str, str] = {
    "answered": "Exactly one answer, with its full evidence trail.",
    "any_of": "More than one answer survived - a genuine tie, not a routing failure.",
    "profile": "No single relation was named - every fact the graph has about this entity.",
    "not_found": "A start entity (and relation, where one was cued) was identified, "
                 "but no path reaches an answer, or every candidate was excluded.",
    "unresolved_entity": "This question does not name an entity the graph recognises.",
    "unresolved_relation": "An entity was recognised, but no relation the graph knows.",
    "ambiguous_entity": "That name is not in the archive - a close local match was found "
                         "and is offered, never picked automatically.",
}


def _hop_view(hop: dict) -> dict:
    return {
        "from": hop["from"],
        "relation": hop["relation"],
        "to": hop["to"],
        "document": hop["document"],
        "field": hop["field"],
        "row": hop["row"],
        "raw": hop["raw"],
        "tier": hop["tier"],
        "assertion": hop.get("assertion", "asserts"),
    }


def _conflict_view(conflict: dict) -> dict:
    return {
        "entity": conflict["entity"],
        "relation": conflict["relation"],
        "excluded_target": conflict["excluded_target"],
        "status": conflict["status"],
        "denial_sentence": conflict["denial_sentence"],
        "home_document": conflict["home_document"],
    }


def build_view(router_result: RouterResult, answer: AnswerResult) -> dict:
    """Everything `ui/render.py` needs, and nothing it would have to reach
    back into `graph/` for."""
    candidates = [
        {"name": c.name, "similarity": c.similarity} for c in router_result.candidates
    ]
    return {
        "question": None,  # filled in by the caller, which knows the raw text
        "status": answer.status,
        "status_gloss": STATUS_GLOSS.get(answer.status, answer.status),
        "answerable": answer.status in _ANSWERABLE,
        "text": answer.text,
        "phrasing": answer.phrasing,
        "model": answer.model,
        "hops": [_hop_view(h) for h in answer.hops],
        "conflicts": [_conflict_view(c) for c in answer.conflicts],
        "candidates": candidates,
        "cued": list(router_result.cued),
        "start_name": router_result.start.name if router_result.start else None,
        "escalated": router_result.escalated,
        "escalation_model": router_result.escalation_model,
    }
