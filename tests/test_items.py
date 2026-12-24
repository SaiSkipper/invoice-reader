"""Product lines: names, quantities and prices, in the ways invoices and receipts print them."""

import io
import time
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from invoice_reader.excel import ITEM_COLUMNS, to_excel
from invoice_reader.fields import extract

from .test_fields import ARABIC, ARABIC_PDF_TEXT, ARABIC_PHOTO_OCR, ENGLISH, RECEIPT

HEAD = "Shop\nDate 05/12/2026\n"


def rows(text):
    return [(i.description, *(None if v is None else str(v) for v in (i.quantity, i.unit_price, i.amount)))
            for i in extract(text).items]


@pytest.mark.parametrize(("text", "expected"), [
    (ENGLISH, [("Printer paper", "3", "4.50", "13.50"), ("Toner", "1", "45.00", "45.00")]),
    (ARABIC, [("قهوة", "2", "3.500", "7.000"), ("سكر", "1", "1.250", "1.250")]),
    (ARABIC_PHOTO_OCR, [("قهوة", "2", "3.500", "7.000"), ("سكر", "1", "1.250", "1.250")]),
    (ARABIC_PDF_TEXT, [("قهوة", "2", "3.500", "7.000")]),  # "قهوة23.5007.000": no spaces between the cells
    (RECEIPT, [("Milk", None, None, "1.20"), ("Bread", None, None, "0.80")]),
    (HEAD + "# Description Qty Unit Price Line Total\n1 Pack of 12 pens 3 4.50 13.50\n2 Total care cream 2 5.00 10.00"
     "\nSubtotal 23.50\nTotal 23.50",
     [("Pack of 12 pens", "3", "4.50", "13.50"), ("Total care cream", "2", "5.00", "10.00")]),
    (HEAD + "Description Quantity Price Amount\nWebsite design and\ndevelopment 1 500.00 500.00\nHosting 12 5.00 60.00"
     "\nincluding backups\nPage 1/2\nDescription Quantity Price Amount\nDomain 1 12.00 12.00\nTotal 572.00",
     [("Website design and development", "1", "500.00", "500.00"), ("Hosting including backups", "12", "5.00", "60.00"),
      ("Domain", "1", "12.00", "12.00")]),
    (HEAD + "Item Qty Price Disc Amount\nChair 2 50.00 10% 90.00\nTable 1 100.00 5.00 95.00\nTotal 185.00",
     [("Chair", "2", "50.00", "90.00"), ("Table", "1", "100.00", "95.00")]),
    (HEAD + "Item Price Qty Amount\nCable 3m JOD 1.250 4 JOD 5.000\nTotal JOD 5.000",
     [("Cable 3m", "4", "1.250", "5.000")]),
    (HEAD + "Consulting for November 2026\nTotal 900.00", []),
    (HEAD + "Milk 1.20\nTotal 9.00", []),  # does not add up to the total, so it is not taken for the list of items
])
def test_items(text, expected):
    assert rows(text) == expected
    assert not any(item.check for item in extract(text).items if text != ARABIC_PDF_TEXT)


def test_an_item_that_sounds_like_a_total_or_tax_is_still_an_item():
    invoice = extract(HEAD + "Item Qty Price Amount\nTax advice 2 50.00 100.00\n"
                      "Subtotal 100.00\nVAT 16% 16.00\nTotal 116.00")
    assert (invoice.tax, invoice.total) == (Decimal("16.00"), Decimal("116.00"))
    assert [item.description for item in invoice.items] == ["Tax advice"]


def test_a_row_that_does_not_multiply_and_a_missing_row_are_marked():
    [chair] = extract(HEAD + "Item Qty Price Amount\nChair 2 50.00 90.00\nTotal 90.00").items
    assert chair.check == "Quantity x price is not the amount"
    [chair] = extract(HEAD + "Item Qty Price Amount\nChair 2 50.00 100.00\nSubtotal 130.00\nTotal 130.00").items
    assert chair.check == "The items add up to 100.00, not to 130.00"


def test_items_have_their_own_sheet_and_never_become_formulas():
    book = load_workbook(io.BytesIO(to_excel([{"File": "a.pdf"}], [
        {"File": "a.pdf", "Invoice no.": "7", "Item": "=1+1", "Quantity": 2.5, "Unit price": 3.5, "Amount": 8.75}])))
    assert book.sheetnames == ["Invoices", "Items"]
    assert [cell.value for cell in book["Items"][1]] == ITEM_COLUMNS
    assert book["Items"]["C2"].data_type == "s" and book["Items"]["F2"].value == 8.75
    assert load_workbook(io.BytesIO(to_excel([{"File": "a.pdf"}]))).sheetnames == ["Invoices"]


@pytest.mark.parametrize("line", ["1" * 50_000, "1.11" * 20_000, "x 1 " * 20_000, "a " * 40_000 + "1.00",
                                  "Item Price\n" * 5_000])
def test_odd_text_finishes_fast(line):
    start = time.perf_counter()
    extract("Item Qty Price Amount\n" + line + "\nTotal 5.00")
    assert time.perf_counter() - start < 2
