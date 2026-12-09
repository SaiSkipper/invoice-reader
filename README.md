# Invoice Reader

Upload invoices or receipts, as PDFs or phone photos, in **Arabic or English**, and download one Excel sheet with the vendor, invoice number, date, subtotal, tax, total and currency of each one.

Built for small shops and accounting offices that still type paper invoices into Excel by hand.

## What it does

- **Reads PDFs directly.** Invoices made by accounting software carry their text, so no guessing is needed.
- **Reads photos and scans with OCR** (Tesseract, Arabic + English).
- **Understands both languages.** It knows labels like "Total", "VAT", "الإجمالي" and "ضريبة المبيعات", Arabic digits (٩٫٥٧٠), and Levantine month names (تشرين الثاني).
- **Checks the numbers.** If subtotal + tax does not equal the total, or the total or date is missing, the row is marked for a check.
- **Lets you fix mistakes** right in the table before downloading.
- **Keeps nothing.** Files are read in memory and never saved.

## Try it

**[Open the live app](https://invoice-reader-cewxyizopdaunqdfjro7hz.streamlit.app)**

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
| PDF text, or OCR for photos and scans | `invoice_reader/reading.py` |
| The Excel sheet | `invoice_reader/excel.py` |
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

- Line items (each product on its own row) are not read yet.
- Handwritten receipts and very blurry photos will need fixing by hand.

## License

MIT
