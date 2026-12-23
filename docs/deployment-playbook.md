# Deployment playbook: taking the AP agent into a customer

How a forward-deployed engineer would roll this out at a real company, and what changes from the demo.

## Week 1: discovery
- Sit with the AP team for a day. Count invoices per month, the share that arrive as PDF, email body or portal, how many are held today, and why.
- Pull 3 months of history: invoices, POs, GRNs, vendor master, payment runs. Measure baseline **straight-through rate**, **days to post** and **duplicate payments recovered** last year.
- Agree on one success metric with the controller, e.g. "70% of PO-backed invoices posted with no human touch, zero wrong postings".

## Week 2: integration
- **Read access** to the ERP's vendor master, PO lines and goods receipts (SAP: BAPI/OData; Tally: XML export; Oracle: REST). Start read-only.
- **Write path** is a draft/parked invoice, never a direct post, until the controller signs off on 2 weeks of shadow results.
- Map the customer's tolerances, which differ by category (e.g. 2% price, 0 quantity over GRN, Rs 1 rounding), plus their GL accounts and tax codes.

## Weeks 3-4: shadow mode
- Run the agent next to the AP team on live invoices. Compare every decision and log each disagreement with its cause.
- Tune extraction on the customer's top 20 vendor layouts. Unknown layouts go to the LLM extractor, and its output must still pass the grounding checks.

## Go-live rules
- The LLM extracts and drafts messages. **Rules decide money.** No model output can post or pay.
- Bank-detail changes and duplicates **block payment**. They are released only after a call-back to a known vendor contact.
- Every decision keeps an audit trail (`reports/sample_audit_trail.json`) for statutory audit.

## What to measure after go-live
Straight-through rate, false holds, missed exceptions found in audit, duplicate and fraud amount blocked, days from receipt to posting, and vendor query turnaround.
