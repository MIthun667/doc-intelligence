from decimal import Decimal

from app.pipeline.compare import compare_records
from app.pipeline.segment import find_invoice_number, segment_pages


def test_compare_identical_records_with_formatting_noise():
    a = {"invoice_number": "INV-1001", "supplier_name": "ACME  Supplies", "total": Decimal("144.00")}
    b = {"invoice_number": "inv 1001", "supplier_name": "acme supplies", "total": "144"}
    assert compare_records(a, b) == []


def test_compare_finds_amount_difference():
    diffs = compare_records({"total": Decimal("144")}, {"total": Decimal("141")})
    assert diffs == [{"field": "total", "a": "144", "b": "141", "kind": "different", "delta": "-3"}]


def test_compare_missing_on_one_side():
    assert compare_records({"tax": Decimal("1")}, {"tax": None})[0]["kind"] == "missing_on_one_side"


def test_find_invoice_number():
    assert find_invoice_number("Invoice No: INV-1001\nDate") == "INV-1001"
    assert find_invoice_number("Thank you for your business") is None


def test_segment_splits_on_new_invoice_number():
    pages = [(1, "Invoice No: A-100"), (2, "continued items"), (3, "Invoice No: A-101"), (4, "Invoice No: A-101 p2")]
    segs = segment_pages(pages)
    assert [(s.page_start, s.page_end) for s in segs] == [(1, 2), (3, 4)]


def test_segment_caps_length_for_huge_pdfs():
    pages = [(i, "no number here") for i in range(1, 1001)]
    segs = segment_pages(pages, max_pages=8)
    assert len(segs) == 125 and all(s.page_end - s.page_start < 8 for s in segs)


def test_heading_above_number_does_not_hide_it():
    assert find_invoice_number("INVOICE\nInvoice No: ACM-2025-0142\nInvoice Date: 2025-04-09") == "ACM-2025-0142"
    assert find_invoice_number("Invoice Date: 2025-04-09") is None


def test_continuation_page_stays_with_its_invoice():
    pages = [(1, "INVOICE\nInvoice No: A-1"), (2, "INVOICE\nInvoice No: A-2"),
             (3, "(continued) Invoice No: A-2"), (4, "INVOICE\nInvoice No: A-3")]
    assert [(s.page_start, s.page_end) for s in segment_pages(pages)] == [(1, 1), (2, 3), (4, 4)]


def test_fields_a_source_cannot_have_are_skipped():
    a = {"customer_name": "Globex", "total": Decimal("10")}
    b = {"customer_name": None, "total": Decimal("10")}
    assert compare_records(a, b, skip={"customer_name"}) == []
