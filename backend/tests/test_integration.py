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

    from app.config import get_settings

    def fake_extract(pages, client=None, images=None, model=None):
        fake_extract.images_seen.append([n for n, _ in images or []])
        text = " ".join(t for _, t in pages)
        if "INV-1001" not in text:
            return ExtractionResult(invoices=[])
        total = 150.0 if "TAMPERED" in text else 144.0
        if "DISPUTE" in text and model == get_settings().second_pass_model:
            total = 141.0  # the second reading disagrees on the total
        return ExtractionResult(invoices=[ExtractedInvoice(
            invoice_number="INV-1001", invoice_date="2025-03-14", supplier_name="ACME Supplies Ltd",
            customer_name="Globex Corp", subtotal=120.0, tax=24.0, total=total, currency="EUR",
            page_start=pages[0][0], page_end=pages[-1][0],
            line_items=[ExtractedLineItem(description="Widget A", quantity=2, unit_price=50, amount=100),
                        ExtractedLineItem(description="Widget B", quantity=1, unit_price=20, amount=20)])])

    fake_extract.images_seen = []
    from app.agent import verifier
    fake_extract.referee_calls = []

    def fake_referee(document_id, invoice_id, pages, disputes, number):
        fake_extract.referee_calls.append(disputes)
        sure = "UNSURE" not in str(fake_extract.referee_mode)
        return {f: {"field": f, "value": "144.00" if sure else None, "sure": sure, "evidence": "TOTAL 144.00 bottom right"}
                for f in disputes}

    fake_extract.referee_mode = "sure"
    monkeypatch.setattr(verifier, "referee", fake_referee)
    monkeypatch.setattr(extract, "extract_invoices", fake_extract)
    monkeypatch.setattr(extract, "transcribe_image", lambda png, client=None: "Receipt No: R-77 Total 9.00")
    from app.pipeline import ocr
    monkeypatch.setattr(ocr, "tesseract_available", lambda: False)  # force the scanned-page path
    return fake_extract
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

    img = client.get(f"/api/documents/{doc_id}/pages/1/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/documents/{doc_id}/pages/9/image").status_code == 404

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

    reviewed = client.post(f"/api/invoices/{inv['id']}/mark-reviewed").json()
    # the document follows its invoice: no invoice left to review means the document is done
    assert client.get(f"/api/documents/{doc_id}").json()["status"] == "completed"
    assert reviewed["needs_review"] is False and all(i["resolved"] for i in reviewed["issues"])
    queue = client.get("/api/invoices", params={"needs_review": "true"}).json()
    assert inv["id"] not in {q["id"] for q in queue}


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
    assert ledger_side["location"] == "Row 2" and ledger_side["invoice_number"] == "INV-1001"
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


def test_scanned_image_is_sent_to_extraction_with_its_page_image(client, fakes):
    import io

    from PIL import Image

    from app.pipeline.runner import process_document

    buf = io.BytesIO()
    Image.new("RGB", (600, 900), "white").save(buf, format="PNG")
    doc_id = _upload(client, "receipt.png", buf.getvalue())["document"]["id"]
    process_document(uuid.UUID(doc_id))
    assert fakes.images_seen[-1] == [1], "the scanned page image must reach the extractor"


def test_double_extraction_dispute_settled_by_referee(client, pdf_factory, fakes):
    from app.pipeline.runner import process_document

    data = open(pdf_factory([INVOICE_TEXT.replace("INV-1001", "INV-1001") + "\nDISPUTE"], name="d.pdf"), "rb").read()
    doc_id = _upload(client, "dispute.pdf", data)["document"]["id"]
    process_document(uuid.UUID(doc_id))
    assert fakes.referee_calls[-1] == {"total": [144.0, 141.0]}
    inv = client.get(f"/api/documents/{doc_id}/results").json()["invoices"][0]
    assert inv["field_confidence"]["total"] == "referee" and inv["field_confidence"]["supplier_name"] == "agreed"
    assert "verify" in {j["stage"] for j in client.get(f"/api/documents/{doc_id}").json()["jobs"]}
    assert not any(i["rule"] == "unverified" for i in inv["issues"])


def test_unsettled_dispute_goes_to_review(client, pdf_factory, fakes):
    from app.pipeline.runner import process_document

    fakes.referee_mode = "UNSURE"
    data = open(pdf_factory([INVOICE_TEXT + "\nDISPUTE unsure"], name="u.pdf"), "rb").read()
    doc_id = _upload(client, "unsure.pdf", data)["document"]["id"]
    process_document(uuid.UUID(doc_id))
    inv = client.get(f"/api/documents/{doc_id}/results").json()["invoices"][0]
    assert inv["field_confidence"]["total"] == "disputed" and inv["needs_review"] is True
    assert any(i["rule"] == "unverified" and i["field"] == "total" for i in inv["issues"])


def test_agent_runs_are_recorded_and_listed(client):
    from app.llm import RunResult, record_run

    record_run("referee", "Two readings disagree on total", "claude-opus-5-5",
               RunResult(output={"decisions": []}, cost_usd=0.02, num_turns=3, duration_ms=4200,
                         tool_calls=[{"tool": "view_page", "input": {"page": 1}, "result": "[page image]"}]))
    record_run("cross_check", "x", "claude-opus-5-5", None, error="AgentRunError: error_max_turns")
    cc_id = uuid.uuid4()
    record_run("cross_check", "compare", "claude-opus-5-5",
               RunResult(output={"verdict": "match"}, cost_usd=0.01, num_turns=2, duration_ms=1000), cross_check_id=cc_id)
    only = client.get("/api/agent-runs", params={"cross_check_id": str(cc_id)}).json()
    assert len(only) == 1 and only[0]["cross_check_id"] == str(cc_id)
    runs = client.get("/api/agent-runs").json()
    assert {r["kind"] for r in runs} >= {"referee", "cross_check"}
    stats = client.get("/api/agent-runs/stats").json()
    assert stats["failed"] >= 1 and stats["tool_calls"] >= 1 and stats["by_kind"]["referee"] >= 1


def test_quality_endpoint(client, pdf_factory):
    from app.pipeline.runner import process_document

    data = open(pdf_factory([INVOICE_TEXT + "\nquality"], name="q.pdf"), "rb").read()
    process_document(uuid.UUID(_upload(client, "quality.pdf", data)["document"]["id"]))
    q = client.get("/api/quality").json()
    assert q["invoices"] >= 1 and 0 <= q["straight_through_rate"] <= 1
    assert set(q["field_verification"]) >= {"total", "supplier_name"}
    assert "referee" in q and "corrections" in q and isinstance(q["daily"], list)


def test_rejects_unsupported_upload(client):
    res = _upload(client, "x.exe", b"MZ\x90\x00")
    assert res["error"] and res["document"] is None


def test_search_keyword(client):
    hits = client.get("/api/search", params={"q": "Globex", "mode": "keyword"}).json()
    assert hits and hits[0]["filename"].endswith(".pdf")


def test_invoice_filters(client):
    rows = client.get("/api/invoices", params={"supplier": "acme", "min_total": 100}).json()
    assert rows and all(r["supplier_name"].lower().startswith("acme") for r in rows)
