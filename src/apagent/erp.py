"""A small mock ERP in SQLite: masters, AP invoice register, journal and payment run file."""
import sqlite3
from datetime import date, timedelta


class ERP:
    def __init__(self, path=":memory:", data=None):
        self.con = sqlite3.connect(path)
        if data:
            for name in ("vendors", "pos", "po_lines", "grns"):
                data[name].to_sql(name, self.con, if_exists="replace", index=False)
        self.con.executescript("""
            CREATE TABLE IF NOT EXISTS ap_invoices(invoice_no TEXT, vendor_id TEXT, po_id TEXT, invoice_date TEXT, total REAL,
                status TEXT, exceptions TEXT, due_date TEXT);
            CREATE TABLE IF NOT EXISTS journal(entry_id INTEGER, invoice_no TEXT, account TEXT, debit REAL, credit REAL);""")

    def record(self, f, vendor, status, exceptions, terms_days=30):
        due = (date.fromisoformat(f["invoice_date"]) + timedelta(days=terms_days)).isoformat() if f.get("invoice_date") else None
        self.con.execute("INSERT INTO ap_invoices VALUES (?,?,?,?,?,?,?,?)", (f.get("invoice_no"), vendor["vendor_id"] if vendor is not None else None,
                         f.get("po_ref"), f.get("invoice_date"), f.get("total"), status, "; ".join(exceptions), due))

    def post(self, f, vendor):
        """Journal: Dr Inventory (taxable), Dr Input CGST/SGST/IGST, Cr Vendor payable (total). Must balance."""
        eid = (self.con.execute("SELECT COALESCE(MAX(entry_id),0)+1 FROM journal").fetchone()[0])
        rows = [(eid, f["invoice_no"], "Inventory / Purchases", f["taxable_value"], 0.0)]
        for k, acct in (("cgst", "Input CGST"), ("sgst", "Input SGST"), ("igst", "Input IGST")):
            if f.get(k):
                rows.append((eid, f["invoice_no"], acct, f[k], 0.0))
        rows.append((eid, f["invoice_no"], f"Payable: {vendor['name']}", 0.0, f["total"]))
        dr, cr = round(sum(r[3] for r in rows), 2), round(sum(r[4] for r in rows), 2)
        if abs(dr - cr) > 0.01:
            raise ValueError(f"unbalanced journal {dr} vs {cr}")
        self.con.executemany("INSERT INTO journal VALUES (?,?,?,?,?)", rows)
        return eid

    def payment_run(self, upto):
        return self.con.execute("""SELECT a.vendor_id, v.name, v.bank_account, v.ifsc, SUM(a.total) AS amount, COUNT(*) AS invoices
            FROM ap_invoices a JOIN vendors v USING(vendor_id) WHERE a.status='posted' AND a.due_date <= ? GROUP BY a.vendor_id ORDER BY amount DESC""",
                                (upto,)).fetchall()
