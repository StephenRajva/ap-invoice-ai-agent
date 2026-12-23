"""Validation rules. Each returns exception codes with a human-readable reason. Money decisions are made here,
deterministically; no LLM can approve or post an invoice."""
import re

from .gst import VALID_RATES, expected_tax, validate_gstin

PRICE_TOL = 0.02     # 2% price tolerance vs PO
AMT_TOL = 1.0        # Rs 1 rounding tolerance

SEVERITY = {"DUPLICATE": "block", "BANK_CHANGED": "block", "INVALID_GSTIN": "hold", "UNKNOWN_VENDOR": "hold", "NO_PO": "hold",
            "PO_VENDOR_MISMATCH": "hold", "PRICE_VARIANCE": "hold", "QTY_EXCEEDS_GRN": "hold", "ITEM_NOT_ON_PO": "hold",
            "TAX_TYPE_MISMATCH": "hold", "TAX_AMOUNT_MISMATCH": "hold", "INVALID_GST_RATE": "hold", "ARITHMETIC_ERROR": "hold"}


def norm_invoice_no(s):
    return re.sub(r"[^0-9A-Z]", "", (s or "").upper())


def find_vendor(f, vendors):
    v = vendors[vendors["gstin"] == f.get("vendor_gstin")]
    if len(v):
        return v.iloc[0], None
    name = (f.get("vendor_name") or "").lower()
    v = vendors[vendors["name"].str.lower() == name]
    return (v.iloc[0], "matched by name, GSTIN differs from master") if len(v) else (None, None)


def vendor_checks(f, vendors):
    ex = []
    ok, why = validate_gstin(f.get("vendor_gstin"))
    v, note = find_vendor(f, vendors)
    if not ok:
        ex.append(("INVALID_GSTIN", f"GSTIN {f.get('vendor_gstin')} fails validation ({why})"))
    elif note:
        ex.append(("INVALID_GSTIN", f"GSTIN {f.get('vendor_gstin')} is valid but not the vendor's GSTIN on master"))
    if v is None:
        ex.append(("UNKNOWN_VENDOR", "vendor not in vendor master"))
        return None, ex
    if f.get("bank_account") and f["bank_account"] != v["bank_account"]:
        ex.append(("BANK_CHANGED", f"bank account on invoice ends {f['bank_account'][-4:]}, master ends {v['bank_account'][-4:]}: verify by phone with a known contact"))
    return v, ex


def po_checks(f, v, pos, po_lines, grns):
    ex = []
    po_id = f.get("po_ref")
    if not po_id or po_id not in set(pos["po_id"]):
        return [("NO_PO", "no valid purchase order reference")]
    po = pos[pos["po_id"] == po_id].iloc[0]
    if v is not None and po["vendor_id"] != v["vendor_id"]:
        ex.append(("PO_VENDOR_MISMATCH", f"{po_id} belongs to another vendor"))
    pl = po_lines[po_lines["po_id"] == po_id].set_index("item")
    gr = grns[grns["po_id"] == po_id].set_index("item")
    for l in f.get("lines", []):
        if l["item"] not in pl.index:
            ex.append(("ITEM_NOT_ON_PO", f"{l['item']} not on {po_id}"))
            continue
        po_price = pl.loc[l["item"], "unit_price"]
        if abs(l["unit_price"] - po_price) / po_price > PRICE_TOL:
            ex.append(("PRICE_VARIANCE", f"{l['item']}: invoiced {l['unit_price']:.2f} vs PO {po_price:.2f} ({(l['unit_price'] / po_price - 1):+.1%})"))
        rec = int(gr.loc[l["item"], "received_qty"]) if l["item"] in gr.index else 0
        if l["qty"] > rec:
            ex.append(("QTY_EXCEEDS_GRN", f"{l['item']}: invoiced {l['qty']} but goods receipt shows {rec}"))
    return ex


def tax_checks(f, v):
    ex = []
    if v is None:
        return ex
    exp = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0}
    for l in f.get("lines", []):
        if l["gst_rate"] not in VALID_RATES:
            ex.append(("INVALID_GST_RATE", f"{l['item']}: {l['gst_rate']}% is not a configured GST rate"))
        t = expected_tax(l["qty"] * l["unit_price"], l["gst_rate"], v["state_code"], f.get("place_of_supply"))
        for k in exp:
            exp[k] = round(exp[k] + t[k], 2)
    inter = v["state_code"] != f.get("place_of_supply")
    charged_igst, charged_local = f.get("igst", 0) > 0, (f.get("cgst", 0) + f.get("sgst", 0)) > 0
    if inter and charged_local or (not inter) and charged_igst:
        ex.append(("TAX_TYPE_MISMATCH", f"{'inter' if inter else 'intra'}-state supply (vendor state {v['state_code']}, place of supply {f.get('place_of_supply')}) "
                                        f"should carry {'IGST' if inter else 'CGST+SGST'}"))
    elif any(abs(f.get(k, 0) - exp[k]) > AMT_TOL for k in exp):
        ex.append(("TAX_AMOUNT_MISMATCH", f"tax charged {f.get('cgst')}/{f.get('sgst')}/{f.get('igst')} vs expected {exp['cgst']}/{exp['sgst']}/{exp['igst']}"))
    return ex


def arithmetic_checks(f):
    ex = []
    s = round(sum(l["qty"] * l["unit_price"] for l in f.get("lines", [])), 2)
    if abs(s - f.get("taxable_value", 0)) > AMT_TOL:
        ex.append(("ARITHMETIC_ERROR", f"lines sum to {s:,.2f}, taxable value says {f.get('taxable_value', 0):,.2f}"))
    tot = round(f.get("taxable_value", 0) + f.get("cgst", 0) + f.get("sgst", 0) + f.get("igst", 0), 2)
    if abs(tot - f.get("total", 0)) > AMT_TOL:
        ex.append(("ARITHMETIC_ERROR", f"taxable + tax = {tot:,.2f}, invoice total says {f.get('total', 0):,.2f}"))
    return ex


def duplicate_check(f, v, seen):
    """seen: list of dicts of previously received invoices (vendor_id, norm_no, total, date)."""
    if v is None:
        return []
    n = norm_invoice_no(f.get("invoice_no"))
    for s in seen:
        if s["vendor_id"] != v["vendor_id"]:
            continue
        if s["norm_no"] == n:
            return [("DUPLICATE", f"same vendor and invoice number as {s['invoice_no']} (received earlier)")]
        if abs(s["total"] - f.get("total", 0)) <= AMT_TOL and s["date"] == f.get("invoice_date"):
            return [("DUPLICATE", f"same vendor, amount and date as {s['invoice_no']}")]
    return []
