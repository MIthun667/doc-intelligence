"""Double extraction: field comparison, pairing, merging, and the review rules that depend on it."""
from decimal import Decimal

from app.pipeline import consensus
from app.pipeline.validate import needs_review, validate_invoice
from app.schemas import ExtractedInvoice

GOOD = {"invoice_number": "INV-1", "invoice_date": "2025-03-14", "supplier_name": "ACME", "customer_name": "Globex",
        "subtotal": Decimal("120"), "tax": Decimal("24"), "total": Decimal("144"), "currency": "EUR"}


def inv(**kw):
    base = dict(invoice_number="R-1", invoice_date="2025-01-09", supplier_name="S.H.H. MOTOR SDN. BHD.",
                subtotal=20.0, tax=None, total=20.0, currency="MYR", page_start=1, page_end=1)
    return ExtractedInvoice(**{**base, **kw})


def test_formatting_differences_still_agree():
    assert consensus.same_value("supplier_name", "S.H.H. MOTOR SDN. BHD.", "SHH Motor Sdn Bhd")
    assert consensus.same_value("total", 20, "20.00")
    assert consensus.same_value("invoice_number", "inv-0001", "INV 0001")
    assert consensus.same_value("tax", None, "")


def test_real_differences_are_disputes():
    assert not consensus.same_value("total", "34.00", "31.00")
    assert not consensus.same_value("invoice_date", "2019-01-09", "2019-09-01")
    assert not consensus.same_value("currency", None, "MYR")


def test_merge_marks_agreement_and_disputes():
    merged, conf, disputes = consensus.merge(inv(), inv(total=21.0, supplier_name="SHH Motor Sdn Bhd"))
    assert conf["supplier_name"] == consensus.AGREED and conf["total"] == consensus.DISPUTED
    assert disputes == {"total": [20.0, 21.0]}
    assert merged.total == 20.0  # first reading kept until the referee decides


def test_value_only_one_pass_found_is_filled_but_disputed():
    merged, conf, disputes = consensus.merge(inv(invoice_date=None), inv())
    assert merged.invoice_date == "2025-01-09" and conf["invoice_date"] == consensus.DISPUTED


def test_self_reported_uncertainty_survives_agreement():
    _, conf, _ = consensus.merge(inv(uncertain_fields=["total"]), inv())
    assert conf["total"] == consensus.UNCERTAIN


def test_single_reading():
    _, conf, _ = consensus.merge(inv(), None)
    assert set(conf.values()) == {consensus.SINGLE}


def test_pairing_by_number_and_leftovers():
    a = [inv(invoice_number="A-1", page_start=1), inv(invoice_number="A-2", page_start=2)]
    b = [inv(invoice_number="A-2", page_start=2), inv(invoice_number="A-1", page_start=1), inv(invoice_number="X-9", page_start=3)]
    pairs = consensus.pair(a, b)
    assert [(p[0].invoice_number, p[1] and p[1].invoice_number) for p in pairs] == [("A-1", "A-1"), ("A-2", "A-2"), ("X-9", None)]


def test_agreed_fields_auto_approve():
    conf = {f: consensus.AGREED for f in consensus.FIELDS}
    assert not needs_review(validate_invoice(GOOD, [], confidence=conf))


def test_disputed_key_field_needs_review_but_customer_does_not():
    conf = {f: consensus.AGREED for f in consensus.FIELDS}
    assert needs_review(validate_invoice(GOOD, [], confidence={**conf, "total": consensus.DISPUTED}))
    assert not needs_review(validate_invoice(GOOD, [], confidence={**conf, "customer_name": consensus.DISPUTED}))


def test_single_reading_needs_review_and_referee_counts_as_verified():
    assert needs_review(validate_invoice(GOOD, [], confidence={"total": consensus.SINGLE}))
    assert not needs_review(validate_invoice(GOOD, [], confidence={"total": consensus.REFEREE}))
