"""Deterministic release gates and a robust, explainable anomaly model."""
import math
import statistics
from . import studio


def validate_document(xml, document):
    report = studio.validate_xml(xml,document["rules"],document.get("xsd"))
    profile = document.get("profile","custom")
    if profile == "peppol-bis-3":
        from .peppol import configured_validator
        external = configured_validator().validate(xml) if report["well_formed"] else {
            "passed":False,"findings":[],"release":"not run"}
        report["peppol"] = external
        report["passed"] = report["passed"] and external["passed"]
    return report


def scenario_suite(document):
    cases = document["cases"]
    if not isinstance(cases,list) or not 2 <= len(cases) <= 100:
        raise ValueError("Provide 2–100 scenarios, including positive and negative examples.")
    if not all(isinstance(c,dict) and isinstance(c.get("expected_pass"),bool)
               and isinstance(c.get("xml"),str) and isinstance(c.get("name"),str) for c in cases):
        raise ValueError("Each scenario needs name, XML and a boolean expected_pass.")
    if not any(c["expected_pass"] for c in cases) or all(c["expected_pass"] for c in cases):
        raise ValueError("Include both a passing and a failing scenario.")
    results = []
    for case in cases:
        report = validate_document(case["xml"],document)
        results.append({"name":case["name"][:200],"expected_pass":case["expected_pass"],
                        "actual_pass":report["passed"],"matched":report["passed"] == case["expected_pass"],
                        "report":report})
    return {"passed":all(r["matched"] for r in results),"scenarios":results}


def train_model(rows):
    """Train a median/MAD amount baseline for one currency. Last 20% is holdout."""
    if not isinstance(rows,list) or not 10 <= len(rows) <= 10000:
        raise ValueError("Provide 10–10,000 historical observations.")
    currencies = {r.get("currency") for r in rows if isinstance(r,dict)}
    if len(currencies) != 1 or not all(isinstance(c,str) and len(c)==3 and c.isalpha() and c.isupper() for c in currencies):
        raise ValueError("Train one model per three-letter currency.")
    try:
        amounts = [float(r["amount"]) for r in rows]
    except (KeyError,TypeError,ValueError):
        raise ValueError("Each observation needs a numeric amount.") from None
    if any(not math.isfinite(x) or x < 0 or x > 1e12 for x in amounts):
        raise ValueError("Amounts must be finite, nonnegative and at most 1e12.")
    split = len(amounts) - max(2,len(amounts)//5)
    train, holdout = amounts[:split], amounts[split:]
    median = statistics.median(train)
    mad = statistics.median(abs(x-median) for x in train)
    return {"algorithm":"median-mad-v1","currency":next(iter(currencies)),"median":median,"mad":mad,
            "training_count":len(train),"holdout_count":len(holdout),
            "holdout_mae":statistics.mean(abs(x-median) for x in holdout),
            "split":"Input order, last 20% holdout"}


def score_model(model, amount, currency):
    if currency != model["currency"]: raise ValueError("Currency differs from model currency.")
    try: amount = float(amount)
    except (ValueError,TypeError): raise ValueError("Amount must be numeric.") from None
    if not math.isfinite(amount) or not 0 <= amount <= 1e12: raise ValueError("Invalid amount.")
    scale = 1.4826 * model["mad"]
    score = abs(amount-model["median"]) / scale if scale else None
    return {"expected_amount":model["median"],"amount":amount,"currency":currency,
            "robust_z":round(score,3) if score is not None else None,
            "review":score > 3.5 if score is not None else amount != model["median"],
            "note":"Heuristic review signal only; never an approval decision."}


def build_artifacts(spec, xml):
    doc = spec["document"]
    report = validate_document(xml,doc)
    if not report["passed"]:
        return None, report
    import json
    manifest = {"spec_id":spec["id"],"name":spec["name"],"validation":report,
                "approved_by":spec["approved_by"],"external_delivery":"not sent"}
    artifacts = {
        "invoice.xml":("application/xml",xml.encode("utf-8")),
        "validation.json":("application/json",json.dumps(manifest,indent=2).encode()),
        "specification.pdf":("application/pdf",studio.specification_pdf(spec["name"],doc["rules"],report)),
    }
    from .ubl_reader import pdf_model
    from .exports import pdf
    invoice = pdf_model(xml)
    if invoice:
        artifacts["invoice.pdf"] = ("application/pdf",pdf(invoice))
    return artifacts, report
