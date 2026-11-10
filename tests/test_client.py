from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import networkx as nx

from wossipy import WossiClient


class WossiClientTests(unittest.TestCase):
    def test_catalog_is_cached_and_can_be_refreshed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            client = WossiClient(cache_dir=directory)
            first_response = {
                "program": "test",
                "result": {"nodeTypes": {"10": {"name": "am_place"}}},
            }
            refreshed_response = {"program": "test", "result": {"nodeTypes": {}}}

            with patch.object(
                client, "_get_json", return_value=first_response
            ) as get_json:
                self.assertEqual(client.get_catalog(), first_response)
                get_json.assert_called_once_with("/catalog")

            with patch.object(client, "_get_json", side_effect=AssertionError):
                self.assertEqual(client.get_catalog(), first_response)

            with patch.object(client, "_get_json", return_value=refreshed_response):
                self.assertEqual(
                    client.get_catalog(force_refresh=True), refreshed_response
                )
            cache_text = (Path(directory) / "catalog.json").read_text()
            self.assertEqual(json.loads(cache_text), refreshed_response)
            self.assertIn('\n  "program"', cache_text)

    def test_invalid_cached_catalog_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / "catalog.json"
            cache_path.write_text("{", encoding="utf-8")
            client = WossiClient(cache_dir=directory)

            with self.assertRaises(ValueError):
                client.get_catalog()

    def test_default_catalog_cache_is_inside_current_project_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch("wossipy.client.Path.cwd", return_value=Path(directory)):
                client = WossiClient()

        self.assertEqual(
            client._catalog_cache_path,
            Path(directory) / ".cache" / "wossipy" / "catalog.json",
        )

    def test_get_nodes_converts_api_result_to_python_list(self) -> None:
        response = {
            "result": [
                {"id": 120000001, "attributes": {"title": "Volks- und Kinderlieder"}}
            ]
        }
        client = WossiClient()

        with patch.object(client, "_get_json", return_value=response) as get_json:
            nodes = client.get_nodes("am_literature")

        self.assertEqual(nodes, response["result"])
        get_json.assert_called_once_with("/nodes/am_literature")

    def test_get_node_returns_node_result(self) -> None:
        node = {"id": 120000001, "attributes": {"title": "Volks- und Kinderlieder"}}
        client = WossiClient()

        with patch.object(
            client, "_get_json", return_value={"result": node}
        ) as get_json:
            self.assertEqual(client.get_node(120000001), node)

        get_json.assert_called_once_with("/node/120000001")

    def test_get_node_by_signature_returns_matching_node(self) -> None:
        node = {
            "id": 130000034,
            "signature": "XMD-M045-000-000-034",
            "attributes": {"abbrev": "Adler"},
        }
        client = WossiClient()

        with patch.object(
            client, "_get_json", return_value={"result": node}
        ) as get_json:
            result = client.get_node_by_signature("XMD-M045-000-000-034")

        self.assertEqual(result, node)
        get_json.assert_called_once_with("/nodebysig/XMD-M045-000-000-034")

    def test_get_incident_subgraph_uses_graph_api_and_filters_edge_types(self) -> None:
        response = {
            "result": {
                "nodes": {
                    str(node_id): {"id": node_id}
                    for node_id in (1, 2, 3, 4)
                },
                "edges": {
                    "10": {
                        "id": 10,
                        "type": {"7": "relation"},
                        "links": {
                            "0": {"node": 1},
                            "1": {"node": 2},
                        },
                    },
                    "11": {
                        "id": 11,
                        "type": {"8": "other"},
                        "links": {
                            "0": {"node": 1},
                            "1": {"node": 4},
                        },
                    },
                    "12": {
                        "id": 12,
                        "type": {"7": "relation"},
                        "links": {
                            "0": {"node": 2},
                            "1": {"node": 3},
                        },
                    },
                },
            }
        }
        client = WossiClient()

        with patch.object(client, "_get_json", return_value=response) as get_json:
            graph = client.get_incident_subgraph(1, ["relation"], max_depth=2)

        self.assertEqual([node["id"] for node in graph.nodes], [1, 2, 3])
        self.assertEqual([edge["id"] for edge in graph.edges], [10, 12])
        self.assertEqual(graph.metadata["edgeTypes"], ["relation"])
        self.assertEqual(graph.metadata["max_depth"], 2)
        get_json.assert_called_once_with(
            "/graph/1/%3Cedge%3Enode%3Cedge%3Enode",
            params={
                "nodeAttrs": True,
                "edgeAttrs": True,
                "linkAttrs": True,
                "graphStats": False,
                "fullEdges": True,
            },
        )

    def test_get_incident_subgraph_uses_api_wildcard_when_edge_types_omitted(
        self,
    ) -> None:
        response = {
            "result": {
                "nodes": {
                    "120000001": {
                        "signature": "XMD-M040-000-000-001",
                        "attributes": {"title": "Volks- und Kinderlieder"},
                    }
                },
                "edges": {},
            }
        }
        client = WossiClient()

        with patch.object(client, "_get_json", return_value=response) as get_json:
            graph = client.get_incident_subgraph(120000001, max_depth=2)

        self.assertEqual(graph.path, "<edge>node<edge>node")
        self.assertEqual(graph.metadata, {"edgeTypes": None, "max_depth": 2})
        get_json.assert_called_once_with(
            "/graph/120000001/%3Cedge%3Enode%3Cedge%3Enode",
            params={
                "nodeAttrs": True,
                "edgeAttrs": True,
                "linkAttrs": True,
                "graphStats": False,
                "fullEdges": True,
            },
        )

    def test_get_incident_subgraph_rejects_non_positive_max_depth(self) -> None:
        client = WossiClient()
        for max_depth in (0, -1, True):
            with self.subTest(max_depth=max_depth):
                with self.assertRaises(ValueError):
                    client.get_incident_subgraph(
                        1, ["relation"], max_depth=max_depth
                    )

    def test_subgraph_converts_to_networkx_multigraph(self) -> None:
        subgraph = WossiClient._parse_subgraph(
            {
                "result": {
                    "nodes": [
                        {
                            "id": 1,
                            "attributes": {"name": "Place"},
                        },
                        {
                            "id": 2,
                            "attributes": {"title": "Source"},
                        },
                        {
                            "id": 3,
                            "attributes": {"abbrev": "Person"},
                        },
                    ],
                    "edges": [
                        {
                            "id": 10,
                            "type": {"70": "narrated"},
                            "links": {
                                "0": {"node": {"id": 1}},
                                "1": {"node": {"id": 2}},
                                "2": {"node": {"id": 3}},
                            },
                        }
                    ],
                }
            },
            pivot_id=1,
            path="narrated",
        )

        graph = subgraph.to_networkx()
        relationship_nodes = [
            node
            for node, data in graph.nodes(data=True)
            if data.get("is_relationship")
        ]
        self.assertEqual(graph.nodes[1]["label"], "Place")
        self.assertEqual(len(relationship_nodes), 1)
        self.assertEqual(graph.number_of_edges(), 3)

    def test_subgraph_exports_static_html_with_hyperedge_nodes(self) -> None:
        subgraph = WossiClient._parse_subgraph(
            {
                "result": {
                    "nodes": [
                        {
                            "id": 1,
                            "type": {"1": "place"},
                            "attributes": {"name": "Town"},
                        },
                        {
                            "id": 2,
                            "type": {"2": "person"},
                            "attributes": {"name": "Alice"},
                        },
                        {
                            "id": 3,
                            "type": {"2": "person"},
                            "attributes": {"name": "Bob"},
                        },
                    ],
                    "edges": [
                        {
                            "id": 10,
                            "type": {"3": "narrated"},
                            "links": {
                                "0": {"node": 1, "role": {"3.0": "place"}},
                                "1": {"node": 2, "role": {"3.1": "narrator"}},
                                "2": {"node": 3, "role": {"3.2": "witness"}},
                            },
                        }
                    ],
                }
            },
            pivot_id=1,
            path="<edge>node",
        )

        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "nested" / "graph.html"
            saved_path = subgraph.to_html(output_path, title="WossiDiA < graph")
            html = saved_path.read_text(encoding="utf-8")

        self.assertEqual(saved_path, output_path)
        self.assertIn("<title>WossiDiA &lt; graph</title>", html)
        self.assertIn(
            "https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js", html
        )
        self.assertNotIn("__DATA__", html)
        data_match = re.search(r"const ALL_DATA = (.*);\nif", html)
        self.assertIsNotNone(data_match)
        data = json.loads(data_match.group(1))
        graph_data = next(iter(data.values()))
        relationship_nodes = [
            node for node in graph_data["nodes"] if node.get("is_relationship")
        ]
        self.assertEqual(len(relationship_nodes), 1)
        self.assertEqual(relationship_nodes[0]["label"], "narrated")
        self.assertEqual(relationship_nodes[0]["group_label"], "Edge: narrated")
        self.assertNotIn("communities", relationship_nodes[0])
        self.assertEqual(len(graph_data["edges"]), 3)
        self.assertTrue(
            all(edge["target"] == "edge:10" for edge in graph_data["edges"])
        )

    def test_subgraph_exports_two_node_relationship_as_direct_edge(self) -> None:
        subgraph = WossiClient._parse_subgraph(
            {
                "result": {
                    "nodes": [
                        {"id": 1, "type": {"1": "place"}, "attributes": {"name": "Town"}},
                        {"id": 2, "type": {"2": "person"}, "attributes": {"name": "Alice"}},
                    ],
                    "edges": [
                        {
                            "id": 11,
                            "type": {"3": "related"},
                            "links": {
                                "0": {"node": 1, "role": {"3.0": "place"}},
                                "1": {"node": 2, "role": {"3.1": "resident"}},
                            },
                        }
                    ],
                }
            },
            pivot_id=1,
            path="<edge>node",
        )

        with tempfile.TemporaryDirectory() as directory:
            html = subgraph.to_html(Path(directory) / "direct.html").read_text(
                encoding="utf-8"
            )
        data_match = re.search(r"const ALL_DATA = (.*);\nif", html)
        self.assertIsNotNone(data_match)
        data = json.loads(data_match.group(1))
        graph_data = next(iter(data.values()))
        self.assertEqual(len(graph_data["nodes"]), 2)
        self.assertEqual(len(graph_data["edges"]), 1)
        edge = graph_data["edges"][0]
        self.assertEqual(edge["source"], 1)
        self.assertEqual(edge["target"], 2)
        self.assertEqual(edge["edge_type"], "related")
        self.assertEqual(edge["group_label"], "Edge: related")
        self.assertEqual(edge["roles"], ["place", "resident"])
        self.assertNotIn("communities", graph_data["nodes"][0])

    def test_graph_response_becomes_subgraph(self) -> None:
        response = {
            "program": "test",
            "result": {
                "nodes": [{"id": 7, "attributes": {"name": "Beispiel"}}],
                "edges": {"42": {"id": 42, "type": "relation"}},
                "statistics": {"nodes": 1, "edges": 1},
            },
        }
        client = WossiClient()

        with patch.object(client, "_get_json", return_value=response) as get_json:
            graph = client.get_subgraph(7, "edge/type")

        self.assertEqual(graph.pivot_id, 7)
        self.assertEqual(graph.path, "edge/type")
        self.assertEqual(
            graph.nodes, ({"id": 7, "attributes": {"name": "Beispiel"}},)
        )
        self.assertEqual(graph.edges, ({"id": 42, "type": "relation"},))
        self.assertEqual(graph.metadata, {"statistics": {"nodes": 1, "edges": 1}})
        get_json.assert_called_once_with(
            "/graph/7/edge/type",
            params={
                "nodeAttrs": True,
                "edgeAttrs": True,
                "linkAttrs": True,
                "graphStats": False,
                "fullEdges": True,
            },
        )

    def test_graph_endpoint_map_response_preserves_ids_for_networkx(self) -> None:
        response = {
            "result": {
                "nodes": {
                    "120000001": {
                        "signature": "XMD-M040-000-000-001",
                        "attributes": {"title": "Volks- und Kinderlieder"},
                    },
                    "130000034": {
                        "signature": "XMD-M045-000-000-034",
                        "attributes": {"abbrev": "Adler"},
                    },
                },
                "edges": {
                    "404994": {
                        "type": {"47": "lit_abbrev"},
                        "links": {
                            "0": {"role": {"47.0": "literature"}, "node": 120000001},
                            "1": {"role": {"47.1": "abbrev"}, "node": 130000034},
                        },
                    }
                },
            }
        }

        subgraph = WossiClient._parse_subgraph(
            response, pivot_id=120000001, path="<edge>node"
        )
        graph = subgraph.to_networkx()

        self.assertEqual([node["id"] for node in subgraph.nodes], [120000001, 130000034])
        self.assertEqual(subgraph.edges[0]["id"], 404994)
        self.assertEqual(graph.number_of_nodes(), 2)
        self.assertEqual(graph.number_of_edges(), 1)

    def test_malformed_graph_response_is_reported(self) -> None:
        client = WossiClient()
        with patch.object(
            client, "_get_json", return_value={"result": {"nodes": []}}
        ):
            with self.assertRaises(ValueError):
                client.get_subgraph(1, "path")

    def test_invalid_pivot_and_empty_path_are_rejected(self) -> None:
        client = WossiClient()
        with self.assertRaises(ValueError):
            client.get_subgraph(True, "path")
        with self.assertRaises(ValueError):
            client.get_subgraph(1, " ")


if __name__ == "__main__":
    unittest.main()
