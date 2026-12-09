"""Write the results as one Excel sheet."""

import datetime
import io
import math
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .numbers import normalize, parse_amount

COLUMNS = ["File", "Vendor", "Invoice no.", "Date", "Subtotal", "Tax", "Total", "Currency", "Check", "Read by"]
AMOUNTS = {"Subtotal", "Tax", "Total"}
WIDTHS = {"File": 24, "Vendor": 30, "Invoice no.": 16, "Date": 12, "Check": 40}


def to_excel(rows: list[dict]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Invoices"
    sheet.append(COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    check_fill = PatternFill("solid", fgColor="FFF2CC")
    for row in rows:
        values = [_value(name, row.get(name)) for name in COLUMNS]
        sheet.append(values)
        for name, cell in zip(COLUMNS, sheet[sheet.max_row], strict=True):
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text from an invoice must never run as a formula
            if name in AMOUNTS:
                cell.number_format = "#,##0.00#"
            if name == "Date" and isinstance(cell.value, datetime.date):
                cell.number_format = "yyyy-mm-dd"
        if row.get("Check"):
            for cell in sheet[sheet.max_row]:
                cell.fill = check_fill

    for index, name in enumerate(COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = WIDTHS.get(name, 11)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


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
