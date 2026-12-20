import datetime
from decimal import Decimal

from invoice_reader.fields import extract

ENGLISH = """
Blue Harbor Supplies Ltd.
12 King Hussein St, Amman
TAX INVOICE
Invoice No: INV-2026-0042
Date: 14/03/2026

Item            Qty   Price   Amount
Printer paper    3    4.50    13.50
Toner            1   45.00    45.00

Subtotal                      58.50
VAT 16%                        9.36
Total (incl. VAT)        JOD  67.86
Thank you for your business
"""

ARABIC = """
مؤسسة النور للتجارة
عمّان - شارع الجامعة
فاتورة ضريبية
رقم الفاتورة: ٧٧٨١
التاريخ: ٠٥/٠١/٢٠٢٦

الصنف          الكمية   السعر
قهوة             ٢      ٣٫٥٠٠
سكر              ١      ١٫٢٥٠

المجموع الفرعي: ٨٫٢٥٠ د.أ
ضريبة المبيعات ١٦٪: ١٫٣٢٠ د.أ
الإجمالي: ٩٫٥٧٠ د.أ
"""

RECEIPT = """
CITY MART
Receipt # 55123
Mar 2, 2026  18:42
Milk 1.20
Bread 0.80
TOTAL 2.00
CASH 5.00
CHANGE 3.00
"""


def test_english_invoice():
    invoice = extract(ENGLISH)
    assert invoice.vendor == "Blue Harbor Supplies Ltd."
    assert invoice.number == "INV-2026-0042"
    assert invoice.date == datetime.date(2026, 3, 14)
    assert invoice.subtotal == Decimal("58.50")
    assert invoice.tax == Decimal("9.36")
    assert invoice.total == Decimal("67.86")
    assert invoice.currency == "JOD"
    assert invoice.issues == []


def test_arabic_invoice():
    invoice = extract(ARABIC)
    assert invoice.vendor == "مؤسسة النور للتجارة"
    assert invoice.number == "7781"
    assert invoice.date == datetime.date(2026, 1, 5)
    assert invoice.subtotal == Decimal("8.250")
    assert invoice.tax == Decimal("1.320")
    assert invoice.total == Decimal("9.570")
    assert invoice.currency == "JOD"
    assert invoice.issues == []


def test_shop_receipt_takes_the_total_not_the_cash_or_change():
    invoice = extract(RECEIPT)
    assert invoice.vendor == "CITY MART"
    assert invoice.number == "55123"
    assert invoice.date == datetime.date(2026, 3, 2)
    assert invoice.total == Decimal("2.00")
    assert invoice.subtotal is None and invoice.tax is None


def test_amounts_that_do_not_add_up_are_flagged():
    invoice = extract("Shop\nSubtotal 10.00\nVAT 1.60\nTotal 12.00\nDate 01/02/2026")
    assert invoice.total == Decimal("12.00")
    assert any("add up" in issue for issue in invoice.issues)


def test_missing_total_and_date_are_flagged():
    invoice = extract("Some shop\nThanks for visiting")
    assert invoice.total is None
    assert "No total found" in invoice.issues
    assert "No date found" in invoice.issues


def test_amount_on_the_line_after_its_label():
    invoice = extract("Shop\nDate: 2026-02-01\nTotal\n15.75")
    assert invoice.total == Decimal("15.75")


def test_vat_total_line_is_tax_not_total():
    invoice = extract("Shop\nDate 01/02/2026\nNet amount 100.00\nTotal VAT 16.00\nGrand total 116.00")
    assert invoice.subtotal == Decimal("100.00")
    assert invoice.tax == Decimal("16.00")
    assert invoice.total == Decimal("116.00")


def test_month_first_date_when_day_first_is_impossible():
    assert extract("Shop\nDate: 03/25/2026\nTotal 1").date == datetime.date(2026, 3, 25)


def test_levantine_month_names():
    invoice = extract("محل\nالتاريخ: 7 تشرين الثاني 2026\nالمجموع 3")
    assert invoice.date == datetime.date(2026, 11, 7)


def test_currency_symbols():
    assert extract("Shop\nTotal $12.00").currency == "USD"
    assert extract("Shop\nTotal 12.00 €").currency == "EUR"
    assert extract("محل\nالمجموع 12 ر.س").currency == "SAR"
    assert extract("Shop\nTotal 12.00").currency == ""


def test_empty_text():
    invoice = extract("")
    assert invoice.vendor == ""
    assert "No total found" in invoice.issues


# Text as pypdf takes it out of a right-to-left PDF printed by a browser
ARABIC_PDF_TEXT = """
شرﻛﺔ اﻟﻮاﺣﺔ ﻟﻠﺘﻮرﻳﺪات
ﻓﺎﺗﻮرة ضرﻳﺒﻴﺔ
7781 :رﻗﻢ اﻟﻔﺎﺗﻮرة
05/01/2026 :اﻟﺘﺎرﻳﺦ
اﻟﺼﻨﻒاﻟﻜﻤﻴﺔاﻟﺴﻌﺮاﻟﻤﺒﻠﻎ
ﻗﻬﻮة23.5007.000
اﻟﻤﺠﻤﻮع اﻟﻔﺮﻋﻲ د.أ8.250
%16 ضرﻳﺒﺔ اﻟﻤﺒﻴﻌﺎت د.أ1.320
الإﺟﻤﺎﻟﻲ د.أ9.570
"""


def test_arabic_pdf_text_with_values_before_labels():
    invoice = extract(ARABIC_PDF_TEXT)
    assert invoice.vendor == "شركة الواحة للتوريدات"
    assert invoice.number == "7781"
    assert invoice.date == datetime.date(2026, 1, 5)
    assert invoice.subtotal == Decimal("8.250")
    assert invoice.tax == Decimal("1.320")
    assert invoice.total == Decimal("9.570")
    assert invoice.issues == []


# What Tesseract really read from samples/arabic-invoice-photo.jpg: one-letter slips in the labels
# (رهم for رقم, القرعي for الفرعي) and the word ضريبة lost from the tax line.
ARABIC_PHOTO_OCR = """
شركة الواحة للتوريدات
فاتورة نموذجية. شركة غير AUBIN
فاتورة ضر يبية
رهم الفاتورة: 7781
التاريخ: 05/01/2026
waa] الكمية السعر المبلق
قهوة 2 3.500 7.000
سكر 1 1.250 1.250
المجموع القرعي 8.250 hs
ay po المبيعات 7616 1.320 hs
:
الإجمالي 9.570 i.
"""


def test_arabic_photo_with_ocr_slips_in_the_labels():
    invoice = extract(ARABIC_PHOTO_OCR)
    assert invoice.vendor == "شركة الواحة للتوريدات"
    assert invoice.number == "7781"
    assert invoice.date == datetime.date(2026, 1, 5)
    assert invoice.subtotal == Decimal("8.250")
    assert invoice.tax == Decimal("1.320")
    assert invoice.total == Decimal("9.570")
    assert invoice.issues == []


def test_slip_tolerance_does_not_change_real_words():
    # المجموعة (a group, one letter longer) is not المجموع, and a sales total is not a tax.
    invoice = extract("مجموعة الريان\nالمجموعة 5\nاجمالي المبيعات 120.000\nالتاريخ: 01/02/2026")
    assert invoice.total == Decimal("120.000")
    assert invoice.tax is None
