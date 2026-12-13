"""Deterministic validation rules. Pure functions so they are trivial to unit-test.

The LLM never decides whether numbers add up: that is done here, exactly, with Decimal.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "total")
RECOMMENDED_FIELDS = ("customer_name", "subtotal", "tax", "currency")
ISO_CURRENCIES = {
    "USD", "EUR", "GBP", "BDT", "INR", "JPY", "CNY", "AUD", "CAD", "CHF", "SEK", "NOK", "DKK", "SGD",
    "HKD", "AED", "SAR", "PKR", "MYR", "THB", "IDR", "PHP", "NZD", "ZAR", "BRL", "MXN", "KRW", "TRY", "PLN",
}


@dataclass(frozen=True)
class Issue:
    rule: str
    severity: str  # error | warning
    message: str
    field: str | None = None


LABELS = {
    "invoice_number": "Invoice number", "invoice_date": "Invoice date", "supplier_name": "Supplier",
    "customer_name": "Customer", "subtotal": "Subtotal", "tax": "Tax", "total": "Total", "currency": "Currency",
}


def label(field: str) -> str:
    """Human name for a field, including line-item paths like 'line_items[2].unit_price'."""
    m = re.fullmatch(r"line_items\[(\d+)\]\.(\w+)", field)
    if m:
        return f"Line {int(m.group(1)) + 1} {m.group(2).replace('_', ' ')}"
    return LABELS.get(field, field.replace("_", " ").capitalize())


def money(v: Decimal) -> str:
    return f"{v:,.2f}"


def _d(v) -> Decimal | None:
    if v is None:
        return None
    return v if isinstance(v, Decimal) else Decimal(str(v))


def validate_invoice(inv: dict, line_items: list[dict], tolerance: Decimal = Decimal("0.02"),
                     uncertain_fields: list[str] | None = None,
                     not_recorded: set[str] | frozenset = frozenset()) -> list[Issue]:
    """not_recorded: fields the source has no place for (a spreadsheet without that column)."""
    issues: list[Issue] = []

    for f in REQUIRED_FIELDS:
        if inv.get(f) in (None, "") and f not in not_recorded:
            issues.append(Issue("missing_field", "error", f"{label(f)} is missing", f))
    for f in RECOMMENDED_FIELDS:
        if inv.get(f) in (None, "") and f not in not_recorded:
            issues.append(Issue("missing_field", "warning", f"{label(f)} is missing", f))

    subtotal, tax, total = _d(inv.get("subtotal")), _d(inv.get("tax")), _d(inv.get("total"))

    for name, val in (("subtotal", subtotal), ("tax", tax), ("total", total)):
        if val is not None and val < 0:
            issues.append(Issue("negative_amount", "warning", f"{label(name)} is negative ({money(val)}). Is this a credit note?", name))
    if tax is not None and subtotal not in (None, Decimal(0)) and subtotal > 0:
        rate = tax / subtotal
        if rate > Decimal("0.5"):
            issues.append(Issue("implausible_tax_rate", "warning", f"Tax is {rate:.0%} of the subtotal, which is unusually high", "tax"))

    if subtotal is not None and tax is not None and total is not None:
        if abs(subtotal + tax - total) > tolerance:
            issues.append(Issue("total_mismatch", "error",
                                f"Total doesn't add up: {money(subtotal)} + {money(tax)} tax = {money(subtotal + tax)}, "
                                f"but the total shows {money(total)}", "total"))
    elif subtotal is not None and tax is None and total is not None and abs(subtotal - total) > tolerance:
        issues.append(Issue("total_mismatch", "warning",
                            f"No tax shown, but the subtotal ({money(subtotal)}) differs from the total ({money(total)})", "total"))

    amounts = [_d(li.get("amount")) for li in line_items]
    if line_items and all(a is not None for a in amounts):
        line_sum = sum(amounts, Decimal(0))
        target = subtotal if subtotal is not None else total
        if target is not None and abs(line_sum - target) > tolerance * max(1, len(amounts)):
            which = "subtotal" if subtotal is not None else "total"
            issues.append(Issue("line_items_mismatch", "error",
                                f"Line items add up to {money(line_sum)}, but the {which} shows {money(target)}", which))
    for i, li in enumerate(line_items, 1):
        q, p, a = _d(li.get("quantity")), _d(li.get("unit_price")), _d(li.get("amount"))
        if q is not None and p is not None and a is not None and abs(q * p - a) > tolerance:
            issues.append(Issue("line_item_math", "warning", f"Line {i}: {q.normalize():f} × {money(p)} = {money(q * p)}, but the line shows {money(a)}"))

    d = inv.get("invoice_date")
    if d:
        try:
            parsed = date.fromisoformat(str(d))
            if parsed > date.today():
                issues.append(Issue("future_date", "warning", f"Invoice date {d} is in the future", "invoice_date"))
            elif parsed.year < 2000:
                issues.append(Issue("implausible_date", "warning", f"Invoice date {d} looks too old to be right", "invoice_date"))
        except ValueError:
            issues.append(Issue("invalid_date", "error", f"Invoice date \"{d}\" isn't a valid date", "invoice_date"))

    cur = inv.get("currency")
    if cur and str(cur).upper() not in ISO_CURRENCIES and not re.fullmatch(r"[A-Z]{3}", str(cur)):
        issues.append(Issue("invalid_currency", "warning", f"\"{cur}\" isn't a recognised currency code", "currency"))

    for f in uncertain_fields or []:
        issues.append(Issue("low_confidence", "warning", f"{label(f)} was hard to read. Please check it", f))

    return issues


def normalize_invoice_number(n: str | None) -> str | None:
    if not n:
        return None
    return re.sub(r"[\s\-_/.#]", "", n).upper().lstrip("0") or "0"


def needs_review(issues: list[Issue]) -> bool:
    return any(i.severity == "error" or i.rule == "low_confidence" for i in issues)
