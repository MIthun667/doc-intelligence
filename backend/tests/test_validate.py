from decimal import Decimal

from app.pipeline.validate import needs_review, normalize_invoice_number, validate_invoice

GOOD = {"invoice_number": "INV-1", "invoice_date": "2025-03-14", "supplier_name": "ACME",
        "customer_name": "Globex", "subtotal": Decimal("120"), "tax": Decimal("24"),
        "total": Decimal("144"), "currency": "EUR"}
LINES = [{"quantity": 2, "unit_price": 50, "amount": 100}, {"quantity": 1, "unit_price": 20, "amount": 20}]


def rules(issues):
    return {i.rule for i in issues}


def test_clean_invoice_passes():
    issues = validate_invoice(GOOD, LINES)
    assert issues == [] and not needs_review(issues)


def test_missing_required_field_flags_review():
    issues = validate_invoice({**GOOD, "invoice_number": None}, LINES)
    assert "missing_field" in rules(issues) and needs_review(issues)


def test_total_mismatch():
    assert "total_mismatch" in rules(validate_invoice({**GOOD, "total": Decimal("150")}, LINES))


def test_rounding_within_tolerance_is_ok():
    assert "total_mismatch" not in rules(validate_invoice({**GOOD, "total": Decimal("144.01")}, LINES))


def test_line_items_do_not_sum_to_subtotal():
    bad = [*LINES, {"quantity": 1, "unit_price": 5, "amount": 5}]
    assert "line_items_mismatch" in rules(validate_invoice(GOOD, bad))


def test_line_item_math():
    bad = [{"quantity": 2, "unit_price": 50, "amount": 90}, LINES[1]]
    assert "line_item_math" in rules(validate_invoice({**GOOD, "subtotal": Decimal("110"),
                                                         "total": Decimal("134")}, bad))


def test_invalid_and_future_dates():
    assert "invalid_date" in rules(validate_invoice({**GOOD, "invoice_date": "14/03/2025"}, LINES))
    assert "future_date" in rules(validate_invoice({**GOOD, "invoice_date": "2999-01-01"}, LINES))


def test_uncertain_fields_force_review():
    issues = validate_invoice(GOOD, LINES, uncertain_fields=["total"])
    assert needs_review(issues)


def test_negative_amount_is_warning_only():
    credit = {**GOOD, "subtotal": Decimal("-120"), "tax": Decimal("-24"), "total": Decimal("-144")}
    issues = validate_invoice(credit, [])
    assert "negative_amount" in rules(issues) and not needs_review(issues)


def test_normalize_invoice_number():
    assert normalize_invoice_number("inv-0001") == normalize_invoice_number("INV 0001") == "INV0001"
    assert normalize_invoice_number(None) is None


def test_fields_not_recorded_by_the_source_are_not_reported_missing():
    ledger_row = {**GOOD, "customer_name": None}
    assert "missing_field" in rules(validate_invoice(ledger_row, []))
    assert "missing_field" not in rules(validate_invoice(ledger_row, [], not_recorded={"customer_name"}))
