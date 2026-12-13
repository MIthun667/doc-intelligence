"""OCR for scanned pages and images: OpenCV clean-up, then Tesseract with a confidence score."""
import io
import shutil
from collections.abc import Iterator
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageSequence, UnidentifiedImageError

from app.pipeline.ingest import CorruptFileError


class OcrUnavailableError(RuntimeError):
    pass


@dataclass
class OcrResult:
    text: str
    confidence: float  # mean word confidence 0..100 (0 when nothing was read)


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def preprocess(img: Image.Image) -> np.ndarray:
    """Grayscale, upscale small scans, denoise, deskew and binarize - helps a lot on poor phone photos."""
    arr = np.array(img.convert("RGB"))
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    if max(h, w) < 1500:
        scale = 1500 / max(h, w)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.fastNlMeansDenoising(gray, h=10)
    gray = _deskew(gray)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)


def _deskew(gray: np.ndarray) -> np.ndarray:
    coords = np.column_stack(np.where(gray < 128))
    if len(coords) < 50:
        return gray
    angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.5 or abs(angle) > 15:
        return gray
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def ocr_image(img: Image.Image) -> OcrResult:
    if not tesseract_available():
        raise OcrUnavailableError("tesseract binary not found")
    import pytesseract

    processed = preprocess(img)
    data = pytesseract.image_to_data(processed, output_type=pytesseract.Output.DICT, config="--psm 3")
    words, confs = [], []
    for word, conf in zip(data["text"], data["conf"]):
        if word.strip():
            words.append(word)
            try:
                c = float(conf)
            except ValueError:
                continue
            if c >= 0:
                confs.append(c)
    text = pytesseract.image_to_string(processed, config="--psm 3").strip()
    return OcrResult(text=text, confidence=float(np.mean(confs)) if confs else 0.0)


def ocr_png_bytes(png: bytes) -> OcrResult:
    return ocr_image(Image.open(io.BytesIO(png)))


def iter_image_frames(path: str) -> Iterator[tuple[int, Image.Image]]:
    """Yield (page_no, frame). Multi-page TIFFs yield one frame per page."""
    try:
        img = Image.open(path)
        img.load()
    except (UnidentifiedImageError, OSError) as e:
        raise CorruptFileError(f"Cannot read image: {e}") from e
    for i, frame in enumerate(ImageSequence.Iterator(img)):
        yield i + 1, frame.copy()


def image_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()
