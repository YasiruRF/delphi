# ui/

The demo surface: a question box with a processing trace, and a graph page -
over the router (`graph/src/query/router.py`) and answer writer
(`graph/src/answer/writer.py`). Not an application - see `Architecture.md`
SS8's "Answer Writer"/"Question Router" rows for what it sits on top of.

**Stdlib `http.server`, not Streamlit, since 2026-09-08** (comparison
dossier "Two Routers, One Corpus" ss4, ported from Mithil's "Ashen Era
Archive Assistant"). No web framework, no template engine, no third-party
package at all - the competition requires every team member to explain and
modify any part of the submission on demand, and `ui/requirements.txt` is
now empty on purpose.

## What it owns

- `server.py` - the `http.server.ThreadingHTTPServer` entrypoint
  (`python -m ui.server`). An `Engine`, built once per process, holds the
  graph (`ui/state.py`'s `get_graph`) and answers `GET /`, `GET /ask?q=...`
  and `GET /graph`. Shows the answer, whether it was AI-phrased or
  templated (and by which model), the full per-hop evidence trail, and any
  same-tier conflict found along the way - never just the final sentence,
  per `docs/TODO.md`'s own requirement for this piece.
- `view.py` - the one seam between `graph/`'s result types
  (`RouterResult`, `AnswerResult`) and rendering: reads, groups and labels
  fields the engine already produced into a plain dict, and does nothing
  else. Its own import list is test-enforced (`ui/tests/test_view.py`) to
  stay exactly `{graph.src.answer.writer, graph.src.query.router}` - no
  reasoning module (`traverse`, `trust`, `entity_resolution`) may be
  imported here.
- `render.py` - every page as hand-written f-strings plus one inlined
  `<style>` block. Must not import anything from `graph.src.*` at all
  (test-enforced); if a page looks wrong, the bug is upstream of here.
- `graph_view.py` - a self-contained static SVG of the whole graph: a
  hand-rolled, deterministically-seeded Fruchterman-Reingold layout
  (`layout()`), then plain `<svg>` markup (`render_svg()`) - no JavaScript,
  no CDN, nothing fetched at render time. Serialising the graph for one
  particular picture is a rendering concern owned here, not something
  `graph_store` needs to know about.
- `log_capture.py` - captures the `graph.*`/`shared.*`/`ui.*` INFO-level
  logging those modules already emit for the duration of one question, so
  the page's collapsible "Processing trace" shows the *real* trace of what
  `route_question`/`write_answer` did - which entity resolved, which
  relations cued, how many candidate paths survived traversal and
  same-tier-conflict exclusion, which model phrased the answer or that it
  fell back to the template. Unlike the retired Streamlit version, this can
  no longer stream live mid-request (stdlib `http.server` has no
  server-push) - it renders once the whole answer is ready, same real log
  lines, just not live. Noted as a deliberate regression, not a silent one.
- `state.py` - the one process-wide cached `get_graph()`. A plain module
  cache rather than a framework decorator, since there is no framework.

## What it does not own

Routing and phrasing logic live in `graph/`, not here - this folder only
renders their output. If a question is answered wrong, the bug is in
`graph/src/query/router.py` or `graph/src/answer/writer.py`, not here.

## Running it

```
pip install -r extraction/requirements.txt -r graph/requirements.txt
python -m ui.server
```

Then open `http://localhost:8000`. The **Graph** page is in the top nav.
No `OPENROUTER_API_KEY` is required - without one, answers fall back to a
deterministic templated sentence built from the same verified evidence
(`graph/src/answer/writer.py`'s `phrasing: "template"` path, visible in
both the status line and the processing trace), which is what this dev
environment runs on by default. Same-tier conflict detection still needs
the corpus on disk for prose-confirmed denials; without it, findings
degrade to a structural-only `excluded` status rather than disappearing.

## Tests

```
pytest ui/tests/
```

`ui/tests/test_server.py` runs the real `ThreadingHTTPServer` on an
ephemeral port and makes real HTTP requests - no mocking of the
request/response cycle. `ui/tests/test_view.py` and `test_render.py`
enforce the import boundaries described above and check escaping,
conflict/candidate rendering, and status colouring directly, without a
running server. `ui/tests/test_graph_view.py` checks the generated SVG:
every node and edge present, self-contained (no script, no external URL),
deterministic across runs, almost nothing pinned to the canvas boundary.
