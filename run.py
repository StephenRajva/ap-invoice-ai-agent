"""Process the synthetic invoice inbox end to end and write the reports."""
import json
from pathlib import Path

import pandas as pd

from src.apagent import evaluate, render, synthetic
from src.apagent.agent import APAgent
from src.apagent.erp import ERP

OUT, DATA = Path("reports"), Path("data")
OUT.mkdir(exist_ok=True); DATA.mkdir(exist_ok=True)


def main(n=300):
    d = synthetic.generate(n=n)
    inbox = DATA / "inbox"; inbox.mkdir(exist_ok=True)
    texts = [render.render(inv, i % 3) for i, inv in enumerate(d["invoices"])]
    for i, t in enumerate(texts[:12]):
        (inbox / f"invoice_{i:03d}.txt").write_text(t)
    for k in ("vendors", "pos", "po_lines", "grns"):
        d[k].to_csv(DATA / f"{k}.csv", index=False)
    db = DATA / "mock_erp.sqlite"
    db.unlink(missing_ok=True)
    erp = ERP(str(db), d)
    agent = APAgent(d, erp)
    results = [agent.process(t) for t in texts]
    erp.con.commit()
    res = pd.DataFrame(results)
    res.drop(columns=["audit_trail"]).to_csv(OUT / "decisions.csv", index=False)
    q = res[res["decision"] != "post"][["invoice_no", "vendor", "total", "decision", "codes", "reasons", "vendor_query"]]
    q.to_csv(OUT / "exception_queue.csv", index=False)
    (OUT / "sample_audit_trail.json").write_text(json.dumps(json.loads(results[0]["audit_trail"]), indent=2))
    summary, per_code = evaluate.score(results, d["labels"])
    per_code.to_csv(OUT / "exception_detection.csv", index=False)
    pay = erp.payment_run("2027-03-31")
    pd.DataFrame(pay, columns=["vendor_id", "vendor", "bank_account", "ifsc", "amount", "invoices"]).to_csv(OUT / "payment_run.csv", index=False)
    tb = erp.con.execute("SELECT ROUND(SUM(debit),2), ROUND(SUM(credit),2) FROM journal").fetchone()
    summary["journal_debits_equal_credits"] = tb[0] == tb[1]
    summary["exceptions_by_code"] = res["codes"].explode().value_counts().to_dict()
    (OUT / "metrics.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2)); print(per_code.to_string(index=False))


if __name__ == "__main__":
    main()
