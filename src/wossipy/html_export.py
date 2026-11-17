"""Export WossiDiA subgraphs as interactive static HTML."""

from __future__ import annotations

import json
from html import escape
from importlib.resources import files
from pathlib import Path
from typing import Any

from .subgraph import Subgraph


def _type_name(value: Any, default: str) -> str:
    if isinstance(value, dict):
        names = [name for name in value.values() if isinstance(name, str)]
        if names:
            return ", ".join(names)
    if isinstance(value, str) and value:
        return value
    return default


def _node_label(node: dict[str, Any], node_id: int) -> str:
    attributes = node.get("attributes")
    if isinstance(attributes, dict):
        for key in ("name", "title", "abbrev", "word"):
            value = attributes.get(key)
            if value:
                return str(value)
    return str(node.get("signature") or node_id)


def _explorer_data(subgraph: Subgraph) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    categories: set[str] = set()
    degrees: dict[int | str, int] = {}
    source_nodes = [
        node
        for node in subgraph.nodes
        if isinstance(node.get("id"), int) and not isinstance(node.get("id"), bool)
    ]
    node_ids = {node["id"] for node in source_nodes}

    for node in source_nodes:
        node_id = node["id"]
        node_type = _type_name(node.get("type"), "unknown")
        categories.add(f"Node: {node_type}")
        degrees[node_id] = 0

    relationships: list[dict[str, Any]] = []
    for index, edge in enumerate(subgraph.edges):
        edge_type = _type_name(edge.get("type"), "unknown edge")
        group_label = f"Edge: {edge_type}"
        categories.add(group_label)
        edge_id = edge.get("id", index)
        relationship_id = f"edge:{edge_id}"
        participants: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        raw_links = edge.get("links")
        if isinstance(raw_links, dict):
            for link in raw_links.values():
                if not isinstance(link, dict):
                    continue
                endpoint = link.get("node")
                endpoint_id = (
                    endpoint.get("id") if isinstance(endpoint, dict) else endpoint
                )
                if (
                    isinstance(endpoint_id, int)
                    and not isinstance(endpoint_id, bool)
                    and endpoint_id in node_ids
                    and endpoint_id not in seen_ids
                ):
                    seen_ids.add(endpoint_id)
                    participants.append(
                        {
                            "node_id": endpoint_id,
                            "role": _type_name(link.get("role"), ""),
                        }
                    )
        if not participants:
            continue

        edge_attributes = edge.get("attributes")
        details = dict(edge_attributes) if isinstance(edge_attributes, dict) else {}
        details["participants"] = participants
        if len(participants) == 2:
            links.append(
                {
                    "source": participants[0]["node_id"],
                    "target": participants[1]["node_id"],
                    "weight": 1,
                    "edge_type": edge_type,
                    "group_label": group_label,
                    "edge_id": edge_id,
                    "roles": [participant["role"] for participant in participants],
                    "attributes": details,
                }
            )
            for participant in participants:
                degrees[participant["node_id"]] += 1
        else:
            relationship = {
                "id": relationship_id,
                "label": edge_type,
                "group_label": group_label,
                "attributes": details,
                "degree": len(participants),
                "regions": [],
                "cross_region": False,
                "document_frequency_ratio": 0,
                "is_relationship": True,
            }
            relationships.append(relationship)
            degrees[relationship_id] = len(participants)
            for participant in participants:
                participant_id = participant["node_id"]
                links.append(
                    {
                        "source": participant_id,
                        "target": relationship_id,
                        "weight": 1,
                        "edge_type": edge_type,
                        "group_label": group_label,
                    }
                )
                degrees[participant_id] += 1

    for node in source_nodes:
        node_id = node["id"]
        node_type = _type_name(node.get("type"), "unknown")
        group_label = f"Node: {node_type}"
        attributes = node.get("attributes")
        signature = node.get("signature")
        nodes.append(
            {
                "id": node_id,
                "label": _node_label(node, node_id),
                "signature": signature if isinstance(signature, str) else "",
                "group_label": group_label,
                "attributes": attributes if isinstance(attributes, dict) else {},
                "degree": degrees[node_id],
                "regions": [],
                "cross_region": False,
                "document_frequency_ratio": 0,
            }
        )

    nodes.extend(relationships)

    top_nodes = sorted(
        (node for node in nodes if not node.get("is_relationship")),
        key=lambda node: (-node["degree"], node["label"]),
    )
    max_depth = subgraph.metadata.get("max_depth", 1)
    return {
        "mode": "wossidia",
        "dataset": f"WossiDiA {subgraph.pivot_id} (depth {max_depth})",
        "total_graph_nodes": len(nodes),
        "total_graph_edges": len(links),
        "shown_nodes": len(nodes),
        "top_keywords_overall": [node["label"] for node in top_nodes[:10]],
        "algorithms": {
            "louvain": {
                "available": True,
                "modularity": None,
                "n_communities": len(categories),
            },
            "girvan_newman": {
                "available": False,
                "modularity": None,
                "n_communities": None,
            },
        },
        "nodes": nodes,
        "edges": links,
    }


def write_subgraph_html(
    subgraph: Subgraph,
    output_path: str | Path,
    *,
    title: str | None = None,
) -> Path:
    """Write an interactive HTML explorer for a subgraph and return its path."""
    data = _explorer_data(subgraph)
    data_json = json.dumps({data["dataset"]: data}, ensure_ascii=False)
    data_json = (
        data_json.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    page_title = title or f"WossiDiA graph around {subgraph.pivot_id}"
    template = files("wossipy").joinpath("explorer.html").read_text(encoding="utf-8")
    html = template.replace("__DATA__", data_json).replace(
        "__TITLE__", escape(page_title)
    )

    output = Path(output_path)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(html, encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"could not write HTML graph to {output}: {exc}") from exc
    return output
