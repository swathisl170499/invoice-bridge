"""Curated Peppol UBL references. Source-system paths are organization-specific."""
BASE = "https://docs.peppol.eu/poacc/billing/3.0"
TREE = BASE + "/syntax/ubl-invoice/tree/"
NAMESPACES = {
    "ubl":"urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cbc":"urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac":"urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
}
# Business terms and syntax paths from the official UBL Invoice syntax tree.
TERMS = [
    ("BT-1","Invoice number","/ubl:Invoice/cbc:ID","string"),
    ("BT-2","Issue date","/ubl:Invoice/cbc:IssueDate","date"),
    ("BT-3","Invoice type code","/ubl:Invoice/cbc:InvoiceTypeCode","string"),
    ("BT-5","Invoice currency code","/ubl:Invoice/cbc:DocumentCurrencyCode","currency"),
    ("BT-9","Payment due date","/ubl:Invoice/cbc:DueDate","date"),
    ("BT-10","Buyer reference","/ubl:Invoice/cbc:BuyerReference","string"),
    ("BT-27","Seller name","/ubl:Invoice/cac:AccountingSupplierParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName","string"),
    ("BT-31","Seller VAT identifier","/ubl:Invoice/cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID","string"),
    ("BT-40","Seller country code","/ubl:Invoice/cac:AccountingSupplierParty/cac:Party/cac:PostalAddress/cac:Country/cbc:IdentificationCode","string"),
    ("BT-44","Buyer name","/ubl:Invoice/cac:AccountingCustomerParty/cac:Party/cac:PartyLegalEntity/cbc:RegistrationName","string"),
    ("BT-48","Buyer VAT identifier","/ubl:Invoice/cac:AccountingCustomerParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID","string"),
    ("BT-55","Buyer country code","/ubl:Invoice/cac:AccountingCustomerParty/cac:Party/cac:PostalAddress/cac:Country/cbc:IdentificationCode","string"),
    ("BT-112","Invoice total including VAT","/ubl:Invoice/cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount","decimal"),
    ("BT-115","Amount due","/ubl:Invoice/cac:LegalMonetaryTotal/cbc:PayableAmount","decimal"),
    ("BT-129","Invoiced quantity","/ubl:Invoice/cac:InvoiceLine/cbc:InvoicedQuantity","decimal"),
    ("BT-131","Invoice line net amount","/ubl:Invoice/cac:InvoiceLine/cbc:LineExtensionAmount","decimal"),
]
COUNTRY_RULES = {
    "DE":[("DE-R-015","Buyer reference when both parties are in Germany")],
    "SE":[("SE-R-001","Swedish VAT identifier length when applicable")],
    "NO":[("NO-R-001","Norwegian VAT identifier format when applicable")],
}

def catalog(country=None):
    return {"terms":[{"id":i,"field":n,"path":p,"type":t,"source":TREE} for i,n,p,t in TERMS],
            "country":country or "", "country_rules":[
                {"id":i,"description":n,"source":BASE + "/rules/ubl-peppol/" + i + "/"}
                for i,n in COUNTRY_RULES.get(country or "",[])],
            "national_rules":BASE + "/national-rules/", "namespaces":NAMESPACES,
            "release":"Curated references; verify against the release used by your access point."}
