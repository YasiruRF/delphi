"""Delphi's demo surface: one question box, a live processing terminal, and
the cited answer with its full evidence trail - a demo surface for the
router (`graph/src/query/router.py`) and answer writer
(`graph/src/answer/writer.py`), not an application.

**Streamlit, not Flask, since 2026-08-31** - see `docs/decisions.md`
ADR-025 for why: easier native graph display and one Python codebase for
the whole demo surface, project owner's call. Routing and phrasing logic
still live entirely in `graph/`; this file only renders their output and,
new with the switch, narrates it live via `ui/log_capture.py` - see
`ui/README.md`.

Run with `streamlit run ui/app.py` (or, in Docker, the image's own CMD).
"""

from __future__ import annotations

import html
import logging
import pathlib
import sys

# Streamlit inserts this script's own directory onto sys.path, not the repo
# root - `graph`/`shared`/`extraction` are siblings of `ui/`, not children
# of it, so without this `from graph...` imports fail regardless of the
# working directory a judge launches `streamlit run` from.
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

from graph.src.answer.writer import AnswerResult, write_answer
from graph.src.query.router import route_question
from shared.settings import MissingCorpusError, get_settings
from ui.log_capture import capture
from ui.state import get_graph

_LOGGER = logging.getLogger("ui.app")

st.set_page_config(page_title="Delphi", page_icon="\U0001f578️", layout="centered")

#: A handful of questions that exercise different shapes (a clean two-hop
#: chain, a genuine any_of, a same-tier conflict, a zero-relation profile) -
#: not the evaluation set, just a starting point for someone who does not
#: yet know what to ask (AGENT.md: sample_questions.json is never the
#: target to fit, and neither is this list).
EXAMPLE_QUESTIONS = [
    "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
    "Which war was won by the organization that included Isolde Mournvale as one of its members?",
    "Which individual was a member of the faction that ultimately won the War of Drowned Light?",
    "Who is Ederon Fellgard?",
]

_STATUS_LABEL = {
    "answered": "answered",
    "any_of": "any of",
    "profile": "profile",
    "not_found": "not found",
    "unresolved_entity": "unresolved entity",
    "unresolved_relation": "unresolved relation",
}
_OK_STATUSES = {"answered", "any_of", "profile"}
_PHRASING_LABEL = {"model": "AI-phrased", "template": "templated", "none": "no phrasing needed"}


def _corpus_root() -> pathlib.Path | None:
    try:
        return get_settings().require_corpus()
    except MissingCorpusError:
        # Same-tier conflict detection degrades to a structural-only pass
        # (find_relational_conflicts accepts corpus_root=None) rather than
        # failing the whole request over a missing prose-confirmation source.
        return None


def _paint_terminal(placeholder, lines: list[str]) -> None:
    body = "\n".join(html.escape(line) for line in lines) or "..."
    placeholder.markdown(
        "<pre style='background:#1c1a17;color:#d8cfbe;padding:0.8rem 1rem;"
        "border-radius:6px;font-size:0.78rem;line-height:1.45;"
        "max-height:280px;overflow-y:auto;margin:0;'>" + body + "</pre>",
        unsafe_allow_html=True,
    )


def _render_result(result: AnswerResult) -> None:
    ok = result.status in _OK_STATUSES
    badge = "\U0001f7e2" if ok else "\U0001f7e0"
    phrasing = _PHRASING_LABEL.get(result.phrasing, result.phrasing)
    model_note = f" — {result.model}" if result.model else ""
    st.markdown(
        f"{badge} **{_STATUS_LABEL.get(result.status, result.status)}**"
        f"&nbsp;&nbsp;·&nbsp;&nbsp;{phrasing}{model_note}"
    )
    st.markdown(f"#### {result.text}")

    if result.hops:
        st.markdown("**Evidence trail**")
        for i, hop in enumerate(result.hops, start=1):
            st.markdown(
                f"{i}. {hop['from']} **→[{hop['relation']}]→** {hop['to']}\n\n"
                f"&nbsp;&nbsp;&nbsp;&nbsp;<span style='color:#8a8172;font-size:0.82em;'>"
                f"{hop['document']} — field \"{hop['field']}\" (row {hop['row']}), "
                f"tier {hop['tier']}: {hop['raw']}</span>",
                unsafe_allow_html=True,
            )

    if result.conflicts:
        st.markdown("**Conflicts found along the way**")
        for conflict in result.conflicts:
            note = f' — "{conflict["denial_sentence"]}"' if conflict["denial_sentence"] else ""
            st.warning(
                f"**{conflict['entity']}**'s own page ({conflict['home_document']}) "
                f"**{conflict['status']}** {conflict['relation']} to "
                f"{conflict['excluded_target']}.{note}"
            )


st.title("Delphi")
st.caption(
    "Ashen Era Knowledge Engine — ask a multi-hop question; every hop and "
    "every conflict is shown, not just the sentence. See the **Graph** page "
    "in the sidebar for the whole knowledge map."
)

if "question" not in st.session_state:
    st.session_state["question"] = ""

with st.expander("Try one of these"):
    for example in EXAMPLE_QUESTIONS:
        if st.button(example, key=f"example-{example}", use_container_width=True):
            st.session_state["question"] = example
            st.rerun()

question = st.text_area("Ask a question", key="question", height=90)
ask = st.button("Ask", type="primary")

if ask:
    text = question.strip()
    if not text:
        st.info("Type a question first.")
    else:
        graph = get_graph()
        log_lines: list[str] = []
        terminal = st.empty()
        _paint_terminal(terminal, log_lines)

        with capture(log_lines, on_line=lambda lines: _paint_terminal(terminal, lines)):
            _LOGGER.info("Question received: %r", text)
            router_result = route_question(graph, text, corpus_root=_corpus_root())
            result = write_answer(router_result, text, graph)

        st.divider()
        _render_result(result)
