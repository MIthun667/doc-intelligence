# Load tests

Measured on one machine (24 cores, 60 GB RAM) with the docker compose stack: 2 workers, at most 6
simultaneous Claude calls per worker, OAuth auth, double extraction on.

## Many documents at once

All 178 evaluation documents (70 synthetic files, 108 receipt photos) uploaded together through the API.

| Metric | Result |
|---|---|
| Wall-clock time, upload to last result | 221 s |
| Throughput | 48.3 documents per minute |
| Pipeline time per document (mean / median / p95 / max) | 18.2 / 14.6 / 32.7 / 41.5 s |
| Failed documents | 0 of 178 |

## One long PDF

| Test | Result |
|---|---|
| 1,000-page PDF, text extraction + invoice segmentation (no AI) | 0.38 s (about 2,600 pages per second); 300 of 300 invoices separated correctly |
| 100-page PDF (28 invoices), full pipeline | 250 s, 24 pages per minute; 28 of 28 invoices found; 24 auto-approved |
| Accuracy on that PDF | 223 of 224 fields; the one miss was the last invoice, which the test generator had cut off before its total (since fixed). The system left that total empty and sent the invoice to review |
| Stage times for the 100-page PDF | extract 231.6 s, verify (referee) 6.3 s, index 5.8 s, text 0.1 s, validate 0.1 s |

## What limits speed, and how to scale

Almost all the time is Claude calls; text extraction, OCR set-up, validation and search indexing take
seconds. A single document is processed by one worker with up to 4 segments in parallel, each read twice.
At the measured rate a 1,000-page PDF would take about 40 minutes with the current settings (not measured
end to end; that run needs ~600 Claude calls).

Ways to go faster, in order of effect:
1. Raise `LLM_MAX_CONCURRENCY` and the per-document segment concurrency (each OAuth call is a separate
   process; the machine has headroom: 60 GB RAM).
2. Add workers (`docker compose up --scale worker=N`); many documents already spread across workers.
3. API-key mode instead of OAuth: no per-call process start-up, plus prompt caching of the extraction prompt.
4. Turn off double extraction for trusted digital PDFs from known suppliers (`DUAL_EXTRACTION=false`) to halve calls.
