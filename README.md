# Document Intelligence System

Upload invoices, receipts, scanned PDFs, images, Excel and CSV files. The system extracts text (OCR when
needed), pulls out structured invoice data with Claude, validates the numbers, cross-checks the same
invoice across files (PDF vs PDF, PDF vs spreadsheet) with an agent, and makes everything searchable
through a REST API and a web UI.

- Architecture and design decisions: [docs/architecture.md](docs/architecture.md)
- Database schema: [docs/schema.md](docs/schema.md)
- Prompts and AI disclosure: [docs/ai-disclosure.md](docs/ai-disclosure.md)
- Evaluation: [backend/eval/README.md](backend/eval/README.md)

## Stack

FastAPI · PostgreSQL + pgvector · Redis + arq workers · Claude API (structured outputs) ·
Claude Agent SDK with in-process MCP tools · Tesseract + OpenCV · pandas/openpyxl · fastembed · Next.js

## Quick start (Docker)

```bash
cp .env.example .env
claude setup-token          # paste the token into CLAUDE_CODE_OAUTH_TOKEN in .env
docker compose up --build
```

## Claude authentication

OAuth is the primary auth method; an API key is the fallback.

| `.env` | Mode | How Claude is called |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` set | **oauth** (primary) | Every call (extraction, vision fallback, verification agent) runs through the Claude Agent SDK, whose bundled Claude Code CLI accepts the token |
| only `ANTHROPIC_API_KEY` set | api_key (fallback) | Extraction and vision use the Messages API directly; the agent uses the Agent SDK |

`LLM_AUTH=auto` (default) picks OAuth whenever a token is present. Set `LLM_AUTH=oauth` to refuse to
start Claude calls without a token, or `LLM_AUTH=api_key` to force the key. In OAuth mode an inherited
`ANTHROPIC_API_KEY` is blanked for the Claude Code process, because Claude Code would otherwise prefer
it over the token. `GET /api/health` reports the active mode.

Trade-offs of OAuth mode: each call starts a Claude Code subprocess (a few seconds of overhead per
call), usage counts against the subscription's limits, and Messages-API-only features (prompt caching
of the extraction prompt) are not used. Anthropic's terms require API-key auth for products offered to
other people, so a production deployment for a company should switch to `LLM_AUTH=api_key`.

- UI: http://localhost:3001
- API docs (Swagger): http://localhost:8000/docs

Postgres is exposed on host port 5433, Redis on 6380 and the UI on 3001 (change with `DB_PORT` / `REDIS_PORT` / `UI_PORT`).

## Local development

```bash
docker compose up -d db redis
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
sudo apt install tesseract-ocr          # for OCR on scanned pages
.venv/bin/uvicorn app.main:app --reload # API on :8000
.venv/bin/arq app.worker.WorkerSettings # worker, in a second terminal
cd ../frontend && npm install && npm run dev
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/documents` | Upload one or more files (multipart field `files`) |
| GET | `/api/documents` | List documents (`status`, `q` filters) |
| GET | `/api/documents/{id}` | Status, progress and processing history |
| GET | `/api/documents/{id}/results` | Extracted invoices, line items, validation issues, corrections |
| POST | `/api/documents/{id}/reprocess` | Reprocess one document |
| POST | `/api/documents/reprocess-failed` | Requeue every failed document |
| GET | `/api/invoices` | Filter invoices (supplier, number, currency, amount and date range, review status) |
| GET / PATCH | `/api/invoices/{id}` | Read / manually correct an invoice (logged, revalidated) |
| POST | `/api/invoices/{id}/resolve` | Ask the agent to investigate a flagged invoice |
| POST | `/api/corrections/{id}/approve` or `/reject` | Decide on an agent-proposed correction |
| GET | `/api/search?q=&mode=keyword\|semantic\|hybrid` | Full-text and semantic search over document text |
| GET / POST | `/api/cross-checks` | List cross-verifications / pair two records manually |

## Tests

```bash
cd backend
.venv/bin/pytest                                   # unit tests, no services needed
docker compose up -d db
TEST_DATABASE_URL=postgresql+psycopg://docintel:docintel@localhost:5433/docintel_test \
  .venv/bin/pytest -m integration                  # API + pipeline against real Postgres
```

Unit tests cover file type detection, corrupted files, PDF text extraction, OCR preprocessing,
multi-page TIFFs, spreadsheet parsing (multi-sheet, offset headers, number formats), segmentation of
1000-page PDFs, every validation rule, record comparison and extraction (Claude mocked). Integration
tests run uploads through the real pipeline and API with Postgres.

## Evaluation

See [backend/eval/README.md](backend/eval/README.md). `python -m eval.run_eval` reports field-level
accuracy, whole-invoice exact match, the rate of invented values on absent fields, seconds per
document, and document success and failure rates.

## Project layout

```
backend/
  app/
    api/            REST routes
    pipeline/       ingest, pdf_text, ocr, spreadsheet, segment, extract, validate, compare, embed, runner
    agent/          verification agent (Claude Agent SDK) + MCP tools
    models.py       SQLAlchemy models        schemas.py   Pydantic + LLM output schema
    services.py     shared persistence/validation helpers
    search.py       keyword / semantic / hybrid search
    worker.py       arq background jobs
  prompts/          every prompt the system uses
  eval/             evaluation harness
  tests/
frontend/           Next.js UI (upload, progress, review and correct, search, cross-checks)
docs/               architecture, schema, AI disclosure
```
