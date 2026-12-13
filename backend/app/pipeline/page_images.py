"""Render a page of a stored document as a compact JPEG.

Used twice: as visual input to Claude for scanned pages (so it can correct OCR mistakes), and for the
document preview in the UI.
"""
import io

import pymupdf
from PIL import Image

from app.pipeline.ocr import iter_image_frames


class NoPageImageError(ValueError):
    pass


def _jpeg(img: Image.Image, max_px: int, quality: int) -> bytes:
    img = img.convert("RGB")
    img.thumbnail((max_px, max_px), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def render_page(path: str, file_type: str, page_no: int, max_px: int = 1600, quality: int = 80) -> bytes:
    if file_type == "pdf":
        with pymupdf.open(path) as doc:
            if not 1 <= page_no <= doc.page_count:
                raise NoPageImageError(f"Page {page_no} does not exist")
            page = doc.load_page(page_no - 1)
            longest = max(page.rect.width, page.rect.height) or 1
            zoom = max_px / longest
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            return _jpeg(img, max_px, quality)
    if file_type == "image":
        for n, frame in iter_image_frames(path):
            if n == page_no:
                return _jpeg(frame, max_px, quality)
        raise NoPageImageError(f"Page {page_no} does not exist")
    raise NoPageImageError("Spreadsheets have no page image")


def render_region(path: str, file_type: str, page_no: int, box: tuple[float, float, float, float],
                  max_px: int = 1600, quality: int = 85) -> bytes:
    """Crop part of a page at high resolution. box = (left, top, right, bottom) as fractions 0..1 of the page.

    Lets the agent read a small, blurry total or date up close instead of squinting at the whole page."""
    left, top, right, bottom = (min(max(v, 0.0), 1.0) for v in box)
    if right - left < 0.02 or bottom - top < 0.02:
        raise NoPageImageError("The region is too small; give at least 2% of the page in each direction")
    if file_type == "pdf":
        with pymupdf.open(path) as doc:
            if not 1 <= page_no <= doc.page_count:
                raise NoPageImageError(f"Page {page_no} does not exist")
            page = doc.load_page(page_no - 1)
            r = page.rect
            clip = pymupdf.Rect(r.x0 + left * r.width, r.y0 + top * r.height, r.x0 + right * r.width, r.y0 + bottom * r.height)
            zoom = max_px / max(clip.width, clip.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip)
            return _jpeg(Image.frombytes("RGB", (pix.width, pix.height), pix.samples), max_px, quality)
    if file_type == "image":
        for n, frame in iter_image_frames(path):
            if n == page_no:
                w, h = frame.size
                crop = frame.convert("RGB").crop((int(left * w), int(top * h), int(right * w), int(bottom * h)))
                scale = max_px / max(crop.size)
                if scale > 1:  # upscale small regions so text is legible
                    crop = crop.resize((int(crop.width * scale), int(crop.height * scale)), Image.LANCZOS)
                return _jpeg(crop, max_px, quality)
        raise NoPageImageError(f"Page {page_no} does not exist")
    raise NoPageImageError("Spreadsheets have no page image")
