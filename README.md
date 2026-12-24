# Invoice Reader

[![tests](https://github.com/SaiSkipper/invoice-reader/actions/workflows/tests.yml/badge.svg)](https://github.com/SaiSkipper/invoice-reader/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

Upload invoices or receipts, as PDFs or phone photos, in **Arabic or English**, and download one Excel file with the vendor, invoice number, date, subtotal, tax, total and currency of each one, plus a second sheet with **every item that was bought**.

Built for small shops and accounting offices that still type paper invoices into Excel by hand.

![Invoice Reader after reading its four sample invoices: two PDFs and two photos, in Arabic and English, with their items below](docs/screenshot.png)

## What it does

- **Reads PDFs directly.** Invoices made by accounting software carry their text, so no guessing is needed.
- **Reads photos and scans with OCR** (Tesseract, Arabic + English), and copes with the usual one-letter OCR slips in Arabic labels (القرعي read for الفرعي).
- **Understands both languages.** It knows labels like "Total", "VAT", "الإجمالي" and "ضريبة المبيعات", Arabic digits (٩٫٥٧٠), and Levantine month names (تشرين الثاني).
- **Knows what is not the answer.** A tax registration number (الرقم الضريبي) is not the tax, a due date is not the invoice date, and "Total paid" or "Balance due" is not the total.
- **Reads the items.** Name, quantity, unit price and amount of each product line. Quantity x price = amount decides which number is which, and items that don't add up to the invoice are marked.
- **Handles different layouts.** Values beside their labels or in a row under them, shipping, discounts, and the usual German labels (Zwischensumme, MwSt., Gesamtbetrag).
- **Checks the numbers.** If subtotal - discount + shipping + tax does not equal the total, or the total or date is missing or unsure, the row is marked for a check.
- **Lets you fix mistakes** right in the table before downloading.
- **Keeps nothing.** Files are read in memory and never saved.

## Try it

**[Open the live app](https://invoice-reader-cewxyizopdaunqdfjro7hz.streamlit.app)**

It runs on Streamlit's free hosting, which puts the app to sleep when nobody has used it for a while. If you see a "Zzzz" page, press the button to wake it and give it about a minute.

Open the page and press **Try the samples** to see it work on four made-up invoices, two PDFs and two photos.

Run it on your own computer:

```bash
pip install -r requirements.txt
streamlit run app.py
```

Photos need [Tesseract](https://github.com/tesseract-ocr/tesseract) with the Arabic language pack. PDFs work without it.

## How it works

| Part | File |
|---|---|
| Plain digits and amounts (`1,250.75`, `1.250,75`, `١٢٫٥٠٠`) | `invoice_reader/numbers.py` |
| Finding vendor, number, date and amounts | `invoice_reader/fields.py` |
| Finding the items | `invoice_reader/items.py` |
| PDF text, or OCR for photos and scans | `invoice_reader/reading.py` |
| The Excel file | `invoice_reader/excel.py` |
| The web page | `app.py` |

The rules are plain keyword and pattern matching, not a paid AI service. That keeps it free to run and makes every decision easy to test and explain.

## Safety

- Limits: 10 MB per file, 20 files per run, 10 pages per PDF, 40 megapixels per image. Huge "decompression bomb" images are refused before they are decoded.
- The file type comes from the content, not the file name.
- Text from an invoice is written to Excel as text, so a vendor name like `=HYPERLINK(...)` can never run as a formula.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Tests run on every push with GitHub Actions, including OCR on the sample photos.

## Limits

- It has been tested on made-up invoices in many layouts, not measured on a large set of real ones. Check the results before relying on them.
- Items are read when the table has a header row (Item, Qty, Price, Amount or similar), or when a receipt's lines add up to its total. Other tables are left out.
- Handwritten receipts and very blurry photos will need fixing by hand.

## License

MIT
