# Evaluation report (2026-12-13T08:01:05)

Model: `claude-opus-5-5` · auth: `oauth` · 3 documents, 8 invoices, 64 labeled fields

| Metric | Value |
|---|---|
| Documents | 3 |
| Document success rate | 100.0% |
| Document failure rate | 0.0% |
| Invoices | 8 |
| Invoice exact match (all 8 fields) | 100.0% |
| Overall field accuracy | 100.0% |
| Invented values on fields absent from the document | 0.0% (0 of 4) |
| Seconds per document (mean / median / max) | 8.0 / 7.0 / 17.0 |

## Accuracy by field

| Field | Accuracy |
|---|---|
| invoice_number | 100.0% |
| invoice_date | 100.0% |
| supplier_name | 100.0% |
| customer_name | 100.0% |
| subtotal | 100.0% |
| tax | 100.0% |
| total | 100.0% |
| currency | 100.0% |

## Per document

| File | Type | Seconds | Invoices found / labeled | Fields correct | Error |
|---|---|---|---|---|---|
| acme_batch.pdf | pdf | 16.99 | 3 / 3 | 24/24 |  |
| scanned_initech.pdf | pdf | 6.97 | 1 / 1 | 8/8 |  |
| ledger.xlsx | xlsx | 0.05 | 4 / 4 | 32/32 |  |
