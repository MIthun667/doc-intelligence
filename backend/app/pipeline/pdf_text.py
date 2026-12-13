"""Page-by-page PDF text extraction. Streams pages so 1000-page files never sit in memory at once."""
from collections.abc import Iterator
from dataclasses import dataclass

import pymupdf

from app.pipeline.ingest import CorruptFileError


@dataclass
class PdfPage:
    page_no: int          # 1-based
    text: str
    needs_ocr: bool
    image_png: bytes | None = None  # rendered page, only when needs_ocr


def open_pdf(path: str) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # pymupdf raises several types for broken files
        raise CorruptFileError(f"Cannot open PDF: {e}") from e
    if doc.needs_pass:
        raise CorruptFileError("PDF is password protected")
    if doc.page_count == 0:
        raise CorruptFileError("PDF has no pages")
    return doc


def page_count(path: str) -> int:
    with open_pdf(path) as doc:
        return doc.page_count


def iter_pages(path: str, min_text_chars: int = 25, dpi: int = 300) -> Iterator[PdfPage]:
    with open_pdf(path) as doc:
        for i in range(doc.page_count):
            try:
                page = doc.load_page(i)
                text = page.get_text("text").strip()
            except Exception:
                # A single damaged page should not sink a 1000-page document.
                yield PdfPage(page_no=i + 1, text="", needs_ocr=False, image_png=None)
                continue
            if len(text) >= min_text_chars:
                yield PdfPage(page_no=i + 1, text=text, needs_ocr=False)
            else:
                pix = page.get_pixmap(dpi=dpi)
                yield PdfPage(page_no=i + 1, text=text, needs_ocr=True, image_png=pix.tobytes("png"))
