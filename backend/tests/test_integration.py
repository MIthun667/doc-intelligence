"""End-to-end tests against a real Postgres (+pgvector). The Claude call and embeddings are faked.

Run:  docker compose up -d db
      TEST_DATABASE_URL=postgresql+psycopg://docintel:docintel@localhost:5433/docintel_test pytest -m integration
"""
import os
import uuid
from types import SimpleNamespace

import pytest

TEST_DB = os.getenv("TEST_DATABASE_URL")
pytestmark = [pytest.mark.integration, pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")]
if TEST_DB:
    os.environ["DATABASE_URL"] = TEST_DB

from tests.conftest import INVOICE_TEXT  # noqa: E402


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from sqlalchemy import create_engine, text

    admin_url = TEST_DB.rsplit("/", 1)[0] + "/postgres"
    dbname = TEST_DB.rsplit("/", 1)[1]
    eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{dbname}"'))
    eng.dispose()

    from app.config import get_settings
    get_settings().storage_dir = tmp_path_factory.mktemp("uploads")
    from app.db import init_db
    init_db()
    return tmp_path_factory


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    from app.pipeline import embed, extract
    from app.schemas import ExtractedInvoice, ExtractedLineItem, ExtractionResult

    def fake_extract(pages, client=None):
        text = " ".join(t for _, t in pages)
        if "INV-1001" not in text:
            return ExtractionResult(invoices=[])
        total = 150.0 if "TAMPERED" in text else 144.0
        return ExtractionResult(invoices=[ExtractedInvoice(
            invoice_number="INV-1001", invoice_date="2025-03-14", supplier_name="ACME Supplies Ltd",
            customer_name="Globex Corp", subtotal=120.0, tax=24.0, total=total, currency="EUR",
            page_start=pages[0][0], page_end=pages[-1][0],
            line_items=[ExtractedLineItem(description="Widget A", quantity=2, unit_price=50, amount=100),
                        ExtractedLineItem(description="Widget B", quantity=1, unit_price=20, amount=20)])])

    monkeypatch.setattr(extract, "extract_invoices", fake_extract)
    monkeypatch.setattr(embed, "embed", lambda texts: [[0.01] * 384 for _ in texts])


@pytest.fixture
def client(env):
    from fastapi.testclient import TestClient

    from app.api.deps import get_queue
    from app.main import app

    enqueued = []

    class FakeQueue:
        async def enqueue_job(self, name, *args):
            enqueued.append((name, args))
            return SimpleNamespace(job_id="test")

    app.dependency_overrides[get_queue] = lambda: FakeQueue()
    with TestClient(app) as c:
        c.enqueued = enqueued
        yield c
    app.dependency_overrides.clear()


def _upload(client, name, data):
    r = client.post("/api/documents", files=[("files", (name, data))])
    assert r.status_code == 200
    return r.json()[0]


def test_upload_process_and_results(client, pdf_factory):
    from app.pipeline.runner import process_document

    data = open(pdf_factory([INVOICE_TEXT]), "rb").read()
    res = _upload(client, "inv.pdf", data)
    doc_id = res["document"]["id"]
    assert client.enqueued[-1][0] == "process_document_task"

    process_document(uuid.UUID(doc_id))
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "completed" and doc["progress"] == 1.0
    assert {j["stage"] for j in doc["jobs"]} >= {"text", "extract", "validate", "index", "link"}

    inv = client.get(f"/api/documents/{doc_id}/results").json()["invoices"][0]
    assert inv["invoice_number"] == "INV-1001" and inv["issues"] == [] and len(inv["line_items"]) == 2

    # duplicate upload is detected by content hash
    assert _upload(client, "same.pdf", data)["duplicate"] is True


def test_validation_flags_and_manual_correction(client, pdf_factory):
    from app.pipeline.runner import process_document

    data = open(pdf_factory([INVOICE_TEXT + "\nTAMPERED"], name="t.pdf"), "rb").read()
    doc_id = _upload(client, "tampered.pdf", data)["document"]["id"]
    process_document(uuid.UUID(doc_id))
    assert client.get(f"/api/documents/{doc_id}").json()["status"] == "needs_review"
    inv = client.get(f"/api/documents/{doc_id}/results").json()["invoices"][0]
    rules = {i["rule"] for i in inv["issues"]}
    assert "total_mismatch" in rules and "duplicate_invoice" in rules

    fixed = client.patch(f"/api/invoices/{inv['id']}", json={"changes": {"total": "144.00"}, "note": "checked"}).json()
    assert "total_mismatch" not in {i["rule"] for i in fixed["issues"]}
    assert fixed["corrections"][0]["source"] == "user"


def test_spreadsheet_creates_cross_check(client, tmp_path):
    from app.pipeline.runner import process_document

    csv = b"Invoice No,Vendor,Net Amount,VAT,Total\nINV-1001,ACME Supplies Ltd,120.00,24.00,141.00\n"
    doc_id = _upload(client, "ledger.csv", csv)["document"]["id"]
    cross_checks = process_document(uuid.UUID(doc_id))
    assert cross_checks, "PDF invoice and ledger row share a number, so a cross-check must be created"
    listed = client.get("/api/cross-checks").json()
    assert any(c["status"] == "queued" for c in listed)
    sides = {listed[0]["a"]["filename"], listed[0]["b"]["filename"]}
    assert "ledger.csv" in sides and any(f.endswith(".pdf") for f in sides)
    ledger_side = next(x for x in (listed[0]["a"], listed[0]["b"]) if x["source"] == "spreadsheet")
    assert ledger_side["location"] == "sheet csv, row 2" and ledger_side["invoice_number"] == "INV-1001"
    # The ledger has no customer/date/currency columns: no "missing" warnings for those.
    inv = client.get(f"/api/documents/{doc_id}/results").json()["invoices"][0]
    assert not {i["field"] for i in inv["issues"] if i["rule"] == "missing_field"} & {"customer_name", "invoice_date", "currency"}


def test_corrupted_file_marks_document_failed(client):
    from app.pipeline.ingest import CorruptFileError
    from app.pipeline.runner import process_document

    doc_id = _upload(client, "broken.pdf", b"%PDF-1.7\n totally broken")["document"]["id"]
    with pytest.raises(CorruptFileError):
        process_document(uuid.UUID(doc_id))
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "failed" and "Cannot open PDF" in doc["error"]

    r = client.post("/api/documents/reprocess-failed").json()
    assert any(d["id"] == doc_id for d in r)


def test_rejects_unsupported_upload(client):
    res = _upload(client, "x.exe", b"MZ\x90\x00")
    assert res["error"] and res["document"] is None


def test_search_keyword(client):
    hits = client.get("/api/search", params={"q": "Globex", "mode": "keyword"}).json()
    assert hits and hits[0]["filename"].endswith(".pdf")


def test_invoice_filters(client):
    rows = client.get("/api/invoices", params={"supplier": "acme", "min_total": 100}).json()
    assert rows and all(r["supplier_name"].lower().startswith("acme") for r in rows)
