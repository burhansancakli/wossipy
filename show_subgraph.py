"""Fetch a WossiDiA subgraph and export an interactive HTML explorer."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from wossipy import WossiClient


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch a WossiDiA subgraph and export a static HTML explorer."
    )
    parser.add_argument(
        "pivot",
        help="PowerGraph ID or WossiDiA signature of the start node",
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
        try:
            pivot_id = int(args.pivot)
        except ValueError:
            node = client.get_node_by_signature(args.pivot)
            pivot_id = node.get("id")
            if isinstance(pivot_id, bool) or not isinstance(pivot_id, int):
                raise ValueError(
                    f"node lookup for signature {args.pivot!r} did not return a valid ID"
                )

        subgraph = client.get_incident_subgraph(
            pivot_id,
            args.edge_type,
            max_depth=args.max_depth,
        )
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
