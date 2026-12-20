"""Transactional, single-node production persistence."""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS specifications (
 id TEXT PRIMARY KEY, author TEXT NOT NULL, created REAL NOT NULL,
 name TEXT NOT NULL, document TEXT NOT NULL, approved_by TEXT, approved_at REAL);
CREATE TABLE IF NOT EXISTS test_runs (
 id TEXT PRIMARY KEY, spec_id TEXT NOT NULL REFERENCES specifications(id),
 actor TEXT NOT NULL, created REAL NOT NULL, passed INTEGER NOT NULL, report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS builds (
 id TEXT PRIMARY KEY, spec_id TEXT NOT NULL REFERENCES specifications(id),
 actor TEXT NOT NULL, created REAL NOT NULL, idempotency TEXT NOT NULL,
 request_hash TEXT NOT NULL, UNIQUE(actor,idempotency));
CREATE TABLE IF NOT EXISTS artifacts (
 build_id TEXT NOT NULL REFERENCES builds(id), name TEXT NOT NULL,
 mime TEXT NOT NULL, data BLOB NOT NULL, PRIMARY KEY(build_id,name));
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, created REAL NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, reference TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
 id TEXT PRIMARY KEY, reference TEXT NOT NULL, event TEXT NOT NULL,
 created REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt REAL NOT NULL, delivered REAL, last_error TEXT);
CREATE TABLE IF NOT EXISTS models (
 id TEXT PRIMARY KEY, actor TEXT NOT NULL, created REAL NOT NULL, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS login_attempts (
 bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, expires REAL NOT NULL);
"""

def uid():
    return str(uuid.uuid4())

def dump(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)

class ProductionStore:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self, immediate=False):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if immediate: db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def audit(db, actor, action, reference):
        db.execute("INSERT INTO audit(created,actor,action,reference) VALUES (?,?,?,?)",
                   (time.time(), actor, action, reference))

    @staticmethod
    def alert(db, event, reference):
        now = time.time()
        db.execute("INSERT INTO outbox(id,reference,event,created,next_attempt) VALUES (?,?,?,?,?)",
                   (uid(),reference,event,now,now))

    def login_attempt(self, bucket, limit=10, window=300):
        now = time.time()
        with self.connection(True) as db:
            db.execute("DELETE FROM login_attempts WHERE expires < ?", (now,))
            row = db.execute("SELECT count FROM login_attempts WHERE bucket=?", (bucket,)).fetchone()
            if row and row["count"] >= limit:
                return False
            db.execute("INSERT INTO login_attempts(bucket,count,expires) VALUES (?,1,?) "
                       "ON CONFLICT(bucket) DO UPDATE SET count=count+1", (bucket,now+window))
        return True

    def create_spec(self, actor, name, document):
        sid = uid()
        with self.connection(True) as db:
            db.execute("INSERT INTO specifications(id,author,created,name,document) VALUES (?,?,?,?,?)",
                       (sid,actor,time.time(),name,dump(document)))
            self.audit(db,actor,"spec.created",sid)
        return sid

    def spec(self, sid):
        with self.connection() as db:
            row = db.execute("SELECT * FROM specifications WHERE id=?", (sid,)).fetchone()
        if not row: raise KeyError("Specification not found.")
        item = dict(row)
        item["document"] = json.loads(item["document"])
        return item

    def list_specs(self):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT id,author,created,name,approved_by,approved_at FROM specifications ORDER BY created DESC LIMIT 100")]

    def save_test(self, actor, sid, passed, report):
        rid = uid()
        with self.connection(True) as db:
            db.execute("INSERT INTO test_runs VALUES (?,?,?,?,?,?)", (rid,sid,actor,time.time(),int(passed),dump(report)))
            self.audit(db,actor,"test.passed" if passed else "test.failed",rid)
            if not passed: self.alert(db,"scenario.failed",rid)
        return rid

    def tests(self, sid):
        with self.connection() as db:
            return [{**dict(r),"report":json.loads(r["report"])} for r in db.execute(
                "SELECT * FROM test_runs WHERE spec_id=? ORDER BY created DESC LIMIT 30",(sid,))]

    def approve(self, actor, sid):
        with self.connection(True) as db:
            spec = db.execute("SELECT * FROM specifications WHERE id=?", (sid,)).fetchone()
            if not spec: raise KeyError("Specification not found.")
            if spec["author"] == actor: raise ValueError("A different approver must review this specification.")
            test = db.execute("SELECT passed FROM test_runs WHERE spec_id=? ORDER BY created DESC LIMIT 1",(sid,)).fetchone()
            if not test or not test["passed"]: raise ValueError("A passing scenario suite is required.")
            if spec["approved_by"]: raise ValueError("Specification is already approved.")
            db.execute("UPDATE specifications SET approved_by=?,approved_at=? WHERE id=?",(actor,time.time(),sid))
            self.audit(db,actor,"spec.approved",sid)

    def save_build(self, actor, sid, key, digest, artifacts):
        with self.connection(True) as db:
            old = db.execute("SELECT id,request_hash FROM builds WHERE actor=? AND idempotency=?",(actor,key)).fetchone()
            if old:
                if old["request_hash"] != digest: raise ValueError("Idempotency key already used for different input.")
                return old["id"]
            spec = db.execute("SELECT approved_by FROM specifications WHERE id=?",(sid,)).fetchone()
            if not spec or not spec["approved_by"]: raise ValueError("Approved specification required.")
            test = db.execute("SELECT passed FROM test_runs WHERE spec_id=? ORDER BY created DESC LIMIT 1",(sid,)).fetchone()
            if not test or not test["passed"]: raise ValueError("Latest scenario suite must pass.")
            bid = uid()
            db.execute("INSERT INTO builds VALUES (?,?,?,?,?,?)",(bid,sid,actor,time.time(),key,digest))
            for name,(mime,data) in artifacts.items():
                db.execute("INSERT INTO artifacts VALUES (?,?,?,?)",(bid,name,mime,data))
            self.audit(db,actor,"build.created",bid)
        return bid

    def build_failed(self, actor, sid):
        rid = uid()
        with self.connection(True) as db:
            self.audit(db,actor,"build.failed",rid)
            self.alert(db,"build.failed",rid)
        return rid

    def builds(self):
        with self.connection() as db:
            rows = [dict(r) for r in db.execute("SELECT id,spec_id,actor,created FROM builds ORDER BY created DESC LIMIT 100")]
            for row in rows:
                row["files"] = [r[0] for r in db.execute("SELECT name FROM artifacts WHERE build_id=? ORDER BY name",(row["id"],))]
            return rows

    def artifact(self, bid, name):
        with self.connection() as db:
            row = db.execute("SELECT mime,data FROM artifacts WHERE build_id=? AND name=?",(bid,name)).fetchone()
        if not row: raise KeyError("Artifact not found.")
        return row["mime"], row["data"]

    def audit_log(self):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 200")]

    def save_model(self, actor, model):
        mid = uid()
        with self.connection(True) as db:
            db.execute("INSERT INTO models VALUES (?,?,?,?)",(mid,actor,time.time(),dump(model)))
            self.audit(db,actor,"model.trained",mid)
        return mid

    def models(self):
        with self.connection() as db:
            return [{**dict(r),"document":json.loads(r["document"])} for r in db.execute("SELECT * FROM models ORDER BY created DESC LIMIT 50")]
