import pytest
from PIL import Image

from app.pipeline.page_images import NoPageImageError, render_page
from tests.conftest import INVOICE_TEXT


def test_pdf_page_renders_to_bounded_jpeg(pdf_factory):
    path = pdf_factory([INVOICE_TEXT, "page two"])
    jpg = render_page(path, "pdf", 2, max_px=800)
    assert jpg.startswith(b"\xff\xd8")
    import io
    assert max(Image.open(io.BytesIO(jpg)).size) <= 800


def test_tiff_frame(tmp_path):
    p = tmp_path / "s.tiff"
    a, b = Image.new("RGB", (400, 600), "white"), Image.new("RGB", (400, 600), "gray")
    a.save(p, save_all=True, append_images=[b])
    assert render_page(str(p), "image", 2).startswith(b"\xff\xd8")


def test_missing_page_and_spreadsheet(pdf_factory):
    with pytest.raises(NoPageImageError):
        render_page(pdf_factory(["x"]), "pdf", 5)
    with pytest.raises(NoPageImageError):
        render_page("ledger.xlsx", "xlsx", 1)


def test_zoom_region_pdf_and_image(pdf_factory, tmp_path):
    from app.pipeline.page_images import render_region
    jpg = render_region(pdf_factory([INVOICE_TEXT]), "pdf", 1, (0.5, 0.5, 1, 1), max_px=600)
    import io
    assert max(Image.open(io.BytesIO(jpg)).size) == 600
    p = tmp_path / "r.png"
    Image.new("RGB", (400, 800), "white").save(p)
    small = render_region(str(p), "image", 1, (0.0, 0.8, 0.5, 1.0), max_px=800)
    assert max(Image.open(io.BytesIO(small)).size) == 800  # small regions are upscaled to be legible


def test_zoom_region_rejects_tiny_box(pdf_factory):
    from app.pipeline.page_images import render_region
    with pytest.raises(NoPageImageError):
        render_region(pdf_factory(["x"]), "pdf", 1, (0.5, 0.5, 0.505, 0.6))
