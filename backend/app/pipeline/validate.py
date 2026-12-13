"""Deterministic validation rules. Pure functions so they are trivial to unit-test.

The LLM never decides whether numbers add up: that is done here, exactly, with Decimal.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

ROUNDING_TOLERANCE = Decimal("0.05")  # largest cash-rounding adjustment treated as normal
REQUIRED_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "total")
# No customer check: receipts never name one, so it would flag almost every receipt.
RECOMMENDED_FIELDS = ("subtotal", "tax", "currency")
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
                     not_recorded: set[str] | frozenset = frozenset(),
                     confidence: dict[str, str] | None = None) -> list[Issue]:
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

    # Cash rounding (e.g. Malaysia rounds totals to 0.05, printed as "Rounding Adj -0.01") moves the total
    # by a few cents. Up to ROUNDING_TOLERANCE that is a note, not an error.
    header_consistent = True
    if subtotal is not None and tax is not None and total is not None:
        gap = abs(subtotal + tax - total)
        if gap > ROUNDING_TOLERANCE:
            header_consistent = False
            issues.append(Issue("total_mismatch", "error",
                                f"Total doesn't add up: {money(subtotal)} + {money(tax)} tax = {money(subtotal + tax)}, "
                                f"but the total shows {money(total)}", "total"))
        elif gap > tolerance:
            issues.append(Issue("rounding_adjustment", "warning",
                                f"Total is {money(total)}, {money(gap)} away from {money(subtotal)} + {money(tax)} tax; "
                                f"likely cash rounding", "total"))
    elif subtotal is not None and tax is None and total is not None and abs(subtotal - total) > tolerance:
        header_consistent = abs(subtotal - total) <= ROUNDING_TOLERANCE
        issues.append(Issue("total_mismatch", "warning",
                            f"No tax shown, but the subtotal ({money(subtotal)}) differs from the total ({money(total)})", "total"))

    amounts = [_d(li.get("amount")) for li in line_items]
    if line_items and all(a is not None for a in amounts):
        line_sum = sum(amounts, Decimal(0))
        target = subtotal if subtotal is not None else total
        if target is not None and abs(line_sum - target) > tolerance * max(1, len(amounts)):
            which = "subtotal" if subtotal is not None else "total"
            # Receipts often carry discount, service-charge or rounding lines that are not separate items, so line
            # items alone don't sum. When the header amounts are consistent, keep it visible as a warning; when the
            # header is inconsistent too, it is an error.
            issues.append(Issue("line_items_mismatch", "warning" if header_consistent else "error",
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

    # Double extraction: only values both readings (or the referee) agree on are trusted without a person.
    conf = confidence or {}
    if any(c == "single" for c in conf.values()):
        issues.append(Issue("unverified", "warning", "Only one of the two readings found this invoice. Please check it"))
    for f, c in conf.items():
        if c == "disputed":
            issues.append(Issue("unverified", "warning",
                                f"The two readings disagreed on {label(f).lower()} and the AI couldn't confirm it "
                                f"from the page. Please check it", f))

    return issues


def normalize_invoice_number(n: str | None) -> str | None:
    if not n:
        return None
    return re.sub(r"[\s\-_/.#]", "", n).upper().lstrip("0") or "0"


# An unsure reading of these fields could put wrong data in the books, so it always goes to a person.
# Unsure line items or customer names are shown as warnings but don't block the invoice.
KEY_FIELDS = {"invoice_number", "invoice_date", "supplier_name", "subtotal", "tax", "total", "currency"}


def needs_review(issues: list[Issue]) -> bool:
    """Auto-approve only when nothing is wrong and every key field is verified."""
    return any(
        i.severity == "error"
        or (i.rule == "low_confidence" and i.field in KEY_FIELDS)
        or (i.rule == "unverified" and (i.field is None or i.field in KEY_FIELDS))
        for i in issues
    )
