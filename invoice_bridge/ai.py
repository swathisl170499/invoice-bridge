"""Optional opt-in model-assisted mapping. Only field names are sent."""
import json
import os
import urllib.request
from urllib.parse import urlparse
from .mapping import FIELDS, suggest


def ai_available():
    return bool(os.getenv("INVOICE_AI_URL") and os.getenv("INVOICE_AI_MODEL"))


def suggest_with_ai(keys):
    if not ai_available():
        raise ValueError("Configure INVOICE_AI_URL and INVOICE_AI_MODEL to enable AI suggestions.")
    url = os.environ["INVOICE_AI_URL"].rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("AI endpoint must use HTTPS or local HTTP.")
    prompt = ("Map target fields to source field names. Return only a JSON object with target keys "
              "and values copied exactly from source fields, or empty strings when uncertain. "
              f"Targets: {json.dumps(FIELDS)}. Source fields: {json.dumps(keys)}")
    body = json.dumps({"model": os.environ["INVOICE_AI_MODEL"],
                       "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
    headers = {"Content-Type": "application/json"}
    if os.getenv("INVOICE_AI_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["INVOICE_AI_KEY"]
    req = urllib.request.Request(url + "/chat/completions", body, headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.loads(response.read(1_000_000))
        result = json.loads(data["choices"][0]["message"]["content"])
        if not isinstance(result, dict):
            raise ValueError
    except Exception as exc:
        raise ValueError("AI provider could not return a valid mapping. Use local suggestions or check configuration.") from exc
    return {field: result.get(field, "") if result.get(field) in keys else "" for field in FIELDS}
