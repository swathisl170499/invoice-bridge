"""Extract a limited, reconciled UBL invoice for human-readable PDF rendering."""
from . import studio
from .mapping import validate, decimal_value, money

NS = {
    "ubl":"urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cbc":"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac":"urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}


def pdf_model(xml):
    """Return None for non-UBL documents. Reject unsupported UBL arithmetic."""
    root = studio.safe_xml(xml)
    if root.tag != "{"+NS["ubl"]+"}Invoice": return None
    def text(path, node=root):
        return (node.findtext(path, namespaces=NS) or "").strip()
    def amount(path, node=root):
        return decimal_value(text(path,node),path)
    if any(root.find("cac:"+tag,NS) is not None for tag in
           ("AllowanceCharge","PrepaidPayment")):
        raise ValueError("PDF rendering does not support allowances, charges or prepayments.")
    if text("cac:LegalMonetaryTotal/cbc:PayableRoundingAmount") not in ("","0","0.00"):
        raise ValueError("PDF rendering does not support payable rounding.")
    currency = text("cbc:DocumentCurrencyCode")
    invoice = {"invoice_number":text("cbc:ID"),"issue_date":text("cbc:IssueDate"),
               "due_date":text("cbc:DueDate"),"currency":currency,"lines":[]}
    for key,tag in (("seller","AccountingSupplierParty"),("buyer","AccountingCustomerParty")):
        base = f"cac:{tag}/cac:Party/"
        invoice[key] = {"name":text(base+"cac:PartyLegalEntity/cbc:RegistrationName")
                        or text(base+"cac:PartyName/cbc:Name"),
                        "tax_id":text(base+"cac:PartyTaxScheme/cbc:CompanyID")}
    for line in root.findall("cac:InvoiceLine",NS):
        if line.find("cac:AllowanceCharge",NS) is not None:
            raise ValueError("PDF rendering does not support line allowances or charges.")
        base_qty = text("cac:Price/cbc:BaseQuantity",line)
        if base_qty and decimal_value(base_qty,"BaseQuantity") != 1:
            raise ValueError("PDF rendering requires a price base quantity of one.")
        rate = text("cac:Item/cac:ClassifiedTaxCategory/cbc:Percent",line)
        if not rate: raise ValueError("PDF rendering requires a line tax percentage.")
        qty = amount("cbc:InvoicedQuantity",line)
        price = amount("cac:Price/cbc:PriceAmount",line)
        if money(qty*price) != amount("cbc:LineExtensionAmount",line):
            raise ValueError("Line extension does not reconcile for PDF rendering.")
        invoice["lines"].append({"description":text("cac:Item/cbc:Name",line),
                                 "quantity":str(qty),"unit_price":str(price),"tax_rate":rate})
    errors, totals = validate(invoice)
    if errors: raise ValueError("Cannot render UBL PDF: " + "; ".join(errors))
    for path,key in (("cac:LegalMonetaryTotal/cbc:LineExtensionAmount","net"),
                     ("cac:TaxTotal/cbc:TaxAmount","tax"),
                     ("cac:LegalMonetaryTotal/cbc:PayableAmount","gross")):
        if amount(path) != decimal_value(totals[key],key):
            raise ValueError("UBL totals do not reconcile for PDF rendering.")
    return invoice
