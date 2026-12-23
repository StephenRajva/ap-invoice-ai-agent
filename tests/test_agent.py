import pandas as pd
import pytest

from src.apagent import checks, evaluate, extract, gst, render, synthetic
from src.apagent.agent import APAgent
from src.apagent.erp import ERP


@pytest.fixture(scope="module")
def run():
    d = synthetic.generate(n=300)
    erp = ERP(":memory:", d)
    a = APAgent(d, erp)
    res = [a.process(render.render(inv, i % 3)) for i, inv in enumerate(d["invoices"])]
    return d, erp, res


def test_gstin_checksum_roundtrip():
    g = gst.make_gstin("33", "ABCCD1234E")
    assert gst.validate_gstin(g) == (True, "ok")
    bad = g[:14] + ("A" if g[14] != "A" else "B")
    assert gst.validate_gstin(bad) == (False, "checksum")
    assert gst.validate_gstin("33ABCDE1234F1Z")[0] is False
    assert gst.validate_gstin("99ABCCD1234E1Z5")[1] in ("unknown state code", "format")


def test_tax_split_intra_vs_inter():
    assert gst.expected_tax(1000, 18, "33", "33") == {"cgst": 90.0, "sgst": 90.0, "igst": 0.0}
    assert gst.expected_tax(1000, 18, "29", "33") == {"cgst": 0.0, "sgst": 0.0, "igst": 180.0}


@pytest.mark.parametrize("layout", [0, 1, 2])
def test_extraction_all_layouts(layout):
    d = synthetic.generate(n=30)
    for inv in d["invoices"]:
        f = extract.extract_rules(render.render(inv, layout))
        assert f["invoice_no"] == inv["invoice_no"] and f["total"] == pytest.approx(inv["total"])
        assert len(f["lines"]) == len(inv["lines"]) and f["invoice_date"] == inv["invoice_date"]


def test_unseen_layout_is_never_posted():
    d = synthetic.generate(n=5)
    weird = "Some new vendor format\nAmount due 99,999.00\nThanks"
    a = APAgent(d, ERP(":memory:", d))
    r = a.process(weird)
    assert r["decision"] != "post" and "EXTRACTION_REVIEW" in r["codes"]


def test_grounding_rejects_hallucinated_total():
    d = synthetic.generate(n=3)
    t = render.render(d["invoices"][0], 0)
    f = extract.extract_rules(t)
    f["total"] = 123456.78
    assert any("total" in p for p in extract.validate_extraction(f, t))


def test_end_to_end_quality(run):
    d, erp, res = run
    s, per = evaluate.score(res, d["labels"])
    assert s["missed_exceptions"] == 0 and s["decision_accuracy"] >= 0.99
    assert (per["recall"] == 1.0).all()


def test_blocking_exceptions_block_payment(run):
    _, _, res = run
    for r in res:
        if "BANK_CHANGED" in r["codes"] or "DUPLICATE" in r["codes"]:
            assert r["decision"] == "block_payment"


def test_journal_balances_and_only_clean_invoices_posted(run):
    _, erp, res = run
    dr, cr = erp.con.execute("SELECT SUM(debit), SUM(credit) FROM journal").fetchone()
    assert dr == pytest.approx(cr)
    posted = {r["invoice_no"] for r in res if r["decision"] == "post"}
    in_journal = {x[0] for x in erp.con.execute("SELECT DISTINCT invoice_no FROM journal")}
    assert posted == in_journal


def test_payment_run_excludes_held(run):
    _, erp, _ = run
    held = {x[0] for x in erp.con.execute("SELECT vendor_id FROM ap_invoices WHERE status != 'posted'")}
    rows = erp.payment_run("2027-03-31")
    assert sum(r[4] for r in rows) == pytest.approx(erp.con.execute(
        "SELECT SUM(total) FROM ap_invoices WHERE status='posted' AND due_date <= '2027-03-31'").fetchone()[0])


def test_vendor_query_drafted_for_holds(run):
    _, _, res = run
    holds = [r for r in res if r["decision"] == "hold" and "PRICE_VARIANCE" in r["codes"]]
    assert holds and all("unit price differs" in r["vendor_query"] for r in holds)


def test_duplicate_with_reformatted_number():
    assert checks.norm_invoice_no("SRI/26-101") == checks.norm_invoice_no("SRI-26-101")
