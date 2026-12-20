import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from invoice_bridge import exports
from invoice_bridge.mapping import read_document, transform, validate, suggest
from invoice_bridge.server import inspect_document, seed
from invoice_bridge.store import Store

ROOT = Path(__file__).resolve().parent.parent

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.rows = read_document((ROOT / "examples/invoices.csv").read_text(), "csv")
        self.config = json.loads((ROOT / "examples/mapping.json").read_text())
        self.results = transform(self.rows, **self.config)

    def test_flat_grouping_and_decimal_totals(self):
        self.assertEqual(len(self.results), 2)
        first = self.results[0]
        self.assertEqual(first["errors"], [])
        self.assertEqual(len(first["invoice"]["lines"]), 2)
        self.assertEqual(first["totals"], {"net":"33000.00","tax":"5940.00","gross":"38940.00"})

    def test_suggestions(self):
        info = inspect_document((ROOT / "examples/invoices.csv").read_text(), "csv")
        self.assertEqual(info["mapping"]["seller.name"], "seller_name")
        self.assertEqual(info["line_mapping"]["unit_price"], "unit_price")
        self.assertEqual(suggest(["seller_name","vendor_name"])["seller.name"], "")

    def test_nested_json(self):
        content = json.dumps({"number":"A1","date":"2026-12-01","ccy":"USD",
            "seller":{"name":"Seller"},"buyer":{"name":"Buyer"},
            "items":[{"product":"Service","qty":2,"price":10,"vat_rate":5}]})
        info = inspect_document(content, "json")
        rows = read_document(content, "json")
        out = transform(rows, info["mapping"], info["line_mapping"])
        self.assertEqual(out[0]["errors"], [])
        self.assertEqual(out[0]["totals"]["gross"], "21.00")

    def test_invalid_and_export_guard(self):
        inv = self.results[0]["invoice"]
        inv["lines"][0]["quantity"] = "NaN"
        errors, _ = validate(inv)
        self.assertTrue(errors)
        with self.assertRaises(ValueError):
            exports.pdf(inv)

    def test_exports(self):
        inv = self.results[0]["invoice"]
        pdf = exports.pdf(inv)
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"38940.00", pdf)
        xml = ET.fromstring(exports.ubl(inv))
        self.assertTrue(xml.tag.endswith("Invoice"))
        self.assertIn(b"38940.00", exports.ubl(inv))

    def test_database_persistence(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / "invoices.sqlite")
            seed(store)
            seed(store)
            self.assertEqual(store.stats(), {"runs":1,"invoices":2,"valid":2})
            self.assertEqual(store.get(1)["invoice_number"], "INV-2026-001")
            with self.assertRaises(KeyError):
                store.get(99)

    def test_reject_bad_mapping_and_conflicting_headers(self):
        with self.assertRaises(ValueError):
            transform(self.rows, {"unknown":"x"})
        self.rows[1]["buyer_name"] = "Different"
        with self.assertRaises(ValueError):
            transform(self.rows, **self.config)

    def test_document_errors(self):
        for content, kind in [("[]","json"), ("null","json"), ("x","xml")]:
            with self.assertRaises(ValueError):
                read_document(content, kind)

if __name__ == "__main__":
    unittest.main()
