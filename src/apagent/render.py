"""Render an invoice dict as plain text in one of three vendor layouts (what arrives in the AP inbox after PDF-to-text)."""
from datetime import date


def _d(iso, style):
    y, m, d = iso.split("-")
    return {0: f"{d}/{m}/{y}", 1: f"{d}-{date(int(y), int(m), int(d)):%b}-{y}", 2: iso}[style]


def _money(x, style):
    return f"{x:,.2f}" if style != 1 else f"Rs. {x:,.2f}"


def render(inv, layout):
    L = []
    if layout == 0:
        L += ["TAX INVOICE", f"{inv['vendor_name']}", f"GSTIN: {inv['vendor_gstin']}", f"Invoice No: {inv['invoice_no']}",
              f"Invoice Date: {_d(inv['invoice_date'], 0)}", f"Buyer PO: {inv['po_ref'] or '-'}", f"Place of Supply: {inv['place_of_supply']}-Tamil Nadu",
              "", "Item Code | Description | Qty | Rate | GST% | Amount"]
        for l in inv["lines"]:
            L.append(f"{l['item']} | {l['desc']} | {l['qty']} | {l['unit_price']:.2f} | {l['gst_rate']:.0f}% | {l['qty'] * l['unit_price']:,.2f}")
        L += ["", f"Taxable Value: {_money(inv['taxable_value'], 0)}", f"CGST: {_money(inv['cgst'], 0)}", f"SGST: {_money(inv['sgst'], 0)}",
              f"IGST: {_money(inv['igst'], 0)}", f"Grand Total: {_money(inv['total'], 0)}", f"Bank A/c: {inv['bank_account']}"]
    elif layout == 1:
        L += [f"{inv['vendor_name'].upper()}  |  GST No. {inv['vendor_gstin']}", "INVOICE", f"Bill # {inv['invoice_no']}    Dated {_d(inv['invoice_date'], 1)}",
              f"Your Order Ref.: {inv['po_ref'] or 'NA'}", "Particulars:"]
        for i, l in enumerate(inv["lines"], 1):
            L.append(f"{i}) [{l['item']}] {l['desc']} - {l['qty']} x Rs.{l['unit_price']:.2f} @ GST {l['gst_rate']:.0f}%")
        tax = [f"IGST {_money(inv['igst'], 1)}"] if inv["igst"] else [f"CGST {_money(inv['cgst'], 1)}", f"SGST {_money(inv['sgst'], 1)}"]
        if inv["igst"] and inv["cgst"]:
            tax = [f"CGST {_money(inv['cgst'], 1)}", f"SGST {_money(inv['sgst'], 1)}", f"IGST {_money(inv['igst'], 1)}"]
        L += [f"Sub-total {_money(inv['taxable_value'], 1)}", *tax, f"TOTAL PAYABLE {_money(inv['total'], 1)}",
              f"Remit to account {inv['bank_account']}", f"POS: {inv['place_of_supply']}"]
    else:
        L += [f"From: {inv['vendor_name']} (GSTIN {inv['vendor_gstin']})", f"invoice_number={inv['invoice_no']}; date={_d(inv['invoice_date'], 2)}; po={inv['po_ref'] or ''}",
              f"place_of_supply_state={inv['place_of_supply']}"]
        for l in inv["lines"]:
            L.append(f"line: code={l['item']}; qty={l['qty']}; price={l['unit_price']}; gst={l['gst_rate']}")
        L += [f"taxable={inv['taxable_value']}; cgst={inv['cgst']}; sgst={inv['sgst']}; igst={inv['igst']}; total={inv['total']}",
              f"pay_to={inv['bank_account']}"]
    return "\n".join(L)
