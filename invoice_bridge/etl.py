"""Read an explicitly selected SQLite source table into the invoice store."""
import argparse
import json
import sqlite3
from pathlib import Path
from .mapping import transform
from .store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Source SQLite database path")
    parser.add_argument("--table", required=True, help="Source table name")
    parser.add_argument("--mapping", required=True, help="JSON mapping configuration")
    parser.add_argument("--db", default="data/invoices.sqlite", help="Destination database")
    args = parser.parse_args()
    uri = Path(args.source).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        db.row_factory = sqlite3.Row
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if args.table not in tables:
            parser.error("Source table does not exist")
        quoted = '"' + args.table.replace('"', '""') + '"'
        rows = [dict(r) for r in db.execute(f"SELECT * FROM {quoted} LIMIT 10001")]
    if len(rows) > 10000 or not rows:
        parser.error("Source must contain 1–10,000 rows")
    config = json.loads(Path(args.mapping).read_text())
    mapping, lines = config["mapping"], config.get("line_mapping", {})
    results = transform(rows, mapping, lines)
    run = Store(args.db).save("SQLite: " + args.table, mapping, lines, results)
    print(f"Run {run}: {len(results)} invoices, {sum(not r['errors'] for r in results)} valid")


if __name__ == "__main__":
    main()
