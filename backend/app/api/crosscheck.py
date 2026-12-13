import uuid

from arq import ArqRedis
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_queue
from app.db import get_db
from app.models import CrossCheck, Document, Invoice
from app.schemas import CrossCheckIn, CrossCheckOut, CrossCheckSide
from app.services import ensure_cross_check

router = APIRouter(prefix="/api/cross-checks", tags=["cross-verification"])


def _side(inv: Invoice | None, doc: Document | None) -> CrossCheckSide | None:
    if inv is None or doc is None:
        return None
    if inv.source == "spreadsheet":
        location = f"Row {inv.row_index}" if inv.sheet_name in (None, "csv") else f"{inv.sheet_name}, row {inv.row_index}"
    elif inv.page_start == inv.page_end:
        location = f"Page {inv.page_start}"
    else:
        location = f"Pages {inv.page_start}–{inv.page_end}"
    return CrossCheckSide(invoice_id=inv.id, document_id=doc.id, filename=doc.filename, source=inv.source,
                          location=location, invoice_number=inv.invoice_number, total=inv.total,
                          currency=inv.currency)


def _with_sides(db: Session, checks: list[CrossCheck]) -> list[CrossCheckOut]:
    ids = {i for c in checks for i in (c.invoice_a_id, c.invoice_b_id)}
    rows = db.execute(select(Invoice, Document).join(Document, Document.id == Invoice.document_id)
                      .where(Invoice.id.in_(ids))).all() if ids else []
    by_id = {inv.id: (inv, doc) for inv, doc in rows}
    out = []
    for c in checks:
        item = CrossCheckOut.model_validate(c)
        item.a = _side(*by_id.get(c.invoice_a_id, (None, None)))
        item.b = _side(*by_id.get(c.invoice_b_id, (None, None)))
        out.append(item)
    return out


@router.get("", response_model=list[CrossCheckOut])
def list_cross_checks(status: str | None = None, db: Session = Depends(get_db)):
    stmt = select(CrossCheck).order_by(CrossCheck.created_at.desc())
    if status:
        stmt = stmt.where(CrossCheck.status == status)
    return _with_sides(db, list(db.scalars(stmt.limit(200))))


@router.post("", response_model=CrossCheckOut, status_code=202)
async def create_cross_check(body: CrossCheckIn, db: Session = Depends(get_db), queue: ArqRedis = Depends(get_queue)):
    """Manually pair two records (e.g. an invoice PDF and a ledger row) for agent cross-verification."""
    a, b = db.get(Invoice, body.invoice_a_id), db.get(Invoice, body.invoice_b_id)
    if not a or not b or a.id == b.id:
        raise HTTPException(422, "Need two different existing invoices")
    cc = ensure_cross_check(db, a, b)
    if cc is None:
        lo, hi = sorted([a.id, b.id], key=str)
        cc = db.scalar(select(CrossCheck).where(CrossCheck.invoice_a_id == lo, CrossCheck.invoice_b_id == hi))
        cc.status = "queued"
    db.commit()
    await queue.enqueue_job("cross_check_task", str(cc.id))
    return _with_sides(db, [cc])[0]


@router.get("/{cross_check_id}", response_model=CrossCheckOut)
def get_cross_check(cross_check_id: uuid.UUID, db: Session = Depends(get_db)):
    cc = db.get(CrossCheck, cross_check_id)
    if not cc:
        raise HTTPException(404)
    return _with_sides(db, [cc])[0]
