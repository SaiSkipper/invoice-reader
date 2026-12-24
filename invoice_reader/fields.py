"""Find the vendor, number, date and amounts in the text of an invoice or receipt.

The rules work on Arabic and English, and know the usual German labels. Arabic letters that are often written
interchangeably (أ إ آ ا, ة ه, ى ي) are folded together before matching, one
character for one character, so line positions never shift.
"""

import datetime
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from .items import Item, find_items, header_columns
from .numbers import amounts_in, may_be_thousands, normalize

MAX_LINE = 1000  # characters: no line of an invoice is longer, and odd files must not take minutes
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
# Real words that are one letter away from a label: "الضريبي" in "الرقم الضريبي" (tax number).
_NOT_SLIPS = {"الضريبي", "ضريبيه"}
_ARABIC_WORD = re.compile(r"[\u0621-\u064A]{5,}")
_NUMBER_WORD_SLIP = re.compile(r"(?<![\u0621-\u064A])ر[\u0621-\u064A]م(?=\s*(?:الفاتوره|الايصال|الوصل))")


def _one_swap(word: str, label: str) -> bool:
    return len(word) == len(label) and sum(a != b for a, b in zip(word, label, strict=True)) == 1


def _repair(line: str) -> str:
    """Undo one-letter OCR slips in Arabic label words. ``line`` is already folded."""
    def fix(match: re.Match) -> str:
        word = match.group(0)
        if word in _LABEL_WORDS or word in _NOT_SLIPS:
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
    "total excluding", "net amount", "net total", "amount before tax",
    "zwischensumme", "nettobetrag", "gesamt netto", "summe netto", "netto",
    "المجموع الفرعي", "قبل الضريبه", "بدون ضريبه", "غير شامل",
)
_TOTAL = _words(
    "grand total", "total due", "amount due", "balance due", "total amount",
    "amount payable", "total",
    "gesamtbetrag", "rechnungsbetrag", "gesamtsumme", "endbetrag", "gesamt", "zu zahlen", "bruttobetrag",
    "الاجمالي", "اجمالي", "المجموع", "المبلغ المطلوب", "المطلوب", "صافي المبلغ", "الصافي",
)
_STRONG_TOTAL = _words(
    "grand total", "total due", "amount due", "balance due", "amount payable",
    "incl", "including", "inclusive", "inkl", "شامل", "مع الضريبه", "المطلوب",
)
_INCLUSIVE = _words("incl", "including", "inclusive", "inkl", "شامل", "مع الضريبه")
_TAX = _words("vat", "sales tax", "tax", "gst", "mwst", "ust", "umsatzsteuer", "mehrwertsteuer",
              "ضريبه المبيعات", "الضريبه", "ضريبه", "ض.م")
# "المبيعات" (sales) alone, when OCR has lost the word ضريبة in front of it. Only used when
# the line has no total word, so "اجمالي المبيعات" (total sales) stays a total.
_WEAK_TAX = _words("المبيعات")
# "Tax No. 123456789" holds a registration number, and "Tax invoice 4417" an invoice number.
_TAX_ID = re.compile(
    r"\b(?:tax|vat|gst|sales tax)\s*(?:payer\s*)?(?:reg\w*\b\.?\s*)?"
    r"(?:no\b|number\b|num\b|id\b|#|identification\b)"
    r"|\bust\W{0,2}id\w*|\bsteuer\W?(?:nr|nummer)\b"
    r"|\b(?:tax|vat|gst)\s*reg\w*|\b(?:trn|tin)\b|\b(?:tax|vat|gst)\s*invoice\b"
    r"|(?:ال)?رقم\s*(?:ال)?(?:ضريبي|تسجيل|وطني)|الضريبي|فاتوره\s*(?:ضريبيه|ضريبه)",
    re.IGNORECASE,
)
_DISCOUNT = _words("discount", "you saved", "savings", "الخصم", "خصم", "حسم", "الحسم")
_SHIPPING = _words(
    "shipping", "delivery", "freight", "postage", "shipping and handling", "shipping & handling", "versand",
    "versandkosten", "الشحن", "شحن", "التوصيل", "توصيل",
)
_NOT_A_SHIPPING_COST = _words("free", "date", "ship to", "address", "مجاني", "تاريخ", "عنوان")
_PAID = _words(
    "paid", "cash", "change", "tendered", "deposit", "payment received", "المدفوع", "مدفوع", "الباقي", "نقدا",
)
# What is still open can be less than the invoice's total, when part of it is paid.
_BALANCE = _words("balance due", "amount due", "balance", "المتبقي", "الرصيد")
_NOT_MONEY = _words("qty", "quantity", "items", "item count", "عدد", "الكميه", "عدد الاصناف")

_ARABIC_NUMBER_LABEL = r"رقم\s*الفاتوره|فاتوره\s*رقم|رقم\s*الايصال|ايصال\s*رقم|رقم\s*الوصل"
_ID = r"((?=[A-Za-z\-/]*\d)[A-Za-z0-9][A-Za-z0-9\-/]*)"  # holds a digit: "Invoice No Date" names no invoice
_NUMBER_AFTER_LABEL = re.compile(
    r"(?:\b(?:invoice|receipt|bill|inv)\b\.?\s*(?:no\b\.?|number\b|num\b|#)|\brechnungs?\W{0,2}(?:nr\b\.?|nummer\b)"
    rf"|{_ARABIC_NUMBER_LABEL})\s*[:#.]?\s*{_ID}",
    re.IGNORECASE,
)
# Right-to-left PDF text often puts the value first: "7781 :رقم الفاتورة"
_NUMBER_BEFORE_LABEL = re.compile(rf"{_ID}\s*[:#.]?\s*(?:{_ARABIC_NUMBER_LABEL})")

_NUMBER_LABEL_ALONE = re.compile(
    r"(?:(?:tax\s*)?(?:invoice|receipt|bill|inv)\s*\.?\s*(?:no\.?|number|num\.?|#)"
    rf"|{_ARABIC_NUMBER_LABEL})\s*[:#.]?",
    re.IGNORECASE,
)
# "No. 7" on a line of its own, when nothing else names the number
_BARE_NUMBER = re.compile(rf"(?:no|nr|number|رقم)\s*[.:#]*\s*{_ID}", re.IGNORECASE)
_ID_ALONE = re.compile(rf"#?\s*{_ID}")
# "Invoice INV-2026-0001" without the word "number"
_NUMBER_AFTER_TITLE = re.compile(
    rf"(?:\b(?:invoice|receipt)\b|فاتوره(?:\s*ضريبيه)?|ايصال)\s*[:#]?\s*{_ID}(?!\S)", re.IGNORECASE
)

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
    **{name: i for i, name in enumerate(
        ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober",
         "november", "dezember"], start=1)},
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
_DAY_MONTH = re.compile(rf"(?<!\d)(\d{{1,2}})\.?\s+({_MONTH})\.?,?\s+(\d{{4}})(?!\d)", re.IGNORECASE)
_MONTH_DAY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})(?!\d)", re.IGNORECASE)
_DATE_LABEL = _words("date", "dated", "datum", "rechnungsdatum", "تاريخ")
_ISSUE_DATE_LABEL = _words("invoice date", "date of issue", "issue date", "issued", "date issued", "rechnungsdatum",
                           "تاريخ الفاتوره", "تاريخ الاصدار")
# Dates on an invoice that are not the invoice's own date
_OTHER_DATE_LABEL = _words(
    "due date", "payment due", "due on", "due by", "due", "pay by", "delivery date", "order date", "expiry date",
    "valid until", "shipping date", "ship date", "fällig am", "fällig", "lieferdatum", "leistungsdatum",
    "تاريخ الاستحقاق", "الاستحقاق", "تستحق", "تاريخ التسليم", "تاريخ الطلب", "تاريخ الانتهاء",
)

_CURRENCIES = {
    # A code can be glued to its amount ("JOD350.75"), so only letters around it rule it out.
    "JOD": re.compile(r"(?<![A-Za-z])JO?D(?![A-Za-z])|د\.أ|دينار"),
    "USD": re.compile(r"(?<![A-Za-z])USD(?![A-Za-z])|\$|دولار"),
    "EUR": re.compile(r"(?<![A-Za-z])EUR(?![A-Za-z])|€|يورو"),
    "GBP": re.compile(r"(?<![A-Za-z])GBP(?![A-Za-z])|£"),
    "SAR": re.compile(r"(?<![A-Za-z])SAR(?![A-Za-z])|ر\.س|ريال سعودي"),
    "AED": re.compile(r"(?<![A-Za-z])AED(?![A-Za-z])|د\.إ|درهم"),
    "EGP": re.compile(r"(?<![A-Za-z])EGP(?![A-Za-z])|ج\.م|جنيه"),
}
_ANY_CURRENCY = re.compile("|".join(p.pattern for p in _CURRENCIES.values()))

_VENDOR_LABEL = re.compile(
    r"^(?:from|vendor|seller|supplier|sold by|company|البائع|المورد|من|الشركه|الشركة)\s*:\s*(?=[^\W\d_])",
    re.IGNORECASE)
_CUSTOMER_LABEL = re.compile(
    r"^(?:to|customer|client|sold to|ship to|الى|العميل|الزبون|السيد|الساده)\s*:", re.IGNORECASE)
_NOT_VENDOR = _words(
    "rechnung", "invoice", "receipt", "bill", "date", "tel", "phone", "page", "www", "http",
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
    discount: Decimal | None = None
    shipping: Decimal | None = None
    currency: str = ""
    items: list[Item] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def extract(text: str) -> Invoice:
    """Read one invoice's text and return what could be found, with any doubts."""
    lines = [line.strip()[:MAX_LINE] for line in normalize(text).splitlines()]
    lines = [line for line in lines if line]
    folded = [_repair(_fold(line)) for line in lines]

    vendor = _vendor(lines, folded)
    plain = _with_values_beside_labels(folded)
    invoice = Invoice(
        vendor=vendor,
        number=_number(plain),
        date=_date(plain),
        currency=_currency("\n".join(lines)),
    )
    doubts = _read_amounts(invoice, plain)
    invoice.items, item_lines = find_items(lines, folded, _is_total, _is_label, _item_sums(invoice))
    verified = {i for i in item_lines if _kind(folded[i])}
    if verified:  # "Tax advice 2 50.00 100.00" is something sold, not the tax
        without = ["" if i in verified else line for i, line in enumerate(folded)]
        doubts = _read_amounts(invoice, _with_values_beside_labels(without))
        invoice.items, _ = find_items(lines, folded, _is_total, _is_label, _item_sums(invoice))
    invoice.issues = _issues(invoice) + doubts
    if invoice.date is None and (other := _any_date(plain)):
        invoice.date = other
        invoice.issues[invoice.issues.index("No date found")] = "Only a due or delivery date was found"
    return invoice


def _read_amounts(invoice: Invoice, lines: list[str]) -> list[str]:
    (invoice.subtotal, invoice.discount, invoice.shipping, invoice.tax, invoice.total, doubts) = _amounts(lines)
    return doubts


def _is_total(line: str) -> bool:
    return _kind(line) is not None


def _is_label(line: str) -> bool:
    """A line of the invoice's head: its number, a date, a phone or tax number."""
    return bool(_NOT_VENDOR.search(line) or _DATE_LABEL.search(line) or _TAX_ID.search(line) or _dates_in(line))


def _item_sums(invoice: Invoice) -> list[Decimal]:
    """What the items may add up to: the subtotal, or the total with or without what is added to it."""
    if invoice.subtotal is not None:
        return [invoice.subtotal, invoice.subtotal + (invoice.discount or 0)]
    if invoice.total is None:
        return []
    extra, off = invoice.shipping or Decimal(0), invoice.discount or Decimal(0)
    net = invoice.total - extra + off
    return [net, net - (invoice.tax or 0), invoice.total]


# The labels a row of headings can hold, in the order they are looked for ("Invoice date" before "Date").
_COLUMN_LABELS = (
    ("total", _words("amount due", "total due", "balance due")),
    ("other date", _OTHER_DATE_LABEL), ("invoice date", _ISSUE_DATE_LABEL), ("date", _DATE_LABEL),
    ("invoice no", re.compile(
        rf"\b(?:invoice|receipt|bill|inv)\b\.?\s*(?:no\b\.?|number\b|num\b|#)|{_ARABIC_NUMBER_LABEL}", re.IGNORECASE)),
    ("subtotal", _SUBTOTAL), ("discount", _DISCOUNT), ("shipping", _SHIPPING), ("total", _TOTAL), ("vat", _TAX),
)
_COLUMN_NAMES = {"other date": "due date"}


def _with_values_beside_labels(lines: list[str]) -> list[str]:
    """Some invoices put a row of headings over a row of values:

        Invoice No   Date         Subtotal   Tax     Total
        INV-7        05/12/2026   100.00     16.00   116.00

    Such a pair becomes one "label value" line for each column. When the two rows do not match, they stay."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        pairs = _columns(lines[i], lines[i + 1]) if i + 1 < len(lines) else []
        out += pairs or [lines[i]]
        i += 2 if pairs else 1
    return out


def _columns(heading: str, values: str) -> list[str]:
    if re.search(r"\d", heading) or not re.search(r"\d", values) or header_columns(heading) or _kind(values):
        return []
    found: list[tuple[int, str]] = []
    left = heading
    for name, pattern in _COLUMN_LABELS:
        for match in pattern.finditer(left):
            found.append((match.start(), name))
        left = pattern.sub(lambda match: "\0" * len(match.group(0)), left)
    if len(found) < 2 or re.search(r"[^\W\d_]{3,}", left):
        return []  # one label, or words between them: a sentence, not a row of headings
    names = [name for _, name in sorted(found)]
    dates = [match.group(0) for pattern in (_YMD, _DMY, _DAY_MONTH, _MONTH_DAY) for match in pattern.finditer(values)]
    rest = values
    for text in dates:
        rest = rest.replace(text, " ", 1)
    dates.sort(key=values.index)
    number = None
    if "invoice no" in names and (match := re.search(rf"(?<!\S)#?{_ID}(?!\S)", rest)):
        number, rest = match.group(1), rest[:match.start()] + " " + rest[match.end():]
    money = amounts_in(rest)
    wanted = {"date": [n for n in names if n.endswith("date")],
              "money": [n for n in names if not n.endswith("date") and n != "invoice no"]}
    if len(dates) != len(wanted["date"]) or len(money) != len(wanted["money"]):
        return []
    if number is None and "invoice no" in names:
        return []
    lines = [f"invoice no {number}"] if number else []
    lines += [f"{_COLUMN_NAMES.get(name, name)} {value}" for name, value in zip(wanted["date"], dates, strict=True)]
    return lines + [f"{name} {value}" for name, value in zip(wanted["money"], money, strict=True)]


def _kind(line: str) -> str | None:
    if _NOT_MONEY.search(line) or _TAX_ID.search(line):
        return None
    if _DISCOUNT.search(line) and not _SUBTOTAL.search(line):
        return "discount"
    if _SHIPPING.search(line) and not _TOTAL.search(line) and not _SUBTOTAL.search(line):
        return None if _NOT_A_SHIPPING_COST.search(line) or not re.search(r"\d", line) else "shipping"
    if _BALANCE.search(line):
        return "balance"
    if _PAID.search(line):
        return "paid" if _TOTAL.search(line) else None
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
    """Subtotal, discount, shipping, tax and total, and doubts about how they were read."""
    found: dict[str, list[tuple[bool, Decimal, str]]] = {
        kind: [] for kind in ("subtotal", "discount", "shipping", "tax", "total", "balance", "paid")
    }
    for i, line in enumerate(lines):
        kind = _kind(line)
        if kind is None:
            continue
        values = amounts_in(line)
        if not values and i + 1 < len(lines) and _only_an_amount(lines[i + 1]):
            line = lines[i + 1]
            values = amounts_in(line)
        if values:
            found[kind].append((bool(_STRONG_TOTAL.search(lines[i])), values[-1], line))

    def first(kind: str) -> Decimal | None:
        return found[kind][0][1] if found[kind] else None

    subtotal, discount, tax, shipping = first("subtotal"), first("discount"), first("tax"), first("shipping")
    discount = abs(discount) if discount is not None else None
    # "Total paid" and "Balance due" only stand in when no line gives the total itself.
    totals = found["total"] or found["balance"] or found["paid"]
    strong = [entry for entry in totals if entry[0]]
    chosen = (strong or totals or [None])[-1]
    total = chosen[1] if chosen else None

    if subtotal is not None and tax is not None:
        # Of several totals or tax lines, the ones that add up are the right ones.
        all_taxes = sum(value for _, value, _ in found["tax"])
        for some_tax in (tax, all_taxes):
            match = next((entry for entry in reversed(totals)
                          if _adds_up(subtotal, discount, some_tax, entry[1], shipping)), None)
            if match:
                chosen, tax, total = match, some_tax, match[1]
                break

    used = [entry for entry in (*found["subtotal"][:1], *found["tax"][:1], chosen) if entry]
    unsure = any(may_be_thousands(line) for _, _, line in used)
    return subtotal, discount, shipping, tax, total, ["An amount may have its thousands cut off"] if unsure else []


def _adds_up(subtotal: Decimal, discount: Decimal | None, tax: Decimal, total: Decimal,
             shipping: Decimal | None = None) -> bool:
    """The discount and the shipping may already be counted in the subtotal, so they count either way."""
    return any(abs(subtotal - off + extra + tax - total) <= Decimal("0.01")
               for off in {Decimal(0), discount or Decimal(0)} for extra in {Decimal(0), shipping or Decimal(0)})


def _number(lines: list[str]) -> str:
    for line in lines:
        match = _NUMBER_AFTER_LABEL.search(line) or _NUMBER_BEFORE_LABEL.search(line)
        if match:
            return match.group(1)
    for line, below in zip(lines, lines[1:], strict=False):
        if _NUMBER_LABEL_ALONE.fullmatch(line) and (match := _ID_ALONE.fullmatch(below)):
            return match.group(1)
    for line in lines:
        match = _NUMBER_AFTER_TITLE.search(line)
        if match and not _dates_in(match.group(1)):
            return match.group(1)
    for line in lines:
        if (match := _BARE_NUMBER.fullmatch(line)) and not _dates_in(match.group(1)):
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
    own, labelled, rest = [], [], []
    for i, line in enumerate(lines):
        other = _OTHER_DATE_LABEL.search(line)
        issue = _ISSUE_DATE_LABEL.search(line)
        if other and not issue:
            # "Date: 05/12/2026  Due date: 05/01/2027": what stands before the due date still counts
            line = line[:other.start()]
            if not _DATE_LABEL.search(line):
                continue
        group = own if issue else labelled if _DATE_LABEL.search(line) else rest
        if group is not rest and not _dates_in(line) and i + 1 < len(lines):
            line = lines[i + 1] if not _DATE_LABEL.search(lines[i + 1]) else ""
        group.append(line)
    return _any_date(own + labelled + rest)


def _any_date(lines: list[str]) -> datetime.date | None:
    return next((dates[0] for line in lines if (dates := _dates_in(line))), None)


def _currency(text: str) -> str:
    counts = Counter({code: len(p.findall(text)) for code, p in _CURRENCIES.items()})
    code, count = counts.most_common(1)[0]
    return code if count else ""


def _vendor(lines: list[str], folded: list[str]) -> str:
    for line, folded_line in list(zip(lines, folded, strict=True))[:8]:
        if (named := _VENDOR_LABEL.match(line)) and line[named.end():]:
            return line[named.end():]
        if _CUSTOMER_LABEL.match(folded_line):
            continue
        letters = sum(ch.isalpha() for ch in line)
        digits = sum(ch.isdigit() for ch in line)
        if letters < 2 or digits > letters:
            continue
        if _NOT_VENDOR.search(folded_line) or _TAX_ID.search(folded_line):
            continue
        if _kind(folded_line) in ("subtotal", "tax", "total") or (_kind(folded_line) and digits):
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
        if not _adds_up(invoice.subtotal, invoice.discount, invoice.tax, invoice.total, invoice.shipping):
            issues.append("Subtotal + tax does not add up to the total")
    return issues
