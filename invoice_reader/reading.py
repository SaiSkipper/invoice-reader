"""Get the text out of an uploaded PDF or photo.

PDFs made by software carry their text, which is read directly. Photos and
scanned PDFs go through OCR. Every file is handled in memory and checked
against size, page and pixel limits before any heavy work starts.
"""

import io
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
MAX_PIXELS = 40_000_000
MIN_PDF_TEXT = 20  # fewer letters than this means the PDF is a scan
OCR_DPI = 300
IMAGE_FORMATS = {"PNG", "JPEG", "MPO", "WEBP"}
OCR_LANGUAGES = "ara+eng"
OCR_TIMEOUT_SECONDS = 60


class ReadError(Exception):
    """A file that cannot be read, with a message fit to show the user."""


@dataclass
class Reading:
    text: str
    method: str  # "PDF text" or "OCR"


Ocr = Callable[[Image.Image], str]


def tesseract_ocr(image: Image.Image) -> str:
    import pytesseract

    try:
        # --psm 6 reads the page as one block, which keeps a label and its
        # amount on the same line even when a wide gap separates them.
        return pytesseract.image_to_string(
            image, lang=OCR_LANGUAGES, config="--psm 6", timeout=OCR_TIMEOUT_SECONDS
        )
    except pytesseract.TesseractNotFoundError as error:
        raise ReadError("Photo reading (OCR) is not available on this computer.") from error
    except pytesseract.TesseractError as error:
        raise ReadError("Photo reading (OCR) failed on this file.") from error
    except RuntimeError as error:  # pytesseract's timeout
        raise ReadError("Reading this photo took too long.") from error


def read_file(name: str, data: bytes, ocr: Ocr = tesseract_ocr) -> Reading:
    """Return the text of one uploaded file. Raises ReadError with a friendly message."""
    if len(data) > MAX_FILE_BYTES:
        raise ReadError(f"File is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if data.startswith(b"%PDF"):
        return _read_pdf(data, ocr)
    return Reading(ocr(_prepare(_open_image(data))), "OCR")


def _read_pdf(data: bytes, ocr: Ocr) -> Reading:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ReadError("This PDF is locked with a password.")
        if len(reader.pages) > MAX_PAGES:
            raise ReadError(f"PDF has more than {MAX_PAGES} pages.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except ReadError:
        raise
    except Exception as error:  # a malformed PDF can fail in many ways
        raise ReadError("This PDF could not be read. It may be damaged.") from error

    if sum(ch.isalpha() for ch in text) >= MIN_PDF_TEXT:
        return Reading(text, "PDF text")
    pages = [ocr(_prepare(image)) for image in _render_pages(data)]
    return Reading("\n".join(pages), "OCR")


def _render_pages(data: bytes) -> list[Image.Image]:
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as error:
        raise ReadError("This PDF could not be read. It may be damaged.") from error
    images = []
    try:
        for index in range(min(len(pdf), MAX_PAGES)):
            page = pdf[index]
            width, height = page.get_size()
            scale = min(OCR_DPI / 72, (MAX_PIXELS / max(width * height, 1)) ** 0.5)
            images.append(page.render(scale=scale).to_pil())
            page.close()
    finally:
        pdf.close()
    return images


def _open_image(data: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError as error:
        raise ReadError("This image is too large. Please use a smaller photo.") from error
    except (UnidentifiedImageError, OSError) as error:
        raise ReadError("This is not a PDF or an image (PNG, JPG or WEBP).") from error
    if image.format not in IMAGE_FORMATS:
        raise ReadError("This is not a PDF or an image (PNG, JPG or WEBP).")
    if image.width * image.height > MAX_PIXELS:
        raise ReadError("This image is too large. Please use a smaller photo.")
    try:
        image.load()
    except Exception as error:
        raise ReadError("This image could not be read. It may be damaged.") from error
    return image


def _prepare(image: Image.Image) -> Image.Image:
    """Turn the photo upright, make it grey, and enlarge small ones so OCR sees the letters."""
    image = ImageOps.exif_transpose(image).convert("L")
    if max(image.size) < 1500:
        factor = 2
        if image.width * image.height * factor * factor <= MAX_PIXELS:
            image = image.resize((image.width * factor, image.height * factor), Image.LANCZOS)
    return ImageOps.autocontrast(image)
