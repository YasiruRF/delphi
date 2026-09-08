"""Delphi's pages, as hand-written HTML. No template engine, no framework.

**Rewritten 2026-09-08**, replacing the Streamlit surface (comparison dossier
"Two Routers, One Corpus" ss4): the competition requires every team member
to explain and modify any part of the submission on demand, and this
module's whole content is plain f-strings and one inlined `<style>` block -
nothing here needs a library to defend.

Every dynamic value goes through `_e()` before it reaches the page - a
question, an entity name, a raw infobox cell can all contain characters
that would otherwise break out of the surrounding markup.

This module must not import anything from `graph.src.query` or
`graph.src.answer` - see `ui/view.py`'s own docstring for why. If a page
looks wrong, the bug is upstream of here.
"""

from __future__ import annotations

from html import escape as _escape


def _e(value) -> str:
    """Escape anything for HTML. Every dynamic value on the page goes through here."""
    return _escape("" if value is None else str(value), quote=True)


CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
    font: 16px/1.55 -apple-system, "Segoe UI", Roboto, sans-serif;
    background: #faf6ef; color: #1c1a17; margin: 0;
}
main { max-width: 860px; margin: 0 auto; padding: 1.5rem 1.25rem 4rem; }
a { color: #7a3b2e; }
h1 { font-size: 1.5rem; margin: 0 0 0.2rem; }
h1 a { color: inherit; text-decoration: none; }
h2 { font-size: 1.05rem; margin: 1.4rem 0 0.6rem; }
.tagline { color: #8a8172; font-size: 0.92rem; margin: 0 0 1.1rem; }
nav { display: flex; gap: 1rem; margin: 0 0 1.4rem; border-bottom: 1px solid #e5ddcd; padding-bottom: 0.6rem; }
nav a { font-size: 0.9rem; text-decoration: none; }
nav a.active { color: #1c1a17; font-weight: 600; }
form.ask { display: flex; flex-direction: column; gap: 0.6rem; }
textarea, input[type=text] {
    font: inherit; padding: 0.6rem 0.7rem; border: 1px solid #d8cfbe; border-radius: 6px;
    background: #fff; color: inherit; width: 100%;
}
textarea { min-height: 4.2rem; resize: vertical; }
button {
    font: inherit; padding: 0.55rem 1.1rem; border-radius: 6px; border: none;
    background: #7a3b2e; color: #fff; cursor: pointer; width: fit-content;
}
button:hover { background: #63301f; }
.examples { display: flex; flex-direction: column; gap: 0.3rem; margin-top: 0.6rem; }
.examples a { font-size: 0.9rem; }
.badge {
    display: inline-block; padding: 0.15rem 0.55rem; border-radius: 999px;
    font-size: 0.78rem; font-weight: 600; margin-right: 0.4rem;
}
.badge.ok { background: #dff3e4; color: #17542c; }
.badge.decline { background: #fde9c9; color: #6d4106; }
.answer { font-size: 1.3rem; font-weight: 600; margin: 0.5rem 0 1rem; }
.meta { color: #8a8172; font-size: 0.85rem; margin-bottom: 0.9rem; }
ol.hops { padding-left: 1.2rem; }
ol.hops li { margin-bottom: 0.7rem; }
.hop-source { color: #8a8172; font-size: 0.82rem; display: block; margin-top: 0.15rem; }
.conflict {
    background: #fdf3e2; border: 1px solid #ecd9ad; border-radius: 6px;
    padding: 0.7rem 0.9rem; margin-bottom: 0.6rem; font-size: 0.92rem;
}
.candidates { list-style: none; padding: 0; }
.candidates li { margin-bottom: 0.3rem; }
.candidates a { text-decoration: none; }
details.trace { margin-top: 1.3rem; }
details.trace summary { cursor: pointer; color: #8a8172; font-size: 0.85rem; }
pre.trace {
    background: #1c1a17; color: #d8cfbe; padding: 0.8rem 1rem; border-radius: 6px;
    font-size: 0.78rem; line-height: 1.45; overflow-x: auto; white-space: pre-wrap;
}
.legend { font-size: 0.82rem; color: #8a8172; margin-bottom: 0.8rem; }
.graph-wrap { border: 1px solid #e5ddcd; border-radius: 8px; overflow: hidden; background: #faf6ef; }
footer { color: #8a8172; font-size: 0.8rem; margin-top: 2.5rem; }
"""

EXAMPLE_QUESTIONS = [
    "Which accord was ultimately won by the faction of which Ederon Fellgard is a member?",
    "Which war was won by the organization that included Isolde Mournvale as one of its members?",
    "Which individual was a member of the faction that ultimately won the War of Drowned Light?",
    "Who is Ederon Fellgard?",
]

_PHRASING_LABEL = {"model": "AI-phrased", "template": "templated", "none": "no phrasing needed"}


def _nav(active: str) -> str:
    def link(href: str, label: str, key: str) -> str:
        cls = ' class="active"' if key == active else ""
        return f'<a href="{href}"{cls}>{label}</a>'

    return (
        "<nav>"
        + link("/", "Ask", "ask")
        + link("/graph", "Graph", "graph")
        + "</nav>"
    )


def _shell(title: str, body: str, *, active: str = "ask") -> str:
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_e(title)}</title><style>{CSS}</style></head><body><main>"
        '<h1><a href="/">Delphi</a></h1>'
        '<p class="tagline">Ashen Era Knowledge Engine &mdash; ask a multi-hop question; '
        "every hop and every conflict is shown, not just the sentence.</p>"
        f"{_nav(active)}"
        f"{body}"
        "<footer>Every fact above cites the document, field and row it was read from.</footer>"
        "</main></body></html>"
    )


def _search_form(question: str = "") -> str:
    examples = "".join(
        f'<a href="/ask?q={_e(q)}">{_e(q)}</a>'
        for q in EXAMPLE_QUESTIONS
    )
    return (
        '<form class="ask" method="get" action="/ask">'
        f'<textarea name="q" placeholder="Ask a question about the Ashen Era archive...">{_e(question)}</textarea>'
        '<button type="submit">Ask</button>'
        "</form>"
        "<h2>Try one of these</h2>"
        f'<div class="examples">{examples}</div>'
    )


def page_index() -> str:
    return _shell("Delphi", _search_form(), active="ask")


def _status_badge(view: dict) -> str:
    cls = "ok" if view["answerable"] else "decline"
    label = view["status"].replace("_", " ")
    return f'<span class="badge {cls}">{_e(label)}</span>'


def _hops_block(view: dict) -> str:
    if not view["hops"]:
        return ""
    items = "".join(
        f"<li>{_e(h['from'])} &rarr;[{_e(h['relation'])}]&rarr; {_e(h['to'])}"
        f'<span class="hop-source">{_e(h["document"])} &mdash; field "{_e(h["field"])}" '
        f'(row {h["row"]}), tier {h["tier"]}: {_e(h["raw"])}</span></li>'
        for h in view["hops"]
    )
    return f"<h2>Evidence trail</h2><ol class=\"hops\">{items}</ol>"


def _conflicts_block(view: dict) -> str:
    if not view["conflicts"]:
        return ""
    blocks = []
    for c in view["conflicts"]:
        note = f' &mdash; "{_e(c["denial_sentence"])}"' if c["denial_sentence"] else ""
        blocks.append(
            f'<div class="conflict"><strong>{_e(c["entity"])}</strong>\'s own page '
            f'({_e(c["home_document"])}) <strong>{_e(c["status"])}</strong> '
            f'{_e(c["relation"])} to {_e(c["excluded_target"])}.{note}</div>'
        )
    return "<h2>Conflicts found along the way</h2>" + "".join(blocks)


def _candidates_block(view: dict) -> str:
    if not view["candidates"]:
        return ""
    items = "".join(
        f'<li><a href="/ask?q={_e("Who is " + c["name"] + "?")}">{_e(c["name"])}</a>'
        f' &mdash; {c["similarity"]:.3f} similar</li>'
        for c in view["candidates"]
    )
    return (
        "<h2>Closest names in the archive</h2>"
        f'<ul class="candidates">{items}</ul>'
        '<p class="meta">Resolution is exact-match only and never picks a winner - '
        "click one to ask about it directly.</p>"
    )


def _trace_block(log_lines: list[str]) -> str:
    if not log_lines:
        return ""
    body = "\n".join(_e(line) for line in log_lines)
    return (
        '<details class="trace"><summary>Processing trace</summary>'
        f"<pre class=\"trace\">{body}</pre></details>"
    )


def page_answer(question: str, view: dict, log_lines: list[str]) -> str:
    phrasing = _PHRASING_LABEL.get(view["phrasing"], view["phrasing"])
    model_note = f" &mdash; {_e(view['model'])}" if view["model"] else ""
    body = (
        _search_form(question)
        + "<h2>Result</h2>"
        + f"<p>{_status_badge(view)}<span class=\"meta\">{_e(view['status_gloss'])} "
        + f"&middot; {_e(phrasing)}{model_note}</span></p>"
        + f'<p class="answer">{_e(view["text"])}</p>'
        + _hops_block(view)
        + _conflicts_block(view)
        + _candidates_block(view)
        + _trace_block(log_lines)
    )
    title = f"{question[:60]} - Delphi" if question else "Delphi"
    return _shell(title, body, active="ask")


def page_graph(svg: str, legend: str, node_count: int, edge_count: int) -> str:
    relation_note = f"{node_count} entities, {edge_count} edges."
    body = (
        "<h2>The knowledge graph</h2>"
        f'<p class="meta">{_e(relation_note)}</p>'
        f'<div class="legend">{legend}</div>'
        f'<div class="graph-wrap">{svg}</div>'
    )
    return _shell("Delphi - Graph", body, active="graph")


def page_error(message: str, *, status: int = 404) -> str:
    body = f'<p class="meta">{status}</p><p class="answer">{_e(message)}</p>{_search_form()}'
    return _shell("Delphi - Not found" if status == 404 else "Delphi - Error", body)
