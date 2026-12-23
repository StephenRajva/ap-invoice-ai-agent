"""Synthetic procure-to-pay data for a fictional buyer (Chennai, Tamil Nadu) with KNOWN correct outcomes.

Each invoice is rendered as messy text in one of three vendor layouts (what an AP clerk actually receives),
plus a label: the correct decision (post / hold) and the exception codes a good reviewer would raise."""
import random
import string
from datetime import date, timedelta

import pandas as pd

from .gst import expected_tax, make_gstin

BUYER = {"name": "Kaveri Components Pvt Ltd (fictional)", "gstin_state": "33", "city": "Chennai"}
ITEMS = [("STL-ROD-10", "Steel rod 10mm", "kg", 78.0, 18.0), ("BRG-6204", "Ball bearing 6204", "nos", 145.0, 18.0),
         ("PKG-BOX-L", "Corrugated box large", "nos", 32.0, 5.0), ("CUT-OIL-5L", "Cutting oil 5L", "can", 1180.0, 18.0),
         ("GLV-NTR", "Nitrile gloves (box)", "box", 410.0, 5.0), ("SNS-PRX", "Proximity sensor", "nos", 2350.0, 18.0),
         ("BLT-M8", "Hex bolt M8 (100)", "pkt", 265.0, 18.0), ("CBL-2.5", "Copper cable 2.5 sqmm (90m)", "coil", 3890.0, 18.0)]
VENDOR_NAMES = ["Sri Murugan Steels", "Deccan Bearings", "Pack Right Industries", "Lubetech Oils", "SafeHands Supplies",
                "Sensa Automation", "Fastener House", "Volt Cables", "Ganga Traders", "Konkan Tools"]


def _pan(rng):
    return "".join(rng.choice(string.ascii_uppercase) for _ in range(3)) + "C" + rng.choice(string.ascii_uppercase) + \
        "".join(rng.choice(string.digits) for _ in range(4)) + rng.choice(string.ascii_uppercase)


def vendors(rng):
    states = ["33", "33", "33", "29", "27", "36", "33", "24", "32", "07"]
    rows = []
    for i, (nm, st) in enumerate(zip(VENDOR_NAMES, states)):
        rows.append({"vendor_id": f"V{i + 1:03d}", "name": nm, "gstin": make_gstin(st, _pan(rng)), "state_code": st,
                     "bank_account": "".join(rng.choice(string.digits) for _ in range(12)), "ifsc": f"HDFC000{rng.randint(1000, 9999)}",
                     "payment_terms_days": rng.choice([30, 45, 60])})
    return pd.DataFrame(rows)


def generate(seed=11, n=200):
    rng = random.Random(seed)
    V = vendors(rng)
    pos, po_line_rows, grns, invoices, labels = [], [], [], [], []
    start = date(2026, 9, 1)
    issued = {}
    for k in range(n):
        v = V.iloc[rng.randrange(len(V))]
        po_id = f"PO-{4500 + k}"
        lines = rng.sample(ITEMS, rng.randint(1, 3))
        po_date = start + timedelta(days=rng.randint(0, 100))
        po_lines = []
        for code, desc, uom, price, rate in lines:
            qty = rng.choice([10, 20, 25, 50, 100, 200]) if price < 500 else rng.choice([2, 4, 5, 10])
            po_lines.append({"po_id": po_id, "item": code, "desc": desc, "uom": uom, "qty": qty, "unit_price": price, "gst_rate": rate})
            received = qty if rng.random() > 0.12 else int(qty * rng.choice([0.5, 0.8]))
            grns.append({"grn_id": f"GRN-{7800 + k}", "po_id": po_id, "item": code, "received_qty": received,
                         "received_on": (po_date + timedelta(days=rng.randint(3, 12))).isoformat()})
        pos.append({"po_id": po_id, "vendor_id": v["vendor_id"], "po_date": po_date.isoformat()})
        pos_lines_df = po_lines
        po_line_rows.extend(po_lines)
        # ---- build the correct invoice, then maybe plant an exception
        g = {r["item"]: r["received_qty"] for r in grns if r["po_id"] == po_id}
        inv_lines = [{"item": l["item"], "desc": l["desc"], "qty": g[l["item"]], "unit_price": l["unit_price"], "gst_rate": l["gst_rate"]} for l in pos_lines_df]
        inv_no = f"{v['name'][:3].upper()}/{26 if rng.random() < 0.5 else 27}-{rng.randint(100, 999)}"
        while (v["vendor_id"], inv_no) in issued:
            inv_no = inv_no + "A"
        inv = {"invoice_no": inv_no, "vendor_name": v["name"], "vendor_gstin": v["gstin"], "po_ref": po_id,
               "invoice_date": (po_date + timedelta(days=rng.randint(5, 15))).isoformat(), "place_of_supply": "33",
               "bank_account": v["bank_account"], "lines": inv_lines}
        codes = []
        r = rng.random()
        if r < 0.08:
            l = rng.choice(inv["lines"]); l["unit_price"] = round(l["unit_price"] * rng.choice([1.06, 1.12]), 2); codes.append("PRICE_VARIANCE")
        elif r < 0.15:
            l = rng.choice(inv["lines"]); po_qty = next(p["qty"] for p in pos_lines_df if p["item"] == l["item"])
            l["qty"] = po_qty + rng.randint(1, 5) if l["qty"] == po_qty else po_qty; codes.append("QTY_EXCEEDS_GRN")
        elif r < 0.21:
            codes.append("TAX_TYPE_MISMATCH")      # vendor charges the wrong tax type (rendering step)
        elif r < 0.25:
            inv["vendor_gstin"] = inv["vendor_gstin"][:14] + ("A" if inv["vendor_gstin"][14] != "A" else "B"); codes.append("INVALID_GSTIN")
        elif r < 0.29:
            inv["bank_account"] = "".join(rng.choice(string.digits) for _ in range(12)); codes.append("BANK_CHANGED")
        elif r < 0.33:
            inv["po_ref"] = ""; codes.append("NO_PO")
        elif r < 0.37:
            codes.append("ARITHMETIC_ERROR")
        # totals
        taxable = round(sum(l["qty"] * l["unit_price"] for l in inv["lines"]), 2)
        tax = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0}
        for l in inv["lines"]:
            t = expected_tax(l["qty"] * l["unit_price"], l["gst_rate"], v["state_code"], inv["place_of_supply"])
            for kk in tax:
                tax[kk] = round(tax[kk] + t[kk], 2)
        if "TAX_TYPE_MISMATCH" in codes:
            tot = round(sum(tax.values()), 2)
            tax = {"cgst": 0.0, "sgst": 0.0, "igst": tot} if tax["igst"] == 0 else {"cgst": round(tot / 2, 2), "sgst": round(tot / 2, 2), "igst": 0.0}
        inv.update({"taxable_value": taxable, **tax, "total": round(taxable + sum(tax.values()), 2)})
        if "ARITHMETIC_ERROR" in codes:
            inv["total"] = round(inv["total"] + rng.choice([100, 1000, 450.5]), 2)
        issued[(v["vendor_id"], inv_no)] = True
        invoices.append(inv)
        labels.append({"invoice_no": inv_no, "vendor_gstin_true": v["gstin"], "expected_codes": codes,
                       "expected_decision": "hold" if codes else "post"})
        # duplicates: resend an earlier invoice (exact or with tweaked number formatting)
        if rng.random() < 0.06 and invoices:
            src = dict(invoices[-1]); src["lines"] = [dict(x) for x in src["lines"]]
            if rng.random() < 0.5:
                src["invoice_no"] = src["invoice_no"].replace("/", "-")
            invoices.append(src)
            prev_codes = labels[-1]["expected_codes"]
            labels.append({"invoice_no": src["invoice_no"], "vendor_gstin_true": labels[-1]["vendor_gstin_true"],
                           "expected_codes": sorted(set(prev_codes + ["DUPLICATE"])), "expected_decision": "hold"})
    return {"vendors": V, "pos": pd.DataFrame(pos), "po_lines": pd.DataFrame(po_line_rows), "grns": pd.DataFrame(grns),
            "invoices": invoices, "labels": labels}
