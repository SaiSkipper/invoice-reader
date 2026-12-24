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
# A currency glued to the number ("JOD350.75", "350.75JOD", "Rs.100") is not part of it.
_GLUED_CURRENCY = re.compile(
    r"(?<![A-Za-z])(?:JOD|JD|USD|EUR|GBP|SAR|SR|AED|EGP|QAR|KWD|BHD|OMR|ILS|TRY|INR|PKR|Rs)\.?(?=\s*-?\d)"
    r"|(?<=\d)(?:JOD|JD|USD|EUR|GBP|SAR|SR|AED|EGP|QAR|KWD|BHD|OMR|ILS|TRY|INR|PKR)(?![A-Za-z])",
    re.IGNORECASE,
)
# Spaces and apostrophes that only ever stand between thousands: 1 160,00 and 1'160.00
_THOUSANDS_SPACE = re.compile("(?<=\\d)[\u00a0\u202f\u2009'\u2019](?=\\d{3}(?!\\d))")
_SPACED_DECIMAL_COMMA = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+,\d{2}(?!\d)")
_SPACED_DECIMAL_POINT = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+\.\d{2}(?!\d)")
# Right-to-left text can glue a currency to the number ("د.أ8.250") or put the
# percent sign first ("%16"), so only Latin letters and digits count as neighbours.
# A minus belongs to the number only when it touches it: "Total - 20.00" is a dash.
_NUMBER = re.compile(
    r"(?<![\d.,A-Za-z])(%\s*)?((?<![\w-])-(?=\d)|\((?=\d[\d,.]*[.,]\d{2,3}\)))?"
    r"(\d[\d,.]*\d|\d)(?![\dA-Za-z]|[.,]\d)(\s*%)?"
)


def normalize(text: str) -> str:
    """Plain digits, plain separators, base Arabic letters."""
    text = _THOUSANDS_SPACE.sub("", text.replace("\u2212", "-"))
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
        if len(parts) == 2 and (len(parts[1]) != 3 or not parts[0].strip("0")):  # 12,50 and 0,125
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


_CURRENCY = re.compile(
    r"[$€£¥₪]|(?<!\w)د\.?\s?[أاإ]\.?(?!\w)|ر\.\s?س\.?|ج\.\s?م\.?|(?<!\w)(?:دينار|ريال|درهم|جنيه|دولار|يورو)(?!\w)"
    r"|(?<![A-Za-z])(?:JOD|JD|USD|EUR|GBP|SAR|AED|EGP|QAR|KWD|BHD|OMR|ILS|TRY|INR|PKR)(?![A-Za-z])"
)


def without_currency(line: str) -> str:
    """The line with its currencies and dates taken out, and spaced thousands joined."""
    line = _GLUED_CURRENCY.sub(" ", _DATE_OR_TIME.sub(" ", normalize(line)))
    line = _CURRENCY.sub(" ", line)
    return _SPACED_DECIMAL_COMMA.sub(lambda match: match.group(0).replace(" ", ""), line)


def amounts_in(line: str) -> list[Decimal]:
    """Every money amount on a line, leaving out percentages, dates and times."""
    line = _GLUED_CURRENCY.sub(" ", _DATE_OR_TIME.sub(" ", normalize(line)))
    line = _SPACED_DECIMAL_COMMA.sub(lambda match: match.group(0).replace(" ", ""), line)
    amounts = []
    for match in _NUMBER.finditer(line):
        if match.group(1) or match.group(4):  # a percentage such as "16%" or "%16"
            continue
        value = parse_amount(match.group(3))
        if value is not None:
            amounts.append(-value if match.group(2) else value)
    return amounts


def may_be_thousands(line: str) -> bool:
    """Whether a line ends like "1 200.50", which is one amount or a 1 followed by 200.50."""
    line = _DATE_OR_TIME.sub(" ", normalize(line))
    matches = list(_SPACED_DECIMAL_POINT.finditer(line))
    return bool(matches) and not re.search(r"\d", line[matches[-1].end():])
