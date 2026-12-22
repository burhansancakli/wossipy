"""Small, dependency-free client for the public WossiDiA API."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .subgraph import Subgraph
from .types import JSONValue

DEFAULT_API_URL = "https://api.wossidia.de"

SEARCH_ORDER = (
    "am_word", "am_person", "am_place", "am_story", "am_literature",
    "mwb_article", "the_dorn", "am_motif", "am_descr_actor",
)


class WossiClient:
    """Client for read-only access to the WossiDiA-PowerGraph API."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_API_URL,
        cache_dir: str | Path | None = None,
        timeout: float = 30.0,
    ) -> None:
        if not base_url.strip():
            raise ValueError("base_url must not be empty")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")

        self.base_url = base_url.strip().rstrip("/")
        if cache_dir is None:
            self.cache_dir = Path.cwd() / ".cache" / "wossipy"
        else:
            self.cache_dir = Path(cache_dir)
        self.timeout = timeout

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
                raise ValueError(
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

    def search_first(self, query: str) -> dict[str, JSONValue] | None:
        """Search one type at a time and return the API's first matching node."""
        term = query.strip()
        if not term:
            raise ValueError("Enter a search term.")
        # Explicit identifiers bypass both the catalog and the type loop.
        numeric = re.fullmatch(r"[0-9]+", term)
        signature = re.fullmatch(r"[A-Za-z]{3}-[A-Za-z][0-9]{3}(?:-?[0-9]+)*", term)
        if numeric or signature:
            try:
                return self.get_node(int(term)) if numeric else self.get_node_by_signature(term.upper())
            except RuntimeError as exc:
                if isinstance(exc.__cause__, HTTPError) and exc.__cause__.code == 404:
                    return None
                raise

        # The API treats * as % and _ as a single-character wildcard.
        if any(ch in term for ch in ("'", "*", "%", "_", "/", chr(92))) or not term.isprintable():
            raise ValueError("Search terms cannot contain quotes, wildcards or slashes.")

        catalog = self._require_object(self.get_catalog().get("result"), "catalog result")
        types = self._require_records(catalog.get("nodeTypes"), "nodeTypes")
        priority = {name: i for i, name in enumerate(SEARCH_ORDER)}
        # Stable sort keeps the remaining types in catalog order.
        for node_type in sorted(types, key=lambda t: priority.get(str(t.get("name")), len(priority))):
            name = str(node_type["name"])
            attrs = self._require_records(node_type.get("attrTypes", {}), "attrTypes")
            names = []
            for attr in attrs:
                props = attr.get("props")
                if isinstance(props, dict) and props.get("searchable") is True:
                    field = str(attr["name"])
                    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", field):
                        raise ValueError(f"Invalid catalog field: {field}")
                    names.append(field)
            if not names:
                continue
            condition = " OR ".join(f"@{field} ILIKE '*{term}*'" for field in names)
            path = f"/nodes/{quote(name, safe='')}/{quote(condition, safe='@*')}"
            response = self._require_object(self._get_json(path), "search response")
            records = self._require_records(response.get("result"), "result")
            if records:
                return records[0]
        return None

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

        unique_edge_types = (
            list(dict.fromkeys(edge_types)) if edge_types is not None else None
        )
        path = "<edge>node" * max_depth
        subgraph = self.get_subgraph(pivot_id, path, full_edges=True)
        if unique_edge_types is None:
            selected_edges = list(subgraph.edges)
            node_ids = {
                node_id
                for edge in selected_edges
                for node_id in self._linked_node_ids(edge)
            }
            node_ids.add(pivot_id)
        else:
            allowed_edge_types = set(unique_edge_types)
            candidate_edges = [
                edge
                for edge in subgraph.edges
                if self._edge_type_names(edge) & allowed_edge_types
            ]
            selected_edge_indices: set[int] = set()
            node_ids = {pivot_id}
            frontier = {pivot_id}
            for _ in range(max_depth):
                next_frontier: set[int] = set()
                for index, edge in enumerate(candidate_edges):
                    linked_ids = self._linked_node_ids(edge)
                    if frontier.intersection(linked_ids):
                        selected_edge_indices.add(index)
                        next_frontier.update(linked_ids - node_ids)
                node_ids.update(next_frontier)
                frontier = next_frontier
                if not frontier:
                    break
            selected_edges = [
                edge
                for index, edge in enumerate(candidate_edges)
                if index in selected_edge_indices
            ]

        nodes = tuple(
            node for node in subgraph.nodes if node.get("id") in node_ids
        )
        return Subgraph(
            pivot_id=pivot_id,
            path=path,
            nodes=nodes,
            edges=tuple(selected_edges),
            metadata={
                **subgraph.metadata,
                "edgeTypes": (
                    cast(list[JSONValue], unique_edge_types)
                    if unique_edge_types is not None
                    else None
                ),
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
            raise RuntimeError(message) from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(f"API request failed for {url}: {exc}") from exc

        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise ValueError(f"API returned invalid JSON for {url}") from exc

    def _write_catalog_cache(self, catalog: dict[str, JSONValue]) -> None:
        self._write_json_cache(self._catalog_cache_path, catalog, indent=2)

    @staticmethod
    def _linked_node_ids(edge: dict[str, JSONValue]) -> set[int]:
        links = edge.get("links")
        if not isinstance(links, dict):
            return set()
        node_ids: set[int] = set()
        for link in links.values():
            if not isinstance(link, dict):
                continue
            node = link.get("node")
            node_id = node.get("id") if isinstance(node, dict) else node
            if isinstance(node_id, int) and not isinstance(node_id, bool):
                node_ids.add(node_id)
        return node_ids

    @staticmethod
    def _edge_type_names(edge: dict[str, JSONValue]) -> set[str]:
        edge_type = edge.get("type")
        if isinstance(edge_type, str):
            return {edge_type}
        if isinstance(edge_type, dict):
            return {name for name in edge_type.values() if isinstance(name, str)}
        return set()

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
            raise RuntimeError(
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
            raise ValueError("graph response must contain an object 'result'")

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
                    raise ValueError(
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
            raise ValueError(
                f"graph response field {field_name!r} must be a list or object"
            )

        if not all(isinstance(record, dict) for record in records):
            raise ValueError(
                f"graph response field {field_name!r} must contain objects"
            )
        return tuple(record for record in records if isinstance(record, dict))

    @staticmethod
    def _require_object(value: JSONValue, description: str) -> dict[str, JSONValue]:
        if not isinstance(value, dict):
            raise ValueError(f"{description} must be a JSON object")
        return value
