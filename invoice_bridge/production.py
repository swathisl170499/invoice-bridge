"""Authenticated ASGI service. Run with uvicorn --factory invoice_bridge.production:create_app."""
import hashlib
import json
import re
from pathlib import Path
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from . import catalog, engine, studio, transformer
from .production_store import ProductionStore, dump
from .security import Settings

ROOT = Path(__file__).resolve().parent.parent
MAX_REQUEST = 6 * 1024 * 1024


class RequestLimits:
    """Bound request bodies before parsing and add browser security headers."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        if scope["method"] in ("POST","PUT","PATCH"):
            while True:
                message = await receive()
                if message["type"] == "http.disconnect": return
                chunk = message.get("body",b"")
                size += len(chunk)
                if size > MAX_REQUEST:
                    return await JSONResponse({"error":"Request exceeds 6 MB."},status_code=413)(scope,receive,send)
                chunks.append(chunk)
                if not message.get("more_body",False): break
            body = b"".join(chunks)
            original = receive
            sent = False
            async def replay():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type":"http.request","body":body,"more_body":False}
                return await original()
            receive = replay
        async def secure_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = list(message.get("headers",[])) + [
                    (b"x-content-type-options",b"nosniff"),(b"x-frame-options",b"DENY"),
                    (b"cache-control",b"no-store"),
                    (b"content-security-policy",b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"),
                    (b"referrer-policy",b"same-origin")]
            await send(message)
        await self.app(scope,receive,secure_send)


def create_app(settings=None):
    cfg = settings or Settings.from_env()
    store = ProductionStore(cfg.db)
    app = FastAPI(title="Invoice Bridge",docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(RequestLimits)
    app.state.store = store

    @app.exception_handler(ValueError)
    async def bad_value(request, exc):
        return JSONResponse({"error":str(exc)},status_code=422)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"error":"Resource or required field not found."},status_code=404)

    def check_origin(request, required=False):
        origin = request.headers.get("origin")
        if (required and not origin) or (origin and origin != cfg.origin):
            raise HTTPException(403,"Origin rejected.")

    def require(permission):
        def principal(request: Request):
            authorization = request.headers.get("authorization","")
            if authorization.startswith("Bearer "):
                name = cfg.principal(authorization[7:])
                if request.headers.get("origin"): check_origin(request)
            else:
                name = cfg.verify(request.cookies.get("ib_session",""))
                if request.method != "GET": check_origin(request,True)
            if not name: raise HTTPException(401,"Authentication required.")
            if not cfg.permits(name,permission): raise HTTPException(403,"Permission denied.")
            return name
        return principal

    @app.get("/health/live")
    def live(): return {"status":"live"}

    @app.get("/health/ready")
    def ready():
        with store.connection() as db: db.execute("SELECT 1").fetchone()
        return {"status":"ready"}

    @app.post("/api/session")
    def login(request: Request, response: Response, body: dict = Body(...)):
        check_origin(request,True)
        host = request.client.host if request.client else "unknown"
        bucket = hashlib.sha256(host.encode()).hexdigest()
        if not store.login_attempt(bucket):
            raise HTTPException(429,"Too many sign-in attempts. Try again later.")
        name = cfg.principal(body.get("token",""))
        if not name: raise HTTPException(401,"Invalid access key.")
        response.set_cookie("ib_session",cfg.sign(name),max_age=3600,httponly=True,
                            secure=cfg.secure_cookie,samesite="strict",path="/")
        with store.connection(True) as db: store.audit(db,name,"session.created",name)
        return {"principal":name,"role":cfg.keys[name]["role"]}

    @app.delete("/api/session")
    def logout(response: Response, actor=Depends(require("read"))):
        response.delete_cookie("ib_session",path="/",secure=cfg.secure_cookie,httponly=True,samesite="strict")
        return {"ok":True}

    @app.get("/api/me")
    def me(actor=Depends(require("read"))):
        return {"principal":actor,"role":cfg.keys[actor]["role"]}

    @app.get("/api/catalog")
    def get_catalog(country: str = "", actor=Depends(require("read"))):
        return catalog.catalog(country.upper())

    @app.get("/api/specs")
    def specs(actor=Depends(require("read"))): return store.list_specs()

    @app.post("/api/specs",status_code=201)
    def create_spec(body: dict = Body(...), actor=Depends(require("write"))):
        name = str(body.get("name","")).strip()
        if not name or len(name)>200: raise ValueError("Provide a specification name of at most 200 characters.")
        rules = studio.check_rules(body.get("rules"))
        cases = body.get("cases")
        if not isinstance(cases,list) or not 2 <= len(cases) <= 100:
            raise ValueError("Provide 2–100 positive and negative scenarios.")
        if not all(isinstance(c,dict) and isinstance(c.get("name"),str)
                   and isinstance(c.get("xml"),str) and isinstance(c.get("expected_pass"),bool) for c in cases):
            raise ValueError("Invalid scenario structure.")
        if not any(c["expected_pass"] for c in cases) or all(c["expected_pass"] for c in cases):
            raise ValueError("Include positive and negative scenarios.")
        xsd = body.get("xsd","")
        if not isinstance(xsd,str): raise ValueError("XSD must be text.")
        profile = body.get("profile","custom")
        if profile not in ("custom","peppol-bis-3"): raise ValueError("Unsupported profile.")
        if profile == "peppol-bis-3":
            from .peppol import configured_validator
            configured_validator()
        source_mapping = transformer.check_mapping(body.get("source_mapping",[]))
        document = {"rules":rules,"cases":cases,"xsd":xsd,"profile":profile,"source_mapping":source_mapping,
                    "country":str(body.get("country",""))[:2].upper()}
        return {"id":store.create_spec(actor,name,document)}

    @app.get("/api/specs/{sid}")
    def get_spec(sid: str, actor=Depends(require("read"))): return store.spec(sid)

    @app.post("/api/specs/{sid}/test")
    def test(sid: str, actor=Depends(require("write"))):
        report = engine.scenario_suite(store.spec(sid)["document"])
        rid = store.save_test(actor,sid,report["passed"],report)
        return {"id":rid,**report}

    @app.get("/api/specs/{sid}/tests")
    def tests(sid: str, actor=Depends(require("read"))): return store.tests(sid)

    @app.post("/api/specs/{sid}/approve")
    def approve(sid: str, actor=Depends(require("approve"))):
        store.approve(actor,sid)
        return {"approved":True}

    @app.post("/api/specs/{sid}/transform")
    def transform(sid: str, body: dict = Body(...), actor=Depends(require("build"))):
        doc = store.spec(sid)["document"]
        xml = transformer.to_xml(body.get("source"),doc["source_mapping"])
        return {"xml":xml,"report":engine.validate_document(xml,doc)}

    @app.post("/api/builds",status_code=201)
    def build(body: dict = Body(...), actor=Depends(require("build"))):
        sid, xml, key = body.get("spec_id"),body.get("xml"),body.get("idempotency_key")
        if not isinstance(sid,str) or not isinstance(key,str) or not 8 <= len(key) <= 128:
            raise ValueError("Provide spec_id, XML and an idempotency key of 8–128 characters.")
        spec = store.spec(sid)
        if not spec["approved_by"]: raise ValueError("Approved specification required.")
        try:
            if "source" in body:
                if "xml" in body: raise ValueError("Provide source JSON or XML, not both.")
                xml = transformer.to_xml(body["source"],spec["document"]["source_mapping"])
            if not isinstance(xml,str): raise ValueError("Provide source JSON or XML.")
            artifacts, report = engine.build_artifacts(spec,xml)
        except ValueError as exc:
            ref = store.build_failed(actor,sid)
            return JSONResponse({"error":str(exc),"reference":ref},status_code=422)
        if not artifacts:
            ref = store.build_failed(actor,sid)
            return JSONResponse({"error":"XML validation failed.","reference":ref,"report":report},status_code=422)
        digest = hashlib.sha256(dump({"spec_id":sid,"xml":xml}).encode()).hexdigest()
        bid = store.save_build(actor,sid,key,digest,artifacts)
        return {"id":bid,"files":list(artifacts)}

    @app.get("/api/builds")
    def builds(actor=Depends(require("read"))): return store.builds()

    @app.get("/api/builds/{bid}/files/{name}")
    def artifact(bid: str, name: str, actor=Depends(require("read"))):
        if name not in ("invoice.xml","invoice.pdf","validation.json","specification.pdf"):
            raise HTTPException(404)
        mime,data = store.artifact(bid,name)
        return Response(data,media_type=mime,headers={"Content-Disposition":f'attachment; filename="{name}"'})

    @app.post("/api/models")
    def train(body: dict = Body(...), actor=Depends(require("model"))):
        model = engine.train_model(body.get("observations"))
        return {"id":store.save_model(actor,model),"model":model}

    @app.get("/api/models")
    def models(actor=Depends(require("read"))): return store.models()

    @app.post("/api/models/{mid}/score")
    def score(mid: str, body: dict = Body(...), actor=Depends(require("read"))):
        model = next((m["document"] for m in store.models() if m["id"] == mid),None)
        if not model: raise KeyError("Model not found.")
        return engine.score_model(model,body.get("amount"),body.get("currency"))

    @app.get("/api/alerts")
    def alerts(actor=Depends(require("audit"))):
        with store.connection() as db:
            return [dict(r) for r in db.execute(
                "SELECT id,reference,event,created,attempts,next_attempt,delivered,last_error FROM outbox ORDER BY created DESC LIMIT 200")]

    @app.get("/api/audit")
    def audit(actor=Depends(require("audit"))): return store.audit_log()

    # Read-only studio endpoints let operators import requirements into the release editor.
    @app.get("/api/studio/example")
    def example(actor=Depends(require("read"))): return studio.example()

    @app.get("/api/examples/release")
    def release_example(actor=Depends(require("read"))):
        xml = (ROOT/"examples/ubl-invoice.xml").read_text()
        rules = studio.read_requirements("csv",(ROOT/"examples/ubl-requirements.csv").read_text())["rules"]
        return {"name":"Example UBL source","rules":rules,"xml":xml,
                "source":json.loads((ROOT/"examples/source-data.json").read_text()),
                "source_mapping":json.loads((ROOT/"examples/source-mapping.json").read_text()),"cases":[
            {"name":"Valid UBL sample","xml":xml,"expected_pass":True},
            {"name":"Missing fields","xml":"<Invoice/>","expected_pass":False}]}

    @app.post("/api/studio/requirements")
    def requirements(body: dict = Body(...), actor=Depends(require("write"))):
        return studio.read_requirements(body["kind"],body["content"])

    @app.get("/")
    def index():
        html = (ROOT/"web/index.html").read_text()
        html = html.replace('<script src="/app.js" defer></script>',
                            '<script src="/production.js" defer></script><script src="/app.js" defer></script>')
        html = html.replace('<nav aria-label="Main navigation">','<nav aria-label="Main navigation"><button class="nav" data-view="operations"><span data-icon="layers"></span>Release console</button>')
        html = re.sub(r'<nav aria-label="Main navigation">.*?</nav>',
            '<nav aria-label="Main navigation"><button class="nav active" data-view="operations"><span data-icon="layers"></span>Release console</button></nav>',
            html, flags=re.S)
        html = html.replace('<script src="/studio.js" defer></script>', '')
        html = html.replace('Local environment', 'Production service')
        html = html.replace('Local workspace', 'Release workspace').replace('SQLite storage', 'Authenticated access')
        return HTMLResponse(html)

    @app.get("/{asset}")
    def asset(asset: str):
        allowed = {"app.js","studio.js","production.js","styles.css"}
        if asset not in allowed: raise HTTPException(404)
        return FileResponse(ROOT/"web"/asset)
    return app
