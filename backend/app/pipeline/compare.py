"""Deterministic field-by-field comparison used for PDF<->PDF and PDF<->Excel cross-verification.

The agent calls this through an MCP tool and explains the result; it never does the arithmetic itself.
"""
from decimal import Decimal

from app.pipeline.validate import normalize_invoice_number

TEXT_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency")
MONEY_FIELDS = ("subtotal", "tax", "total")


def _norm_text(v) -> str | None:
    return " ".join(str(v).lower().split()) if v not in (None, "") else None


def compare_records(a: dict, b: dict, tolerance: Decimal = Decimal("0.02"),
                    skip: set[str] | frozenset = frozenset()) -> list[dict]:
    """skip: fields one side cannot have (e.g. a ledger with no customer column) - not a disagreement."""
    diffs: list[dict] = []
    for f in TEXT_FIELDS:
        if f in skip:
            continue
        va, vb = a.get(f), b.get(f)
        if f == "invoice_number":
            na, nb = normalize_invoice_number(va), normalize_invoice_number(vb)
        else:
            na, nb = _norm_text(va), _norm_text(vb)
        if na is None or nb is None:
            if na != nb:
                diffs.append({"field": f, "a": va, "b": vb, "kind": "missing_on_one_side"})
        elif na != nb:
            diffs.append({"field": f, "a": va, "b": vb, "kind": "different"})
    for f in MONEY_FIELDS:
        if f in skip:
            continue
        va, vb = a.get(f), b.get(f)
        if va is None or vb is None:
            if va != vb:
                diffs.append({"field": f, "a": _s(va), "b": _s(vb), "kind": "missing_on_one_side"})
        elif abs(Decimal(str(va)) - Decimal(str(vb))) > tolerance:
            diffs.append({"field": f, "a": _s(va), "b": _s(vb), "kind": "different",
                          "delta": str(Decimal(str(vb)) - Decimal(str(va)))})
    return diffs


def _s(v):
    return None if v is None else str(v)
