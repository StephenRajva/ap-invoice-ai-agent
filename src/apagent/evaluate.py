"""Score the agent against labelled invoices."""
from collections import Counter

import pandas as pd

CODE_ALIASES = {"TAX_AMOUNT_MISMATCH": "TAX_TYPE_MISMATCH"}   # count a wrong-tax amount as catching the planted tax error


def score(results, labels):
    rows = []
    tp, fp, fn = Counter(), Counter(), Counter()
    for r, l in zip(results, labels):
        pred = {CODE_ALIASES.get(c, c) for c in r["codes"]}
        true = set(l["expected_codes"])
        for c in pred & true: tp[c] += 1
        for c in pred - true: fp[c] += 1
        for c in true - pred: fn[c] += 1
        rows.append({"invoice_no": r["invoice_no"], "expected": l["expected_decision"], "decision": r["decision"],
                     "decision_ok": (r["decision"] == "post") == (l["expected_decision"] == "post"), "total": r["total"]})
    per = []
    for c in sorted(set(tp) | set(fp) | set(fn)):
        p = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 1.0
        rc = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else 1.0
        per.append({"code": c, "tp": tp[c], "fp": fp[c], "fn": fn[c], "precision": round(p, 3), "recall": round(rc, 3)})
    d = pd.DataFrame(rows)
    blocked = sum(r["total"] for r, l in zip(results, labels) if r["decision"] == "block_payment")
    clean = d[d["expected"] == "post"]
    return {"invoices": len(d), "decision_accuracy": round(d["decision_ok"].mean(), 4),
            "straight_through_rate": round((d["decision"] == "post").mean(), 3),
            "false_holds": int(((clean["decision"] != "post")).sum()), "missed_exceptions": int(((d["expected"] == "hold") & (d["decision"] == "post")).sum()),
            "payment_blocked_inr": round(blocked, 2)}, pd.DataFrame(per)
