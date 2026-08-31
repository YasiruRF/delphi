"""Delphi's minimal question-answering UI.

One form, one result panel - a demo surface for the router
(`graph/src/query/router.py`) and answer writer (`graph/src/answer/writer.py`),
not an application. Per `docs/TODO.md`'s own requirement, the result shows
the full evidence trail for every hop and any same-tier conflict found along
the way, not just the final sentence - the whole point of this project is
that the answer is checkable, and a UI that hides the chain behind the
prose would throw that away.

The graph is built once, at process start, and held in memory for the
process lifetime (`get_graph`) - Architecture.md SS3.6 already measured that
267 edges needs no precomputed shortcut, and the same reasoning applies to
"how often does the UI rebuild the graph": never, once per run is enough.
"""

from __future__ import annotations

from flask import Flask, render_template, request

from graph.src.answer.writer import AnswerResult, write_answer
from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Graph
from graph.src.query.router import route_question
from shared.settings import MissingCorpusError, get_settings

app = Flask(__name__)

_graph: Graph | None = None

#: A handful of questions that exercise different shapes (a clean two-hop
#: chain, a genuine any_of, a same-tier conflict) - not the evaluation set,
#: just a starting point for someone who does not yet know what to ask.
EXAMPLE_QUESTIONS = [
    "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
    "Which war was won by the organization that included Isolde Mournvale as one of its members?",
    "Which individual was a member of the faction that ultimately won the War of Drowned Light?",
    "Who is Ederon Fellgard?",
]


def get_graph() -> Graph:
    """Build the graph once per process; every request reuses it."""
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def _corpus_root():
    try:
        return get_settings().require_corpus()
    except MissingCorpusError:
        # Same-tier conflict detection degrades to a structural-only pass
        # (find_relational_conflicts accepts corpus_root=None) rather than
        # failing the whole request over a missing prose-confirmation source.
        return None


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html", examples=EXAMPLE_QUESTIONS, result=None, question="")


@app.route("/ask", methods=["POST"])
def ask():
    question = request.form.get("question", "").strip()
    result: AnswerResult | None = None

    if question:
        graph = get_graph()
        router_result = route_question(graph, question, corpus_root=_corpus_root())
        result = write_answer(router_result, question, graph)

    return render_template(
        "index.html", examples=EXAMPLE_QUESTIONS, result=result, question=question
    )


def main() -> None:
    graph = get_graph()
    print(f"Delphi: graph built ({len(graph.nodes)} entities, {len(graph.edges)} edges).")
    app.run(host="0.0.0.0", port=8000, debug=False)


if __name__ == "__main__":
    main()
