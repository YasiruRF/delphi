"""In-memory logging capture, for the Q&A page's live processing terminal.

`graph/src/query/router.py`, `graph/src/answer/writer.py`,
`graph/src/entity_resolution/disambiguate.py`, and
`shared/clients/openrouter.py` already log their own decision points at
INFO level (added alongside this UI - see `docs/decisions.md` ADR-025):
which entity resolved, which relations were cued, how many candidate paths
survived, which same-tier conflicts were found and excluded, which model
answered or that phrasing fell back to the template. This module just
listens for the duration of one question, so the terminal shows the real
trace of what `route_question`/`write_answer` actually did - not a
narrative reconstructed after the fact.

Scoped to the "graph" and "shared" logger namespaces (everything above
lives under one of those two packages) rather than the root logger, so a
third-party library's own INFO logging never leaks into the terminal.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Iterator

_NAMESPACES = ("graph", "shared", "ui")
_FORMAT = "%(asctime)s  %(name)s: %(message)s"
_DATEFMT = "%H:%M:%S"


class _ListHandler(logging.Handler):
    """Appends each formatted record to `sink`, notifying `on_line` after."""

    def __init__(self, sink: list[str], on_line: Callable[[list[str]], None] | None) -> None:
        super().__init__()
        self.sink = sink
        self.on_line = on_line
        self.setFormatter(logging.Formatter(_FORMAT, _DATEFMT))

    def emit(self, record: logging.LogRecord) -> None:
        self.sink.append(self.format(record))
        if self.on_line is not None:
            self.on_line(self.sink)


@contextlib.contextmanager
def capture(
    sink: list[str], *, on_line: Callable[[list[str]], None] | None = None
) -> Iterator[list[str]]:
    """Capture every graph.*/shared.*/ui.* INFO+ record into `sink`.

    `on_line`, if given, runs synchronously after each record is appended.
    Not used by `ui/server.py` since the 2026-09-08 move to stdlib
    `http.server` (comparison dossier "Two Routers, One Corpus" ss4) -
    a plain request/response cycle has no server-push to repaint with, so
    the trace is read from `sink` once the whole question has finished and
    rendered as a static block instead. The callback stays available for
    any caller that *can* repaint live (the retired Streamlit `app.py` used
    it this way, and a future UI could again).

    Removes the handler and restores each logger's prior level when the
    with-block exits, so a handler never survives past the one question it
    was attached for and reruns never accumulate duplicate handlers.
    """
    handler = _ListHandler(sink, on_line)
    loggers = [logging.getLogger(name) for name in _NAMESPACES]
    previous_levels = [logger.level for logger in loggers]
    try:
        for logger in loggers:
            logger.setLevel(logging.INFO)
            logger.addHandler(handler)
        yield sink
    finally:
        for logger, level in zip(loggers, previous_levels):
            logger.removeHandler(handler)
            logger.setLevel(level)
