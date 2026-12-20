"""SQLite persistence with parameterized queries and short-lived connections."""
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 mapping TEXT NOT NULL, line_mapping TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invoices (
 id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id),
 payload TEXT NOT NULL, errors TEXT NOT NULL, totals TEXT NOT NULL);
"""

class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def save(self, source, mapping, lines, results):
        with self.connect() as db:
            cur = db.execute("INSERT INTO runs(source,mapping,line_mapping) VALUES (?,?,?)",
                             (source, json.dumps(mapping), json.dumps(lines)))
            run_id = cur.lastrowid
            for r in results:
                db.execute("INSERT INTO invoices(run_id,payload,errors,totals) VALUES (?,?,?,?)",
                           (run_id, json.dumps(r["invoice"]), json.dumps(r["errors"]), json.dumps(r["totals"])))
        return run_id

    def list_invoices(self):
        with self.connect() as db:
            rows = db.execute("SELECT i.*,r.source,r.created FROM invoices i JOIN runs r ON r.id=i.run_id ORDER BY i.id DESC LIMIT 1000").fetchall()
        return [{"id": r["id"], "run_id": r["run_id"], "source": r["source"], "created": r["created"],
                 "invoice": json.loads(r["payload"]), "errors": json.loads(r["errors"]),
                 "totals": json.loads(r["totals"])} for r in rows]

    def get(self, invoice_id):
        with self.connect() as db:
            row = db.execute("SELECT payload FROM invoices WHERE id=?", (invoice_id,)).fetchone()
        if not row:
            raise KeyError("Invoice not found")
        return json.loads(row["payload"])

    def stats(self):
        with self.connect() as db:
            runs = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            rows = db.execute("SELECT errors FROM invoices").fetchall()
        return {"runs": runs, "invoices": len(rows), "valid": sum(not json.loads(r[0]) for r in rows)}
