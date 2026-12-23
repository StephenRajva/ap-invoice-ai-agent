# AP Invoice AI Agent (India GST, 3-way match)

An accounts-payable agent that does what an AP clerk does with every vendor invoice:
1. Reads the invoice.
2. Checks the vendor, GSTIN and GST.
3. Matches it to the purchase order and goods receipt.
4. Catches duplicates and bank-detail fraud.
5. Posts clean invoices to the ERP with a balanced journal, or routes the rest to an exception queue with a drafted vendor query.

> **Synthetic data.** The buyer, vendors, POs, GRNs and 320 invoices are generated with known correct outcomes (`src/apagent/synthetic.py`), so the agent can be scored.

## Design principle: AI where it helps, rules where money moves
- **Extraction:** a deterministic parser handles the known vendor layouts. An LLM (Anthropic or OpenAI, if a key is set) handles new ones. Every extraction, from either source, must pass **grounding checks**: the totals and GSTIN must appear in the document, and the line items must add up to the taxable value. An invoice that fails is held for review and never posted.
- **Decisions:** posting and payment are decided only by explicit rules. Bank-detail changes and duplicates **block payment** until someone calls a known vendor contact.
- **Audit:** every step is logged (`reports/sample_audit_trail.json`).

## Checks
| Area | Rule |
|---|---|
| Vendor | GSTIN format, state code and **checksum**; GSTIN matches vendor master; **bank account matches master** (blocks payment if changed) |
| 3-way match | PO exists and belongs to the vendor; each line is on the PO; **price within 2%** of PO; **quantity not above goods receipt** |
| GST | **Intra-state → CGST + SGST, inter-state → IGST** (vendor state vs place of supply); amounts match rate × taxable value within Rs 1; rate is a configured GST rate |
| Arithmetic | Lines sum to the taxable value; taxable value + taxes = total |
| Duplicates | Same vendor + same invoice number after normalising (`SRI/26-101` = `SRI-26-101`), or same vendor + amount + date (blocks payment) |

## Results on 320 synthetic invoices (`python run.py`)
| Measure | Result |
|---|---|
| Field extraction across 3 vendor layouts | all fields correct on all 320 invoices |
| Decision accuracy (post vs hold) | **99.7%** |
| Missed exceptions | **0**: recall 1.0 for every exception type |
| False holds | 1: a legitimate repeat order with the same amount and date, held by the conservative duplicate rule |
| Straight-through posting | 57.8% (the rest have planted exceptions) |
| Payment blocked (duplicates and bank changes) | **Rs 11.3 lakh** |
| Journal | debits = credits; only clean invoices posted |

These scores show the checks are wired correctly against known planted scenarios. They are not a claim about real-world accuracy. That needs a shadow run on a customer's real invoices (see the [deployment playbook](docs/deployment-playbook.md)).

## Outputs
- `reports/exception_queue.csv`: held and blocked invoices, with reasons and a drafted vendor query.
- `reports/decisions.csv`: every invoice and its decision.
- `reports/payment_run.csv`: payable by vendor for the next run, built from posted invoices only.
- `reports/exception_detection.csv`: precision and recall for each exception type.
- `data/mock_erp.sqlite`: vendors, POs, GRNs, the AP register and the journal.

## Run
```bash
pip install -r requirements.txt
python run.py            # optional: export ANTHROPIC_API_KEY=... to use LLM extraction for unknown layouts
python -m pytest -q      # 13 tests
```

## Structure
```
src/apagent/gst.py        GSTIN checksum, state codes, CGST/SGST vs IGST split, configurable rates
src/apagent/render.py     invoice text in three vendor layouts
src/apagent/extract.py    rule parser, optional LLM extractor, grounding checks
src/apagent/checks.py     vendor, 3-way match, GST, arithmetic, duplicate rules
src/apagent/erp.py        mock ERP (SQLite): AP register, balanced journal, payment run
src/apagent/agent.py      orchestration, audit trail, vendor query drafts
src/apagent/evaluate.py   scoring against labels
```

GST rates are configuration (`VALID_RATES`). Confirm them against current GST notifications before real use. MIT License. Author: Stephen Raj V.A.
