"""Renders the whole built graph as a self-contained static SVG - no
JavaScript, no CDN, nothing fetched at render time.

**Rewritten 2026-09-08**, replacing the pyvis/vis-network version (comparison
dossier "Two Routers, One Corpus" ss4): ported from Mithil's ("Ashen Era
Archive Assistant") `src/ui/graphview.py`. Their own stated reason is the one
that mattered here too - the competition requires every team member to
explain and modify any part of the submission on demand, and a
CDN-fetched JS library nobody on this project wrote does not clear that bar
the way a hand-rolled ~100-line force-directed layout does. It also removes
the one place `ui/` needed a live network fetch (pyvis's `cdn_resources="remote"`)
to render at all.

Still owned entirely by `ui/`, not `graph_store` - serialising the graph for
one particular picture is a rendering concern (`ui/README.md`'s own stated
boundary, unchanged by this rewrite).

Layout is a plain Fruchterman-Reingold force-directed simulation, seeded
deterministically from each node's own key (not an RNG) so the picture is
byte-identical on every run - a report screenshot has to match what a judge
sees live, and a random layout would not guarantee that.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

from graph.src.graph_store.schema import Graph

#: Matches Node.entity_type exactly (graph/src/graph_store/schema.py's own
#: comment: "character | faction | location | creature | conflict |
#: artifact | None"), plus "unknown" for the ~third of nodes that are
#: edge-only (mentioned as a link target, no wiki page of their own).
ENTITY_TYPE_COLORS = {
    "character": "#7a3b2e",
    "faction": "#3c6e47",
    "location": "#3b5a7a",
    "creature": "#a85b1f",
    "conflict": "#6a4c93",
    "artifact": "#2f7a6e",
    "unknown": "#8a8172",
}

WIDTH = 1100
HEIGHT = 760
ITERATIONS = 200


@dataclass
class Point:
    x: float
    y: float


def _seeded_position(key: str) -> Point:
    """A deterministic starting position derived from `key`'s own hash,
    not an RNG - the same graph always lays out to the same picture."""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    angle = (int.from_bytes(digest[:4], "big") / 0xFFFFFFFF) * 2 * math.pi
    radius = 0.25 + (int.from_bytes(digest[4:8], "big") / 0xFFFFFFFF) * 0.7
    return Point(
        WIDTH / 2 + math.cos(angle) * radius * WIDTH * 0.42,
        HEIGHT / 2 + math.sin(angle) * radius * HEIGHT * 0.42,
    )


def layout(graph: Graph, iterations: int = ITERATIONS) -> dict[str, Point]:
    """Fruchterman-Reingold force-directed layout over every node the graph
    has, edge-only nodes included.

    `k` (the ideal inter-node distance) is the textbook `sqrt(area/n)`
    scaled by a measured `0.5` factor - the unscaled textbook value crowds
    a large minority of nodes against the canvas boundary at this graph's
    density; `0.5` was swept against 0.35/0.65/0.8 and keeps almost nothing
    pinned to the edge (regression-tested in `ui/tests/test_graph_view.py`).
    """
    keys = sorted(graph.nodes)
    positions = {key: _seeded_position(key) for key in keys}
    if not keys:
        return positions

    area = WIDTH * HEIGHT
    k = math.sqrt(area / len(keys)) * 0.5
    temperature = WIDTH / 8
    adjacency = [
        (e.source, e.target)
        for e in graph.edges
        if e.source in positions and e.target in positions
    ]

    for _ in range(iterations):
        disp = {key: Point(0.0, 0.0) for key in keys}

        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                dx = positions[a].x - positions[b].x
                dy = positions[a].y - positions[b].y
                distance = max(math.hypot(dx, dy), 0.01)
                force = (k * k) / distance
                ux, uy = dx / distance, dy / distance
                disp[a].x += ux * force
                disp[a].y += uy * force
                disp[b].x -= ux * force
                disp[b].y -= uy * force

        for source, target in adjacency:
            dx = positions[source].x - positions[target].x
            dy = positions[source].y - positions[target].y
            distance = max(math.hypot(dx, dy), 0.01)
            force = (distance * distance) / k
            ux, uy = dx / distance, dy / distance
            disp[source].x -= ux * force
            disp[source].y -= uy * force
            disp[target].x += ux * force
            disp[target].y += uy * force

        for key in keys:
            p = positions[key]
            disp[key].x += (WIDTH / 2 - p.x) * 0.03
            disp[key].y += (HEIGHT / 2 - p.y) * 0.03

        for key in keys:
            d = disp[key]
            magnitude = max(math.hypot(d.x, d.y), 0.01)
            step = min(magnitude, temperature)
            p = positions[key]
            p.x = min(WIDTH - 60, max(60, p.x + (d.x / magnitude) * step))
            p.y = min(HEIGHT - 40, max(40, p.y + (d.y / magnitude) * step))

        temperature = max(temperature * 0.95, 0.5)

    return positions


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_svg(graph: Graph, positions: dict[str, "Point"] | None = None) -> str:
    """The whole graph as one self-contained `<svg>` string - every node,
    every edge, arrows omitted (undirected-looking lines read better at
    this density than 265+ arrowheads would), hoverable `<title>` citations,
    no sampling or "top N by degree" trimming.
    """
    if positions is None:
        positions = layout(graph)

    parts = [
        f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" width="100%" '
        'xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="The Delphi knowledge graph: {len(graph.nodes)} entities, '
        f'{len(graph.edges)} edges">',
        f"<rect width=\"{WIDTH}\" height=\"{HEIGHT}\" fill=\"#faf6ef\"/>",
        "<g stroke=\"#c9bfae\" stroke-width=\"0.8\" opacity=\"0.75\">",
    ]

    for edge in graph.edges:
        if edge.source not in positions or edge.target not in positions:
            continue
        a, b = positions[edge.source], positions[edge.target]
        dashes = "" if edge.assertion == "asserts" else " stroke-dasharray=\"4 3\""
        title = _escape(f"{edge.relation} - {edge.document} ({edge.field_name}): {edge.raw}")
        parts.append(
            f'<line x1="{a.x:.1f}" y1="{a.y:.1f}" x2="{b.x:.1f}" y2="{b.y:.1f}"{dashes}>'
            f"<title>{title}</title></line>"
        )
    parts.append("</g>")

    for key, node in sorted(graph.nodes.items()):
        if key not in positions:
            continue
        p = positions[key]
        group = node.entity_type or "unknown"
        color = ENTITY_TYPE_COLORS.get(group, ENTITY_TYPE_COLORS["unknown"])
        radius = 6 if node.page else 4
        page_line = node.page or "(no wiki page of its own - a link target)"
        title = _escape(f"{node.name} ({group})\n{page_line}")
        parts.append(
            f'<circle cx="{p.x:.1f}" cy="{p.y:.1f}" r="{radius}" fill="{color}">'
            f"<title>{title}</title></circle>"
        )
        parts.append(
            f'<text x="{p.x:.1f}" y="{p.y - radius - 3:.1f}" font-size="7.5" '
            f'text-anchor="middle" fill="#1c1a17">{_escape(node.name)}</text>'
        )

    parts.append("</svg>")
    return "".join(parts)


def legend_html() -> str:
    """Inline-styled legend spans, standalone from `ui/render.py`'s own CSS -
    the same reasoning `render_svg` follows: this page never depends on
    anything not shipped inside it."""
    swatches = "".join(
        f'<span style="display:inline-block;width:0.7rem;height:0.7rem;'
        f'border-radius:50%;background:{color};margin:0 0.35rem 0 0.9rem;'
        f'vertical-align:middle;"></span>{group}'
        for group, color in ENTITY_TYPE_COLORS.items()
    )
    return (
        '<div style="font-size:0.82rem;color:#8a8172;">'
        f"{swatches}"
        '<br>Larger dot = has its own wiki page. Dashed line = a denied or '
        "secret claim, not an ordinary asserted fact."
        "</div>"
    )
