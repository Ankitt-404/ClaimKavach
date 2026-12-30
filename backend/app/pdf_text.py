from io import BytesIO

from pypdf import PdfReader

MAX_PDF_BYTES = 2_000_000
MAX_PDF_PAGES = 5
MIN_TEXT_CHARACTERS = 50


class PdfRejectedError(ValueError):
    """The upload is not a PDF we can safely read. The message is safe to show the user."""


def extract_pdf_text(pdf_bytes: bytes) -> str:
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise PdfRejectedError("The PDF is too large.")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise PdfRejectedError("The file is not a PDF.")
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        if reader.is_encrypted:
            raise PdfRejectedError("Password-protected PDFs are not supported.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise PdfRejectedError(f"The PDF has more than {MAX_PDF_PAGES} pages.")
        page_texts = [page.extract_text() or "" for page in reader.pages]
    except PdfRejectedError:
        raise
    except Exception as error:  # the file is untrusted, so any parser failure means reject
        raise PdfRejectedError("The PDF could not be read.") from error
    extracted_text = "\n".join(page_texts).strip()
    if len(extracted_text) < MIN_TEXT_CHARACTERS:
        raise PdfRejectedError("The PDF has no readable text. Scanned PDFs are not supported.")
    return extracted_text