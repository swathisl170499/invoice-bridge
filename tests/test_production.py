import json
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from invoice_bridge.production import create_app
from invoice_bridge.security import Settings
from invoice_bridge.alerts import deliver_one
from invoice_bridge.engine import train_model, score_model

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = "https://invoice.test"
KEYS = {name:{"role":role,"token":name*32} for name,role in
        [("writer","operator"),("review","approver"),("admin","admin"),("viewer","viewer")]}


class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        cfg = Settings(str(Path(self.tmp.name)/"test.sqlite"),ORIGIN,"s"*32,KEYS)
        self.app = create_app(cfg)
        self.client = TestClient(self.app,base_url=ORIGIN)

    def auth(self, name):
        return {"Authorization":"Bearer "+KEYS[name]["token"]}

    def example(self):
        return self.client.get("/api/examples/release",headers=self.auth("writer")).json()

    def create(self):
        ex = self.example()
        response = self.client.post("/api/specs",headers=self.auth("writer"),json=ex)
        self.assertEqual(response.status_code,201,response.text)
        return response.json()["id"],ex

    def test_auth_and_csrf(self):
        self.assertEqual(self.client.get("/api/specs").status_code,401)
        self.assertEqual(self.client.post("/api/specs",headers=self.auth("viewer"),json={}).status_code,403)
        self.assertEqual(self.client.post("/api/session",json={"token":KEYS["writer"]["token"]}).status_code,403)
        response = self.client.post("/api/session",headers={"Origin":ORIGIN},json={"token":KEYS["writer"]["token"]})
        self.assertEqual(response.status_code,200)
        self.assertIn("HttpOnly",response.headers["set-cookie"])
        self.assertEqual(self.client.get("/api/me").json()["principal"],"writer")
        self.assertEqual(self.client.post("/api/specs",json={}).status_code,403)
        self.assertEqual(self.client.delete("/api/session",headers={"Origin":ORIGIN}).status_code,200)

    def test_release_gate_build_and_idempotency(self):
        sid,ex = self.create()
        build = {"spec_id":sid,"xml":ex["xml"],"idempotency_key":"build-0001"}
        self.assertEqual(self.client.post("/api/builds",headers=self.auth("writer"),json=build).status_code,422)
        run = self.client.post(f"/api/specs/{sid}/test",headers=self.auth("writer"),json={})
        self.assertTrue(run.json()["passed"],run.text)
        self.assertEqual(self.client.post(f"/api/specs/{sid}/approve",headers=self.auth("writer"),json={}).status_code,403)
        self.assertEqual(self.client.post(f"/api/specs/{sid}/approve",headers=self.auth("review"),json={}).status_code,200)
        result = self.client.post("/api/builds",headers=self.auth("writer"),json=build)
        self.assertEqual(result.status_code,201,result.text)
        bid = result.json()["id"]
        self.assertIn("invoice.pdf",result.json()["files"])
        pdf = self.client.get(f"/api/builds/{bid}/files/invoice.pdf",headers=self.auth("viewer"))
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        repeat = self.client.post("/api/builds",headers=self.auth("writer"),json=build)
        self.assertEqual(repeat.json()["id"],bid)
        bad = {**build,"xml":"<Invoice/>","idempotency_key":"build-0002"}
        self.assertEqual(self.client.post("/api/builds",headers=self.auth("writer"),json=bad).status_code,422)
        sent = []
        self.assertTrue(deliver_one(self.app.state.store,sent.append))
        self.assertEqual(sent[0]["event"],"build.failed")
        self.assertFalse(deliver_one(self.app.state.store,sent.append))

    def test_self_approval_denied_and_failed_suite(self):
        ex = self.example()
        ex["cases"][1]["expected_pass"] = True
        response = self.client.post("/api/specs",headers=self.auth("admin"),json=ex)
        self.assertEqual(response.status_code,422)
        ex["cases"][1]["expected_pass"] = False
        ex["cases"][1]["xml"] = ex["xml"]
        sid = self.client.post("/api/specs",headers=self.auth("admin"),json=ex).json()["id"]
        self.assertFalse(self.client.post(f"/api/specs/{sid}/test",headers=self.auth("admin"),json={}).json()["passed"])
        self.assertEqual(self.client.post(f"/api/specs/{sid}/approve",headers=self.auth("review"),json={}).status_code,422)
        self.assertEqual(self.client.post(f"/api/specs/{sid}/approve",headers=self.auth("admin"),json={}).status_code,422)

    def test_source_mapping_build(self):
        sid,ex = self.create()
        preview = self.client.post(f"/api/specs/{sid}/transform",headers=self.auth("writer"),
                                   json={"source":ex["source"]})
        self.assertTrue(preview.json()["report"]["passed"],preview.text)
        self.client.post(f"/api/specs/{sid}/test",headers=self.auth("writer"),json={})
        self.client.post(f"/api/specs/{sid}/approve",headers=self.auth("review"),json={})
        result = self.client.post("/api/builds",headers=self.auth("writer"),
            json={"spec_id":sid,"source":ex["source"],"idempotency_key":"source-build-1"})
        self.assertEqual(result.status_code,201,result.text)
        self.assertIn("invoice.pdf",result.json()["files"])
        self.assertEqual(self.client.post(f"/api/specs/{sid}/transform",headers=self.auth("writer"),
            json={"source":{}}).status_code,422)

    def test_catalog_and_model(self):
        catalog = self.client.get("/api/catalog?country=DE",headers=self.auth("viewer")).json()
        self.assertEqual(catalog["country_rules"][0]["id"],"DE-R-015")
        rows = [{"currency":"INR","amount":100+i} for i in range(20)]
        model = self.client.post("/api/models",headers=self.auth("writer"),json={"observations":rows}).json()
        result = self.client.post(f'/api/models/{model["id"]}/score',headers=self.auth("viewer"),
                                  json={"currency":"INR","amount":10000})
        self.assertTrue(result.json()["review"])
        self.assertEqual(self.client.get("/api/audit",headers=self.auth("viewer")).status_code,403)
        self.assertEqual(self.client.get("/api/audit",headers=self.auth("admin")).status_code,200)

    def test_public_ui_contains_only_production_navigation(self):
        html = self.client.get("/").text
        self.assertIn("/production.js",html)
        self.assertNotIn('data-view="import"',html)
        self.assertEqual(self.client.get("/production.js").status_code,200)


if __name__ == "__main__": unittest.main()
