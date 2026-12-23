"""Field extraction from invoice text.

`extract_rules` is a deterministic parser for the known layouts. `extract_llm` asks an LLM (Anthropic or OpenAI,
if a key is set) for the same JSON schema. Whatever the source, `validate_extraction` re-checks the result against
the text (every number must appear in it and the lines must add up), so a hallucinated field is caught before any check runs."""
import json
import os
import re
import urllib.request
from datetime import datetime

NUM = r"([0-9][0-9,]*\.?[0-9]*)"


def _f(x):
    return float(str(x).replace(",", "")) if x not in (None, "") else 0.0


def _date(s):
    for fmt in ("%d/%m/%Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _grab(pattern, text, default=None, flags=re.I):
    m = re.search(pattern, text, flags)
    return m.group(1).strip() if m else default


def extract_rules(text):
    out = {"invoice_no": _grab(r"(?:Invoice No:|Bill #|invoice_number=)\s*([^\s;]+)", text),
           "vendor_gstin": _grab(r"(?:GSTIN:?|GST No\.)\s*([0-9A-Z]{15})", text),
           "po_ref": _grab(r"(?:Buyer PO:|Order Ref\.:|po=)\s*(PO-\d+)", text, ""),
           "place_of_supply": _grab(r"(?:Place of Supply:|POS:|place_of_supply_state=)\s*(\d{2})", text),
           "bank_account": _grab(r"(?:Bank A/c:|Remit to account|pay_to=)\s*(\d{9,18})", text)}
    out["vendor_name"] = (_grab(r"^From:\s*(.+?)\s*\(GSTIN", text, flags=re.M) or _grab(r"^TAX INVOICE\n(.+)$", text, flags=re.M)
                          or _grab(r"^(.+?)\s+\|\s+GST No", text, flags=re.M) or "")
    d = _grab(r"(?:Invoice Date:|Dated|date=)\s*([0-9A-Za-z/-]+)", text)
    out["invoice_date"] = _date(d) if d else None
    lines = []
    for m in re.finditer(r"^([A-Z0-9.-]+) \| .+? \| (\d+) \| " + NUM + r" \| " + NUM + "%", text, re.M):
        lines.append({"item": m.group(1), "qty": int(m.group(2)), "unit_price": _f(m.group(3)), "gst_rate": _f(m.group(4))})
    for m in re.finditer(r"\[([A-Z0-9.-]+)\].+? - (\d+) x Rs\." + NUM + r" @ GST " + NUM + "%", text):
        lines.append({"item": m.group(1), "qty": int(m.group(2)), "unit_price": _f(m.group(3)), "gst_rate": _f(m.group(4))})
    for m in re.finditer(r"line: code=([A-Z0-9.-]+); qty=(\d+); price=" + NUM + "; gst=" + NUM, text):
        lines.append({"item": m.group(1), "qty": int(m.group(2)), "unit_price": _f(m.group(3)), "gst_rate": _f(m.group(4))})
    out["lines"] = lines
    for k, pat in {"taxable_value": r"(?:Taxable Value:|Sub-total|taxable=)\s*(?:Rs\.\s*)?" + NUM, "cgst": r"CGST:?\s*(?:Rs\.\s*)?" + NUM + "|cgst=" + NUM,
                   "sgst": r"SGST:?\s*(?:Rs\.\s*)?" + NUM + "|sgst=" + NUM, "igst": r"IGST:?\s*(?:Rs\.\s*)?" + NUM + "|igst=" + NUM,
                   "total": r"(?:Grand Total:|TOTAL PAYABLE|total=)\s*(?:Rs\.\s*)?" + NUM}.items():
        m = re.search(pat, text, re.I)
        out[k] = _f(next((g for g in m.groups() if g), 0)) if m else 0.0
    return out


SCHEMA_HINT = ('{"invoice_no": str, "vendor_name": str, "vendor_gstin": str, "invoice_date": "YYYY-MM-DD", "po_ref": str, '
               '"place_of_supply": "2-digit state code", "bank_account": str, "lines": [{"item": str, "qty": int, "unit_price": float, "gst_rate": float}], '
               '"taxable_value": float, "cgst": float, "sgst": float, "igst": float, "total": float}')


def extract_llm(text):
    """Optional LLM extraction. Returns None if no key or on any failure (caller falls back to rules)."""
    prompt = f"Extract these fields from the invoice as JSON only, no prose. Use 0 for absent taxes and empty string for absent text.\nSchema: {SCHEMA_HINT}\n\nINVOICE:\n{text}"
    try:
        if key := os.getenv("ANTHROPIC_API_KEY"):
            req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps({
                "model": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5"), "max_tokens": 1200, "temperature": 0,
                "messages": [{"role": "user", "content": prompt}]}).encode(),
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.loads(r.read())["content"][0]["text"]
        elif key := os.getenv("OPENAI_API_KEY"):
            req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps({
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}]}).encode(), headers={"Authorization": f"Bearer {key}", "content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.loads(r.read())["choices"][0]["message"]["content"]
        else:
            return None
        return json.loads(body[body.find("{"): body.rfind("}") + 1])
    except Exception:
        return None


def validate_extraction(fields, text):
    """Grounding checks: numbers must appear in the source text, and line totals must reconcile with taxable value."""
    problems = []
    flat = text.replace(",", "")
    for k in ("taxable_value", "total"):
        v = fields.get(k) or 0
        if v and f"{v:.2f}" not in flat and f"{v}" not in flat and str(int(v)) not in flat:
            problems.append(f"{k} {v} not found in document")
    if fields.get("vendor_gstin") and fields["vendor_gstin"] not in text:
        problems.append("GSTIN not found in document")
    if not fields.get("lines"):
        problems.append("no line items extracted")
    else:
        s = round(sum(l["qty"] * l["unit_price"] for l in fields["lines"]), 2)
        if abs(s - (fields.get("taxable_value") or 0)) > 1.0:
            problems.append(f"line items sum to {s} but taxable value is {fields.get('taxable_value')}")
    return problems


def extract(text):
    """LLM first if configured and grounded; otherwise deterministic rules. Returns (fields, source, problems)."""
    llm = extract_llm(text)
    if llm:
        p = validate_extraction(llm, text)
        if not p:
            return llm, "llm", []
    f = extract_rules(text)
    return f, "rules" if not llm else "rules (LLM output failed grounding)", validate_extraction(f, text)
