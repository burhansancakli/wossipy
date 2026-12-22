"""Local web server for the interactive WossiDiA graph explorer."""

from __future__ import annotations

import argparse
import json
import os
import struct
import zlib
from html import escape
from importlib.resources import files
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .client import WossiClient
from .html_export import (
    _explorer_data,
    _render_explorer_data_html,
)
from .subgraph import Subgraph, _combine_subgraphs
from .svg_export import DEFAULT_EXPLORER_URL, render_graph_svg, validate_explorer_url

MAX_INTERACTIVE_DEPTH = 3
MAX_REQUEST_BYTES = 1_048_576


def _resolve_pivot(client: WossiClient, value: str) -> int:
    try:
        pivot_id = int(value)
    except ValueError:
        node = client.get_node_by_signature(value)
        pivot_id = node.get("id")
    if isinstance(pivot_id, bool) or not isinstance(pivot_id, int) or pivot_id < 0:
        raise ValueError(f"could not resolve {value!r} to a valid node ID")
    return pivot_id


def _request_pivots(payload: dict[str, Any]) -> list[int]:
    pivots = payload.get("pivots")
    if (
        not isinstance(pivots, list)
        or not pivots
        or any(
            isinstance(pivot, bool) or not isinstance(pivot, int) or pivot < 0
            for pivot in pivots
        )
    ):
        raise ValueError("A non-empty list of valid pivot IDs is required")
    return pivots


def _pivot_index(payload: dict[str, Any], pivots: list[int]) -> int:
    index = payload.get("pivot_index")
    if (
        isinstance(index, bool)
        or not isinstance(index, int)
        or not 0 <= index < len(pivots)
    ):
        raise ValueError("A valid pivot index is required")
    return index


def _build_subgraph(
    client: WossiClient,
    pivots: list[int],
    *,
    depths: list[int],
) -> Subgraph:
    if not pivots:
        raise ValueError("A graph requires at least one pivot")
    if len(set(pivots)) != len(pivots):
        raise ValueError("Pivots must be different nodes")
    if (
        not isinstance(depths, list)
        or len(depths) != len(pivots)
        or any(type(d) is not int or not 1 <= d <= MAX_INTERACTIVE_DEPTH for d in depths)
    ):
        raise ValueError("Provide one valid depth per pivot")
    if len(pivots) == 1:
        return client.get_incident_subgraph(pivots[0], max_depth=depths[0])
    subgraphs = [
        client.get_incident_subgraph(pivot_id, max_depth=depth)
        for pivot_id, depth in zip(pivots, depths)
    ]
    return _combine_subgraphs(subgraphs, max_depth=max(depths))


def _empty_graph_data(max_depth: int) -> dict[str, Any]:
    return {
        "mode": "wossidia",
        "dataset": f"WossiDiA graph (no pivots, depth {max_depth})",
        "pivot_id": None,
        "pivot_ids": [],
        "pivot_depths": [],
        "cooccurrence": False,
        "max_depth": max_depth,
        "total_graph_nodes": 0,
        "total_graph_edges": 0,
        "shown_nodes": 0,
        "top_keywords_overall": [],
        "algorithms": {
            "louvain": {
                "available": True,
                "modularity": None,
                "n_communities": 0,
            },
            "girvan_newman": {
                "available": False,
                "modularity": None,
                "n_communities": None,
            },
        },
        "nodes": [],
        "edges": [],
    }


def _encode_png(width: int, height: int, rgba: bytes) -> bytes:
    """Encode validated RGBA8 rows with PNG filter type zero."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(data, zlib.crc32(kind))))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    compressor = zlib.compressobj(level=3)
    pixels = memoryview(rgba)
    stride = width * 4
    compressed = bytearray()
    for start in range(0, len(rgba), stride):
        compressed.extend(compressor.compress(b"\x00"))
        compressed.extend(compressor.compress(pixels[start:start + stride]))
    compressed.extend(compressor.flush())
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", compressed) + chunk(b"IEND", b""))


def _preview_graph(
    client: WossiClient,
    query: dict[str, list[str]],
    default_depth: int,
    initial: dict[str, Any] | None,
) -> dict[str, Any]:
    layouts = query.get("layout", ["force"])
    if layouts not in (["force"], ["radial"]):
        raise ValueError("Expected layout=force or layout=radial")
    ids = query.get("pivot", [])
    values = query.get("depth", [str(default_depth)])
    if any(not value.isascii() or not value.isdecimal() for value in ids):
        raise ValueError("Expected numeric pivot IDs")
    pivots = [int(value) for value in ids]
    if any(pivot > 2**53 - 1 for pivot in pivots):
        raise ValueError("Pivot ID exceeds browser integer precision")
    if len(values) != 1 and len(values) != len(pivots):
        raise ValueError("Provide one shared depth or one depth per pivot")
    if any(value not in {"1", "2", "3"} for value in values):
        raise ValueError("Depth must be between 1 and 3")
    depths = [int(v) for v in values]
    if len(depths) == 1:
        depths *= len(pivots)

    if initial and "pivot" not in query and "depth" not in query:
        data = initial
    elif not pivots:
        data = _empty_graph_data(int(values[0]))
    elif (initial and pivots == [initial["pivot_id"]]
          and depths == [initial["max_depth"]]):
        data = initial
    else:
        data = _explorer_data(_build_subgraph(client, pivots, depths=depths))

    # Send only fields used by the embedded view, never the full detail records.
    focus = query.get("focus", [])
    keys = ("id", "label", "degree", "group_label", "is_relationship", "is_shared")
    return {
        "layout": layouts[0],
        "empty_depth": data["max_depth"],
        "pivots": data["pivot_ids"] or (
            [] if data["pivot_id"] is None else [data["pivot_id"]]
        ),
        "depths": data.get("pivot_depths", [data["max_depth"]] * (len(data["pivot_ids"]) or 1)),
        "focus": focus[0] if len(focus) == 1 else None,
        "nodes": [{key: node.get(key) for key in keys} for node in data["nodes"]],
        "links": [
            {"source": link["source"], "target": link["target"]}
            for link in data["edges"]
        ],
    }


def _graph_fragment(graph: dict[str, Any]) -> bytes:
    encoded = escape(json.dumps(graph, ensure_ascii=False, separators=(",", ":")))
    return f'<div class="wossipy-graph" data-wossipy="{encoded}"></div>'.encode()


def _make_handler(
    client: WossiClient,
    page: str,
    default_depth: int,
    initial: dict[str, Any] | None = None,
    explorer_url: str = DEFAULT_EXPLORER_URL,
) -> type[BaseHTTPRequestHandler]:
    explorer_url = validate_explorer_url(explorer_url)

    class ExplorerRequestHandler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if getattr(self, "_embed", False):
                self.send_header("Vary", "Origin")
                if self.headers.get("Origin") == "https://apps.wossidia.de":
                    self.send_header("Access-Control-Allow-Origin", "https://apps.wossidia.de")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8")

        def do_GET(self) -> None:
            url = urlsplit(self.path)
            query = parse_qs(url.query, keep_blank_values=True)
            if url.path == "/api/search":
                try:
                    node = client.search_first(query.get("q", [""])[0])
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except RuntimeError:
                    self._send_json(502, {"error": "WossiDiA search failed."})
                else:
                    self._send_json(200, {"result": node})
                return
            if url.path == "/embed.js":
                self._embed = True
                # One browser module with exactly the explorer's layout functions.
                package = files("wossipy")
                script = f"const explorerRoot = {json.dumps(explorer_url)};\n".encode()
                script += b"\n".join(
                    package.joinpath(name).read_bytes() for name in ("layout.js", "embed.js")
                )
                self._send(200, script, "text/javascript; charset=utf-8")
                return
            data_only = url.path == "/graph.json"
            svg = url.path == "/" and query.get("svg-only") == ["1"]
            fragment = url.path == "/" and query.get("div-only") == ["1"]
            if data_only or svg or fragment:
                self._embed = True
                try:
                    graph = _preview_graph(client, query, default_depth, initial)
                    if data_only:
                        self._send_json(200, graph)
                        return
                    body = (render_graph_svg(graph, graph["layout"], explorer_url=explorer_url)
                            if svg else _graph_fragment(graph))
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except RuntimeError as exc:
                    self._send_json(502, {"error": str(exc)})
                else:
                    mime = "image/svg+xml" if svg else "text/html"
                    self._send(200, body, f"{mime}; charset=utf-8")
                return
            if url.path != "/":
                self._send_json(404, {"error": "Not found"})
                return
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

        def _screenshot(self) -> None:
            try:
                width = int(self.headers.get("X-Width", "0"))
                height = int(self.headers.get("X-Height", "0"))
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid dimensions or length"})
                return
            if (self.headers.get_content_type() != "application/octet-stream"
                    or not 1 <= width <= 16384 or not 1 <= height <= 16384
                    or width * height > 12_000_000 or size != width * height * 4):
                self._send_json(400, {"error": "Invalid RGBA image"})
                return
            pixels = self.rfile.read(size)
            if len(pixels) != size:
                self._send_json(400, {"error": "Incomplete image"})
                return
            self._send(200, _encode_png(width, height, pixels), "image/png")

        def do_POST(self) -> None:
            if urlsplit(self.path).path == "/api/screenshot":
                self._screenshot()
                return
            if urlsplit(self.path).path != "/api/subgraph":
                self._send_json(404, {"error": "Not found"})
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length"})
                return
            if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
                self._send_json(400, {"error": "Request body is missing or too large"})
                return
            try:
                payload = json.loads(self.rfile.read(content_length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"error": "Request body must be valid JSON"})
                return
            if not isinstance(payload, dict):
                self._send_json(400, {"error": "Request body must be a JSON object"})
                return

            action = payload.get("action", "set")
            if not isinstance(action, str) or action not in {
                "set",
                "add",
                "change",
                "remove",
                "restore",
            }:
                self._send_json(
                    400, {"error": "Action must be set, add, change, remove, or restore"}
                )
                return
            depth = payload.get("max_depth", default_depth)
            if (
                isinstance(depth, bool)
                or not isinstance(depth, int)
                or depth < 1
                or depth > MAX_INTERACTIVE_DEPTH
            ):
                self._send_json(
                    400,
                    {"error": f"Depth must be between 1 and {MAX_INTERACTIVE_DEPTH}"},
                )
                return

            try:
                if action == "restore":
                    if payload.get("pivots") == []:
                        self._send_json(200, _empty_graph_data(depth))
                        return
                    pivots = _request_pivots(payload)
                elif action == "set":
                    value = payload.get("node")
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError("Enter a node ID or signature")
                    pivots = [_resolve_pivot(client, value.strip())]
                elif action == "add":
                    value = payload.get("node")
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError("Enter a node ID or signature")
                    pivots = _request_pivots(payload)
                    pivots.append(_resolve_pivot(client, value.strip()))
                elif action == "change":
                    pivots = _request_pivots(payload)
                    index = _pivot_index(payload, pivots)
                    value = payload.get("node")
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError("Enter a replacement node ID or signature")
                    pivots[index] = _resolve_pivot(client, value.strip())
                else:
                    pivots = _request_pivots(payload)
                    pivots.pop(_pivot_index(payload, pivots))
                    if not pivots:
                        self._send_json(200, _empty_graph_data(depth))
                        return

                # Depths follow the resulting pivot order after the action.
                depths = payload.get("pivot_depths", [depth] * len(pivots))
                subgraph = _build_subgraph(client, pivots, depths=depths)
                self._send_json(200, _explorer_data(subgraph))
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except RuntimeError as exc:
                self._send_json(502, {"error": str(exc)})

    return ExplorerRequestHandler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve an interactive WossiDiA graph explorer on localhost."
    )
    parser.add_argument(
        "pivot",
        nargs="?",
        help="PowerGraph ID or WossiDiA signature (omit to start with an empty graph)",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=1,
        choices=range(1, MAX_INTERACTIVE_DEPTH + 1),
        help="relationship steps to load (1-3, default: 1)",
    )
    parser.add_argument(
        "--port", type=int, default=8000, help="local port (default: 8000)"
    )
    parser.add_argument(
        "--explorer-url", type=validate_explorer_url,
        default=os.environ.get("WOSSIPY_EXPLORER_URL", DEFAULT_EXPLORER_URL),
        help="Public explorer URL for SVG and embed links",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    try:
        client = WossiClient()
        if args.pivot is None:
            initial = _empty_graph_data(args.max_depth)
        else:
            pivot_id = _resolve_pivot(client, args.pivot)
            initial = _explorer_data(
                client.get_incident_subgraph(pivot_id, max_depth=args.max_depth)
            )
        page = _render_explorer_data_html(initial, server_enabled=True)
    except (RuntimeError, ValueError) as exc:
        parser.exit(1, f"wossipy error: {exc}\n")

    try:
        server = ThreadingHTTPServer(
            ("127.0.0.1", args.port),
            _make_handler(client, page, args.max_depth, initial, args.explorer_url),
        )
    except OSError as exc:
        parser.exit(1, f"wossipy error: could not start local server: {exc}\n")
    print(f"Explorer running at http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping explorer.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
