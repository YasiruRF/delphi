# ui/

The demo surface: one form, one result panel, over the router
(`graph/src/query/router.py`) and answer writer
(`graph/src/answer/writer.py`). Not an application - see
`Architecture.md` SS8's "Answer Writer"/"Question Router" rows for what it
sits on top of.

## What it owns

- `app.py` - the Flask app. Builds the graph once at process start
  (`get_graph`) and holds it in memory; every request reuses it.
- `templates/index.html` - one page. Shows the answer, whether it was
  AI-phrased or templated (and by which model), the full per-hop evidence
  trail, and any same-tier conflict found along the way - never just the
  final sentence, per `docs/TODO.md`'s own requirement for this piece.
- `/graph` (`templates/graph.html`) - a force-directed view of the whole
  built graph (vis-network, via CDN - no new Python dependency), colored by
  `Node.entity_type`, edges labeled by relation and hoverable for their
  source citation. `/graph/data` is the JSON endpoint it fetches from -
  serialising the graph for this one visualisation library is a rendering
  concern owned here, not something `graph_store` needs to know about.

## What it does not own

Routing and phrasing logic live in `graph/`, not here - this folder only
renders their output. If a question is answered wrong, the bug is in
`graph/src/query/router.py` or `graph/src/answer/writer.py`, not here.

## Running it

```
pip install -r ui/requirements.txt -r extraction/requirements.txt -r graph/requirements.txt
python -m ui.app
```

Then open `http://localhost:8000`, or `http://localhost:8000/graph` to see
the graph itself rather than ask it a question. No `OPENROUTER_API_KEY` is required -
without one, answers fall back to a deterministic templated sentence built
from the same verified evidence (`graph/src/answer/writer.py`'s
`phrasing: "template"` path), which is what this dev environment runs on by
default. Same-tier conflict detection still needs the corpus on disk for
prose-confirmed denials; without it, findings degrade to a structural-only
`excluded` status rather than disappearing.

## Tests

```
pytest ui/tests/
```

Uses Flask's test client against the real corpus-built graph (skipped if
the corpus is absent) - no network, no browser.
