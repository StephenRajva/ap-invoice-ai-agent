"""The AP agent: one invoice in, a decision and a full audit trail out.

Steps (each logged): extract -> vendor checks -> PO / GRN three-way match -> GST checks -> arithmetic -> duplicate
-> decide -> post to ERP or route to the exception queue with a drafted vendor query."""
import json
from datetime import datetime

from . import checks, extract as ex
from .checks import SEVERITY

QUERY_TEMPLATES = {
    "PRICE_VARIANCE": "the unit price differs from our purchase order",
    "QTY_EXCEEDS_GRN": "the invoiced quantity is more than we have received",
    "TAX_TYPE_MISMATCH": "the GST type does not match the place of supply",
    "TAX_AMOUNT_MISMATCH": "the GST amount does not match the rate and taxable value",
    "INVALID_GSTIN": "the GSTIN on the invoice does not match our records",
    "NO_PO": "there is no valid purchase order reference",
    "ARITHMETIC_ERROR": "the totals do not add up",
    "ITEM_NOT_ON_PO": "an item is not on the purchase order",
}


class APAgent:
    def __init__(self, data, erp):
        self.d, self.erp, self.seen, self.trail = data, erp, [], []

    def _log(self, step, detail):
        self.trail.append({"ts": datetime(2026, 12, 23, 10, 0).isoformat(), "step": step, "detail": detail})

    def process(self, text):
        self.trail = []
        f, source, problems = ex.extract(text)
        self._log("extract", {"source": source, "invoice_no": f.get("invoice_no"), "grounding_problems": problems})
        exceptions = []
        if problems:
            exceptions.append(("EXTRACTION_REVIEW", "; ".join(problems)))
        v, e = checks.vendor_checks(f, self.d["vendors"]); exceptions += e
        self._log("vendor_checks", [c for c, _ in e] or "ok")
        e = checks.po_checks(f, v, self.d["pos"], self.d["po_lines"], self.d["grns"]); exceptions += e
        self._log("three_way_match", [c for c, _ in e] or "ok")
        e = checks.tax_checks(f, v); exceptions += e
        self._log("gst_checks", [c for c, _ in e] or "ok")
        e = checks.arithmetic_checks(f); exceptions += e
        self._log("arithmetic", [c for c, _ in e] or "ok")
        e = checks.duplicate_check(f, v, self.seen); exceptions += e
        self._log("duplicate_check", [c for c, _ in e] or "ok")
        if v is not None:
            self.seen.append({"vendor_id": v["vendor_id"], "norm_no": checks.norm_invoice_no(f.get("invoice_no")), "total": f.get("total", 0),
                              "date": f.get("invoice_date"), "invoice_no": f.get("invoice_no")})
        codes = sorted({c for c, _ in exceptions})
        if not codes:
            decision = "post"
            eid = self.erp.post(f, v)
            self._log("post", {"journal_entry": eid})
        else:
            decision = "block_payment" if any(SEVERITY.get(c) == "block" for c in codes) else "hold"
            self._log("route", {"queue": "AP exceptions", "decision": decision})
        self.erp.record(f, v, "posted" if decision == "post" else decision, codes, int(v["payment_terms_days"]) if v is not None else 30)
        return {"invoice_no": f.get("invoice_no"), "vendor": v["name"] if v is not None else f.get("vendor_name"), "total": f.get("total"),
                "decision": decision, "codes": codes, "reasons": [r for _, r in exceptions],
                "vendor_query": self.vendor_query(f, v, exceptions) if decision == "hold" else None, "audit_trail": json.dumps(self.trail)}

    @staticmethod
    def vendor_query(f, v, exceptions):
        asks = sorted({QUERY_TEMPLATES[c] for c, _ in exceptions if c in QUERY_TEMPLATES})
        if not asks:
            return None
        name = v["name"] if v is not None else f.get("vendor_name")
        return (f"Dear {name} team, we are unable to process invoice {f.get('invoice_no')} dated {f.get('invoice_date')} because "
                + "; ".join(asks) + ". Details: " + " | ".join(r for c, r in exceptions if c in QUERY_TEMPLATES)
                + ". Please share a corrected invoice or credit note. Regards, Accounts Payable.")
