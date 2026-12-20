"""Portable invoice exports. UBL is a basic document, not a certified profile."""
from xml.etree import ElementTree as ET
from .mapping import validate, decimal_value, money


def require_valid(invoice):
    errors, totals = validate(invoice)
    if errors:
        raise ValueError("Cannot export invalid invoice: " + "; ".join(errors))
    return totals


def pdf(invoice):
    totals = require_valid(invoice)
    currency = invoice["currency"]
    text = ["INVOICE", invoice["invoice_number"],
            f"Issued: {invoice['issue_date']}    Due: {invoice.get('due_date') or '-'}",
            "", f"Seller: {invoice['seller']['name']}",
            f"Seller tax ID: {invoice['seller'].get('tax_id', '-')}",
            f"Buyer: {invoice['buyer']['name']}",
            f"Buyer tax ID: {invoice['buyer'].get('tax_id', '-')}", "", "LINE ITEMS", ""]
    for i, line in enumerate(invoice["lines"], 1):
        desc = str(line["description"])
        # Wrap long descriptions to keep text within the page.
        import textwrap
        text.extend(textwrap.wrap(f"{i}. {desc}", 78) or [""])
        qty = decimal_value(line["quantity"], "quantity")
        price = decimal_value(line["unit_price"], "unit_price")
        rate = decimal_value(line.get("tax_rate"), "tax_rate", 0)
        text.append(f"    {qty} x {price} {currency}   Tax {rate}%   Net {money(qty * price)}")
    text.extend(["", f"Net: {totals['net']} {currency}", f"Tax: {totals['tax']} {currency}",
                 f"TOTAL: {totals['gross']} {currency}"])
    return text_pdf(text)


def text_pdf(text):
    """Render plain text lines to a portable, paginated PDF."""
    import textwrap
    text = [part for line in text for part in (textwrap.wrap(str(line), 82) or [""])]
    pages = [text[i:i+48] for i in range(0, len(text), 48)]
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    page_ids = []
    for page in pages:
        page_id = len(objects) + 1
        page_ids.append(page_id)
        stream_id = page_id + 1
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {stream_id} 0 R >>".encode())
        commands = ["BT /F1 11 Tf 15 TL 40 750 Td"]
        for line in page:
            safe = str(line).encode("latin-1", "replace").decode("latin-1")
            safe = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", " ").replace("\n", " ")
            commands.append(f"({safe}) Tj T*")
        commands.append("ET")
        stream = "\n".join(commands).encode("latin-1")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode()
    result = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        result.extend(f"{offset:010} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return bytes(result)


def ubl(invoice):
    totals = require_valid(invoice)
    ns = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
    cbc = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
    cac = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
    ET.register_namespace("", ns)
    ET.register_namespace("cbc", cbc)
    ET.register_namespace("cac", cac)
    root = ET.Element(f"{{{ns}}}Invoice")
    def basic(parent, tag, value, **attrs):
        el = ET.SubElement(parent, f"{{{cbc}}}{tag}", attrs)
        el.text = str(value)
        return el
    def aggregate(parent, tag):
        return ET.SubElement(parent, f"{{{cac}}}{tag}")
    basic(root, "ID", invoice["invoice_number"])
    basic(root, "IssueDate", invoice["issue_date"])
    if invoice.get("due_date"):
        basic(root, "DueDate", invoice["due_date"])
    basic(root, "InvoiceTypeCode", "380")
    currency = invoice["currency"]
    basic(root, "DocumentCurrencyCode", currency)
    for key, tag in (("seller", "AccountingSupplierParty"), ("buyer", "AccountingCustomerParty")):
        party = aggregate(aggregate(root, tag), "Party")
        basic(aggregate(party, "PartyName"), "Name", invoice[key]["name"])
        if invoice[key].get("tax_id"):
            basic(aggregate(party, "PartyTaxScheme"), "CompanyID", invoice[key]["tax_id"])
    basic(aggregate(root, "TaxTotal"), "TaxAmount", totals["tax"], currencyID=currency)
    monetary = aggregate(root, "LegalMonetaryTotal")
    for tag, key in (("LineExtensionAmount", "net"), ("TaxExclusiveAmount", "net"),
                     ("TaxInclusiveAmount", "gross"), ("PayableAmount", "gross")):
        basic(monetary, tag, totals[key], currencyID=currency)
    for i, line in enumerate(invoice["lines"], 1):
        el = aggregate(root, "InvoiceLine")
        basic(el, "ID", i)
        basic(el, "InvoicedQuantity", line["quantity"])
        net = money(decimal_value(line["quantity"], "quantity") * decimal_value(line["unit_price"], "unit_price"))
        basic(el, "LineExtensionAmount", net, currencyID=currency)
        basic(aggregate(el, "Item"), "Name", line["description"])
        basic(aggregate(el, "Price"), "PriceAmount", line["unit_price"], currencyID=currency)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
