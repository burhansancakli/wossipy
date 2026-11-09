"""Small, dependency-free client for the public WossiDiA API."""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import matplotlib.pyplot as plt
import networkx as nx

JSONValue: TypeAlias = (
    None | bool | int | float | str | list["JSONValue"] | dict[str, "JSONValue"]
)

DEFAULT_API_URL = "https://api.wossidia.de"


class WossiDiAError(RuntimeError):
    """Raised when a WossiDiA API request or cache operation fails."""


class APIResponseError(WossiDiAError):
    """Raised when the API returns JSON in an unexpected format."""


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
                node_id = node if isinstance(node, int) else (
                    node.get("id") if isinstance(node, dict) else None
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
            if len(node_ids) == 2:
                graph.add_edge(
                    node_ids[0],
                    node_ids[1],
                    key=str(edge_id),
                    edge_type=edge_type,
                    data=edge,
                )
            elif len(node_ids) > 2:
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

    def draw(
        self,
        *,
        output_path: str | Path | None = None,
        show: bool = True,
        layout_seed: int = 7,
    ) -> nx.MultiGraph:
        """Draw this subgraph with NetworkX and optionally save or display it."""
        graph = self.to_networkx()
        if not graph:
            raise ValueError("Cannot draw an empty subgraph")

        positions = nx.spring_layout(graph, seed=layout_seed)
        labels = nx.get_node_attributes(graph, "label")
        figure, axis = plt.subplots()
        nx.draw_networkx(
            graph,
            positions,
            labels=labels,
            with_labels=True,
            node_size=2400,
            font_size=8,
            ax=axis,
        )
        axis.set_axis_off()
        figure.tight_layout()
        if output_path is not None:
            figure.savefig(output_path, dpi=200, bbox_inches="tight")
        if show:
            plt.show()
        else:
            plt.close(figure)
        return graph


class WossiClient:
    """Client for read-only access to the WossiDiA-PowerGraph API."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_API_URL,
        cache_dir: str | Path | None = None,
        timeout: float = 30.0,
        edge_cache_ttl: float = 24 * 60 * 60,
    ) -> None:
        if not base_url.strip():
            raise ValueError("base_url must not be empty")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if edge_cache_ttl < 0:
            raise ValueError("edge_cache_ttl must not be negative")

        self.base_url = base_url.strip().rstrip("/")
        if cache_dir is None:
            self.cache_dir = Path.cwd() / ".cache" / "wossipy"
        else:
            self.cache_dir = Path(cache_dir)
        self.timeout = timeout
        self.edge_cache_ttl = edge_cache_ttl

    @property
    def _catalog_cache_path(self) -> Path:
        return self.cache_dir / "catalog.json"

    def get_catalog(self, *, force_refresh: bool = False) -> dict[str, JSONValue]:
        """Return the catalog, using the disk cache unless explicitly refreshed."""
        cache_path = self._catalog_cache_path
        if not force_refresh and cache_path.exists():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise APIResponseError(
                    f"could not read cached catalog at {cache_path}: {exc}"
                ) from exc
            return self._require_object(cached, "cached catalog")

        response = self._get_json("/catalog")
        catalog = self._require_object(response, "catalog response")
        self._write_catalog_cache(catalog)
        return catalog

    def get_nodes(self, node_type: str) -> list[dict[str, JSONValue]]:
        """Return all nodes of a catalog node type."""
        if not node_type.strip():
            raise ValueError("node_type must not be empty")

        response = self._get_json(f"/nodes/{quote(node_type, safe='-_~')}")
        envelope = self._require_object(response, "nodes response")
        return list(self._require_records(envelope.get("result"), "result"))

    def get_node(self, node_id: int) -> dict[str, JSONValue]:
        """Return one node by its PowerGraph ID."""
        if isinstance(node_id, bool) or not isinstance(node_id, int) or node_id < 0:
            raise ValueError("node_id must be a non-negative integer")

        response = self._get_json(f"/node/{node_id}")
        envelope = self._require_object(response, "node response")
        return self._require_object(envelope.get("result"), "node result")

    def get_node_by_signature(self, signature: str) -> dict[str, JSONValue]:
        """Return one node by its WossiDiA signature."""
        if not signature.strip():
            raise ValueError("signature must not be empty")

        encoded_signature = quote(signature, safe="-._~")
        response = self._get_json(f"/nodebysig/{encoded_signature}")
        envelope = self._require_object(response, "node response")
        return self._require_object(envelope.get("result"), "node result")

    def get_incident_subgraph(
        self,
        pivot_id: int,
        edge_types: list[str] | tuple[str, ...] | None = None,
        *,
        max_depth: int = 1,
        force_refresh: bool = False,
    ) -> Subgraph:
        """Build a subgraph using all edge types or a selected subset."""
        if isinstance(pivot_id, bool) or not isinstance(pivot_id, int) or pivot_id < 0:
            raise ValueError("pivot_id must be a non-negative integer")
        if (
            isinstance(max_depth, bool)
            or not isinstance(max_depth, int)
            or max_depth < 1
        ):
            raise ValueError("max_depth must be a positive integer")
        if edge_types is not None and (
            not edge_types or any(not edge_type.strip() for edge_type in edge_types)
        ):
            raise ValueError("edge_types must contain at least one non-empty type name")

        if edge_types is None:
            path = "<edge>node" * max_depth
            subgraph = self.get_subgraph(
                pivot_id,
                path,
                full_edges=True,
            )
            return Subgraph(
                pivot_id=subgraph.pivot_id,
                path=subgraph.path,
                nodes=subgraph.nodes,
                edges=subgraph.edges,
                metadata={
                    **subgraph.metadata,
                    "edgeTypes": None,
                    "max_depth": max_depth,
                },
            )

        pivot = self.get_node(pivot_id)
        unique_edge_types = list(dict.fromkeys(edge_types))
        adjacency: dict[
            int, list[tuple[tuple[str, int], dict[str, JSONValue], list[int]]]
        ] = {}
        for edge_type in unique_edge_types:
            records = self._get_edge_records(
                edge_type, force_refresh=force_refresh
            )
            for record_index, edge in enumerate(records):
                links = edge.get("links")
                if not isinstance(links, dict):
                    continue
                linked_ids: list[int] = []
                for link in links.values():
                    if not isinstance(link, dict):
                        continue
                    node = link.get("node")
                    if not isinstance(node, dict):
                        continue
                    node_id = node.get("id")
                    if (
                        isinstance(node_id, int)
                        and not isinstance(node_id, bool)
                        and node_id not in linked_ids
                    ):
                        linked_ids.append(node_id)
                edge_id = edge.get("id")
                identity = (
                    edge_type,
                    edge_id if isinstance(edge_id, int) else record_index,
                )
                for node_id in linked_ids:
                    adjacency.setdefault(node_id, []).append(
                        (identity, edge, linked_ids)
                    )

        node_ids = {pivot_id}
        frontier = {pivot_id}
        selected_edges: dict[tuple[str, int], dict[str, JSONValue]] = {}
        for _ in range(max_depth):
            next_frontier: set[int] = set()
            for node_id in frontier:
                for identity, edge, linked_ids in adjacency.get(node_id, []):
                    selected_edges[identity] = edge
                    next_frontier.update(set(linked_ids) - node_ids)
            node_ids.update(next_frontier)
            frontier = next_frontier
            if not frontier:
                break

        nodes = [pivot]
        for node_id in sorted(node_ids - {pivot_id}):
            nodes.append(self.get_node(node_id))

        return Subgraph(
            pivot_id=pivot_id,
            path=", ".join(unique_edge_types),
            nodes=tuple(nodes),
            edges=tuple(selected_edges.values()),
            metadata={
                "edgeTypes": unique_edge_types,
                "max_depth": max_depth,
            },
        )

    def get_subgraph(
        self,
        pivot_id: int,
        path: str,
        *,
        node_attrs: bool = True,
        edge_attrs: bool = True,
        link_attrs: bool = True,
        graph_stats: bool = False,
        full_edges: bool = True,
    ) -> Subgraph:
        """Fetch and convert a path-defined subgraph from a pivot node."""
        if (
            isinstance(pivot_id, bool)
            or not isinstance(pivot_id, int)
            or pivot_id < 0
        ):
            raise ValueError("pivot_id must be a non-negative integer")
        if not path or not path.strip():
            raise ValueError("path must not be empty")

        encoded_path = quote(path, safe="/-._~")
        response = self._get_json(
            f"/graph/{pivot_id}/{encoded_path}",
            params={
                "nodeAttrs": node_attrs,
                "edgeAttrs": edge_attrs,
                "linkAttrs": link_attrs,
                "graphStats": graph_stats,
                "fullEdges": full_edges,
            },
        )
        return self._parse_subgraph(response, pivot_id=pivot_id, path=path)

    def _get_json(
        self, path: str, *, params: dict[str, bool | str | int] | None = None
    ) -> JSONValue:
        url = f"{self.base_url}/{path.lstrip('/')}"
        if params:
            query = urlencode(
                {
                    key: str(value).lower() if isinstance(value, bool) else value
                    for key, value in params.items()
                }
            )
            url = f"{url}?{query}"

        request = Request(url, headers={"Accept": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = response.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            message = f"API request failed with HTTP {exc.code} for {url}"
            if detail:
                message = f"{message}: {detail[:500]}"
            raise WossiDiAError(message) from exc
        except (URLError, TimeoutError) as exc:
            raise WossiDiAError(f"API request failed for {url}: {exc}") from exc

        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise APIResponseError(f"API returned invalid JSON for {url}") from exc

    def _write_catalog_cache(self, catalog: dict[str, JSONValue]) -> None:
        self._write_json_cache(self._catalog_cache_path, catalog, indent=2)

    def _edge_cache_path(self, edge_type: str) -> Path:
        return self.cache_dir / "edges" / f"{quote(edge_type, safe='')}.json"

    def _get_edge_records(
        self, edge_type: str, *, force_refresh: bool = False
    ) -> tuple[dict[str, JSONValue], ...]:
        cache_path = self._edge_cache_path(edge_type)
        if not force_refresh and cache_path.exists():
            try:
                cache_age = max(0.0, time.time() - cache_path.stat().st_mtime)
                if self.edge_cache_ttl > 0 and cache_age <= self.edge_cache_ttl:
                    cached = json.loads(cache_path.read_text(encoding="utf-8"))
                    return self._require_records(cached, "cached edge collection")
            except (OSError, json.JSONDecodeError) as exc:
                raise APIResponseError(
                    f"could not read cached edge collection at {cache_path}: {exc}"
                ) from exc

        response = self._get_json(f"/edges/{quote(edge_type, safe='-_~')}")
        envelope = self._require_object(response, "edges response")
        records = self._require_records(envelope.get("result"), "result")
        self._write_json_cache(cache_path, list(records), indent=None)
        return records

    def _write_json_cache(
        self,
        cache_path: Path,
        value: JSONValue,
        *,
        indent: int | None,
    ) -> None:
        temporary_path: Path | None = None
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=cache_path.parent,
                prefix=f".{cache_path.stem}-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                json.dump(value, temporary_file, ensure_ascii=False, indent=indent)
                temporary_file.write("\n")
            os.replace(temporary_path, cache_path)
            temporary_path = None
        except OSError as exc:
            raise WossiDiAError(
                f"could not write cache at {cache_path}: {exc}"
            ) from exc
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink()
                except FileNotFoundError:
                    pass

    @classmethod
    def _parse_subgraph(
        cls, response: JSONValue, *, pivot_id: int, path: str
    ) -> Subgraph:
        envelope = cls._require_object(response, "graph response")
        result = envelope.get("result")
        if not isinstance(result, dict):
            raise APIResponseError("graph response must contain an object 'result'")

        nodes = cls._records_with_ids(result.get("nodes"), "nodes")
        edges = cls._records_with_ids(result.get("edges"), "edges")
        for edge in edges:
            links = edge.get("links")
            if not isinstance(links, dict):
                continue
            for link in links.values():
                if not isinstance(link, dict):
                    continue
                endpoint = link.get("node")
                if isinstance(endpoint, int) and not isinstance(endpoint, bool):
                    link["node"] = {"id": endpoint}
        metadata = {
            key: value
            for key, value in result.items()
            if key not in {"nodes", "edges"}
        }
        return Subgraph(
            pivot_id=pivot_id,
            path=path,
            nodes=nodes,
            edges=edges,
            metadata=metadata,
        )

    @classmethod
    def _records_with_ids(
        cls, value: JSONValue | None, field_name: str
    ) -> tuple[dict[str, JSONValue], ...]:
        if isinstance(value, dict):
            records: list[dict[str, JSONValue]] = []
            for record_id, record in value.items():
                if not isinstance(record, dict):
                    raise APIResponseError(
                        f"graph response field {field_name!r} must contain objects"
                    )
                normalized = dict(record)
                normalized.setdefault("id", int(record_id))
                records.append(normalized)
            return tuple(records)
        return cls._require_records(value, field_name)

    @staticmethod
    def _require_records(
        value: JSONValue | None, field_name: str
    ) -> tuple[dict[str, JSONValue], ...]:
        if isinstance(value, list):
            records = value
        elif isinstance(value, dict):
            records = list(value.values())
        else:
            raise APIResponseError(
                f"graph response field {field_name!r} must be a list or object"
            )

        if not all(isinstance(record, dict) for record in records):
            raise APIResponseError(
                f"graph response field {field_name!r} must contain objects"
            )
        return tuple(record for record in records if isinstance(record, dict))

    @staticmethod
    def _require_object(value: JSONValue, description: str) -> dict[str, JSONValue]:
        if not isinstance(value, dict):
            raise APIResponseError(f"{description} must be a JSON object")
        return value
