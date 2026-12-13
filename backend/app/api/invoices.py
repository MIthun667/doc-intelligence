import uuid
from decimal import Decimal, InvalidOperation

from arq import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_queue
from app.db import get_db
from app.models import Correction, Document, Invoice
from app.schemas import CorrectionIn, CorrectionOut, InvoiceDetail, InvoiceListItem
from app.services import EDITABLE_FIELDS, refresh_document_status, revalidate, set_field

router = APIRouter(prefix="/api", tags=["invoices"])


@router.get("/invoices", response_model=list[InvoiceListItem])
def list_invoices(supplier: str | None = Query(None, max_length=200), invoice_number: str | None = None,
                  currency: str | None = None, needs_review: bool | None = None,
                  min_total: Decimal | None = None, max_total: Decimal | None = None,
                  date_from: str | None = None, date_to: str | None = None,
                  limit: int = Query(50, le=500), offset: int = 0, db: Session = Depends(get_db)):
    """Keyword/structured filtering over extracted invoices."""
    stmt = (select(Invoice, Document.filename).join(Document, Document.id == Invoice.document_id)
            .options(selectinload(Invoice.issues)).order_by(Invoice.created_at.desc()))
    if supplier:
        stmt = stmt.where(Invoice.supplier_name.ilike(f"%{supplier}%"))
    if invoice_number:
        stmt = stmt.where(Invoice.invoice_number.ilike(f"%{invoice_number}%"))
    if currency:
        stmt = stmt.where(Invoice.currency == currency.upper())
    if needs_review is not None:
        stmt = stmt.where(Invoice.needs_review == needs_review)
    if min_total is not None:
        stmt = stmt.where(Invoice.total >= min_total)
    if max_total is not None:
        stmt = stmt.where(Invoice.total <= max_total)
    if date_from:
        stmt = stmt.where(Invoice.invoice_date >= date_from)
    if date_to:
        stmt = stmt.where(Invoice.invoice_date <= date_to)
    out = []
    for inv, filename in db.execute(stmt.limit(limit).offset(offset)).all():
        item = InvoiceListItem.model_validate(inv)
        item.filename = filename
        item.issues = [i for i in item.issues if not i.resolved]
        out.append(item)
    return out


def _load(db: Session, invoice_id: uuid.UUID) -> Invoice:
    inv = db.scalar(select(Invoice).where(Invoice.id == invoice_id).options(
        selectinload(Invoice.line_items), selectinload(Invoice.issues), selectinload(Invoice.corrections)))
    if not inv:
        raise HTTPException(404, "Invoice not found")
    return inv


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetail)
def get_invoice(invoice_id: uuid.UUID, db: Session = Depends(get_db)):
    return _load(db, invoice_id)


@router.patch("/invoices/{invoice_id}", response_model=InvoiceDetail)
def correct_invoice(invoice_id: uuid.UUID, body: CorrectionIn, db: Session = Depends(get_db)):
    """Manual correction: every change is logged in `corrections`, then validation re-runs."""
    inv = _load(db, invoice_id)
    unknown = set(body.changes) - set(EDITABLE_FIELDS)
    if unknown:
        raise HTTPException(422, f"Not editable: {sorted(unknown)}")
    for field, value in body.changes.items():
        old = getattr(inv, field)
        try:
            set_field(inv, field, value)
        except (InvalidOperation, ValueError) as e:
            raise HTTPException(422, f"Bad value for {field}: {e}") from e
        inv.corrections.append(Correction(field=field, old_value=None if old is None else str(old),
                                          new_value=None if value is None else str(value),
                                          source="user", evidence=body.note, status="applied"))
        (inv.field_confidence or {}).pop(field, None)  # a human confirmed it
    inv.field_confidence = dict(inv.field_confidence or {})
    revalidate(db, inv)
    refresh_document_status(db, inv.document_id)
    db.commit()
    return _load(db, invoice_id)


@router.post("/corrections/{correction_id}/{action}", response_model=CorrectionOut)
def decide_correction(correction_id: int, action: str, db: Session = Depends(get_db)):
    """Approve or reject a correction the agent proposed."""
    if action not in ("approve", "reject"):
        raise HTTPException(404)
    c = db.get(Correction, correction_id)
    if not c or c.status != "pending":
        raise HTTPException(404, "No pending correction with that id")
    if action == "approve":
        inv = _load(db, c.invoice_id)
        set_field(inv, c.field, c.new_value)
        inv.field_confidence = {k: v for k, v in (inv.field_confidence or {}).items() if k != c.field}
        c.status = "applied"
        revalidate(db, inv)
        refresh_document_status(db, inv.document_id)
    else:
        c.status = "rejected"
    db.commit()
    return c


@router.post("/invoices/{invoice_id}/mark-reviewed", response_model=InvoiceDetail)
def mark_reviewed(invoice_id: uuid.UUID, db: Session = Depends(get_db)):
    """A person checked the invoice against the original and accepts it as it is."""
    inv = _load(db, invoice_id)
    for issue in inv.issues:
        issue.resolved = True
    inv.needs_review = False
    inv.corrections.append(Correction(field="review", old_value="needs review", new_value="reviewed",
                                      source="user", evidence="Marked as reviewed", status="applied"))
    refresh_document_status(db, inv.document_id)
    db.commit()
    return _load(db, invoice_id)


@router.post("/invoices/{invoice_id}/resolve", status_code=202)
async def resolve_with_agent(invoice_id: uuid.UUID, db: Session = Depends(get_db),
                             queue: ArqRedis = Depends(get_queue)):
    """Ask the verification agent to investigate this invoice's validation issues."""
    _load(db, invoice_id)
    job = await queue.enqueue_job("resolve_flags_task", str(invoice_id))
    return {"queued": True, "job_id": job.job_id if job else None}
