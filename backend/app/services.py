"""Persistence helpers shared by the pipeline, the API and the agent tools."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import CrossCheck, DocStatus, Document, Invoice, LineItem, ValidationIssue
from app.pipeline.validate import Issue, needs_review, normalize_invoice_number, validate_invoice

EDITABLE_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name",
                   "subtotal", "tax", "total", "currency")
MONEY = {"subtotal", "tax", "total"}


def invoice_as_dict(inv: Invoice) -> dict:
    return {f: getattr(inv, f) for f in EDITABLE_FIELDS}


def not_recorded(inv: Invoice) -> set[str]:
    """Fields a spreadsheet record cannot have because its sheet has no column for them.
    Spreadsheet raw_extraction holds exactly the mapped columns."""
    if inv.source != "spreadsheet":
        return set()
    return set(EDITABLE_FIELDS) - set((inv.raw_extraction or {}).keys())


def compare_skip(a: Invoice, b: Invoice) -> set[str]:
    return not_recorded(a) | not_recorded(b)


def to_decimal(v) -> Decimal | None:
    if v is None or v == "":
        return None
    return Decimal(str(v))


def set_field(inv: Invoice, field: str, value) -> None:
    if field not in EDITABLE_FIELDS:
        raise ValueError(f"Field '{field}' cannot be edited")
    if field in MONEY:
        value = to_decimal(value)
    elif value is not None:
        value = str(value).strip() or None
    setattr(inv, field, value)
    if field == "invoice_number":
        inv.invoice_number_norm = normalize_invoice_number(value)


def duplicate_issues(db: Session, inv: Invoice) -> list[Issue]:
    """Same invoice number + supplier seen in another record of the same kind = likely duplicate.
    A PDF invoice matching a spreadsheet row is NOT a duplicate: that pair is a cross-check."""
    if not inv.invoice_number_norm:
        return []
    q = select(Invoice).where(Invoice.invoice_number_norm == inv.invoice_number_norm,
                              Invoice.id != inv.id, Invoice.source == inv.source)
    issues = []
    for other in db.scalars(q):
        same_supplier = (not inv.supplier_name or not other.supplier_name
                         or inv.supplier_name.strip().lower() == other.supplier_name.strip().lower())
        if same_supplier:
            issues.append(Issue("duplicate_invoice", "error",
                                f"Possible duplicate: invoice {inv.invoice_number} from this supplier was already uploaded",
                                "invoice_number"))
    return issues


def revalidate(db: Session, inv: Invoice, uncertain_fields: list[str] | None = None) -> list[Issue]:
    tol = Decimal(str(get_settings().money_tolerance))
    items = [{"quantity": li.quantity, "unit_price": li.unit_price, "amount": li.amount} for li in inv.line_items]
    if uncertain_fields is None:
        uncertain_fields = [f for f, c in (inv.field_confidence or {}).items() if c == "uncertain"]
    issues = validate_invoice(invoice_as_dict(inv), items, tol, uncertain_fields,
                              not_recorded(inv), inv.field_confidence or {}) + duplicate_issues(db, inv)
    inv.issues.clear()
    inv.issues.extend(ValidationIssue(rule=i.rule, severity=i.severity, field=i.field, message=i.message)
                      for i in issues)
    inv.needs_review = needs_review(issues)
    return issues


def refresh_document_status(db: Session, document_id) -> None:
    """Keep a document's status in step with its invoices after any re-check (manual fix, approved suggestion,
    mark as reviewed, rule change). Documents still being read, or that failed, are left alone."""
    doc = db.get(Document, document_id)
    if doc is None or doc.status in (DocStatus.queued, DocStatus.processing, DocStatus.failed):
        return
    db.flush()
    flagged = db.scalar(select(Invoice.id).where(Invoice.document_id == document_id, Invoice.needs_review.is_(True)).limit(1))
    doc.status = DocStatus.needs_review if flagged or doc.error else DocStatus.completed


def cross_check_candidates(db: Session, inv: Invoice) -> list[Invoice]:
    """Records from other documents with the same invoice number (PDF<->PDF, PDF<->Excel)."""
    if not inv.invoice_number_norm:
        return []
    q = select(Invoice).where(Invoice.invoice_number_norm == inv.invoice_number_norm,
                              Invoice.document_id != inv.document_id)
    return list(db.scalars(q))


def ensure_cross_check(db: Session, a: Invoice, b: Invoice) -> CrossCheck | None:
    lo, hi = sorted([a.id, b.id], key=str)
    exists = db.scalar(select(CrossCheck).where(CrossCheck.invoice_a_id == lo, CrossCheck.invoice_b_id == hi))
    if exists:
        return None
    cc = CrossCheck(invoice_a_id=lo, invoice_b_id=hi)
    db.add(cc)
    return cc


def add_line_items(inv: Invoice, items: list[dict]) -> None:
    for pos, li in enumerate(items, 1):
        inv.line_items.append(LineItem(position=pos, description=li.get("description"),
                                       quantity=to_decimal(li.get("quantity")),
                                       unit_price=to_decimal(li.get("unit_price")),
                                       amount=to_decimal(li.get("amount"))))
