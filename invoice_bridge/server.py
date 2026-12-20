"""Local HTTP application. No third-party runtime dependencies."""
import argparse
import csv
import io
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from . import exports, studio
from .ai import ai_available, suggest_with_ai, suggest_business_rules
from .mapping import (FIELDS, LINE_FIELDS, LINE_ALIASES, flatten_keys, read_document,
                      suggest, transform)
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
MAX_BODY = 5 * 1024 * 1024


def inspect_document(content, kind):
    rows = read_document(content, kind)
    keys = list(dict.fromkeys(k for row in rows[:100] for k in flatten_keys(row)))
    mapping = suggest(keys)
    nested = next((row.get(mapping["lines"]) for row in rows
                   if isinstance(row.get(mapping["lines"]), list)), None)
    line_keys = list(dict.fromkeys(k for item in nested[:100] if isinstance(item, dict)
                                   for k in flatten_keys(item))) if nested else keys
    return {"keys": keys, "line_keys": line_keys, "mapping": mapping,
            "line_mapping": suggest(line_keys, LINE_ALIASES), "record_count": len(rows),
            "nested": bool(mapping.get("lines"))}


def seed(store):
    if store.stats()["runs"]:
        return
    content = (ROOT / "examples/invoices.csv").read_text()
    config = json.loads((ROOT / "examples/mapping.json").read_text())
    results = transform(read_document(content, "csv"), config["mapping"], config["line_mapping"])
    store.save("Example · invoices.csv", config["mapping"], config["line_mapping"], results)


class Handler(BaseHTTPRequestHandler):
    server_version = "InvoiceBridge/1.0"

    def reply(self, status, data, mime="application/json; charset=utf-8", filename=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/state":
                return self.reply(200, {"stats": self.server.store.stats(),
                    "invoices": self.server.store.list_invoices(), "fields": FIELDS,
                    "line_fields": LINE_FIELDS, "ai_available": ai_available()})
            if path == "/api/studio/example":
                return self.reply(200, studio.example())
            if path == "/api/example":
                return self.reply(200, {"name": "invoices.csv", "kind": "csv",
                    "content": (ROOT / "examples/invoices.csv").read_text()})
            parts = path.strip("/").split("/")
            if len(parts) == 4 and parts[:2] == ["api", "invoices"]:
                invoice = self.server.store.get(int(parts[2]))
                fmt = parts[3]
                if fmt == "pdf":
                    return self.reply(200, exports.pdf(invoice), "application/pdf", f"invoice-{int(parts[2])}.pdf")
                if fmt == "xml":
                    return self.reply(200, exports.ubl(invoice), "application/xml", f"invoice-{int(parts[2])}.xml")
                if fmt == "json":
                    return self.reply(200, invoice, filename=f"invoice-{int(parts[2])}.json")
                raise KeyError("Unknown format")
            files = {"/": "index.html", "/app.js": "app.js", "/studio.js": "studio.js", "/styles.css": "styles.css"}
            if path not in files:
                raise KeyError("Not found")
            file = ROOT / "web" / files[path]
            return self.reply(200, file.read_bytes(), mimetypes.guess_type(file)[0] or "text/plain")
        except (KeyError, FileNotFoundError):
            self.reply(404, {"error": "Not found"})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})

    def do_POST(self):
        # Browser requests must originate from this local application.
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            return self.reply(403, {"error": "Cross-origin requests are not allowed."})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Expected application/json."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self.reply(413, {"error": "Request must be between 1 byte and 5 MB."})
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            path = urlparse(self.path).path
            if path == "/api/studio/requirements":
                return self.reply(200, studio.read_requirements(body["kind"], body["content"]))
            if path == "/api/studio/ai":
                return self.reply(200, {"rules": suggest_business_rules(body["rules"])})
            if path == "/api/studio/validate":
                return self.reply(200, studio.validate_xml(body["xml"], body["rules"], body.get("xsd")))
            if path == "/api/studio/pdf":
                rules = studio.check_rules(body["rules"])
                report = studio.validate_xml(body["xml"], rules, body.get("xsd")) if body.get("xml") else None
                return self.reply(200, studio.specification_pdf(body.get("name", "Source system"), rules, report),
                                  "application/pdf", "source-validation-specification.pdf")
            if path == "/api/inspect":
                return self.reply(200, inspect_document(body["content"], body["kind"]))
            if path == "/api/ai-suggest":
                keys = body["keys"]
                if not isinstance(keys, list) or len(keys) > 500 or not all(isinstance(k,str) and len(k)<256 for k in keys):
                    raise ValueError("Invalid field names.")
                return self.reply(200, {"mapping": suggest_with_ai(keys)})
            if path == "/api/mapping":
                content, kind = body["content"], body["kind"]
                if kind == "json":
                    config = json.loads(content)
                elif kind == "csv":
                    entries = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
                    config = {"mapping": {}, "line_mapping": {}}
                    for row in entries:
                        group = "line_mapping" if row.get("target", "").startswith("lines.") else "mapping"
                        target = row.get("target", "").removeprefix("lines.")
                        config[group][target] = row.get("source", "")
                else:
                    raise ValueError("Mapping must be JSON or CSV.")
                if not isinstance(config, dict):
                    raise ValueError("Mapping must be an object.")
                return self.reply(200, config)
            if path in ("/api/preview", "/api/run"):
                rows = read_document(body["content"], body["kind"])
                mapping, lines = body["mapping"], body.get("line_mapping", {})
                results = transform(rows, mapping, lines)
                if path == "/api/run":
                    source = str(body.get("name", "upload"))[:200]
                    run = self.server.store.save(source, mapping, lines, results)
                    return self.reply(201, {"run_id": run, "count": len(results)})
                return self.reply(200, {"results": results[:20], "count": len(results),
                                       "valid": sum(not r["errors"] for r in results)})
            self.reply(404, {"error": "Not found"})
        except (ValueError, KeyError, TypeError, csv.Error, UnicodeError, OverflowError) as exc:
            self.reply(400, {"error": str(exc)})


def main():
    parser = argparse.ArgumentParser(description="Run Invoice Bridge locally")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default=os.getenv("INVOICE_DB", "data/invoices.sqlite"))
    parser.add_argument("--no-seed", action="store_true")
    args = parser.parse_args()
    store = Store(args.db)
    if not args.no_seed:
        seed(store)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.store = store
    print(f"Invoice Bridge listening on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
