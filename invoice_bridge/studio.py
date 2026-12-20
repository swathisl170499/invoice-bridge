"""Requirements ingestion, proposed business rules and XML validation."""
import io
import json
import posixpath
import re
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET
from .exports import text_pdf

TYPES = ("string", "date", "decimal", "integer", "boolean", "currency", "email", "gstin")
MAX_XML = 12 * 1024 * 1024
SHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def safe_xml(content):
    raw = content.encode("utf-8") if isinstance(content, str) else content
    if len(raw) > MAX_XML or b"\x00" in raw or re.search(br"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I):
        raise ValueError("XML exceeds limits or contains a prohibited DTD/entity declaration.")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML: {exc}") from exc


def xlsx_rows(raw):
    """Read the first worksheet of an XLSX without executing formulas or extracting files."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as book:
            entries = book.infolist()
            if len(entries) > 1000 or sum(e.file_size for e in entries) > MAX_XML:
                raise ValueError("Workbook exceeds the size limit.")
            def read(name):
                return safe_xml(book.read(name))
            workbook = read("xl/workbook.xml")
            sheet = workbook.find(f"{{{SHEET_NS}}}sheets/{{{SHEET_NS}}}sheet")
            if sheet is None:
                raise ValueError("Workbook has no worksheets.")
            rel_id = sheet.get(f"{{{REL_NS}}}id")
            rels = read("xl/_rels/workbook.xml.rels")
            target = next((r.get("Target") for r in rels if r.get("Id") == rel_id
                           and r.get("TargetMode") != "External"), None)
            if not target:
                raise ValueError("Worksheet relationship not found.")
            path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
            if not path.startswith("xl/worksheets/"):
                raise ValueError("Invalid worksheet location.")
            strings = []
            if "xl/sharedStrings.xml" in book.namelist():
                strings = ["".join(t.text or "" for t in si.iter(f"{{{SHEET_NS}}}t"))
                           for si in read("xl/sharedStrings.xml")]
            rows = []
            for row in read(path).iter(f"{{{SHEET_NS}}}row"):
                cells = {}
                for cell in row.findall(f"{{{SHEET_NS}}}c"):
                    ref = cell.get("r", "")
                    col = re.match(r"([A-Z]+)", ref)
                    if not col or len(col[1]) > 3:
                        continue
                    value = cell.findtext(f"{{{SHEET_NS}}}v", "")
                    if cell.get("t") == "s":
                        value = strings[int(value)] if value else ""
                    elif cell.get("t") == "inlineStr":
                        value = "".join(t.text or "" for t in cell.iter(f"{{{SHEET_NS}}}t"))
                    cells[col[1]] = value.strip()
                if any(cells.values()):
                    rows.append(cells)
                if len(rows) > 501:
                    raise ValueError("Maximum 500 requirement rows.")
            if not rows:
                raise ValueError("Worksheet is empty.")
            headers = rows[0]
            return [{headers[k]: v for k, v in row.items() if k in headers and headers[k]}
                    for row in rows[1:]], sheet.get("name", "Sheet 1")
    except (zipfile.BadZipFile, KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError(f"Cannot read XLSX workbook: {exc}") from exc


def normalize_header(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def proposed_rules(rows):
    if not isinstance(rows, list) or not 0 < len(rows) <= 500:
        raise ValueError("Provide 1–500 requirement rows.")
    rules, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Requirement rows must be objects.")
        row = {normalize_header(k): str(v or "").strip() for k,v in row.items()}
        path = row.get("pufpath") or row.get("xmlpath") or row.get("path")
        name = row.get("fieldname") or row.get("field")
        if not path and not name:
            continue
        if not path or not name:
            raise ValueError("Every row needs both PUF path and Field name.")
        if path in seen:
            raise ValueError(f"Duplicate PUF path: {path}")
        seen.add(path)
        if len(path) > 300 or len(name) > 150:
            raise ValueError("Path or field name exceeds the length limit.")
        label = normalize_header(name)
        inferred = ("date" if "date" in label else "currency" if "currency" in label
                    else "gstin" if "gstin" in label else "email" if "email" in label
                    else "decimal" if any(k in label for k in ("amount","price","quantity","taxrate","total"))
                    else "string")
        dtype = (row.get("datatype") or inferred).lower()
        if dtype not in TYPES:
            raise ValueError(f"Unsupported data type for {name}: {dtype}")
        req = row.get("required") or row.get("mandatory")
        if req and req.lower() not in ("yes","no","true","false","1","0","required","optional"):
            raise ValueError(f"Invalid required flag for {name}.")
        required = (req.lower() in ("yes","true","1","required")) if req else label in (
            "invoicenumber", "invoiceno", "invoicedate", "issuedate", "currency", "currencycode")
        rules.append({"path":path, "field":name, "type":dtype, "required":required,
                      "min":row.get("min",""), "max":row.get("max",""),
                      "allowed":row.get("allowedvalues",""),
                      "notes":row.get("notes") or "Proposed rule; confirm with source-system owner."})
    if not rules:
        raise ValueError("No requirements found.")
    return check_rules(rules)


def check_rules(rules):
    if not isinstance(rules, list) or not 0 < len(rules) <= 500:
        raise ValueError("Provide 1–500 rules.")
    seen = set()
    result = []
    for r in rules:
        if not isinstance(r, dict):
            raise ValueError("Invalid rule.")
        item = {k:str(r.get(k) or "").strip() for k in ("path","field","type","min","max","allowed","notes")}
        item["required"] = r.get("required") is True
        if not item["path"] or not item["field"] or item["type"] not in TYPES:
            raise ValueError("Each rule needs a path, field and supported type.")
        if len(item["path"]) > 300 or len(item["field"]) > 150 or len(item["notes"]) > 1000:
            raise ValueError("Rule exceeds length limits.")
        if item["path"] in seen:
            raise ValueError("Duplicate rule path: " + item["path"])
        seen.add(item["path"])
        for key in ("min","max"):
            if item[key]:
                try:
                    n = Decimal(item[key])
                    if not n.is_finite() or abs(n) > Decimal("1e18") or item["type"] not in ("decimal","integer"):
                        raise ValueError
                except (InvalidOperation, ValueError):
                    raise ValueError(f"{key} requires a finite numeric bound on a numeric field.") from None
        if item["min"] and item["max"] and Decimal(item["min"]) > Decimal(item["max"]):
            raise ValueError("Minimum must not exceed maximum.")
        result.append(item)
    return result


def select_values(root, path, namespaces):
    """Absolute element paths with optional namespace prefixes and final @attribute."""
    if not path.startswith("/") or "//" in path:
        raise ValueError("Use an absolute /Root/Element path.")
    parts = path.strip("/").split("/")
    attr = parts.pop()[1:] if parts[-1].startswith("@") else None
    if not parts or any(not re.fullmatch(r"[A-Za-z_][\w.-]*(?::[A-Za-z_][\w.-]*)?", p) for p in parts):
        raise ValueError("Unsupported path syntax. Use element names and optional @attribute.")
    def matches(tag, name):
        if ":" in name:
            prefix, local = name.split(":",1)
            if prefix not in namespaces:
                raise ValueError(f"Unknown XML prefix {prefix}.")
            return tag == "{" + namespaces[prefix] + "}" + local
        return tag.rsplit("}",1)[-1] == name
    nodes = [root] if matches(root.tag, parts[0]) else []
    for part in parts[1:]:
        nodes = [child for node in nodes for child in node if matches(child.tag, part)]
    if attr:
        return [v for node in nodes for k,v in node.attrib.items() if matches(k, attr)]
    return ["".join(n.itertext()).strip() for n in nodes]


def value_error(value, rule):
    kind = rule["type"]
    try:
        if kind == "date":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value): raise ValueError
            date.fromisoformat(value)
        elif kind in ("decimal","integer"):
            n = Decimal(value)
            if not n.is_finite() or abs(n) > Decimal("1e18"): raise ValueError
            if kind == "integer" and n != n.to_integral_value(): raise ValueError
            if rule["min"] and n < Decimal(rule["min"]): return "Below minimum."
            if rule["max"] and n > Decimal(rule["max"]): return "Above maximum."
        elif kind == "boolean" and value.lower() not in ("true","false","0","1"): raise ValueError
        elif kind == "currency" and not re.fullmatch("[A-Z]{3}", value): raise ValueError
        elif kind == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value): raise ValueError
        elif kind == "gstin" and not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]", value): raise ValueError
    except (ValueError, InvalidOperation):
        return f"Invalid {kind} format."
    allowed = [v.strip() for v in rule["allowed"].split("|") if v.strip()]
    if allowed and value not in allowed:
        return "Value is outside the allowed list."
    return None


def validate_xml(xml, rules, xsd=None):
    rules = check_rules(rules)
    try:
        root = safe_xml(xml)
    except ValueError as exc:
        return {"well_formed":False,"checks":[],"schema":{"status":"not run","detail":"XML parsing failed."},
                "passed":False,"error":str(exc)}
    raw = xml.encode() if isinstance(xml,str) else xml
    from .catalog import NAMESPACES
    namespaces = dict(NAMESPACES)
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(raw), events=("start-ns",)):
        if prefix:
            namespaces[prefix] = uri
    checks = []
    for rule in rules:
        issues = []
        try:
            values = select_values(root, rule["path"], namespaces)
            if rule["required"] and (not values or any(not v.strip() for v in values)):
                issues.append("Required value is missing or empty.")
            for value in values:
                if value:
                    error = value_error(value.strip(), rule)
                    if error and error not in issues: issues.append(error)
            count = len(values)
        except ValueError as exc:
            issues.append(str(exc))
            count = 0
        checks.append({"field":rule["field"],"path":rule["path"],"count":count,
                       "status":"fail" if issues else "pass" if count else "optional absent",
                       "issues":issues})
    schema = {"status":"not run", "detail":"No XSD supplied."}
    if xsd:
        safe_xml(xsd)
        try:
            from lxml import etree
        except ImportError:
            raise ValueError("XSD validation requires the optional lxml package.") from None
        schema_root = safe_xml(xsd)
        forbidden = {"include","import","redefine","override"}
        if any(el.tag.rsplit("}",1)[-1] in forbidden for el in schema_root.iter()):
            raise ValueError("XSD imports/includes are disabled. Supply a standalone schema.")
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        try:
            validator = etree.XMLSchema(etree.fromstring(xsd.encode(), parser))
            valid = validator.validate(etree.fromstring(raw, parser))
            schema = {"status":"pass" if valid else "fail",
                      "detail":"Standalone XSD validation passed." if valid else str(validator.error_log.last_error)}
        except (etree.XMLSyntaxError, etree.XMLSchemaParseError) as exc:
            raise ValueError(f"Invalid XSD: {exc}") from exc
    return {"well_formed":True,"checks":checks,"schema":schema,
            "passed":all(c["status"] != "fail" for c in checks) and schema["status"] != "fail"}


def specification_pdf(name, rules, report=None):
    rules = check_rules(rules)
    lines = ["INVOICE BRIDGE | SOURCE SYSTEM VALIDATION SPECIFICATION", "",
             "Specification: " + str(name)[:200], "Status: Draft for business and source-system review",
             "Scope: Proposed field-level validation rules", "",
             "1. Validation approach",
             "Validate XML well-formedness, then resolve each PUF path and check field rules.",
             "Apply the agreed XSD and business rules before regulatory submission.",
             "Unspecified business constraints require source-system owner approval.", "",
             "2. Field validation matrix"]
    for i,r in enumerate(rules,1):
        lines.extend(["", f"{i}. {r['field']}", "PUF path: " + r["path"],
                      f"Type: {r['type']} | Required: {'Yes' if r['required'] else 'No'}",
                      f"Min: {r['min'] or '-'} | Max: {r['max'] or '-'} | Allowed: {r['allowed'] or '-'}",
                      "Rule notes: " + (r["notes"] or "None")])
    lines.extend(["", "3. XML validation evidence"])
    if report:
        lines.extend(["XML well-formedness: " + ("PASS" if report["well_formed"] else "FAIL"), "Overall: " + ("PASS" if report["passed"] else "FAIL"),
                      "XSD: " + report["schema"]["status"] + " - " + report["schema"]["detail"]])
        if report.get("error"): lines.append(report["error"])
        if report.get("peppol"):
            p = report["peppol"]
            lines.append("Peppol: " + ("PASS" if p["passed"] else "FAIL") + " | Release: " + p["release"])
            for finding in p["findings"]:
                lines.append(f"{finding.get('id','')} {finding['severity']}: {finding['message']}")
        for check in report["checks"]:
            lines.append(f"{check['field']} | {check['status']} | Matches: {check['count']} | " + "; ".join(check["issues"]))
    else:
        lines.append("No sample XML validated for this specification.")
    lines.extend(["", "4. Review and handoff",
                  "Business owner: ____________________  Date: __________",
                  "Source-system owner: _______________  Date: __________",
                  "Share the approved specification with the source-system team for implementation."])
    return text_pdf(lines)


def read_requirements(kind, content):
    import base64
    import csv
    if kind == "xlsx":
        try:
            raw = base64.b64decode(content, validate=True)
        except ValueError:
            raise ValueError("Invalid workbook encoding.") from None
        rows, sheet = xlsx_rows(raw)
    elif kind == "csv":
        rows = list(csv.DictReader(io.StringIO(content.lstrip("\ufeff"))))
        sheet = "CSV"
    else:
        raise ValueError("Use an XLSX or CSV requirements file.")
    return {"rules": proposed_rules(rows), "sheet": sheet}


def example():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "examples"
    return {**read_requirements("csv", (root / "requirements.csv").read_text()),
            "xml": (root / "source-invoice.xml").read_text(), "name": "Example source system"}
