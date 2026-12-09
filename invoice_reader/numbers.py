"""Turn the many ways invoices write numbers into plain decimals."""

import re
import unicodedata
from decimal import Decimal, InvalidOperation

_TRANSLATE = str.maketrans(
    {
        **{chr(0x0660 + i): str(i) for i in range(10)},  # Arabic-Indic digits
        **{chr(0x06F0 + i): str(i) for i in range(10)},  # Persian digits
        chr(0x066B): ".",  # Arabic decimal separator
        chr(0x066C): ",",  # Arabic thousands separator
        chr(0x066A): "%",  # Arabic percent sign
        chr(0x0640): None,  # tatweel, the letter-stretching stroke
    }
)

# Dates and times hold digits that are not money, so they are blanked out first.
_DATE_OR_TIME = re.compile(
    r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{1,2}:\d{2}(?::\d{2})?"
)
# Right-to-left text can glue a currency to the number ("د.أ8.250") or put the
# percent sign first ("%16"), so only Latin letters and digits count as neighbours.
_NUMBER = re.compile(r"(?<![\d.,A-Za-z])(%\s*)?(\d[\d,.]*\d|\d)(?![\dA-Za-z])(\s*%)?")


def normalize(text: str) -> str:
    """Plain digits, plain separators, base Arabic letters."""
    return unicodedata.normalize("NFKC", text).translate(_TRANSLATE)


def parse_amount(token: str) -> Decimal | None:
    """Read "1,250.75", "1.250,75", "12,50" or "12.500" as a decimal."""
    text = token.strip()
    if not re.fullmatch(r"\d[\d,.]*", text) or not text[-1].isdigit():
        return None
    if "," in text and "." in text:
        decimal_mark = "," if text.rfind(",") > text.rfind(".") else "."
        thousands_mark = "." if decimal_mark == "," else ","
        text = text.replace(thousands_mark, "").replace(decimal_mark, ".")
    elif "," in text:
        parts = text.split(",")
        if len(parts) == 2 and len(parts[1]) != 3:
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def amounts_in(line: str) -> list[Decimal]:
    """Every money amount on a line, leaving out percentages, dates and times."""
    line = _DATE_OR_TIME.sub(" ", normalize(line))
    amounts = []
    for match in _NUMBER.finditer(line):
        if match.group(1) or match.group(3):  # a percentage such as "16%" or "%16"
            continue
        value = parse_amount(match.group(2))
        if value is not None:
            amounts.append(value)
    return amounts
