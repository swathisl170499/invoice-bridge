"""Start a loopback-only development service with ephemeral access keys."""
import json
import os
import secrets
import subprocess
import sys

env = os.environ.copy()
keys = {name:{"role":role,"token":secrets.token_urlsafe(32)} for name,role in
        (("author","operator"),("reviewer","approver"),("admin","admin"))}
env.update(INVOICE_ORIGIN="http://127.0.0.1:8000",INVOICE_DEV_HTTP="1",
           INVOICE_SESSION_SECRET=secrets.token_urlsafe(48),INVOICE_API_KEYS=json.dumps(keys),
           INVOICE_DB="data/dev-production.sqlite")
print("Local development only. Open http://127.0.0.1:8000",flush=True)
for name,entry in keys.items():
    print(f"{name} ({entry['role']}): {entry['token']}",flush=True)
sys.exit(subprocess.call([sys.executable,"-m","uvicorn","invoice_bridge.production:create_app",
                           "--factory","--host","127.0.0.1","--port","8000","--no-proxy-headers"],env=env))
