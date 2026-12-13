import io
import json
import threading
import unittest
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import Mock, patch

from wossipy.html_export import _render_explorer_data_html, _render_subgraph_html
from wossipy.server import _empty_graph_data, _make_handler, main
from wossipy.subgraph import Subgraph


class FakeClient:
    def __init__(self):
        self.signature_lookups = []
        self.subgraph_lookups = []

    def get_node_by_signature(self, signature):
        self.signature_lookups.append(signature)
        node_ids = {"XMD-SECOND": 43, "XMD-THIRD": 44, "XMD-FOURTH": 45}
        return {"id": node_ids.get(signature, 42)}

    def get_incident_subgraph(self, pivot_id, *, max_depth):
        self.subgraph_lookups.append((pivot_id, max_depth))
        return Subgraph(
            pivot_id=pivot_id,
            path="<edge>node" * max_depth,
            nodes=(
                {
                    "id": pivot_id,
                    "type": {"1": "am_word"},
                    "attributes": {"word": "example"},
                },
                {
                    "id": pivot_id + 1,
                    "type": {"1": "am_word"},
                    "attributes": {"word": "related"},
                },
            ),
            edges=(
                {
                    "id": pivot_id,
                    "type": {"1": "related_to"},
                    "links": {
                        "source": {"node": pivot_id, "role": "source"},
                        "target": {"node": pivot_id + 1, "role": "target"},
                    },
                },
            ),
            metadata={"max_depth": max_depth},
        )


class ExplorerServerTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            _make_handler(self.client, "<html>live explorer</html>", 1),
        )
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_serves_explorer_page(self):
        with urlopen(self.base_url) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b"<html>live explorer</html>")

    def test_server_render_enables_set_node_control(self):
        subgraph = self.client.get_incident_subgraph(42, max_depth=1)
        live_page = _render_subgraph_html(subgraph, server_enabled=True)
        static_page = _render_subgraph_html(subgraph)

        self.assertIn("const SERVER_MODE = true;", live_page)
        self.assertIn("Active pivots", live_page)
        self.assertIn('change.textContent = "Change";', live_page)
        self.assertNotIn("__DATA__", live_page)
        self.assertNotIn("__SERVER_MODE__", live_page)
        self.assertIn("const SERVER_MODE = false;", static_page)

    def test_server_render_supports_an_empty_start(self):
        page = _render_explorer_data_html(
            _empty_graph_data(2),
            server_enabled=True,
        )

        self.assertIn("WossiDiA graph (no pivots)", page)
        self.assertIn('"pivot_id": null', page)
        self.assertIn('"max_depth": 2', page)
        self.assertIn("const SERVER_MODE = true;", page)

    def test_main_starts_without_an_initial_pivot(self):
        fake_server = Mock()
        with patch("wossipy.server.WossiClient") as client_factory:
            with patch(
                "wossipy.server.ThreadingHTTPServer",
                return_value=fake_server,
            ) as server_factory:
                with redirect_stdout(io.StringIO()):
                    result = main(["--max-depth", "2", "--port", "8766"])

        self.assertEqual(result, 0)
        client_factory.assert_called_once_with()
        client_factory.return_value.get_incident_subgraph.assert_not_called()
        server_factory.assert_called_once()
        self.assertEqual(server_factory.call_args.args[0], ("127.0.0.1", 8766))
        fake_server.serve_forever.assert_called_once_with()
        fake_server.server_close.assert_called_once_with()

    def test_fetches_signature_neighborhood(self):
        request = Request(
            f"{self.base_url}/api/subgraph",
            data=json.dumps({"node": "XMD-EXAMPLE", "max_depth": 2}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            result = json.load(response)

        self.assertEqual(self.client.signature_lookups, ["XMD-EXAMPLE"])
        self.assertEqual(self.client.subgraph_lookups, [(42, 2)])
        self.assertEqual(result["pivot_id"], 42)
        self.assertEqual(len(result["nodes"]), 3)

    def test_add_combines_more_than_two_pivot_neighborhoods(self):
        request = Request(
            f"{self.base_url}/api/subgraph",
            data=json.dumps(
                {
                    "action": "add",
                    "pivots": [42, 43],
                    "node": "XMD-THIRD",
                    "max_depth": 2,
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            result = json.load(response)

        self.assertEqual(
            self.client.subgraph_lookups, [(42, 2), (43, 2), (44, 2)]
        )
        self.assertTrue(result["cooccurrence"])
        self.assertEqual(result["pivot_ids"], [42, 43, 44])
        shared_node_ids = {
            node["id"]
            for node in result["nodes"]
            if not node.get("is_relationship", False) and node["is_shared"]
        }
        self.assertEqual(shared_node_ids, {43, 44})

    def test_change_replaces_a_pivot_in_a_multi_pivot_graph(self):
        request = Request(
            f"{self.base_url}/api/subgraph",
            data=json.dumps(
                {
                    "action": "change",
                    "pivots": [42, 43, 44],
                    "pivot_index": 1,
                    "node": "XMD-FOURTH",
                    "max_depth": 1,
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            result = json.load(response)

        self.assertTrue(result["cooccurrence"])
        self.assertEqual(result["pivot_ids"], [42, 45, 44])
        self.assertEqual(self.client.subgraph_lookups, [(42, 1), (45, 1), (44, 1)])

    def test_removing_a_pivot_preserves_the_others(self):
        request = Request(
            f"{self.base_url}/api/subgraph",
            data=json.dumps(
                {
                    "action": "remove",
                    "pivots": [42, 43, 44],
                    "pivot_index": 1,
                    "max_depth": 1,
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            result = json.load(response)

        self.assertEqual(result["pivot_ids"], [42, 44])
        self.assertEqual(self.client.subgraph_lookups, [(42, 1), (44, 1)])

    def test_removing_last_pivot_returns_empty_graph(self):
        request = Request(
            f"{self.base_url}/api/subgraph",
            data=json.dumps(
                {
                    "action": "remove",
                    "pivots": [42],
                    "pivot_index": 0,
                    "max_depth": 1,
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            result = json.load(response)

        self.assertIsNone(result["pivot_id"])
        self.assertEqual(result["pivot_ids"], [])
        self.assertEqual(result["nodes"], [])

    def test_rejects_out_of_range_depth(self):
        request = Request(
            f"{self.base_url}/api/subgraph",
            data=json.dumps({"node": "42", "max_depth": 4}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as error:
            urlopen(request)

        self.assertEqual(error.exception.code, 400)
        try:
            response_body = error.exception.read().decode()
        finally:
            error.exception.close()
        self.assertIn("Depth must be between 1 and 3", response_body)
