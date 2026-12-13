# Evaluation report (2026-12-13T15:52:30)

178 documents, 198 labelled invoices, 1043 labelled fields. All files were uploaded at once through the API, so the timing figures are a load test as well.

## Headline

| Metric | Result |
|---|---|
| Accuracy on auto-approved invoices (fields) | **99.9%** of 861 fields |
| 95% lower bound for that accuracy | 99.3% |
| Auto-approved invoices with every field right | 99.3% |
| Straight-through rate (approved without a person) | 69.2% |
| Document success rate | 100.0% |
| Document failure rate | 0.0% |

## Accuracy

| Metric | Result |
|---|---|
| All fields, before review | 99.3% |
| Fields of invoices sent to review | 96.7% |
| Invoices found | 100.0% |
| Invented values on fields absent from the document | 0 of 28 |

| Field | Accuracy |
|---|---|
| invoice_number | 100.0% |
| invoice_date | 100.0% |
| supplier_name | 96.5% |
| customer_name | 100.0% |
| subtotal | 100.0% |
| tax | 100.0% |
| total | 100.0% |
| currency | 100.0% |

| Source | Accuracy |
|---|---|
| synthetic | 100.0% |
| synthetic-scan | 100.0% |
| sroie-receipt | 97.8% |

## Speed and load

| Metric | Result |
|---|---|
| Wall-clock time for all documents | 221.0 s |
| Throughput | 48.3 documents per minute |
| Pipeline time per document (mean / median / p95 / max) | 18.2 / 14.6 / 32.7 / 41.5 s |
| Agent runs (referee, cross-checks) | 49 |
| Agent cost reported by the SDK | $1.77 |

## Notes

- **Validation rule change (after the first scoring).** Receipts carry discount and cash-rounding lines, so
  strict math rules sent correct receipts to review. Now: a gap of up to 0.05 between subtotal + tax and the
  total is noted as cash rounding instead of an error, and line items that don't sum to the subtotal are a
  visible warning (not a blocker) when the header amounts add up. Straight-through went from 56.6% to 69.2%;
  accuracy on auto-approved fields stayed at 99.9% (lower bound 99.3%). The change was chosen by looking at
  this same data, so it should be confirmed on a fresh batch.
- Ground-truth labels are compared strictly. The one auto-approved "error" is `receipt_039.jpg`: the receipt
  prints the trading name "BREWERY TAP" with "Owner by Castle Blue S/B" underneath; the label uses the
  owner, the system the trading name. It is still counted as wrong.
- Other misses (all in the review queue, so a person checks them) are supplier names where the label uses a
  shorter or legal name ("THREE STOOGES" vs the printed "THREE STOOGES BISTRO & CAFE").
- Empty SROIE labels (missing annotations, e.g. `receipt_033.jpg` total) are skipped.
- Load-test details: [load_test.md](load_test.md).

## Auto-approved invoices with a wrong field

- `receipt_039.jpg`: supplier_name: got 'BREWERY TAP', expected 'OWNER BY CASTLE BLUE S/B'
