"""Pydantic schemas: the LLM extraction contract and the API response shapes."""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

INVOICE_FIELDS = (
    "invoice_number", "invoice_date", "supplier_name", "customer_name",
    "subtotal", "tax", "total", "currency",
)


# ---------- LLM extraction contract (sent to Claude as the output schema) ----------

class ExtractedLineItem(BaseModel):
    description: str | None = Field(None, description="Item text exactly as printed")
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = Field(None, description="Line total as printed")


class ExtractedInvoice(BaseModel):
    invoice_number: str | None = Field(None, description="Exactly as printed; null if not present")
    invoice_date: str | None = Field(None, description="ISO 8601 YYYY-MM-DD; null if absent or ambiguous")
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = Field(None, description="ISO 4217 code; null unless stated or shown by an unambiguous symbol")
    line_items: list[ExtractedLineItem] = Field(default_factory=list)
    page_start: int | None = Field(None, description="First page number of this invoice, from the [PAGE n] markers")
    page_end: int | None = None
    uncertain_fields: list[str] = Field(
        default_factory=list,
        description="Names of fields whose value was hard to read, ambiguous or inferred",
    )
    notes: str | None = Field(None, description="Short note on anything unusual; null otherwise")


class ExtractionResult(BaseModel):
    invoices: list[ExtractedInvoice] = Field(
        default_factory=list, description="Every invoice or receipt found; empty if the text contains none"
    )


# ---------- API shapes ----------

class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class JobOut(ORM):
    id: int
    kind: str
    stage: str | None
    status: str
    attempt: int
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None


class DocumentOut(ORM):
    id: uuid.UUID
    filename: str
    file_type: str
    size_bytes: int
    page_count: int | None
    status: str
    progress: float
    error: str | None
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentOut):
    jobs: list[JobOut] = []


class UploadResult(BaseModel):
    document: DocumentOut | None = None
    filename: str
    duplicate: bool = False
    error: str | None = None


class LineItemOut(ORM):
    position: int
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    amount: Decimal | None


class IssueOut(ORM):
    id: int
    rule: str
    severity: str
    field: str | None
    message: str
    resolved: bool


class CorrectionOut(ORM):
    id: int
    field: str
    old_value: str | None
    new_value: str | None
    source: str
    evidence: str | None
    status: str
    created_at: datetime


class InvoiceOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    source: str
    page_start: int | None
    page_end: int | None
    sheet_name: str | None
    row_index: int | None
    invoice_number: str | None
    invoice_date: str | None
    supplier_name: str | None
    customer_name: str | None
    subtotal: Decimal | None
    tax: Decimal | None
    total: Decimal | None
    currency: str | None
    field_confidence: dict
    needs_review: bool


class InvoiceListItem(InvoiceOut):
    filename: str | None = None
    issues: list[IssueOut] = []


class InvoiceDetail(InvoiceOut):
    line_items: list[LineItemOut] = []
    issues: list[IssueOut] = []
    corrections: list[CorrectionOut] = []


class DocumentResults(BaseModel):
    document: DocumentOut
    invoices: list[InvoiceDetail]


class CorrectionIn(BaseModel):
    """Map of field -> new value (string, number or null)."""
    changes: dict[str, str | float | None]
    note: str | None = None


class SearchHit(BaseModel):
    document_id: uuid.UUID
    filename: str
    page_no: int
    snippet: str
    score: float


class CrossCheckIn(BaseModel):
    invoice_a_id: uuid.UUID
    invoice_b_id: uuid.UUID


class CrossCheckSide(BaseModel):
    invoice_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    source: str
    location: str          # "pages 2-3" or "sheet AP Ledger, row 6"
    invoice_number: str | None
    total: Decimal | None
    currency: str | None


class CrossCheckOut(ORM):
    id: uuid.UUID
    invoice_a_id: uuid.UUID
    invoice_b_id: uuid.UUID
    a: CrossCheckSide | None = None
    b: CrossCheckSide | None = None
    status: str
    diffs: list
    agent_summary: str | None
    cost_usd: float | None
    created_at: datetime


SearchMode = Literal["keyword", "semantic", "hybrid"]
