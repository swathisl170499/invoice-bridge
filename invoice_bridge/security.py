"""Named API principals and short-lived signed browser sessions."""
import hashlib
import hmac
import json
import os
import time
import base64
from urllib.parse import urlsplit
from dataclasses import dataclass

ROLES = {
    "viewer":{"read"},
    "operator":{"read","write","build","model"},
    "approver":{"read","approve"},
    "admin":{"read","write","build","model","approve","audit"},
}

@dataclass(frozen=True)
class Settings:
    db: str
    origin: str
    session_secret: str
    keys: dict
    secure_cookie: bool = True

    @classmethod
    def from_env(cls):
        origin = os.environ.get("INVOICE_ORIGIN","").rstrip("/")
        secret = os.environ.get("INVOICE_SESSION_SECRET","")
        keys = json.loads(os.environ.get("INVOICE_API_KEYS","{}"))
        parsed = urlsplit(origin)
        local_dev = (os.getenv("INVOICE_DEV_HTTP") == "1" and parsed.scheme == "http"
                     and parsed.hostname in ("127.0.0.1","localhost") and not parsed.path)
        valid_https = parsed.scheme == "https" and bool(parsed.hostname) and not parsed.path and not parsed.username and not parsed.query and not parsed.fragment
        if not (valid_https or local_dev) or len(secret) < 32 or secret.startswith("REPLACE_") or not keys:
            raise RuntimeError("Set HTTPS INVOICE_ORIGIN, 32+ character INVOICE_SESSION_SECRET and INVOICE_API_KEYS.")
        tokens = set()
        for name,entry in keys.items():
            if not name or len(name)>80 or entry.get("role") not in ROLES or len(entry.get("token",""))<32 or entry["token"].startswith("REPLACE_"):
                raise RuntimeError("Each principal needs a role and a unique 32+ character token.")
            if entry["token"] in tokens: raise RuntimeError("Tokens must be unique.")
            tokens.add(entry["token"])
        return cls(os.environ.get("INVOICE_DB","/data/production.sqlite"),origin,secret,keys,not local_dev)

    def principal(self, token):
        for name, entry in self.keys.items():
            if hmac.compare_digest(str(token).encode(),entry["token"].encode()):
                return name
        return None

    def permits(self, name, permission):
        return name in self.keys and permission in ROLES[self.keys[name]["role"]]

    def sign(self, name):
        payload = base64.urlsafe_b64encode(json.dumps([name,int(time.time())+3600]).encode()).decode().rstrip("=")
        sig = hmac.new(self.session_secret.encode(),payload.encode(),hashlib.sha256).hexdigest()
        return payload+"."+sig

    def verify(self, cookie):
        try:
            payload,sig = cookie.rsplit(".",1)
            expected = hmac.new(self.session_secret.encode(),payload.encode(),hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig,expected): return None
            name,expiry = json.loads(base64.urlsafe_b64decode(payload+"="*(-len(payload)%4)))
            return name if name in self.keys and expiry > time.time() else None
        except (ValueError,TypeError,UnicodeError):
            return None
