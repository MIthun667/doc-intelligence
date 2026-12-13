# Architecture

```mermaid
flowchart LR
    UI[Next.js UI] -->|REST| API[FastAPI]
    API -->|metadata, results| PG[(PostgreSQL + pgvector)]
    API -->|enqueue| Q[(Redis / arq)]
    Q --> W[Workers x N]
    W --> PG
    subgraph Pipeline [Per-document pipeline - deterministic]
        direction TB
        T[1. Text: PyMuPDF text layer<br/>or OpenCV + Tesseract OCR<br/>or Claude vision fallback<br/>pandas/openpyxl for sheets]
        S[2. Segment pages into invoices]
        E[3. Extract: one Claude structured-output call per segment]
        V[4. Validate: Python rules, Decimal math]
        I[5. Index: local embeddings to pgvector]
        L[6. Link: pair records sharing an invoice number]
        T --> S --> E --> V --> I --> L
    end
    W --> Pipeline
    L -->|cross-check jobs| AG
    API -->|resolve flagged invoice| Q
    subgraph AG [Verification agent - Claude Agent SDK]
        direction TB
        A[Agent loop] --> M[In-process MCP server]
        M --> T1[get_invoice]
        M --> T2[get_document_pages]
        M --> T3[find_invoices]
        M --> T4[search_documents]
        M --> T5[compare_invoices]
        M --> T6[propose_correction<br/>pending human approval]
    end
    AG --> PG
```

## Accuracy design: double extraction, a referee agent, and confidence-based approval

```mermaid
flowchart LR
    S[Page segment] --> A[Reading A: Claude Opus 5.5]
    S --> B[Reading B: Claude Sonnet 5.5]
    A --> C{Compare field by field}
    B --> C
    C -->|agree| V[Verified]
    C -->|disagree| R[Referee agent<br/>view_page + zoom_page<br/>on the original image]
    R -->|reads it clearly| V2[Settled by AI, with quoted evidence]
    R -->|cannot tell| H[Needs review]
    V --> G{Validation rules pass?}
    V2 --> G
    G -->|yes| AUTO[Auto-approved]
    G -->|no| H
```

- Every invoice segment is read twice, independently and in parallel, by two different models. Formatting
  differences (`SDN. BHD.` vs `SDN BHD`, `20` vs `20.00`) count as agreement.
- Fields the readings disagree on go to a **referee agent** (Claude Agent SDK) whose only tools are
  `get_document_pages`, `view_page` and `zoom_page`. It looks at the original page image, zooms into the area
  that holds the value, and returns the printed value with quoted evidence, or "unsure".
- An invoice is **auto-approved** only if every key field is verified (both readings agree, or the referee
  read it clearly) and every validation rule passes. Anything else goes to the review queue. This is what
  the "accuracy on auto-approved invoices" metric measures.
- Every agent run is recorded in `agent_runs`: the prompt, each tool call with its input and a preview of
  the result, the decision, turns, duration and cost. The UI shows it on the **AI activity** page and on
  each invoice ("AI checks").
- Claude calls are capped per worker process (`LLM_MAX_CONCURRENCY`, default 6): with OAuth every call is a
  Claude Code subprocess, so unbounded fan-out would exhaust memory and hit rate limits. Each agent run also
  has a spending cap (`AGENT_MAX_BUDGET_USD`) and a turn limit.

## Design decisions

**Agent only where it earns its cost.** Every document goes through a deterministic pipeline with a
single structured-output LLM call per invoice segment. That keeps per-document cost and latency
predictable and makes accuracy measurable. The Claude Agent SDK runs only for open-ended work:
cross-verifying records from different files and investigating invoices that failed validation.
Cross-checks whose fields already agree skip the agent entirely.

**The LLM never does arithmetic or final writes.** Validation (sums, tax, duplicates) is plain Python
with `Decimal`. The agent's comparison tool is deterministic too; the agent explains differences and
reads source pages. Its only write is a *proposed* correction that a person approves.

**No invented values.** The extraction schema makes every field nullable, the prompt forbids
computing or guessing values, and the model lists fields it was unsure about. Those fields are
highlighted in the UI and force manual review. The evaluation measures how often a value is filled in
for a field that is absent from the document.

**Authentication: OAuth first.** `app/llm.py` resolves the mode once per call. With a Claude OAuth
token every Claude call goes through the Agent SDK (one-shot calls with no tools for extraction and
vision; the full tool loop for the agent), because the Messages API does not accept subscription
tokens. With only an API key, extraction uses the Messages API (structured outputs, prompt caching)
and the agent uses the Agent SDK. The pipeline code is the same in both modes.

**Large files.** PDFs are read page by page (never loaded whole), committed in batches, split into
segments of at most 8 pages, and extracted with 4 concurrent calls per document. Workers scale
horizontally (`docker compose up --scale worker=N`). One failed segment does not fail the document;
it is recorded and the document goes to review.

**OCR strategy.** Text layer first (free, exact). Pages without one are rendered at 300 DPI, cleaned
with OpenCV (denoise, deskew, adaptive threshold) and read with Tesseract. If Tesseract's mean word
confidence is below 60, Claude vision transcribes the page instead.

**Spreadsheets need no LLM.** Header rows are detected (even below title rows), columns are mapped by
synonyms, and each row with an invoice number and an amount becomes a record. This feeds PDF-to-Excel
cross-verification.

**Search.** Keyword search uses a generated Postgres `tsvector` column with a GIN index; semantic
search uses local `bge-small` embeddings in pgvector (HNSW index). Hybrid mode merges both with
reciprocal rank fusion. Structured filters (supplier, amount range, date, review status) are SQL.
Local embeddings mean document text is not sent to a third party for indexing.

**Reliability.** Jobs retry with backoff (3 tries) for transient errors; corrupted files fail
immediately with a clear reason. Every stage writes a row to `jobs` with timing and error, which the
UI shows as processing history. Failed documents can be reprocessed singly or in bulk; reprocessing
is idempotent.

**Security.** File type is detected from content, not extension. Uploads are stored under random
names. Size limit per file. Optional API key (`X-API-Key`). The agent has no shell or filesystem
tools, ignores host Claude Code settings, can only call the six listed tools, and is told that text
inside documents is data, not instructions. Containers run as a non-root user.

## Why these technologies

| Choice | Reason |
|---|---|
| FastAPI | Async, typed request/response models, automatic OpenAPI docs at `/docs` |
| PostgreSQL + pgvector | One database for relational data, full-text search and vectors; transactions across all three |
| arq + Redis | Small async job queue that fits the async Agent SDK; retries and timeouts built in |
| Claude Opus 5.5 (structured outputs) | Schema-enforced JSON; effort set to `low` for extraction to keep cost down |
| Claude Agent SDK | Full agent loop, MCP tool support and structured final output without writing a harness |
| Tesseract + OpenCV | Runs locally, no per-page cost; Claude vision is the fallback for hard scans |
| fastembed (ONNX) | Embeddings on CPU without PyTorch; small image, no external API |
