# Evaluation

1. Put 30-100 real or realistic documents in `eval/dataset/files/` covering every type: digital PDFs,
   scanned PDFs, phone photos, TIFF, XLSX/XLS/CSV, at least one long multi-invoice PDF, and a few
   corrupted files.
2. Label them by hand in `eval/dataset/labels.json` (format: `labels.example.json`). Use `null` for any
   field that is not on the document: the eval rewards the extractor for leaving it empty and counts
   it as an invented value if it fills one in.
3. Run `python -m eval.run_eval` from `backend/`. It writes `eval/results/report.md` and `results.json`.

Public datasets that help: SROIE (scanned receipts), CORD (receipts), and generated invoices
(for example rendered from templates with known values) for exact ground truth.

To compare models, run with `EXTRACTION_MODEL=...` set to each candidate and keep each report.
