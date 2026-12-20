"""Pure transformations shared by HTTP and batch ingestion."""
import csv
import io
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

FIELDS = ("invoice_number", "issue_date", "due_date", "currency", "seller.name",
          "seller.tax_id", "buyer.name", "buyer.tax_id", "lines")
LINE_FIELDS = ("description", "quantity", "unit_price", "tax_rate")
ALIASES = {
    "invoice_number": ["invoice_number", "invoice_no", "invoice_id", "inv_no", "number"],
    "issue_date": ["issue_date", "invoice_date", "date", "issued"],
    "due_date": ["due_date", "payment_due"],
    "currency": ["currency", "currency_code", "ccy"],
    "seller.name": ["seller_name", "supplier_name", "vendor_name", "seller.name"],
    "seller.tax_id": ["seller_tax_id", "supplier_gstin", "seller_gstin", "vendor_tax_id"],
    "buyer.name": ["buyer_name", "customer_name", "client_name", "buyer.name"],
    "buyer.tax_id": ["buyer_tax_id", "customer_gstin", "buyer_gstin"],
    "lines": ["lines", "items", "line_items"],
}
LINE_ALIASES = {
    "description": ["description", "item_description", "product", "item"],
    "quantity": ["quantity", "qty"],
    "unit_price": ["unit_price", "price", "rate"],
    "tax_rate": ["tax_rate", "gst_rate", "vat_rate"],
}


def read_document(content, kind):
    if kind == "csv":
        rows = list(csv.DictReader(io.StringIO(content.lstrip("\ufeff"))))
    elif kind == "json":
        rows = json.loads(content)
        if isinstance(rows, dict):
            rows = rows.get("records", [rows])
    else:
        raise ValueError("Only CSV and JSON documents are supported.")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ValueError("Document must contain one or more object records.")
    if len(rows) > 10000:
        raise ValueError("Maximum 10,000 records per import.")
    return rows


def flatten_keys(record, prefix=""):
    keys = []
    for key, value in record.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        keys.append(path)
        if isinstance(value, dict):
            keys.extend(flatten_keys(value, path))
    return list(dict.fromkeys(keys))


def get_path(record, path):
    if not path:
        return None
    if path in record:
        return record[path]
    value = record
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def put_path(record, path, value):
    parts = path.split(".")
    for part in parts[:-1]:
        record = record.setdefault(part, {})
    record[parts[-1]] = value


def normalized(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def suggest(keys, aliases=ALIASES):
    result = {}
    for target, names in aliases.items():
        candidates = {normalized(n) for n in [target, *names]}
        matches = [k for k in keys if normalized(k) in candidates]
        result[target] = matches[0] if len(matches) == 1 else ""
    return result


def decimal_value(value, label, default=None):
    if value is None or value == "":
        if default is not None:
            return Decimal(str(default))
        raise ValueError(f"{label} is required")
    try:
        number = Decimal(str(value))
        if not number.is_finite() or abs(number) > Decimal("1000000000000"):
            raise InvalidOperation
        return number
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a finite number") from None


def money(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate(invoice):
    from datetime import date
    errors = []
    for field in ("invoice_number", "issue_date", "currency", "seller.name", "buyer.name"):
        value = get_path(invoice, field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} is required")
    for field in ("issue_date", "due_date"):
        value = invoice.get(field)
        if value:
            try:
                date.fromisoformat(str(value))
            except ValueError:
                errors.append(f"{field} must use YYYY-MM-DD")
    if invoice.get("currency") and not re.fullmatch(r"[A-Z]{3}", str(invoice["currency"])):
        errors.append("currency must be a three-letter uppercase code")
    lines = invoice.get("lines")
    if not isinstance(lines, list) or not lines:
        errors.append("At least one line item is required")
        return errors, {}
    totals = {"net": Decimal(0), "tax": Decimal(0), "gross": Decimal(0)}
    for i, line in enumerate(lines, 1):
        try:
            if not isinstance(line, dict) or not str(line.get("description") or "").strip():
                raise ValueError("description is required")
            qty = decimal_value(line.get("quantity"), "quantity")
            price = decimal_value(line.get("unit_price"), "unit_price")
            rate = decimal_value(line.get("tax_rate"), "tax_rate", 0)
            if qty <= 0 or price < 0 or not 0 <= rate <= 100:
                raise ValueError("quantity must be positive, price nonnegative and tax rate 0–100")
            net = money(qty * price)
            tax = money(net * rate / 100)
            totals["net"] += net
            totals["tax"] += tax
            totals["gross"] += net + tax
        except ValueError as exc:
            errors.append(f"Line {i}: {exc}")
    return errors, {k: str(money(v)) for k, v in totals.items()}


def transform(records, mapping, line_mapping=None):
    """Map nested invoices or flat CSV rows. Flat rows group by invoice number."""
    if not isinstance(mapping, dict) or any(k not in FIELDS for k in mapping):
        raise ValueError("Mapping contains unsupported target fields.")
    if any(not isinstance(v, str) for v in mapping.values()):
        raise ValueError("Mapping source paths must be strings.")
    line_mapping = line_mapping or {}
    if not isinstance(line_mapping, dict) or any(k not in LINE_FIELDS or not isinstance(v, str) for k,v in line_mapping.items()):
        raise ValueError("Invalid line mapping.")
    results, groups = [], {}
    for record in records:
        invoice = {}
        for target, source in mapping.items():
            if target != "lines" and source:
                value = get_path(record, source)
                if value is not None:
                    put_path(invoice, target, str(value).strip())
        nested = get_path(record, mapping.get("lines", ""))
        if isinstance(nested, list):
            invoice["lines"] = [({k: get_path(item, v) for k,v in line_mapping.items() if v}
                                 if line_mapping else item) for item in nested if isinstance(item, dict)]
            results.append(invoice)
        elif line_mapping:
            line = {k: get_path(record, v) for k,v in line_mapping.items() if v}
            number = invoice.get("invoice_number")
            if number and number in groups:
                existing = groups[number]
                if any(existing.get(k) != v for k,v in invoice.items()):
                    raise ValueError(f"Inconsistent header fields for invoice {number}")
                existing["lines"].append(line)
            else:
                invoice["lines"] = [line]
                results.append(invoice)
                if number:
                    groups[number] = invoice
        else:
            invoice["lines"] = []
            results.append(invoice)
    output = []
    for invoice in results:
        errors, totals = validate(invoice)
        output.append({"invoice": invoice, "errors": errors, "totals": totals})
    return output
