from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

import pymupdf as fitz


def get_ocr_capabilities() -> dict[str, bool]:
    tesseract_bin = shutil.which("tesseract") is not None
    pytesseract_ok = False
    paddle_ok = False
    try:
        import pytesseract  # noqa: F401
        pytesseract_ok = True
    except ImportError:
        pass
    try:
        import paddleocr  # noqa: F401
        paddle_ok = True
    except ImportError:
        pass
    return {
        "tesseract_bin": tesseract_bin,
        "pytesseract": pytesseract_ok,
        "paddleocr": paddle_ok,
        "available": (tesseract_bin and pytesseract_ok) or paddle_ok,
    }


def ocr_pdf_page(pdf_path: Path, page_number: int, dpi: int = 200) -> Optional[str]:
    """Run optional local OCR on a PDF page if Tesseract or PaddleOCR is installed."""
    caps = get_ocr_capabilities()
    if not caps["available"]:
        return None

    doc = fitz.open(pdf_path)
    try:
        page = doc[page_number - 1]
        pix = page.get_pixmap(dpi=dpi)
        img_bytes = pix.tobytes("png")
    finally:
        doc.close()

    if caps["tesseract_bin"] and caps["pytesseract"]:
        import io
        from PIL import Image
        import pytesseract

        image = Image.open(io.BytesIO(img_bytes))
        return pytesseract.image_to_string(image)

    return None
