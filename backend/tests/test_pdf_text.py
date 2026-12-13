import pytest

from app.pipeline.ingest import CorruptFileError
from app.pipeline.pdf_text import iter_pages, page_count
from tests.conftest import INVOICE_TEXT


def test_digital_pdf_text(pdf_factory):
    path = pdf_factory([INVOICE_TEXT])
    pages = list(iter_pages(path))
    assert len(pages) == 1 and not pages[0].needs_ocr
    assert "INV-1001" in pages[0].text


def test_blank_page_is_routed_to_ocr(pdf_factory):
    path = pdf_factory([INVOICE_TEXT, None])
    pages = list(iter_pages(path, dpi=50))
    assert [p.needs_ocr for p in pages] == [False, True]
    assert pages[1].image_png.startswith(b"\x89PNG")


def test_multi_page(pdf_factory):
    path = pdf_factory([f"Page {i} " * 10 for i in range(30)])
    assert page_count(path) == 30
    assert [p.page_no for p in iter_pages(path)] == list(range(1, 31))


def test_corrupted_pdf(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.7\n garbage garbage")
    with pytest.raises(CorruptFileError):
        page_count(str(bad))
