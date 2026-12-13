import os

os.environ.setdefault("SKIP_DB_INIT", "1")

import pymupdf
import pytest


def make_pdf(path, pages: list[str | None]):
    """None = a blank page (simulates a scanned page with no text layer)."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def pdf_factory(tmp_path):
    def _make(pages, name="doc.pdf"):
        return str(make_pdf(tmp_path / name, pages))
    return _make


INVOICE_TEXT = """ACME Supplies Ltd
Invoice No: INV-1001
Date: 2025-03-14
Bill To: Globex Corp
Widget A   2 x 50.00   100.00
Widget B   1 x 20.00    20.00
Subtotal 120.00
VAT 24.00
Total 144.00 EUR"""
