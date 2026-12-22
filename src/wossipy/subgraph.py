"""Subgraph model and NetworkX conversion helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import networkx as nx

from .types import JSONValue


@dataclass(frozen=True, slots=True)
class Subgraph:
    """A graph returned by the WossiDiA graph endpoint."""

    pivot_id: int
    path: str
    nodes: tuple[dict[str, JSONValue], ...]
    edges: tuple[dict[str, JSONValue], ...]
    metadata: dict[str, JSONValue]

    def to_networkx(self) -> nx.MultiGraph:
        """Convert this subgraph to a NetworkX multigraph."""
        graph = nx.MultiGraph()
        for node in self.nodes:
            node_id = node.get("id")
            if not isinstance(node_id, int) or isinstance(node_id, bool):
                continue

            attributes = node.get("attributes")
            if not isinstance(attributes, dict):
                attributes = {}
            label = (
                attributes.get("name")
                or attributes.get("title")
                or attributes.get("abbrev")
                or attributes.get("word")
                or node.get("signature")
                or str(node_id)
            )
            graph.add_node(node_id, label=str(label), data=node)

        for index, edge in enumerate(self.edges):
            links = edge.get("links")
            if not isinstance(links, dict):
                continue

            node_ids: list[int] = []
            for link in links.values():
                if not isinstance(link, dict):
                    continue
                node = link.get("node")
                node_id = (
                    node
                    if isinstance(node, int)
                    else node.get("id") if isinstance(node, dict) else None
                )
                if (
                    isinstance(node_id, int)
                    and not isinstance(node_id, bool)
                    and node_id in graph
                    and node_id not in node_ids
                ):
                    node_ids.append(node_id)

            edge_types = edge.get("type")
            edge_type = (
                str(next(iter(edge_types.values())))
                if isinstance(edge_types, dict) and edge_types
                else "edge"
            )
            edge_id = edge.get("id", index)
            if len(node_ids) >= 2:
                relation_node = ("wossidia-edge", edge_id)
                graph.add_node(
                    relation_node,
                    label=edge_type,
                    is_relationship=True,
                    data=edge,
                )
                for node_id in node_ids:
                    graph.add_edge(
                        node_id,
                        relation_node,
                        key=f"{edge_id}:{node_id}",
                        edge_type=edge_type,
                    )

        return graph

    def to_html(
        self,
        output_path: str | Path,
        *,
        title: str | None = None,
    ) -> Path:
        """Export this subgraph as an interactive HTML file."""
        from .html_export import write_subgraph_html

        return write_subgraph_html(self, output_path, title=title)


def _combine_subgraphs(
    subgraphs: Sequence[Subgraph],
    *,
    max_depth: int,
) -> Subgraph:
    if len(subgraphs) < 2:
        raise ValueError("At least two subgraphs are required")

    nodes = {
        node["id"]: node
        for subgraph in subgraphs
        for node in subgraph.nodes
        if isinstance(node.get("id"), int) and not isinstance(node.get("id"), bool)
    }
    edges = {
        edge["id"]: edge
        for subgraph in subgraphs
        for edge in subgraph.edges
        if isinstance(edge.get("id"), int) and not isinstance(edge.get("id"), bool)
    }
    return Subgraph(
        pivot_id=subgraphs[0].pivot_id,
        path=" + ".join(subgraph.path for subgraph in subgraphs),
        nodes=tuple(nodes.values()),
        edges=tuple(edges.values()),
        metadata={
            "max_depth": max_depth,
            "cooccurrence": True,
            "pivot_ids": [subgraph.pivot_id for subgraph in subgraphs],
            "pivot_depths": [
                subgraph.metadata.get("max_depth", max_depth) for subgraph in subgraphs
            ],
            "neighborhood_node_ids": [
                [
                    node["id"]
                    for node in subgraph.nodes
                    if isinstance(node.get("id"), int)
                    and not isinstance(node.get("id"), bool)
                ]
                for subgraph in subgraphs
            ],
            "neighborhood_edge_ids": [
                [
                    edge["id"]
                    for edge in subgraph.edges
                    if isinstance(edge.get("id"), int)
                    and not isinstance(edge.get("id"), bool)
                ]
                for subgraph in subgraphs
            ],
        },
    )
