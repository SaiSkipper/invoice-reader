"""Write the results as an Excel workbook: one row per invoice, and a second sheet with their items."""

import datetime
import io
import math
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .numbers import normalize, parse_amount

COLUMNS = ["File", "Vendor", "Invoice no.", "Date", "Subtotal", "Discount", "Shipping", "Tax", "Total", "Currency",
           "Check", "Read by"]
ITEM_COLUMNS = ["File", "Invoice no.", "Item", "Quantity", "Unit price", "Amount", "Check"]
AMOUNTS = {"Subtotal", "Discount", "Shipping", "Tax", "Total", "Quantity", "Unit price", "Amount"}
WIDTHS = {"File": 24, "Vendor": 30, "Invoice no.": 16, "Date": 12, "Check": 40, "Item": 40}


def to_excel(rows: list[dict], items: list[dict] | None = None) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Invoices"
    _fill(sheet, COLUMNS, rows)
    if items:
        _fill(workbook.create_sheet("Items"), ITEM_COLUMNS, items)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _fill(sheet, columns: list[str], rows: list[dict]) -> None:
    sheet.append(columns)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    check_fill = PatternFill("solid", fgColor="FFF2CC")
    for number, row in enumerate(rows, start=2):
        sheet.append([_value(name, row.get(name)) for name in columns])
        cells = [sheet.cell(number, column) for column in range(1, len(columns) + 1)]
        for name, cell in zip(columns, cells, strict=True):
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text from an invoice must never run as a formula
            if name in AMOUNTS:
                cell.number_format = "#,##0.###" if name == "Quantity" else "#,##0.00#"
            if name == "Date" and isinstance(cell.value, datetime.date):
                cell.number_format = "yyyy-mm-dd"
        if row.get("Check"):
            for cell in cells:
                cell.fill = check_fill

    for index, name in enumerate(columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = WIDTHS.get(name, 11)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def _empty(value) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) or value == ""


def _value(name: str, value):
    if _empty(value):
        return None
    if name in AMOUNTS:
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, (int, float)):
            return value
        parsed = parse_amount(normalize(str(value)).strip())
        return float(parsed) if parsed is not None else str(value)
    if name == "Date":
        if hasattr(value, "to_pydatetime"):  # pandas Timestamp
            value = value.to_pydatetime()
        if isinstance(value, datetime.datetime):
            return value.date()
        if isinstance(value, datetime.date):
            return value
    return str(value)
