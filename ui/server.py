"""Delphi's demo surface: one question box, a processing trace, and the
cited answer with its full evidence trail - stdlib `http.server`, no
framework, no template engine.

**Rewritten 2026-09-08**, replacing Streamlit (comparison dossier "Two
Routers, One Corpus" ss4, ported from Mithil's "Ashen Era Archive
Assistant"). Routing and phrasing logic still live entirely in `graph/`;
this module only calls into it and renders the result (`ui/view.py`,
`ui/render.py`).

One deliberate capability regression from the Streamlit version, noted
rather than silently dropped: the processing trace can no longer stream
live mid-request (stdlib `http.server` has no server-push), so it is
rendered as a static, collapsible block once the whole answer has been
produced - the same real `graph.*`/`shared.*` log lines as before
(`ui/log_capture.py`, unchanged), just shown after the fact.

Run with `python -m ui.server` (or, in Docker, the image's own CMD).
"""

from __future__ import annotations

import argparse
import logging
import pathlib
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from graph.src.answer.writer import write_answer
from graph.src.graph_store.build import build_graph
from graph.src.graph_store.schema import Graph
from graph.src.query.router import route_question
from shared.settings import MissingCorpusError, get_settings
from ui import graph_view, render
from ui.log_capture import capture

_LOGGER = logging.getLogger("ui.server")


def _corpus_root() -> pathlib.Path | None:
    try:
        return get_settings().require_corpus()
    except MissingCorpusError:
        # Same-tier conflict detection degrades to a structural-only pass
        # (find_relational_conflicts accepts corpus_root=None) rather than
        # failing the whole request over a missing prose-confirmation source.
        return None


class Engine:
    """Built once per process: the graph, and the two cached renders that
    do not change once it is built."""

    def __init__(self, *, pool: object | None = None) -> None:
        self.graph: Graph = build_graph()
        self._svg: str | None = None
        #: Injected model client, for tests (mirrors `route_question`'s and
        #: `write_answer`'s own `pool` parameter) - `None` in production,
        #: which builds a real `OpenRouterPool` lazily inside those calls.
        self.pool = pool

    def graph_svg(self) -> str:
        if self._svg is None:
            self._svg = graph_view.render_svg(self.graph, graph_view.layout(self.graph))
        return self._svg

    def ask(self, question: str) -> tuple[dict, list[str]]:
        log_lines: list[str] = []
        with capture(log_lines):
            _LOGGER.info("Question received: %r", question)
            router_result = route_question(
                self.graph, question, corpus_root=_corpus_root(), pool=self.pool
            )
            answer = write_answer(router_result, question, self.graph, pool=self.pool)
        from ui.view import build_view

        view = build_view(router_result, answer)
        view["question"] = question
        return view, log_lines


def make_handler(engine: Engine) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "DelphiUI/1.0"

        def _send(self, body: str, status: int = 200) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:  # noqa: N802 - stdlib's own method name
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send(render.page_index())
                return
            if parsed.path == "/graph":
                graph = engine.graph
                relation_count = len({e.relation for e in graph.edges})
                legend = graph_view.legend_html()
                self._send(
                    render.page_graph(
                        engine.graph_svg(), legend, len(graph.nodes), len(graph.edges)
                    )
                )
                return
            if parsed.path == "/ask":
                question = (parse_qs(parsed.query).get("q") or [""])[0].strip()
                if not question:
                    self._send(render.page_index())
                    return
                try:
                    view, log_lines = engine.ask(question)
                except Exception as exc:  # noqa: BLE001 - render, never crash the server
                    _LOGGER.exception("Question failed: %r", question)
                    self._send(
                        render.page_error(f"{type(exc).__name__}: {exc}", status=500),
                        status=500,
                    )
                    return
                self._send(render.page_answer(question, view, log_lines))
                return
            self._send(render.page_error(f"No such page: {parsed.path}", status=404), status=404)

        def log_message(self, fmt: str, *args) -> None:  # noqa: A002 - stdlib signature
            print(f"  {self.address_string()} {fmt % args}")

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    engine = Engine()
    graph = engine.graph
    print(
        f"Delphi\n  {len(graph.nodes)} entities, {len(graph.edges)} edges, "
        f"{len({e.relation for e in graph.edges})} relations\n"
    )
    server = ThreadingHTTPServer((host, port), make_handler(engine))
    print(f"  Delphi on http://{host}:{port}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Delphi - Ashen Era Knowledge Engine")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
