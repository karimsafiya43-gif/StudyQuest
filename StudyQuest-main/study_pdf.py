"""PDF page rasterization for notebook annotations."""

from __future__ import annotations

import pymupdf as fitz

from study_engine import MAX_PDF_PAGES, StudyContentError


def _open_pdf(pdf_bytes: bytes) -> fitz.Document:
    if not pdf_bytes:
        raise StudyContentError("The PDF is empty.")
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except (fitz.FileDataError, RuntimeError, ValueError) as exc:
        raise StudyContentError("This file could not be read as a valid PDF.") from exc

    if document.needs_pass:
        document.close()
        raise StudyContentError("Password-protected PDFs are not supported yet.")
    if not document.page_count:
        document.close()
        raise StudyContentError("This PDF has no pages.")
    if document.page_count > MAX_PDF_PAGES:
        document.close()
        raise StudyContentError("Please upload a PDF with no more than 1000 pages.")
    return document


def get_pdf_page_count(pdf_bytes: bytes) -> int:
    document = _open_pdf(pdf_bytes)
    try:
        return document.page_count
    finally:
        document.close()


def render_pdf_page(pdf_bytes: bytes, page_number: int) -> tuple[bytes, int, int]:
    document = _open_pdf(pdf_bytes)
    try:
        if (
            isinstance(page_number, bool)
            or not isinstance(page_number, int)
            or not 1 <= page_number <= document.page_count
        ):
            raise StudyContentError("Choose a page from this PDF.")
        page = document.load_page(page_number - 1)
        page_size = page.rect
        largest_dimension = max(page_size.width, page_size.height)
        if largest_dimension <= 0:
            raise StudyContentError("This page couldn't be displayed. Please try again.")
        scale = min(1.5, 1800 / largest_dimension)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        return pixmap.tobytes("png"), pixmap.width, pixmap.height
    except StudyContentError:
        raise
    except (fitz.FileDataError, RuntimeError, ValueError) as exc:
        raise StudyContentError("This page couldn't be displayed. Please try again.") from exc
    finally:
        document.close()
