import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from wossipy.svg_export import render_graph_svg


class SvgLayoutTests(unittest.TestCase):
    graph = {
        "nodes": [
            dict(id=key, label=str(key), degree=degree, group_label="test",
                 is_shared=False, is_relationship=key == "edge:1")
            for key, degree in [(42, 1), (43, 1), ("edge:1", 2)]
        ],
        "links": [{"source": key, "target": "edge:1"} for key in (42, 43)],
        "pivots": [43, 42],
        "depths": [2, 1],
        "focus": "42",
    }

    def check_svg(self, body, layout):
        root = ElementTree.fromstring(body)
        url = urlsplit(root.find("{*}a").attrib["href"])
        self.assertEqual(url.netloc, "mining.wossidia.de")
        self.assertEqual(parse_qs(url.query), {
            "layout": [layout], "pivot": ["43", "42"], "depth": ["2", "1"], "focus": ["42"]
        })
        self.assertEqual(len(root.findall(".//{*}circle")), 2)
        self.assertEqual(len(root.findall(".//{*}polygon")), 1)

        self.assertEqual(root.get("data-layout"), layout)
        self.assertEqual(root.get("data-pivots"), "43,42")
        self.assertEqual(root.get("data-depths"), "2,1")
        self.assertEqual(root.get("data-focus"), "42")
        self.assertEqual([n.get("data-node-id") for n in root.iter() if "data-node-id" in n.attrib],
                         ["42", "43", "edge:1"])
        self.assertEqual([(n.get("data-source"), n.get("data-target"))
                          for n in root.findall(".//{*}line")],
                         [("42", "edge:1"), ("43", "edge:1")])
        self.assertFalse(root.findall(".//{*}script"))

    def test_radial(self):
        self.check_svg(render_graph_svg(self.graph, "radial"), "radial")

    def test_label_is_text(self):
        node = dict(self.graph["nodes"][0], label='</title><script>alert(1)</script> & Ä')
        graph = dict(self.graph, nodes=[node, *self.graph["nodes"][1:]])
        root = ElementTree.fromstring(render_graph_svg(graph))
        self.assertEqual(root.find(".//{*}circle/{*}title").text, node["label"])
        self.assertFalse(root.findall(".//{*}script"))

    def test_default_force(self):
        self.check_svg(render_graph_svg(self.graph), "force")

    def test_force_coordinates_cached_across_focus_changes(self):
        from wossipy.svg_export import _cached_simulation
        _cached_simulation.cache_clear()
        self.addCleanup(_cached_simulation.cache_clear)
        first = ElementTree.fromstring(render_graph_svg(self.graph))
        second = ElementTree.fromstring(render_graph_svg(dict(self.graph, focus="43")))
        self.assertEqual(_cached_simulation.cache_info().hits, 1)
        for root in (first, second):
            marks = root.findall(".//*[@data-node-id]")
            self.assertEqual(len(marks), 3)
            self.assertTrue(all(n.get("data-x") and n.get("data-y") for n in marks))
        self.assertNotEqual(first.get("data-focus"), second.get("data-focus"))

    def test_missing_engine_does_not_change_layout(self):
        with patch.dict("sys.modules", {"quickjs": None}):
            with self.assertRaisesRegex(RuntimeError, "quickjs-ng"):
                render_graph_svg(dict(self.graph, links=[]))
            self.check_svg(render_graph_svg(self.graph, "radial"), "radial")

    def test_custom_explorer_url(self):
        svg = render_graph_svg(self.graph, "radial", explorer_url="https://example.org/graph/")
        href = ElementTree.fromstring(svg).find("{*}a").get("href")
        self.assertTrue(href.startswith("https://example.org/graph/?layout=radial&"))
        self.assertEqual(parse_qs(urlsplit(href).query)["depth"], ["2", "1"])
        with self.assertRaises(ValueError):
            render_graph_svg(self.graph, "radial", explorer_url="javascript:alert(1)")

    def test_invalid_layout(self):
        with self.assertRaises(ValueError):
            render_graph_svg(self.graph, "unknown")
