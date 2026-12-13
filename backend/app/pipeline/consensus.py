"""Double extraction: compare two independent readings of the same invoice, field by field.

Fields where both passes agree are treated as verified. Fields where they disagree are "disputed" and go to
the referee agent, which looks at the original page. This is what lets auto-approved data reach very high
accuracy: a value is only trusted without a person when two independent readings (or the referee) agree.
"""
import re
from decimal import Decimal, InvalidOperation

from app.pipeline.validate import normalize_invoice_number
from app.schemas import ExtractedInvoice

FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency")
MONEY = {"subtotal", "tax", "total"}

# Confidence labels stored per field in Invoice.field_confidence
AGREED, REFEREE, DISPUTED, UNCERTAIN, SINGLE, USER = "agreed", "referee", "disputed", "uncertain", "single", "user"


def _text(v) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(v).upper()) if v not in (None, "") else ""


def same_value(field: str, a, b) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    if a in (None, "") or b in (None, ""):
        return False
    if field in MONEY:
        try:
            return abs(Decimal(str(a)) - Decimal(str(b))) <= Decimal("0.01")
        except InvalidOperation:
            return False
    if field == "invoice_number":
        return normalize_invoice_number(str(a)) == normalize_invoice_number(str(b))
    if field in ("invoice_date", "currency"):
        return str(a).strip().upper() == str(b).strip().upper()
    return _text(a) == _text(b)


def pair(first: list[ExtractedInvoice], second: list[ExtractedInvoice]) -> list[tuple[ExtractedInvoice, ExtractedInvoice | None]]:
    """Match each invoice of the first pass to one of the second: same number, else same first page, else order."""
    left = list(second)
    out = []
    for i, inv in enumerate(first):
        match = next((o for o in left if inv.invoice_number and same_value("invoice_number", inv.invoice_number, o.invoice_number)), None)
        if match is None:
            match = next((o for o in left if o.page_start and o.page_start == inv.page_start), None)
        if match is None and len(first) == len(second) and left:
            match = left[0]
        if match is not None:
            left.remove(match)
        out.append((inv, match))
    # Invoices only the second pass found are kept too; merge() marks them as single readings.
    out.extend((extra, None) for extra in left)
    return out


def merge(a: ExtractedInvoice, b: ExtractedInvoice | None) -> tuple[ExtractedInvoice, dict[str, str], dict[str, list]]:
    """Returns (merged invoice, confidence per field, disputes {field: [value_a, value_b]})."""
    if b is None:
        conf = {f: SINGLE for f in FIELDS}
        conf.update({f: UNCERTAIN for f in a.uncertain_fields if f in FIELDS})
        return a, conf, {}
    conf: dict[str, str] = {}
    disputes: dict[str, list] = {}
    flagged = set(a.uncertain_fields) | set(b.uncertain_fields)
    for f in FIELDS:
        va, vb = getattr(a, f), getattr(b, f)
        if same_value(f, va, vb):
            conf[f] = UNCERTAIN if f in flagged and va not in (None, "") else AGREED
        else:
            conf[f] = DISPUTED
            disputes[f] = [va, vb]
    merged = a.model_copy(deep=True)
    # Fill a value only one pass found; it stays disputed, so the referee or a person confirms it.
    for f, (va, vb) in disputes.items():
        if va in (None, "") and vb not in (None, ""):
            setattr(merged, f, vb)
    return merged, conf, disputes
