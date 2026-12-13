# Invoice Intelligence

Invoice Intelligence reads invoices, receipts, scanned PDFs, photos and spreadsheets, pulls out the
fields an accounts team cares about, checks the numbers, and compares the same invoice across files
(say, a supplier's PDF against your Excel ledger). Anything it can't confirm goes to a person, with the
reason spelled out.

It was built as a take-home assignment for an AI engineer role, so the brief shaped the scope: document
processing, AI extraction, validation, a REST API, search, a web UI, and an evaluation with real
measured numbers.

![Overview](docs/screenshots/overview.png)

**Measured on 178 documents (1,043 fields with known answers):** 99.9% accuracy on invoices the
system approves on its own, 69% of invoices approved without a person, no failed documents, about
48 documents per minute. Details and caveats are in [Evaluation](#evaluation).

## Contents

- [How it works](#how-it-works)
- [Screenshots](#screenshots)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Using it](#using-it)
- [API](#api)
- [Evaluation](#evaluation)
- [Tests](#tests)
- [Project layout](#project-layout)
- [Design notes](#design-notes)
- [Known limitations](#known-limitations)
- [What I'd do next](#what-id-do-next)

## How it works

Every uploaded file goes onto a queue, and a worker takes it through the same steps:

1. **Read the text.** Digital PDFs use their text layer. Scanned pages and photos are cleaned up with
   OpenCV and read with Tesseract; if Tesseract isn't confident, Claude reads the image instead.
   Spreadsheets are parsed with pandas, every sheet, with the header row found automatically.
2. **Split long PDFs into invoices.** A new invoice number on a page starts a new invoice, and no chunk
   is longer than eight pages, so a 1,000-page file never turns into one giant request.
3. **Extract the fields twice.** Each chunk is read by two different models (Claude Opus 5.5 and
   Claude Sonnet 5.5) in parallel. For scanned pages both get the page image alongside the OCR text, and
   are told to trust the image.
4. **Settle disagreements.** Fields the two readings agree on are marked verified. Where they disagree,
   a referee agent opens the original page, zooms into the area that holds the value, and decides,
   quoting what it saw. If it can't read it clearly, it says so.
5. **Check the numbers.** Plain Python with exact decimals: required fields, subtotal + tax = total,
   line items, dates, currencies, duplicates. The model never decides whether numbers add up.
6. **Index for search** with Postgres full-text search and local embeddings in pgvector.
7. **Look for the same invoice in other files.** When an invoice number shows up twice, an agent
   compares the two records and explains each difference (typing error, misread scan, or genuinely
   different invoices that happen to share a number).

An invoice is approved automatically only when every key field is verified and every check passes.
Everything else lands in **Needs review**.

```mermaid
flowchart LR
    UI[Next.js UI] -->|REST| API[FastAPI]
    API --> PG[(PostgreSQL + pgvector)]
    API -->|jobs| Q[(Redis)]
    Q --> W[Workers]
    W --> T[Text: PDF layer / OCR / vision / sheets]
    T --> S[Split into invoices]
    S --> A[Reading A: Opus 5.5]
    S --> B[Reading B: Sonnet 5.5]
    A --> C{Agree?}
    B --> C
    C -->|yes| V[Verified]
    C -->|no| R[Referee agent<br/>view and zoom the page]
    R --> V
    V --> CH[Validation rules]
    CH -->|all pass| OK[Auto-approved]
    CH -->|something's off| HR[Needs review]
    W --> PG
```

The agents run on the **Claude Agent SDK** with an in-process MCP server. They only get tools that
read the database and the page images, plus one write: proposing a correction, which a person
approves. Built-in shell and file tools are switched off. Every agent run is stored with its prompt,
each tool call, its decision, time and cost, and is visible on the **AI activity** page.

More detail, including the reasoning behind each technology choice, is in
[docs/architecture.md](docs/architecture.md). The database schema is in [docs/schema.md](docs/schema.md).

## Screenshots

| | |
|---|---|
| ![Review screen](docs/screenshots/review-screen.png) **Review screen.** The original page next to what was extracted. Badges show how each field was verified. | ![Needs review](docs/screenshots/needs-review.png) **Needs review.** Invoices that need a person, most serious first. |
| ![Ledger matching](docs/screenshots/ledger-matching.png) **Ledger matching.** Comparisons grouped by why they differ. | ![Comparison detail](docs/screenshots/ledger-matching-detail.png) **A comparison, expanded.** Field-by-field table, the AI's explanation and its steps. |
| ![AI activity](docs/screenshots/ai-activity.png) **AI activity.** A referee run: looked at the page, a zoom that failed, a better zoom, then a decision with evidence. | ![AI quality](docs/screenshots/ai-quality.png) **AI quality.** Measured accuracy against the 99% target, plus live figures. |
| ![Documents](docs/screenshots/documents.png) **Documents.** Every file and where it is in the pipeline. | ![Search](docs/screenshots/search.png) **Search.** Exact words, similar meaning, or both. |

## Getting started

### What you need

- Docker with Compose v2
- Claude credentials: either a Claude subscription token (`claude setup-token`) or an Anthropic API key

### Run it

```bash
git clone https://github.com/MIthun667/doc-intelligence.git
cd doc-intelligence
cp .env.example .env
```

Put your credentials in `.env`, either the OAuth token:

```bash
CLAUDE_CODE_OAUTH_TOKEN=...
```

or an API key:

```bash
ANTHROPIC_API_KEY=...
```

Then start everything:

```bash
docker compose up --build
```

| | |
|---|---|
| Web app | http://localhost:3001 |
| API docs (Swagger) | http://localhost:8000/docs |
| Health check | http://localhost:8000/api/health |

The first build takes a few minutes: the worker image installs Tesseract and downloads the embedding
model so it can run offline afterwards. Postgres is published on port 5433 and Redis on 6380 to avoid
clashing with local installs; change them with `DB_PORT`, `REDIS_PORT` and `UI_PORT`.

To try it quickly, generate a few sample invoices and a ledger with a deliberate mistake in it, then
drop the files into the upload panel:

```bash
cd backend
python -m eval.make_samples --out eval/samples
```

### Working on the code

```bash
docker compose up -d db redis

cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload       # API on :8000
.venv/bin/arq app.worker.WorkerSettings       # worker, in another terminal

cd ../frontend
npm install
npm run dev                                   # UI on :3000
```

Install Tesseract (`apt install tesseract-ocr`) if you want OCR outside Docker. Without it, scanned
pages fall back to Claude vision.

## Configuration

Everything is read from `.env`. The ones you're most likely to touch:

| Setting | Default | What it does |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | | Claude subscription token. Used first when set |
| `ANTHROPIC_API_KEY` | | API key. Used when no OAuth token is set |
| `LLM_AUTH` | `auto` | `auto`, `oauth` or `api_key` |
| `EXTRACTION_MODEL` | `claude-opus-5-5` | First reading |
| `SECOND_PASS_MODEL` | `claude-sonnet-5-5` | Second, independent reading |
| `REFEREE_MODEL` | `claude-opus-5-5` | Settles disagreements |
| `DUAL_EXTRACTION` | `true` | Turn off to read each invoice once (half the calls, less certainty) |
| `LLM_MAX_CONCURRENCY` | `6` | Claude calls at once per worker process |
| `AGENT_MAX_BUDGET_USD` | `1.0` | Spending cap per agent run |
| `USE_VISION_FALLBACK` | `true` | Let Claude read scans Tesseract can't |
| `API_KEY` | | If set, every API call needs an `X-API-Key` header |
| `MAX_UPLOAD_MB` | `200` | Per-file upload limit |

With an OAuth token, every Claude call goes through the Agent SDK, because the Messages API doesn't
accept subscription tokens. That's fine for development and demos. Anthropic's terms require API keys
for products other people use, so a real deployment should set `LLM_AUTH=api_key`.

## Using it

- **Upload** from the button at the top right. You can drop many files at once and watch each one's
  progress in the panel.
- **Needs review** lists invoices the system wouldn't approve on its own, with the reason. Open one to
  see the page and the fields side by side, fix what's wrong, or ask the AI to take another look. It
  suggests corrections with a quote from the page, and you choose whether to apply them.
- **Ledger matching** shows every invoice that appears in two files, grouped by why they differ. The
  value of typing errors in the ledger is totalled at the top.
- **AI activity** is the audit trail: every agent run, step by step.
- **AI quality** shows the measured accuracy, how fields were verified, and why invoices go to review.

## API

All endpoints are under `/api` and documented at `/docs`. The main ones:

| Method | Path | |
|---|---|---|
| `POST` | `/documents` | Upload one or more files (multipart, field `files`) |
| `GET` | `/documents`, `/documents/{id}` | List documents; status, progress and processing history |
| `GET` | `/documents/{id}/results` | Extracted invoices with line items, issues and corrections |
| `GET` | `/documents/{id}/pages/{n}/image` | A page of the original, as an image |
| `POST` | `/documents/{id}/reprocess`, `/documents/reprocess-failed` | Read one file again, or every failed one |
| `GET` | `/invoices` | Filter by supplier, number, currency, amount, date, review status |
| `GET` `PATCH` | `/invoices/{id}` | Read or correct an invoice (logged, then checked again) |
| `POST` | `/invoices/{id}/mark-reviewed` | Accept an invoice as checked |
| `POST` | `/invoices/{id}/resolve` | Ask the agent to re-check a flagged invoice |
| `POST` | `/corrections/{id}/approve`, `/corrections/{id}/reject` | Decide on a suggested correction |
| `GET` | `/search?q=&mode=keyword\|semantic\|hybrid` | Search document text |
| `GET` `POST` | `/cross-checks` | Comparisons between files; pair two records by hand |
| `GET` | `/agent-runs`, `/agent-runs/stats` | Agent activity log |
| `GET` | `/quality` | Live quality figures plus the last evaluation |

## Evaluation

The evaluation uploads every labelled file at once through the API, waits for the workers, and scores
what came out. That makes it a load test too.

| | |
|---|---|
| Documents / invoices / labelled fields | 178 / 198 / 1,043 |
| Accuracy on auto-approved invoices | **99.9%** (860 of 861 fields) |
| 95% lower bound for that | 99.3% |
| Invoices approved without a person | 69% |
| Accuracy on all fields, before any review | 99.3% |
| Values invented for fields that aren't on the document | 0 of 28 |
| Failed documents | 0 |
| Throughput | 48 documents per minute (2 workers, one machine) |

The set mixes 90 generated invoices (three layouts, six currencies, country-specific date formats,
rotated and blurred scans, missing fields) with 108 real shop receipts from the public
[SROIE dataset](https://github.com/zzzDavid/ICDAR-2019-SROIE).

Things worth knowing before quoting these numbers:

- The one auto-approved "mistake" is a receipt that prints the trading name *BREWERY TAP* above the
  legal owner *Castle Blue S/B*. The label uses the owner, the system took the trading name. It's
  still counted as wrong.
- Two validation rules were relaxed after the first run: up to 0.05 of cash rounding is a note rather
  than an error, and line items that don't sum are a warning when the totals do add up. That raised
  straight-through from 57% to 69% without letting any errors through on this set, but I chose the
  change by looking at the same data, so it should be confirmed on a fresh batch.
- Generated invoices are easier than real ones. The real receipts on their own scored 97.8% across all
  fields; the misses are in the review queue, which is where they should be.

Full report: [backend/eval/results_full/report.md](backend/eval/results_full/report.md).
Load tests: [backend/eval/results_full/load_test.md](backend/eval/results_full/load_test.md). A
1,000-page PDF is split into its 300 invoices in under half a second; a 100-page PDF runs end to end in
about four minutes, and nearly all of that is waiting on Claude.

To reproduce:

```bash
cd backend
python -m eval.make_dataset --out eval/dataset     # generated invoices with known answers
bash eval/real/download_sroie.sh 0 107             # real receipts and their labels
python -m eval.run_api_eval --reprocess            # upload, process, score
```

A full run is roughly 450 Claude calls and takes four minutes on the setup above.

## Tests

```bash
cd backend
.venv/bin/pytest                                   # unit tests, no services needed

docker compose up -d db
TEST_DATABASE_URL=postgresql+psycopg://docintel:docintel@localhost:5433/docintel_test \
  .venv/bin/pytest -m integration                  # API and pipeline against real Postgres
```

108 tests. Unit tests cover file detection and corrupted files, PDF text, OCR preprocessing, TIFF
frames, spreadsheet parsing, page splitting, every validation rule, the comparison between readings,
the auth modes, agent traces and the concurrency limit. Integration tests run uploads through the real
pipeline and API with Claude mocked out, including a disagreement the referee settles and one it can't.

## Project layout

```
backend/
  app/
    api/          REST endpoints
    pipeline/     ingest, pdf_text, ocr, spreadsheet, segment, extract, consensus, validate, compare, embed, runner
    agent/        referee and comparison agents, and their MCP tools
    llm.py        Claude auth, the Agent SDK call path, concurrency limit, run tracing
    models.py     SQLAlchemy models
    worker.py     background jobs (arq)
  prompts/        every prompt the system sends
  eval/           dataset generator, evaluation, load tests, reports
  tests/
frontend/         Next.js app
docs/             architecture, schema, AI disclosure, screenshots
```

## Design notes

**An agent only where it earns its keep.** The tempting design is "an agent processes each document".
It's slow, expensive and hard to measure. Here extraction is a plain structured call, done twice, and
the agent only runs on the disagreements and the cross-file comparisons. On the evaluation set that was
49 agent runs for 198 invoices.

**Two readings beat one confident one.** Models are bad at knowing when they're wrong. Two independent
readings that agree are a much stronger signal than a self-reported confidence score, and they cost one
extra call that runs in parallel.

**Arithmetic stays in code.** Totals, tax and duplicates are checked with `Decimal`. The comparison
agent gets a deterministic diff as a tool rather than computing it.

**Spreadsheets skip the LLM.** Ledger columns are already structured. A header-synonym map is free,
fast and exact.

**Local embeddings.** Invoice text doesn't leave the machine just to be indexed.

**Postgres for everything.** Relational data, full-text search and vectors in one database, with
transactions across all three.

## Known limitations

- The full 1,000-page AI run hasn't been measured end to end. At the measured rate it would take about
  40 minutes with two workers.
- The straight-through rate depends heavily on document quality. Clean digital invoices pass almost
  always; crumpled receipts often don't.
- Tables are created with `create_all`; there are no Alembic migrations yet.
- Auth is a single shared API key. There are no user accounts or roles.
- "Verified fields people fixed" on the AI quality page only becomes meaningful once real users start
  correcting things.

## What I'd do next

1. Learn from corrections: keep a few examples per supplier and include them in that supplier's prompt.
2. A supplier master list (names, tax IDs, currencies) to catch misread names automatically.
3. Classify documents first (invoice, receipt, credit note, statement) and use a prompt for each.
4. Migrations, proper user accounts, and an approval workflow with roles.
5. Run the 1,000-page test end to end and tune concurrency on bigger hardware.

---

How AI tools were used while building this is described in [docs/ai-disclosure.md](docs/ai-disclosure.md).
