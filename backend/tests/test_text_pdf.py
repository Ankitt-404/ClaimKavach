from io import BytesIO

import pytest
from reportlab.pdfgen import canvas

from app.pdf_text import MAX_PDF_BYTES, MAX_PDF_PAGES, PdfRejectedError, extract_pdf_text


def build_pdf(page_lines: list[list[str]]) -> bytes:
    buffer = BytesIO()
    pdf_canvas = canvas.Canvas(buffer)
    for lines in page_lines:
        for line_number, line in enumerate(lines):
            pdf_canvas.drawString(72, 750 - 20 * line_number, line)
        pdf_canvas.showPage()
    pdf_canvas.save()
    return buffer.getvalue()


ESTIMATE_LINES = [
    "Garage estimate for vehicle DL-01-AB-1234",
    "Front bumper replacement  25000.00",
    "Labour charges  15000.00",
]


def test_text_pdf_is_extracted():
    extracted_text = extract_pdf_text(build_pdf([ESTIMATE_LINES]))
    assert "Front bumper replacement" in extracted_text
    assert "25000.00" in extracted_text


def test_pdf_without_text_is_rejected():
    with pytest.raises(PdfRejectedError, match="no readable text"):
        extract_pdf_text(build_pdf([[]]))


def test_non_pdf_bytes_are_rejected():
    with pytest.raises(PdfRejectedError, match="not a PDF"):
        extract_pdf_text(b"just some text pretending to be a file")


def test_corrupt_pdf_is_rejected():
    with pytest.raises(PdfRejectedError):
        extract_pdf_text(b"%PDF-1.4 this is not a real pdf body")


def test_too_many_pages_is_rejected():
    many_pages = build_pdf([ESTIMATE_LINES] * (MAX_PDF_PAGES + 1))
    with pytest.raises(PdfRejectedError, match="pages"):
        extract_pdf_text(many_pages)


def test_oversized_file_is_rejected():
    with pytest.raises(PdfRejectedError, match="too large"):
        extract_pdf_text(b"%PDF-" + b"0" * MAX_PDF_BYTES)