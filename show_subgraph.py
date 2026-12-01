"""Fetch a WossiDiA subgraph and export an interactive HTML explorer."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from wossipy import Subgraph, WossiClient


def _resolve_pivot(client: WossiClient, value: str) -> int:
    try:
        return int(value)
    except ValueError:
        node = client.get_node_by_signature(value)
        pivot_id = node.get("id")
        if isinstance(pivot_id, bool) or not isinstance(pivot_id, int):
            raise ValueError(
                f"node lookup for signature {value!r} did not return a valid ID"
            )
        return pivot_id


def _combine_subgraphs(
    first: Subgraph,
    second: Subgraph,
    *,
    max_depth: int,
) -> Subgraph:
    nodes = {
        node["id"]: node
        for node in (*first.nodes, *second.nodes)
        if isinstance(node.get("id"), int) and not isinstance(node.get("id"), bool)
    }
    edges = {
        edge["id"]: edge
        for edge in (*first.edges, *second.edges)
        if isinstance(edge.get("id"), int) and not isinstance(edge.get("id"), bool)
    }
    return Subgraph(
        pivot_id=first.pivot_id,
        path=f"{first.path} + {second.path}",
        nodes=tuple(nodes.values()),
        edges=tuple(edges.values()),
        metadata={
            "max_depth": max_depth,
            "cooccurrence": True,
            "pivot_ids": [first.pivot_id, second.pivot_id],
            "first_node_ids": [
                node["id"]
                for node in first.nodes
                if isinstance(node.get("id"), int)
                and not isinstance(node.get("id"), bool)
            ],
            "second_node_ids": [
                node["id"]
                for node in second.nodes
                if isinstance(node.get("id"), int)
                and not isinstance(node.get("id"), bool)
            ],
            "first_edge_ids": [
                edge["id"]
                for edge in first.edges
                if isinstance(edge.get("id"), int)
                and not isinstance(edge.get("id"), bool)
            ],
            "second_edge_ids": [
                edge["id"]
                for edge in second.edges
                if isinstance(edge.get("id"), int)
                and not isinstance(edge.get("id"), bool)
            ],
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch a WossiDiA subgraph and export a static HTML explorer."
    )
    parser.add_argument(
        "pivot",
        help="first PowerGraph ID or WossiDiA signature",
    )
    parser.add_argument(
        "--second-pivot",
        help="second PowerGraph ID or WossiDiA signature; combines both depth-limited neighborhoods",
    )
    parser.add_argument(
        "--edge-type",
        action="append",
        help="edge type to follow; repeat to include more than one type",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=1,
        help="number of edge steps from the pivot (default: 1)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("wossidia.html"),
        help="output HTML path (default: wossidia.html)",
    )
    args = parser.parse_args()

    if args.max_depth < 1:
        parser.error("--max-depth must be at least 1")

    try:
        client = WossiClient()
        pivot_id = _resolve_pivot(client, args.pivot)
        first_subgraph = client.get_incident_subgraph(
            pivot_id, args.edge_type, max_depth=args.max_depth
        )
        if args.second_pivot:
            second_pivot_id = _resolve_pivot(client, args.second_pivot)
            if second_pivot_id == pivot_id:
                raise ValueError("the two pivots must be different nodes")
            second_subgraph = client.get_incident_subgraph(
                second_pivot_id, args.edge_type, max_depth=args.max_depth
            )
            subgraph = _combine_subgraphs(
                first_subgraph,
                second_subgraph,
                max_depth=args.max_depth,
            )
        else:
            subgraph = first_subgraph
        subgraph.to_html(args.output)
    except (RuntimeError, ValueError) as exc:
        print(f"wossipy error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Saved {args.output}: {len(subgraph.nodes)} nodes, "
        f"{len(subgraph.edges)} relationships"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
