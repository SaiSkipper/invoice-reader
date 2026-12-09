import io
import shutil
import struct
import zlib
from decimal import Decimal
from pathlib import Path

import pytest
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter

from invoice_reader.fields import extract
from invoice_reader.reading import MAX_FILE_BYTES, MAX_PAGES, ReadError, read_file


class FakeOcr:
    def __init__(self, text="Shop\nTotal 5.00"):
        self.text = text
        self.images = []

    def __call__(self, image):
        self.images.append(image)
        return self.text


def text_pdf(lines, pages=1):
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for _ in range(pages):
        pdf.add_page()
        for line in lines:
            pdf.cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def png(width=400, height=200, color="white"):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, "PNG")
    return buffer.getvalue()


def scanned_pdf():
    pdf = FPDF()
    pdf.add_page()
    pdf.image(io.BytesIO(png(800, 1000)), x=10, y=10, w=180)
    return bytes(pdf.output())


def test_pdf_with_text_is_read_without_ocr():
    ocr = FakeOcr()
    reading = read_file("a.pdf", text_pdf(["Blue Harbor Supplies Ltd.", "Total 67.86"]), ocr=ocr)
    assert "Total 67.86" in reading.text
    assert reading.method == "PDF text"
    assert ocr.images == []


def test_scanned_pdf_goes_through_ocr():
    ocr = FakeOcr("Scanned shop\nTotal 9.00")
    reading = read_file("scan.pdf", scanned_pdf(), ocr=ocr)
    assert reading.method == "OCR"
    assert reading.text == "Scanned shop\nTotal 9.00"
    assert len(ocr.images) == 1


def test_photo_goes_through_ocr_as_greyscale():
    ocr = FakeOcr()
    reading = read_file("photo.jpg", png(), ocr=ocr)
    assert reading.method == "OCR"
    assert ocr.images[0].mode == "L"


def test_file_type_comes_from_the_content_not_the_name():
    ocr = FakeOcr()
    assert read_file("looks-like.pdf", png(), ocr=ocr).method == "OCR"
    with pytest.raises(ReadError, match="PDF or an image"):
        read_file("invoice.png", b"<html>not an image</html>", ocr=ocr)


def test_too_large_file_is_refused():
    with pytest.raises(ReadError, match="larger than"):
        read_file("big.pdf", b"%PDF" + b"0" * MAX_FILE_BYTES, ocr=FakeOcr())


def test_too_many_pages_is_refused():
    with pytest.raises(ReadError, match="pages"):
        read_file("long.pdf", text_pdf(["x"], pages=MAX_PAGES + 1), ocr=FakeOcr())


def test_password_protected_pdf_is_refused():
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(text_pdf(["Total 1"]))))
    writer.encrypt("secret", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(ReadError, match="password"):
        read_file("locked.pdf", buffer.getvalue(), ocr=FakeOcr())


def test_broken_pdf_is_refused_cleanly():
    with pytest.raises(ReadError):
        read_file("broken.pdf", b"%PDF-1.7\n garbage", ocr=FakeOcr())


def _png_header_only(width, height):
    """A tiny PNG that claims to be huge: the classic decompression bomb."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    row = b"\x00" + b"\x00" * width
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(row * 10)) + chunk(b"IEND", b"")


def test_huge_image_is_refused_before_it_is_decoded():
    with pytest.raises(ReadError, match="too large"):
        read_file("bomb.png", _png_header_only(20000, 20000), ocr=FakeOcr())


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
def test_real_ocr_reads_printed_english():
    image = Image.new("RGB", (1400, 400), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=60)
    draw.text((40, 60), "CITY MART", fill="black", font=font)
    draw.text((40, 200), "TOTAL 12.50", fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    text = read_file("receipt.png", buffer.getvalue()).text
    assert "CITY MART" in text and "12.50" in text


SAMPLES = Path(__file__).resolve().parent.parent / "samples"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
@pytest.mark.parametrize(
    "name, vendor, total",
    [
        ("arabic-invoice-photo.jpg", "شركة الواحة للتوريدات", Decimal("9.570")),
        ("receipt-photo.jpg", "CITY MART", Decimal("2.00")),
    ],
)
def test_sample_photos_end_to_end(name, vendor, total):
    reading = read_file(name, (SAMPLES / name).read_bytes())
    invoice = extract(reading.text)
    assert reading.method == "OCR"
    assert invoice.vendor == vendor, reading.text
    assert invoice.total == total, reading.text
