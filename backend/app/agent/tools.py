"""In-process MCP tools for the verification agent.

The agent gets read-only views of the data plus exactly one write: proposing a correction, which a human
must approve. No shell, no filesystem, no raw SQL.
"""
import base64
import json
import uuid
from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Correction, Document, Invoice, Page
from app.pipeline.compare import compare_records
from app.pipeline.page_images import NoPageImageError, render_page, render_region
from app.pipeline.validate import normalize_invoice_number
from app.search import hybrid_search
from app.services import EDITABLE_FIELDS, compare_skip, invoice_as_dict

SERVER_NAME = "docintel"
MAX_PAGES_PER_CALL = 10
MAX_CHARS_PER_PAGE = 6000


def _ok(payload: Any) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, default=str, indent=1)}]}


def _err(msg: str) -> dict:
    return {"content": [{"type": "text", "text": msg}], "is_error": True}


def _uuid(v: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(v))
    except ValueError:
        return None


def _invoice_payload(inv: Invoice, doc: Document) -> dict:
    return {
        "invoice_id": str(inv.id), "document_id": str(inv.document_id), "filename": doc.filename,
        "source": inv.source, "pages": [inv.page_start, inv.page_end], "sheet": inv.sheet_name,
        "row": inv.row_index, **invoice_as_dict(inv),
        "line_items": [{"description": li.description, "quantity": li.quantity, "unit_price": li.unit_price,
                        "amount": li.amount} for li in inv.line_items],
        "validation_issues": [{"rule": i.rule, "severity": i.severity, "message": i.message}
                              for i in inv.issues if not i.resolved],
        "uncertain_fields": [f for f, c in (inv.field_confidence or {}).items() if c == "uncertain"],
    }


@tool("get_invoice", "Get one extracted invoice record with its line items and open validation issues.",
      {"invoice_id": str})
async def get_invoice(args: dict[str, Any]) -> dict:
    inv_id = _uuid(args["invoice_id"])
    with SessionLocal() as db:
        inv = db.get(Invoice, inv_id) if inv_id else None
        if not inv:
            return _err(f"No invoice {args['invoice_id']}")
        return _ok(_invoice_payload(inv, db.get(Document, inv.document_id)))


@tool("get_document_pages",
      f"Read the extracted text of pages (or spreadsheet sheets) of a document. At most {MAX_PAGES_PER_CALL} pages per call.",
      {"type": "object",
       "properties": {"document_id": {"type": "string"}, "page_start": {"type": "integer", "minimum": 1},
                      "page_end": {"type": "integer", "minimum": 1}},
       "required": ["document_id", "page_start", "page_end"]})
async def get_document_pages(args: dict[str, Any]) -> dict:
    doc_id = _uuid(args["document_id"])
    start = int(args["page_start"])
    end = min(int(args["page_end"]), start + MAX_PAGES_PER_CALL - 1)
    with SessionLocal() as db:
        pages = db.scalars(select(Page).where(Page.document_id == doc_id, Page.page_no.between(start, end))
                           .order_by(Page.page_no)).all()
        if not pages:
            return _err("No pages found for that document/page range")
        return _ok([{"page": p.page_no, "sheet": p.sheet_name, "method": p.method,
                     "ocr_confidence": p.ocr_confidence, "text": p.text[:MAX_CHARS_PER_PAGE]} for p in pages])


@tool("find_invoices", "Find invoice records by invoice number and/or supplier name (partial match). Max 20 results.",
      {"type": "object",
       "properties": {"invoice_number": {"type": "string"}, "supplier_name": {"type": "string"}},
       "required": []})
async def find_invoices(args: dict[str, Any]) -> dict:
    stmt = select(Invoice, Document).join(Document, Document.id == Invoice.document_id)
    if args.get("invoice_number"):
        stmt = stmt.where(Invoice.invoice_number_norm == normalize_invoice_number(args["invoice_number"]))
    if args.get("supplier_name"):
        stmt = stmt.where(Invoice.supplier_name.ilike(f"%{args['supplier_name']}%"))
    if not (args.get("invoice_number") or args.get("supplier_name")):
        return _err("Give invoice_number or supplier_name")
    with SessionLocal() as db:
        rows = db.execute(stmt.limit(20)).all()
        return _ok([{"invoice_id": str(i.id), "filename": d.filename, "source": i.source,
                     "invoice_number": i.invoice_number, "supplier_name": i.supplier_name, "total": i.total,
                     "currency": i.currency} for i, d in rows])


@tool("search_documents", "Hybrid keyword + semantic search over all processed document text. Returns page snippets.",
      {"query": str})
async def search_documents(args: dict[str, Any]) -> dict:
    with SessionLocal() as db:
        return _ok(hybrid_search(db, args["query"], limit=10))


@tool("compare_invoices",
      "Deterministic field-by-field comparison of two invoice records (numbers compared exactly with a small rounding tolerance).",
      {"invoice_a_id": str, "invoice_b_id": str})
async def compare_invoices(args: dict[str, Any]) -> dict:
    with SessionLocal() as db:
        a = db.get(Invoice, _uuid(args["invoice_a_id"]))
        b = db.get(Invoice, _uuid(args["invoice_b_id"]))
        if not a or not b:
            return _err("Both invoice ids must exist")
        skip = compare_skip(a, b)
        return _ok({"differences": compare_records(invoice_as_dict(a), invoice_as_dict(b), skip=skip),
                    "not_compared": sorted(skip)})


def _image(jpg: bytes, caption: str) -> dict:
    return {"content": [{"type": "image", "data": base64.b64encode(jpg).decode(), "mimeType": "image/jpeg"},
                        {"type": "text", "text": caption}]}


def _doc_for(document_id: str):
    with SessionLocal() as db:
        doc = db.get(Document, _uuid(document_id)) if _uuid(document_id) else None
        return (doc.storage_path, doc.file_type) if doc else None


@tool("view_page", "See the original page as an image (the real document, not OCR text). Use it to locate where a value is.",
      {"type": "object",
       "properties": {"document_id": {"type": "string"}, "page": {"type": "integer", "minimum": 1}},
       "required": ["document_id", "page"]})
async def view_page(args: dict[str, Any]) -> dict:
    found = _doc_for(args["document_id"])
    if not found:
        return _err("Unknown document")
    try:
        jpg = render_page(*found, int(args["page"]), max_px=1400)
    except NoPageImageError as e:
        return _err(str(e))
    return _image(jpg, f"Page {args['page']}. To read a small area closely, call zoom_page with its position as fractions of the page.")


@tool("zoom_page",
      "Zoom into part of a page at high resolution to read small or blurry text (totals, dates, numbers). "
      "Give the region as fractions of the page: left, top, right, bottom between 0 and 1 "
      "(e.g. the bottom-right quarter is 0.5, 0.75, 1, 1).",
      {"type": "object",
       "properties": {"document_id": {"type": "string"}, "page": {"type": "integer", "minimum": 1},
                      "left": {"type": "number", "minimum": 0, "maximum": 1}, "top": {"type": "number", "minimum": 0, "maximum": 1},
                      "right": {"type": "number", "minimum": 0, "maximum": 1}, "bottom": {"type": "number", "minimum": 0, "maximum": 1}},
       "required": ["document_id", "page", "left", "top", "right", "bottom"]})
async def zoom_page(args: dict[str, Any]) -> dict:
    found = _doc_for(args["document_id"])
    if not found:
        return _err("Unknown document")
    box = (float(args["left"]), float(args["top"]), float(args["right"]), float(args["bottom"]))
    try:
        jpg = render_region(*found, int(args["page"]), box)
    except NoPageImageError as e:
        return _err(str(e))
    return _image(jpg, f"Zoomed region {box} of page {args['page']}.")


@tool("propose_correction",
      "Suggest a corrected value for one field of an invoice. A human must approve it. "
      "evidence must quote the source text that shows the correct value.",
      {"type": "object",
       "properties": {"invoice_id": {"type": "string"},
                      "field": {"type": "string", "enum": list(EDITABLE_FIELDS)},
                      "value": {"type": ["string", "number", "null"]},
                      "evidence": {"type": "string", "minLength": 5}},
       "required": ["invoice_id", "field", "value", "evidence"]})
async def propose_correction(args: dict[str, Any]) -> dict:
    with SessionLocal() as db:
        inv = db.get(Invoice, _uuid(args["invoice_id"]))
        if not inv:
            return _err("Unknown invoice")
        c = Correction(invoice_id=inv.id, field=args["field"], old_value=str(getattr(inv, args["field"])),
                       new_value=None if args["value"] is None else str(args["value"]),
                       source="agent", evidence=args["evidence"][:2000], status="pending")
        db.add(c)
        db.commit()
        return _ok({"correction_id": c.id, "status": "pending human approval"})


TOOLS = [get_invoice, get_document_pages, view_page, zoom_page, find_invoices, search_documents, compare_invoices,
         propose_correction]
READ_ONLY_TOOLS = [t for t in TOOLS if t is not propose_correction]
# The referee only needs to look at the document; it returns its decision as structured output.
REFEREE_TOOLS = [get_document_pages, view_page, zoom_page]


def build_server(tools=TOOLS):
    return create_sdk_mcp_server(name=SERVER_NAME, version="1.0.0", tools=tools)


def tool_names(tools=TOOLS) -> list[str]:
    return [f"mcp__{SERVER_NAME}__{t.name}" for t in tools]
