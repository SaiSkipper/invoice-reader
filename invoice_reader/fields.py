"""Find the vendor, number, date and amounts in the text of an invoice or receipt.

The rules work on Arabic and English. Arabic letters that are often written
interchangeably (أ إ آ ا, ة ه, ى ي) are folded together before matching, one
character for one character, so line positions never shift.
"""

import datetime
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from .numbers import amounts_in, normalize

_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي"})


def _fold(text: str) -> str:
    return text.translate(_FOLD)


# OCR on Arabic often gets one letter of a label wrong: القرعي for الفرعي, رهم for رقم.
# A word that is one swapped letter away from a label word becomes that label word. Only
# swaps, never added or dropped letters, so the line keeps its length, and only for words of
# five letters or more, where one slip cannot turn one real word into another.
_LABEL_WORDS = (
    "الفرعي", "الاجمالي", "اجمالي", "المجموع", "الضريبه", "ضريبه", "المبيعات",
    "الفاتوره", "فاتوره", "الايصال", "ايصال", "التاريخ", "تاريخ", "المطلوب", "الصافي",
)
_ARABIC_WORD = re.compile(r"[\u0621-\u064A]{5,}")
_NUMBER_WORD_SLIP = re.compile(r"(?<![\u0621-\u064A])ر[\u0621-\u064A]م(?=\s*(?:الفاتوره|الايصال|الوصل))")


def _one_swap(word: str, label: str) -> bool:
    return len(word) == len(label) and sum(a != b for a, b in zip(word, label, strict=True)) == 1


def _repair(line: str) -> str:
    """Undo one-letter OCR slips in Arabic label words. ``line`` is already folded."""
    def fix(match: re.Match) -> str:
        word = match.group(0)
        if word in _LABEL_WORDS:
            return word
        return next((label for label in _LABEL_WORDS if _one_swap(word, label)), word)

    return _NUMBER_WORD_SLIP.sub("رقم", _ARABIC_WORD.sub(fix, line))


def _words(*words: str) -> re.Pattern:
    parts = []
    for word in sorted(words, key=len, reverse=True):
        pattern = re.escape(word).replace(r"\ ", r"\s*")
        parts.append(rf"\b{pattern}\b" if word[0].isascii() else pattern)
    return re.compile("|".join(parts), re.IGNORECASE)


_SUBTOTAL = _words(
    "subtotal", "sub total", "sub-total", "total before tax", "total excl",
    "total excluding", "net amount", "amount before tax",
    "المجموع الفرعي", "قبل الضريبه", "بدون ضريبه", "غير شامل",
)
_TOTAL = _words(
    "grand total", "total due", "amount due", "balance due", "total amount",
    "amount payable", "total",
    "الاجمالي", "اجمالي", "المجموع", "المبلغ المطلوب", "المطلوب", "صافي المبلغ", "الصافي",
)
_STRONG_TOTAL = _words(
    "grand total", "total due", "amount due", "balance due", "amount payable",
    "incl", "including", "inclusive", "شامل", "مع الضريبه", "المطلوب",
)
_INCLUSIVE = _words("incl", "including", "inclusive", "شامل", "مع الضريبه")
_TAX = _words("vat", "sales tax", "tax", "gst", "ضريبه المبيعات", "الضريبه", "ضريبه", "ض.م")
# "المبيعات" (sales) alone, when OCR has lost the word ضريبة in front of it. Only used when
# the line has no total word, so "اجمالي المبيعات" (total sales) stays a total.
_WEAK_TAX = _words("المبيعات")
_NOT_MONEY = _words("qty", "quantity", "items", "item count", "عدد", "الكميه", "عدد الاصناف")

_ARABIC_NUMBER_LABEL = r"رقم\s*الفاتوره|فاتوره\s*رقم|رقم\s*الايصال|ايصال\s*رقم|رقم\s*الوصل"
_ID = r"([A-Za-z0-9][A-Za-z0-9\-/]*)"
_NUMBER_AFTER_LABEL = re.compile(
    r"(?:\b(?:invoice|receipt|bill|inv)\b\.?\s*(?:no\b\.?|number\b|num\b|#)"
    rf"|{_ARABIC_NUMBER_LABEL})\s*[:#.]?\s*{_ID}",
    re.IGNORECASE,
)
# Right-to-left PDF text often puts the value first: "7781 :رقم الفاتورة"
_NUMBER_BEFORE_LABEL = re.compile(rf"{_ID}\s*[:#.]?\s*(?:{_ARABIC_NUMBER_LABEL})")

_MONTHS = {
    **{name: i for i, name in enumerate(
        ["january", "february", "march", "april", "may", "june", "july",
         "august", "september", "october", "november", "december"], start=1)},
    **{name: i for i, name in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1)},
    "sept": 9,
    **{name: i for i, name in enumerate(
        ["يناير", "فبراير", "مارس", "ابريل", "مايو", "يونيو", "يوليو", "اغسطس",
         "سبتمبر", "اكتوبر", "نوفمبر", "ديسمبر"], start=1)},
    # Month names used in Jordan, Syria, Lebanon and Palestine
    **{name: i for i, name in enumerate(
        ["كانون الثاني", "شباط", "اذار", "نيسان", "ايار", "حزيران", "تموز", "اب",
         "ايلول", "تشرين الاول", "تشرين الثاني", "كانون الاول"], start=1)},
}
_MONTH = "|".join(
    re.escape(name).replace(r"\ ", r"\s+") for name in sorted(_MONTHS, key=len, reverse=True)
)
_YMD = re.compile(r"(?<!\d)(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})(?!\d)")
_DMY = re.compile(r"(?<!\d)(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})(?!\d)")
_DAY_MONTH = re.compile(rf"(?<!\d)(\d{{1,2}})\s+({_MONTH})\.?,?\s+(\d{{4}})(?!\d)", re.IGNORECASE)
_MONTH_DAY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})(?!\d)", re.IGNORECASE)
_DATE_LABEL = _words("date", "dated", "تاريخ")

_CURRENCIES = {
    "JOD": re.compile(r"\bJOD\b|\bJD\b|د\.أ|دينار"),
    "USD": re.compile(r"\bUSD\b|\$|دولار"),
    "EUR": re.compile(r"\bEUR\b|€|يورو"),
    "GBP": re.compile(r"\bGBP\b|£"),
    "SAR": re.compile(r"\bSAR\b|ر\.س|ريال سعودي"),
    "AED": re.compile(r"\bAED\b|د\.إ|درهم"),
    "EGP": re.compile(r"\bEGP\b|ج\.م|جنيه"),
}
_ANY_CURRENCY = re.compile("|".join(p.pattern for p in _CURRENCIES.values()))

_NOT_VENDOR = _words(
    "invoice", "receipt", "bill", "date", "tel", "phone", "page", "www", "http",
    "فاتوره", "ايصال", "وصل", "تاريخ", "التاريخ", "هاتف", "صفحه", "رقم",
)


@dataclass
class Invoice:
    vendor: str = ""
    number: str = ""
    date: datetime.date | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str = ""
    issues: list[str] = field(default_factory=list)


def extract(text: str) -> Invoice:
    """Read one invoice's text and return what could be found, with any doubts."""
    lines = [line.strip() for line in normalize(text).splitlines()]
    lines = [line for line in lines if line]
    folded = [_repair(_fold(line)) for line in lines]

    invoice = Invoice(
        vendor=_vendor(lines, folded),
        number=_number(folded),
        date=_date(folded),
        currency=_currency("\n".join(lines)),
    )
    invoice.subtotal, invoice.tax, invoice.total = _amounts(folded)
    invoice.issues = _issues(invoice)
    return invoice


def _kind(line: str) -> str | None:
    if _NOT_MONEY.search(line):
        return None
    if _SUBTOTAL.search(line):
        return "subtotal"
    has_tax, has_total = bool(_TAX.search(line)), bool(_TOTAL.search(line))
    if has_tax and has_total:
        return "total" if _INCLUSIVE.search(line) else "tax"
    if has_total:
        return "total"
    if has_tax or _WEAK_TAX.search(line):
        return "tax"
    return None


def _only_an_amount(line: str) -> bool:
    rest = _ANY_CURRENCY.sub(" ", line)
    return bool(re.fullmatch(r"[\d\s.,:%-]+", rest)) and bool(re.search(r"\d", rest))


def _amounts(lines: list[str]):
    found: dict[str, list[tuple[bool, Decimal]]] = {"subtotal": [], "tax": [], "total": []}
    for i, line in enumerate(lines):
        kind = _kind(line)
        if kind is None:
            continue
        values = amounts_in(line)
        if not values and i + 1 < len(lines) and _only_an_amount(lines[i + 1]):
            values = amounts_in(lines[i + 1])
        if values:
            found[kind].append((bool(_STRONG_TOTAL.search(line)), values[-1]))

    subtotal = found["subtotal"][0][1] if found["subtotal"] else None
    tax = found["tax"][0][1] if found["tax"] else None
    totals = found["total"]
    strong = [value for is_strong, value in totals if is_strong]
    total = strong[-1] if strong else (totals[-1][1] if totals else None)
    return subtotal, tax, total


def _number(lines: list[str]) -> str:
    for line in lines:
        match = _NUMBER_AFTER_LABEL.search(line) or _NUMBER_BEFORE_LABEL.search(line)
        if match:
            return match.group(1)
    return ""


def _make_date(year: int, month: int, day: int) -> datetime.date | None:
    if year < 100:
        year += 2000
    if not 1990 <= year <= 2100:
        return None
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def _dates_in(line: str) -> list[datetime.date]:
    dates = []
    for m in _YMD.finditer(line):
        dates.append(_make_date(int(m[1]), int(m[2]), int(m[3])))
    for m in _DMY.finditer(line):
        a, b, year = int(m[1]), int(m[2]), int(m[3])
        day_first = a > 12 or b <= 12  # Jordan writes the day first
        dates.append(_make_date(year, b, a) if day_first else _make_date(year, a, b))
    for m in _DAY_MONTH.finditer(line):
        dates.append(_make_date(int(m[3]), _month(m[2]), int(m[1])))
    for m in _MONTH_DAY.finditer(line):
        dates.append(_make_date(int(m[3]), _month(m[1]), int(m[2])))
    return [d for d in dates if d]


def _month(name: str) -> int:
    return _MONTHS[re.sub(r"\s+", " ", name.lower())]


def _date(lines: list[str]) -> datetime.date | None:
    labelled = [line for line in lines if _DATE_LABEL.search(line)]
    for line in labelled + lines:
        dates = _dates_in(line)
        if dates:
            return dates[0]
    return None


def _currency(text: str) -> str:
    counts = Counter({code: len(p.findall(text)) for code, p in _CURRENCIES.items()})
    code, count = counts.most_common(1)[0]
    return code if count else ""


def _vendor(lines: list[str], folded: list[str]) -> str:
    for line, folded_line in list(zip(lines, folded, strict=True))[:8]:
        letters = sum(ch.isalpha() for ch in line)
        digits = sum(ch.isdigit() for ch in line)
        if letters < 2 or digits > letters:
            continue
        if _NOT_VENDOR.search(folded_line) or _kind(folded_line):
            continue
        return line
    return ""


def _issues(invoice: Invoice) -> list[str]:
    issues = []
    if invoice.total is None:
        issues.append("No total found")
    if invoice.date is None:
        issues.append("No date found")
    if None not in (invoice.subtotal, invoice.tax, invoice.total):
        if abs(invoice.subtotal + invoice.tax - invoice.total) > Decimal("0.01"):
            issues.append("Subtotal + tax does not add up to the total")
    return issues
