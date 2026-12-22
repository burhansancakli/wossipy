import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import unquote

from wossipy import WossiClient


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.client = WossiClient()
        types = {}
        for name, fields in [("am_place", ["name"]), ("am_person", ["name", "firstname"]),
                             ("am_word", ["word"]), ("meta", [])]:
            types[name] = {"name": name, "attrTypes": {
                f: {"name": f, "props": {"searchable": True}} for f in fields
            }}
        self.client.get_catalog = Mock(return_value={"result": {"nodeTypes": types}})
        self.client._get_json = Mock()

    def test_direct_identifiers_skip_catalog(self):
        self.client._get_json.return_value = {"result": {"id": 42}}
        for query, path in [
            (" 42 ", "/node/42"),
            ("xmd-m030-000-011-349", "/nodebysig/XMD-M030-000-011-349"),
            ("ZAW-B906-006", "/nodebysig/ZAW-B906-006"),
        ]:
            with self.subTest(query=query):
                self.client._get_json.reset_mock()
                self.assertEqual(self.client.search_first(query), {"id": 42})
                self.client._get_json.assert_called_once_with(path)
        self.client.get_catalog.assert_not_called()

    def test_missing_id_does_not_trigger_text_search(self):
        error = RuntimeError("Not found")
        error.__cause__ = HTTPError("https://example.org", 404, "Missing", {}, None)
        self.client._get_json.side_effect = error
        self.assertIsNone(self.client.search_first("123"))
        self.client._get_json.assert_called_once_with("/node/123")
        self.client.get_catalog.assert_not_called()

    def test_first_record_stops_search(self):
        self.client._get_json.return_value = {"result": [{"id": 7}, {"id": 2}]}
        self.assertEqual(self.client.search_first("Werwolf"), {"id": 7})
        self.client._get_json.assert_called_once()
        self.assertEqual(unquote(self.client._get_json.call_args.args[0]),
                         "/nodes/am_word/@word ILIKE '*Werwolf*'")

    def test_next_type_only_when_empty(self):
        self.client._get_json.side_effect = [{"result": []}, {"result": [{"id": 42}]}]
        self.assertEqual(self.client.search_first("Müller"), {"id": 42})
        self.assertEqual(self.client._get_json.call_count, 2)
        self.assertEqual(unquote(self.client._get_json.call_args.args[0]),
                         "/nodes/am_person/@name ILIKE '*Müller*' OR @firstname ILIKE '*Müller*'")

    def test_no_matches(self):
        self.client._get_json.return_value = {"result": []}
        self.assertIsNone(self.client.search_first("nothing"))
        self.assertEqual(self.client._get_json.call_count, 3)

    def test_reject_empty_and_wildcard(self):
        for term in (" ", "*", "%", "_", "'"):
            with self.assertRaises(ValueError):
                self.client.search_first(term)
        self.client._get_json.assert_not_called()
