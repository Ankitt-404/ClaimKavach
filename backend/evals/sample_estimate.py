from io import BytesIO

from reportlab.pdfgen import canvas

SAMPLE_ESTIMATE_LINES = [
    "Sample Auto Works - Repair Estimate",
    "Vehicle: DL-01-AB-1234 (synthetic sample, not a real document)",
    "Front bumper replacement 25,000.00",
    "Left headlamp assembly 8,500.00",
    "Bonnet panel repair 12,000.00",
    "Labour charges 15,000.00",
    "Subtotal 60,500.00",
    "GST 18% 10,890.00",
    "Total 71,390.00",
]


def build_sample_estimate_pdf() -> bytes:
    buffer = BytesIO()
    pdf_canvas = canvas.Canvas(buffer)
    for line_number, line in enumerate(SAMPLE_ESTIMATE_LINES):
        pdf_canvas.drawString(72, 750 - 20 * line_number, line)
    pdf_canvas.showPage()
    pdf_canvas.save()
    return buffer.getvalue()