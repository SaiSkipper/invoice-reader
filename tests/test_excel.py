import datetime
import io
import math
from decimal import Decimal

from openpyxl import load_workbook

from invoice_reader.excel import COLUMNS, to_excel


def sheet(rows):
    return load_workbook(io.BytesIO(to_excel(rows))).active


def test_header_and_values():
    ws = sheet([{
        "File": "a.pdf", "Vendor": "Blue Harbor", "Invoice no.": "INV-1",
        "Date": datetime.date(2026, 3, 14), "Subtotal": Decimal("58.50"), "Tax": 9.36,
        "Total": Decimal("67.86"), "Currency": "JOD", "Check": "", "Read by": "PDF text",
    }])
    assert [c.value for c in ws[1]] == COLUMNS
    row = {name: cell for name, cell in zip(COLUMNS, ws[2], strict=True)}
    assert row["Vendor"].value == "Blue Harbor"
    assert row["Total"].value == 67.86 and row["Total"].data_type == "n"
    assert row["Tax"].value == 9.36
    assert row["Date"].value == datetime.datetime(2026, 3, 14)
    assert row["Date"].is_date


def test_text_from_an_invoice_never_becomes_a_formula():
    ws = sheet([{"Vendor": '=HYPERLINK("http://evil.example","x")', "Invoice no.": "=1+1", "File": "+cmd.pdf"}])
    row = {name: cell for name, cell in zip(COLUMNS, ws[2], strict=True)}
    for name in ("Vendor", "Invoice no.", "File"):
        assert row[name].data_type == "s"
    assert row["Vendor"].value.startswith("=HYPERLINK")


def test_missing_and_edited_values():
    ws = sheet([{"Total": math.nan, "Subtotal": None, "Tax": "1,250.50", "Date": "sometime"}])
    row = {name: cell for name, cell in zip(COLUMNS, ws[2], strict=True)}
    assert row["Total"].value is None
    assert row["Subtotal"].value is None
    assert row["Tax"].value == 1250.5
    assert row["Date"].value == "sometime"


def test_pandas_timestamp_dates():
    import pandas as pd

    ws = sheet([{"Date": pd.Timestamp("2026-01-05")}])
    assert ws["D2"].value == datetime.datetime(2026, 1, 5)
