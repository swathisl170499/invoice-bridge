"""Run operator-provisioned, pinned Peppol validation artifacts offline."""
import hashlib
import json
import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET
from .studio import safe_xml


class PeppolValidator:
    def __init__(self, root, manifest_sha):
        self.root = Path(root).resolve()
        manifest_path = self.root / "manifest.json"
        raw = manifest_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest_sha:
            raise ValueError("Peppol artifact manifest checksum mismatch.")
        self.manifest = json.loads(raw)
        self.files = set()
        for name, digest in self.manifest["sha256"].items():
            path = (self.root/name).resolve()
            if not path.is_relative_to(self.root) or not path.is_file():
                raise ValueError("Invalid Peppol artifact path.")
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("Peppol artifact checksum mismatch: "+name)
            self.files.add(path)
        self.jar = self.file(self.manifest["saxon_jar"])
        self.xsd = self.file(self.manifest["ubl_xsd"])
        self.stylesheets = [self.file(p) for p in self.manifest["stylesheets"]]
        if len(self.stylesheets) < 2:
            raise ValueError("Provide EN 16931 and Peppol rule stylesheets.")
        self.release = self.manifest["release"]

    def file(self, name):
        path = (self.root/name).resolve()
        if path not in self.files: raise ValueError("Unpinned Peppol artifact.")
        return path

    def validate(self, xml):
        from lxml import etree
        safe_xml(xml)
        allowed = self.files
        class LocalResolver(etree.Resolver):
            def resolve(self, url, public_id, context):
                from urllib.parse import urlparse, unquote
                parsed = urlparse(url)
                if parsed.scheme not in ("","file") or parsed.netloc:
                    raise ValueError("Remote schema references are disabled.")
                path = Path(unquote(parsed.path)).resolve()
                if path not in allowed:
                    raise ValueError("Unpinned schema dependency.")
                return self.resolve_filename(str(path),context)
        parser = etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False)
        parser.resolvers.add(LocalResolver())
        try:
            schema = etree.XMLSchema(etree.parse(str(self.xsd),parser))
            document = etree.fromstring(xml.encode(),etree.XMLParser(resolve_entities=False,no_network=True))
            if not schema.validate(document):
                return {"passed":False,"release":self.release,"findings":[{"stage":"XSD","severity":"fatal",
                        "message":str(schema.error_log.last_error)[:1000]}]}
        except (etree.XMLSchemaParseError,etree.XMLSyntaxError) as exc:
            raise ValueError("Unable to load pinned UBL schema.") from exc
        findings = []
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/"invoice.xml"
            source.write_text(xml,encoding="utf-8")
            for i,stylesheet in enumerate(self.stylesheets):
                output = Path(temp)/f"report-{i}.xml"
                try:
                    subprocess.run(["java","-jar",str(self.jar),"-dtd:off","-ext:off",
                                    "-s:"+str(source),"-xsl:"+str(stylesheet),"-o:"+str(output)],
                                   check=True,timeout=60,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                except (subprocess.SubprocessError,OSError) as exc:
                    raise ValueError("Peppol rule engine failed or timed out.") from exc
                if not output.exists() or output.stat().st_size > 20_000_000:
                    raise ValueError("Invalid Schematron report.")
                root = safe_xml(output.read_bytes())
                ns = {"svrl":"http://purl.oclc.org/dsdl/svrl"}
                for assertion in root.findall(".//svrl:failed-assert",ns):
                    flag = (assertion.get("flag") or assertion.get("role") or "fatal").lower()
                    findings.append({"stage":"Schematron","id":assertion.get("id",""),
                        "severity":"warning" if flag in ("warning","warn","info") else "fatal",
                        "message":" ".join(assertion.itertext()).strip()[:1000]})
                if root.tag != "{http://purl.oclc.org/dsdl/svrl}schematron-output":
                    raise ValueError("Rule engine did not produce SVRL.")
        return {"passed":not any(f["severity"]=="fatal" for f in findings),
                "release":self.release,"findings":findings}


@lru_cache(maxsize=1)
def configured_validator():
    root = os.getenv("PEPPOL_BUNDLE_DIR")
    checksum = os.getenv("PEPPOL_MANIFEST_SHA256")
    if not root or not checksum:
        raise ValueError("Peppol validation artifacts are not configured.")
    return PeppolValidator(root,checksum)
