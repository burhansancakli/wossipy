"""Export WossiDiA subgraphs as interactive static HTML."""

from __future__ import annotations

import json
from collections import Counter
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
        for key in ("name", "title", "lemma", "abbrev", "word"):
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
    cooccurrence = subgraph.metadata.get("cooccurrence") is True
    pivot_ids = subgraph.metadata.get("pivot_ids", [])
    if not isinstance(pivot_ids, list):
        pivot_ids = []
    neighborhood_node_ids = subgraph.metadata.get("neighborhood_node_ids", [])
    neighborhood_edge_ids = subgraph.metadata.get("neighborhood_edge_ids", [])
    node_neighborhood_counts = Counter(
        node_id
        for neighborhood in neighborhood_node_ids
        if isinstance(neighborhood, list)
        for node_id in neighborhood
    )
    edge_neighborhood_counts = Counter(
        edge_id
        for neighborhood in neighborhood_edge_ids
        if isinstance(neighborhood, list)
        for edge_id in neighborhood
    )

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
        is_shared_relationship = cooccurrence and edge_neighborhood_counts[edge_id] > 1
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
        if len(participants) < 2:
            continue

        edge_attributes = edge.get("attributes")
        details = dict(edge_attributes) if isinstance(edge_attributes, dict) else {}
        details["participants"] = participants
        relationship = {
            "id": relationship_id,
            "edge_id": edge_id,
            "label": edge_type,
            "group_label": group_label,
            "attributes": details,
            "degree": len(participants),
            "regions": [],
            "cross_region": False,
            "document_frequency_ratio": 0,
            "is_relationship": True,
            "is_shared": is_shared_relationship,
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
                    "edge_id": edge_id,
                    "roles": [participant["role"]],
                    "attributes": details,
                    "is_hyperedge_link": True,
                    "is_shared": is_shared_relationship,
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
                "is_pivot": cooccurrence and node_id in pivot_ids,
                "pivot_number": (
                    pivot_ids.index(node_id) + 1
                    if cooccurrence and node_id in pivot_ids
                    else None
                ),
                "is_shared": cooccurrence and node_neighborhood_counts[node_id] > 1,
            }
        )

    nodes.extend(relationships)

    top_nodes = sorted(
        (node for node in nodes if not node.get("is_relationship")),
        key=lambda node: (-node["degree"], node["label"]),
    )
    max_depth = subgraph.metadata.get("max_depth", 1)
    pivot_depths = subgraph.metadata.get(
        "pivot_depths", [max_depth] * (len(pivot_ids) if cooccurrence else 1)
    )
    if cooccurrence:
        depth_label = (
            f"depth {max_depth}" if len(set(pivot_depths)) == 1
            else "depths " + ", ".join(map(str, pivot_depths))
        )
        dataset = f"Co-occurrence graph ({len(pivot_ids)} pivots, {depth_label})"
    else:
        dataset = f"WossiDiA {subgraph.pivot_id} (depth {max_depth})"
    return {
        "mode": "wossidia",
        "dataset": dataset,
        "pivot_id": subgraph.pivot_id,
        "pivot_ids": pivot_ids if cooccurrence else [],
        "pivot_depths": pivot_depths,
        "cooccurrence": cooccurrence,
        "max_depth": max_depth,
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
    html = _render_subgraph_html(subgraph, title=title)

    output = Path(output_path)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(html, encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"could not write HTML graph to {output}: {exc}") from exc
    return output


def _render_subgraph_html(
    subgraph: Subgraph,
    *,
    title: str | None = None,
    server_enabled: bool = False,
) -> str:
    return _render_explorer_data_html(
        _explorer_data(subgraph),
        title=title,
        server_enabled=server_enabled,
    )


def _render_explorer_data_html(
    data: dict[str, Any],
    *,
    title: str | None = None,
    server_enabled: bool = False,
) -> str:
    data_json = json.dumps({data["dataset"]: data}, ensure_ascii=False)
    data_json = (
        data_json.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    if title is not None:
        page_title = title
    elif data["cooccurrence"]:
        pivot_labels = {
            node["id"]: node["label"]
            for node in data["nodes"]
            if node.get("is_pivot")
        }
        pivot_names = [
            str(pivot_labels.get(pivot_id, pivot_id))
            for pivot_id in data["pivot_ids"]
        ]
        page_title = (
            f"Co-occurrence graph: {', '.join(pivot_names)}"
        )
    elif data["pivot_id"] is None:
        page_title = "WossiDiA graph (no pivots)"
    else:
        page_title = f"WossiDiA graph around {data['pivot_id']}"
    template = files("wossipy").joinpath("explorer.html").read_text(encoding="utf-8")
    return (
        template.replace("__LAYOUT_JS__", files("wossipy").joinpath("layout.js").read_text(encoding="utf-8"))
        .replace("__DATA__", data_json)
        .replace("__TITLE__", escape(page_title))
        .replace("__SERVER_MODE__", "true" if server_enabled else "false")
    )
