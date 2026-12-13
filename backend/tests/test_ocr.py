import pytest
from PIL import Image, ImageDraw

from app.pipeline import ocr
from app.pipeline.ingest import CorruptFileError


def _image_with_text(text="Invoice No: INV-2002  Total 99.50"):
    img = Image.new("RGB", (1400, 300), "white")
    ImageDraw.Draw(img).text((40, 120), text, fill="black", font_size=48)
    return img


def test_preprocess_returns_binary_image():
    arr = ocr.preprocess(_image_with_text())
    assert set(arr.flatten().tolist()) <= {0, 255}


def test_multipage_tiff_frames(tmp_path):
    p = tmp_path / "scan.tiff"
    frames = [_image_with_text(f"page {i}") for i in range(3)]
    frames[0].save(p, save_all=True, append_images=frames[1:])
    assert [n for n, _ in ocr.iter_image_frames(str(p))] == [1, 2, 3]


def test_corrupted_image(tmp_path):
    p = tmp_path / "bad.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n broken")
    with pytest.raises(CorruptFileError):
        list(ocr.iter_image_frames(str(p)))


@pytest.mark.ocr
@pytest.mark.skipif(not ocr.tesseract_available(), reason="tesseract not installed")
def test_tesseract_reads_text():
    result = ocr.ocr_image(_image_with_text())
    assert "INV-2002" in result.text.replace(" ", "") or "2002" in result.text
    assert result.confidence > 50


def test_missing_tesseract_raises(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_available", lambda: False)
    with pytest.raises(ocr.OcrUnavailableError):
        ocr.ocr_image(_image_with_text())
