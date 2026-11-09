"""Fetch a WossiDiA subgraph and draw it with NetworkX."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from wossipy import WossiClient, WossiDiAError


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch and draw a WossiDiA subgraph with NetworkX."
    )
    parser.add_argument("pivot_id", type=int, help="PowerGraph ID of the start node")
    parser.add_argument(
        "--edge-type",
        action="append",
        required=True,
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
        default=Path("teilgraph.png"),
        help="output image path (default: teilgraph.png)",
    )
    args = parser.parse_args()

    if args.max_depth < 1:
        parser.error("--max-depth must be at least 1")

    try:
        subgraph = WossiClient().get_incident_subgraph(
            args.pivot_id,
            args.edge_type,
            max_depth=args.max_depth,
        )
        graph = subgraph.draw(output_path=args.output)
    except (WossiDiAError, ValueError) as exc:
        print(f"wossipy error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Saved {args.output}: {graph.number_of_nodes()} nodes, "
        f"{graph.number_of_edges()} edges"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
