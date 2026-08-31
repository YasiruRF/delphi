# ui/

The demo surface: a question box with a live processing terminal, and a
graph page - over the router (`graph/src/query/router.py`) and answer
writer (`graph/src/answer/writer.py`). Not an application - see
`Architecture.md` SS8's "Answer Writer"/"Question Router" rows for what it
sits on top of.

**Streamlit, not Flask, since 2026-08-31** (`docs/decisions.md` ADR-025) -
one Python codebase for the whole demo surface, and native graph display
without hand-writing a Jinja/vis-network template.

## What it owns

- `app.py` - the question page (Streamlit's entrypoint script, run via
  `streamlit run ui/app.py`). Builds the graph once per process
  (`ui/state.py`'s `get_graph`, `st.cache_resource`-cached) and reuses it
  for every question. Shows the answer, whether it was AI-phrased or
  templated (and by which model), the full per-hop evidence trail, and any
  same-tier conflict found along the way - never just the final sentence,
  per `docs/TODO.md`'s own requirement for this piece.
- `pages/1_Graph.py` - a force-directed view of the whole built graph,
  colored by `Node.entity_type`, edges labeled by relation and hoverable
  for their source citation. Auto-discovered in Streamlit's sidebar nav
  because it sits in `pages/` next to `app.py` - Streamlit's own
  multipage convention, not wired up by hand.
- `graph_view.py` - builds the graph page's HTML (via `pyvis`, which wraps
  vis-network in pure Python). Serialising the graph for one particular JS
  visualisation library is a rendering concern owned here, not something
  `graph_store` needs to know about - unchanged from the retired Flask
  version's stated boundary, just built with a Python library instead of a
  hand-written Jinja template.
- `log_capture.py` - the question page's live processing terminal. Listens
  to the `graph.*`/`shared.*`/`ui.*` INFO-level logging those modules
  already emit (added alongside this UI) for the duration of one question,
  so the terminal shows the *real* trace of what `route_question`/
  `write_answer` did - which entity resolved, which relations cued, how
  many candidate paths survived traversal and same-tier-conflict
  exclusion, which model phrased the answer or that it fell back to the
  template - not a narrative reconstructed after the fact.
- `state.py` - the one `st.cache_resource`-cached `get_graph()`, shared by
  both pages. Defined once here rather than once per page, because
  Streamlit's cache keys by decorated-function-identity - two separately
  defined copies would each get their own cache entry and the graph would
  build twice.

## What it does not own

Routing and phrasing logic live in `graph/`, not here - this folder only
renders their output (and, since the Streamlit switch, narrates it live by
listening to logging calls those modules make - it still never decides
anything). If a question is answered wrong, the bug is in
`graph/src/query/router.py` or `graph/src/answer/writer.py`, not here.

## Running it

```
pip install -r ui/requirements.txt -r extraction/requirements.txt -r graph/requirements.txt
streamlit run ui/app.py
```

Then open `http://localhost:8501` (Streamlit's default port; the Docker
image runs it on 8000 instead - see the root `Dockerfile`). The **Graph**
page is in the sidebar. No `OPENROUTER_API_KEY` is required - without one,
answers fall back to a deterministic templated sentence built from the
same verified evidence (`graph/src/answer/writer.py`'s `phrasing:
"template"` path, visible in both the answer badge and the terminal),
which is what this dev environment runs on by default. Same-tier conflict
detection still needs the corpus on disk for prose-confirmed denials;
without it, findings degrade to a structural-only `excluded` status rather
than disappearing.

## Tests

```
pytest ui/tests/
```

`ui/tests/test_app.py` uses `streamlit.testing.v1.AppTest` against the
real corpus-built graph (skipped if the corpus is absent) - no browser, no
network; the same in-process boundary the retired Flask `test_client()`
tests used. `ui/tests/test_graph_view.py` checks the generated graph HTML
directly: every node and edge present, no dangling edges, arrows and
hover citations in place, physics freezes once stable, the search box is
wired up.
