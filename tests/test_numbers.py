from decimal import Decimal

import pytest

from invoice_reader.numbers import amounts_in, normalize, parse_amount


def test_arabic_digits_and_separators_become_plain():
    assert normalize("المجموع ١٢٬٥٠٠٫٧٥") == "المجموع 12,500.75"
    assert normalize("۱۲۳") == "123"


def test_tatweel_and_presentation_forms_are_removed():
    # "المجموع" stretched with tatweel, and written in presentation forms as some PDFs do
    assert normalize("المجـــموع") == "المجموع"
    assert normalize("ﺍﻟﻤﺠﻤﻮﻉ") == "المجموع"


@pytest.mark.parametrize(
    "token, expected",
    [
        ("12", "12"),
        ("12.500", "12.500"),
        ("1,250", "1250"),
        ("1,250.75", "1250.75"),
        ("1.250,75", "1250.75"),
        ("12,50", "12.50"),
        ("1.250.000", "1250000"),
    ],
)
def test_parse_amount(token, expected):
    assert parse_amount(token) == Decimal(expected)


def test_parse_amount_refuses_text():
    assert parse_amount("abc") is None
    assert parse_amount("") is None


def test_amounts_in_skips_percentages_and_dates():
    assert amounts_in("VAT 16% 4.00") == [Decimal("4.00")]
    assert amounts_in("Date 12/03/2026 Total 45.50") == [Decimal("45.50")]
    assert amounts_in("2026-03-12 total 10") == [Decimal("10")]


def test_amounts_in_reads_currency_symbols_next_to_numbers():
    assert amounts_in("Total: $1,250.00") == [Decimal("1250.00")]
    assert amounts_in("المجموع: 25.500 د.أ") == [Decimal("25.500")]


def test_amounts_glued_to_arabic_currency_and_percent_written_first():
    # How PDF text from right-to-left pages often comes out
    assert amounts_in("المجموع الفرعي د.أ8.250") == [Decimal("8.250")]
    assert amounts_in("%16 ضريبة المبيعات د.أ1.320") == [Decimal("1.320")]
    assert amounts_in("الإجمالي 9.570د.أ") == [Decimal("9.570")]
