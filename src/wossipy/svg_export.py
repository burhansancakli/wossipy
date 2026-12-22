"""Standalone, linked SVG previews of the explorer's incidence graph."""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from importlib.resources import files
from itertools import chain
from threading import BoundedSemaphore
from typing import Any
from urllib.parse import urlencode, urlsplit
from xml.etree.ElementTree import Element, SubElement, tostring

DEFAULT_EXPLORER_URL = "https://mining.wossidia.de/"

COLORS = (
    "#c9a24b", "#8a9a5b", "#b3563b", "#5c7a9e", "#a0678c", "#6ba3a0",
    "#c98a4b", "#7d7db0", "#9a5b5b", "#5b9a7d", "#b0a06b", "#6b8ac9",
    "#9a7db0", "#7db09a", "#c9705b", "#8ab06b", "#d4b25e", "#7396b5",
)
PIVOT_COLORS = ("#ffd166", "#5eead4", "#f472b6", "#fb923c", "#a78bfa",
                "#60a5fa", "#a3e635", "#f87171", "#2dd4bf", "#e879f9")
BACKGROUND = "#14171f"


def _label(value: object) -> str:
    # XML 1.0 excludes several control characters even in escaped text.
    clean = re.sub(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(value))
    return " ".join(clean.split())


_FORCE_WORKERS = BoundedSemaphore(2)


def _force_positions(nodes, links):
    """Run the explorer's synchronous simulation in a request-local QuickJS context."""
    if not nodes:
        return {}
    payload = json.dumps({
        "nodes": [{"id": key, "degree": node["degree"]} for key, node in nodes.items()],
        "links": [{"source": a, "target": b} for a, b in links],
    }, allow_nan=False, separators=(",", ":"))
    # Cache only geometry, independent of focus, titles and other display data.
    simulate = _cached_simulation if len(payload) <= 1_000_000 else _simulate
    return dict(zip(nodes, simulate(payload), strict=True))


def _simulate(payload: str) -> tuple[tuple[float, float], ...]:
    try:
        import quickjs
    except ImportError as exc:
        raise RuntimeError("Install quickjs-ng to render force SVGs.") from exc

    if not _FORCE_WORKERS.acquire(timeout=2):
        raise RuntimeError("Force layout busy. Please retry.")
    try:
        context = quickjs.Context()
        context.set_memory_limit(128 * 1024 * 1024)
        context.set_time_limit(30)
        # D3 schedules a timer at construction. layout.js stops it immediately
        # and advances the simulation manually, so no event loop is needed.
        context.eval("""
            function setTimeout() { return 1; }
            function setInterval() { return 1; }
            function clearTimeout() {}
            function clearInterval() {}
        """)
        for name in ("d3-5.16.0.min.js", "layout.js"):
            context.eval(files("wossipy").joinpath(name).read_text(encoding="utf-8"))
        context.set("graph", context.parse_json(payload))
        result = context.eval("""
            forceLayout(d3, graph.nodes, graph.links);
            JSON.stringify(graph.nodes.map(n => [n.x, n.y]));
        """)
        return tuple((round(x, 3), round(y, 3)) for x, y in json.loads(result))
    except (quickjs.JSException, OSError, TypeError, ValueError, MemoryError) as exc:
        raise RuntimeError("QuickJS could not compute the D3 force layout.") from exc
    finally:
        _FORCE_WORKERS.release()


_cached_simulation = lru_cache(maxsize=8)(_simulate)


def _positions(nodes, links, pivots):
    """Walk the incidence graph in breadth-first rings, keeping siblings together."""
    adjacent = {key: [] for key in nodes}
    for source, target in links:
        adjacent[source].append(target)
        adjacent[target].append(source)

    roots = [p for p in pivots if p in nodes]
    positions = {}
    seen = set()
    radius = 0.0
    # Remaining components start on new rings. Each adjacency is visited once.
    for group in chain([roots], ([key] for key in nodes if key not in seen)):
        ring = [key for key in group if key not in seen]
        seen.update(ring)
        while ring:
            if positions or len(ring) > 1:
                radius = max(radius + max(105, len(ring) * 0.6), len(ring) * 29 / math.tau)
            following = []
            for i, key in enumerate(ring):
                angle = math.tau * i / len(ring) - math.pi / 2
                positions[key] = (round(radius * math.cos(angle)), round(radius * math.sin(angle)))
                for other in adjacent[key]:
                    if other not in seen:
                        seen.add(other)
                        following.append(other)
            ring = following
    return positions


def validate_explorer_url(value: str) -> str:
    url = urlsplit(value)
    if (url.scheme not in {"http", "https"} or not url.hostname
            or url.username is not None or "?" in value or "#" in value
            or chr(92) in value or any(c.isspace() for c in value)):
        raise ValueError("Expected an HTTP(S) explorer URL without credentials, query or fragment")
    return value


def render_graph_svg(
    graph: dict[str, Any], layout: str = "force", *, explorer_url: str = DEFAULT_EXPLORER_URL,
) -> bytes:
    if layout not in ("force", "radial"):
        raise ValueError("Expected layout=force or layout=radial")
    nodes = {node["id"]: node for node in graph["nodes"]}
    links = [(edge["source"], edge["target"]) for edge in graph["links"]
             if edge["source"] in nodes and edge["target"] in nodes]
    focus = next((key for key in nodes if str(key) == graph["focus"]), None)
    pivots = graph["pivots"]
    params = [("layout", layout)]
    for pivot, depth in zip(pivots, graph["depths"]):
        params.extend([("pivot", pivot), ("depth", depth)])
    if not pivots:
        params.append(("depth", graph["empty_depth"]))
    if focus is not None:
        params.append(("focus", focus))
    href = validate_explorer_url(explorer_url) + "?" + urlencode(params)

    points = (_positions(nodes, links, pivots) if layout == "radial"
              else _force_positions(nodes, links))
    neighbors = {v if u == focus else u for u, v in links if focus in (u, v)}
    xs = [x for x, _ in points.values()] or [0]
    ys = [y for _, y in points.values()] or [0]
    span = max(540, max(xs) - min(xs), max(ys) - min(ys))
    font = max(15, round(span / 55))
    width = max(720, max(xs) - min(xs) + 24 * font)
    height = max(400, max(ys) - min(ys) + 10 * font)
    left = (min(xs) + max(xs) - width) // 2
    top = (min(ys) + max(ys) - height) // 2
    svg = Element("svg", xmlns="http://www.w3.org/2000/svg",
                  viewBox=f"{left} {top} {width} {height}",
                  width="1200", height=str(round(1200 * height / width)))
    svg.set("data-layout", layout)
    svg.set("data-pivots", ",".join(map(str, pivots)))
    svg.set("data-depths", ",".join(map(str, graph["depths"])))
    if not pivots:
        svg.set("data-empty-depth", str(graph["empty_depth"]))
    if focus is not None:
        svg.set("data-focus", _label(focus))
    SubElement(svg, "title").text = "WossiDiA · Open interactive graph"
    canvas = SubElement(svg, "a", href=href, target="_top")
    SubElement(canvas, "rect", x=str(left), y=str(top), width=str(width),
               height=str(height), fill=BACKGROUND)
    if not nodes:
        SubElement(canvas, "text", fill="#fff", **{"text-anchor": "middle"}).text = "No nodes"

    colors = {group: COLORS[i % len(COLORS)] for i, group in
              enumerate(sorted({node["group_label"] for node in nodes.values()}))}
    pivot_colors = {p: PIVOT_COLORS[i % len(PIVOT_COLORS)] for i, p in enumerate(pivots)}
    # Keep incidence links distinct so the host can rebuild D3's link force.
    for source, target in links:
        x, y = points[source]
        u, v = points[target]
        faded = focus is not None and focus not in (source, target)
        SubElement(canvas, "line", x1=str(x), y1=str(y), x2=str(u), y2=str(v),
                   stroke="#4a5266", opacity="0.025" if faded else "0.62",
                   **{"stroke-width": "1.42", "data-source": _label(source),
                      "data-target": _label(target)})

    max_degree = max((n["degree"] for n in nodes.values()), default=0) or 1
    labels = []
    for key, node in nodes.items():
        x, y = points[key]
        selected = key == focus
        pivot = key in pivot_colors
        size = 4 + 32 * math.sqrt(node["degree"] / max_degree)
        faded = focus is not None and not selected and key not in neighbors
        attrs = {
            "data-node-id": _label(key),
            "data-x": str(x),
            "data-y": str(y),
            "data-degree": str(node["degree"]),
            "data-group": _label(node["group_label"]),
            "data-shared": "1" if node["is_shared"] else "0",
            "fill": colors[node["group_label"]],
            "stroke": "#c9a24b" if selected else pivot_colors.get(
                key, "#fff" if node["is_shared"] else BACKGROUND),
            "stroke-width": "3" if selected or pivot else "2.5" if node["is_shared"] else "1.2",
            "opacity": "0.07" if faded else "1",
        }
        if node["is_shared"]:
            attrs["stroke-dasharray"] = "2,1"
        if node["is_relationship"]:
            # D3 symbolTriangle takes an area and uses the centroid as its origin.
            half = size * 1.2 / math.sqrt(math.sqrt(3))
            dy = half / math.sqrt(3)
            shape = SubElement(canvas, "polygon", **attrs,
                               points=f"{x},{y-2*dy} {x+half},{y+dy} {x-half},{y+dy}")
        else:
            shape = SubElement(canvas, "circle", cx=str(x), cy=str(y),
                               r=str(size / math.sqrt(math.pi)), **attrs)
        title = _label(node["label"])
        SubElement(shape, "title").text = title
        if selected or pivot or (not faded and node["degree"] > max_degree * 0.32):
            labels.append((x, y - size - 4, title, selected))
    for x, y, text, selected in labels:
        SubElement(canvas, "text", x=str(x), y=str(y),
                   fill="#ffd166" if selected else "#b9b2a0", stroke=BACKGROUND,
                   **{"text-anchor": "middle", "font-family": "sans-serif",
                      "font-size": str(font), "paint-order": "stroke",
                      "stroke-width": str(round(font * 0.28))}).text = text
    return tostring(svg, encoding="utf-8", xml_declaration=True)
