# Invoice Reader: design

## Why

A free web page where someone uploads invoices or receipts (PDF or phone photos, Arabic or English) and downloads one clean Excel sheet. It is a live demo for the owner's portfolio and something a small shop or accounting office can try on real paperwork.

## Goals

- Read each file: the text layer of a PDF when it has one, OCR (Tesseract, `ara+eng`) for photos and scanned PDFs.
- Pull out per file: vendor, invoice number, date, subtotal, tax, total, currency.
- Check the numbers: subtotal + tax must equal total. Anything missing or not adding up is marked "check".
- Let the user correct any cell on the page, then download Excel.
- Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩) and separators (٫ ٬) read as normal numbers.

## Non-goals (v1)

- Line items (each product on its own row). Added later in `invoice_reader/items.py`.
- Accounts, storage, history.
- Paid AI or any API key.

## Anti-goals

- Keeping anyone's invoices: files are processed in memory and never written to disk.
- Text from an invoice turning into an Excel formula.
- A single huge or malformed file taking the site down.

## Approach

Picked with the owner: rule-based extraction (keywords and patterns in Arabic and English), not a paid AI model. It is free, explainable and testable. Hosting is Streamlit Community Cloud (free, deploys from GitHub). Render's free tier (512 MB) is too small for OCR, and Hugging Face's free tier is unreliable in 2026.

## Shape

- `invoice_reader/numbers.py`: digit and separator normalising, amount parsing.
- `invoice_reader/fields.py`: `extract(text) -> Invoice`, the field rules.
- `invoice_reader/reading.py`: `read_file(name, data) -> Reading`, PDF text or OCR, with size, page and pixel limits.
- `invoice_reader/excel.py`: `to_excel(rows, items) -> bytes`.
- `app.py`: the Streamlit page.

## Limits (builder's calls)

- 10 MB per file, 20 files per run, 10 pages per PDF, 40 megapixels per image.
- Dates are read day-first (Jordan) unless the numbers only make sense month-first.
