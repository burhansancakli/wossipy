import shutil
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

    @patch("wossipy.svg_export.subprocess.run", side_effect=FileNotFoundError)
    def test_radial_without_node_and_explicit_force_error(self, run):
        self.check_svg(render_graph_svg(self.graph, "radial"), "radial")
        run.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "Node.js"):
            render_graph_svg(self.graph)

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_default_force(self):
        self.check_svg(render_graph_svg(self.graph), "force")

    def test_invalid_layout(self):
        with self.assertRaises(ValueError):
            render_graph_svg(self.graph, "unknown")
