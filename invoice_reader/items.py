"""Read the product lines of an invoice: what was bought, how many, at what price.

A line only counts when it stands in the items table (a header row that names at least two of
item / quantity / price / amount, down to the first total), or, on a receipt without such a header,
when the lines above the total add up to it. Quantity x price = amount decides which number is which,
and a row where that fails is kept but marked for a check.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from .numbers import normalize, parse_amount, without_currency

CENT = Decimal("0.011")  # shops round each line
MAX_ITEMS = 500
MAX_LINE = 300  # no row of a table is longer


@dataclass
class Item:
    description: str
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    check: str = ""


# Header words, folded (ا for أ, ه for ة, ي for ى).
_HEADER = {
    "name": re.compile(r"\b(?:item|items|description|product|service|details|article|artikel|beschreibung"
                       r"|bezeichnung)\b"
                       r"|الصنف|الاصناف|البيان|الوصف|المنتج|الماده|الخدمه|التفاصيل", re.I),
    "quantity": re.compile(r"\b(?:qty|quantity|units|hours|hrs|menge|anzahl)\b|الكميه|العدد", re.I),
    "price": re.compile(r"\b(?:unit\s?price|unit\s?cost|price|rate|einzelpreis|preis)\b|السعر|سعر", re.I),
    "amount": re.compile(r"\b(?:amount|line\s?total|total|gesamtpreis|gesamt|betrag|summe)\b"
                         r"|المبلغ|الاجمالي|المجموع|القيمه", re.I),
}
_NUMBER = re.compile(r"\(?-?\d[\d.,]*\)?")
_PERCENT = re.compile(r"%?\d[\d.,]*%?")
_PERCENT_ON_LINE = re.compile(r"(\d[\d.,]*)\s?%|%\s?(\d[\d.,]*)")
_FILLER = re.compile(r"[x×*@=|]|pcs?\.?|ea\.?|each|hrs?|h|stk\.?|[A-Z]", re.I)
_GLUED = re.compile(r"(?P<name>.*?[^\d\s.,])\s*(?P<numbers>\d+[.]\d{2,3}\d+[.]\d{2,3})$")
_LINE_NUMBER = re.compile(r"^(\d{1,3})[.)]?\s+(?=\D)")
_NO_NAME = re.compile(r"[\W\d_]*")


def find_items(lines: list[str], folded: list[str], is_total: Callable[[str], bool],
               is_label: Callable[[str], bool], sums: list[Decimal]) -> tuple[list[Item], set[int]]:
    """The items, and the numbers of the lines they stand on. ``sums``: what the items may add up to."""
    end = 0
    for start, line in enumerate(folded):
        if start >= end and (columns := header_columns(line)):
            items, used, end = _table(lines, folded, start + 1, columns, is_total)
            if items:
                _compare(items, sums)
                return items, used
    return _receipt(lines, folded, is_total, is_label, sums)


def header_columns(line: str) -> list[str]:
    """The number columns a header row names, in order, or [] when the line is not such a header."""
    if re.search(r"\d", line):
        return []
    places = {key: match.start() for key, pattern in _HEADER.items() if (match := pattern.search(line))}
    if len(places) < 2 or not places.keys() & {"name", "quantity", "price"} or not places.keys() & {"price", "amount"}:
        return []
    return sorted((key for key in places if key != "name"), key=places.__getitem__)


def _table(lines, folded, start, columns, is_total) -> tuple[list[Item], set[int], int]:
    """The rows from ``start`` to the first total, the numbers of their lines, and the line it stopped at."""
    items: list[Item] = []
    used: set[int] = set()
    waiting = ""  # a long name can stand on the lines above its numbers
    i = start
    for i in range(start, len(lines)):
        name, numbers = split_row(lines[i])
        item = _verified(name, numbers, columns) or _unglued(lines[i])
        if item is None and is_total(folded[i]):
            break
        if item is None and not numbers:
            if header_columns(folded[i]) or re.search(r"\d", lines[i]):
                continue  # the header again on the next page, "Page 1/2", "SKU 4417"
            if items and not waiting:
                items[-1].description = f"{items[-1].description} {lines[i]}"[:200]
            elif not items:
                waiting = lines[i]
            continue
        item = item or _by_position(name, numbers, columns, lines[i])
        if waiting and not items:
            item.description, waiting = f"{waiting} {item.description}".strip(), ""
        if _NO_NAME.fullmatch(item.description):
            continue
        items.append(item)
        used.add(i)
        if len(items) == MAX_ITEMS:
            break
    _drop_line_numbers(items)
    return items, used, i + 1


def split_row(line: str) -> tuple[str, list[Decimal]]:
    """ "Printer paper A4 3 4.500 13.500" -> the name and its numbers. Percentages are left out."""
    if len(line) > MAX_LINE:
        return line[:MAX_LINE], []
    words = without_currency(line).split()
    numbers = _numbers_at_the_end(words)
    if not numbers and re.search(r"[\u0600-\u06FF]", line):  # right-to-left text can put the numbers first
        words.reverse()
        numbers = _numbers_at_the_end(words)
        words.reverse()
        return " ".join(words[_count(words):]), numbers
    end = len(words) - _count(words[::-1])
    return " ".join(words[:end]), numbers


def _count(words: list[str]) -> int:
    """How many words at the start are numbers, percentages or the small words between them."""
    count = last_number = 0
    for word in words:
        if _NUMBER.fullmatch(word) or _PERCENT.fullmatch(word):
            last_number = count + 1
        elif not _FILLER.fullmatch(word):
            break
        count += 1
    return last_number


def _numbers_at_the_end(words: list[str]) -> list[Decimal]:
    numbers = []
    for word in reversed(words[len(words) - _count(words[::-1]):]):
        if _NUMBER.fullmatch(word):
            value = parse_amount(word.strip("()-"))
            if value is None:
                return []
            numbers.append(-value if word[0] in "(-" else value)
    return numbers[::-1]


def _multiplies(quantity: Decimal, price: Decimal, amount: Decimal) -> bool:
    return abs(quantity * price - amount) <= CENT


def _verified(name: str, numbers: list[Decimal], columns: list[str]) -> Item | None:
    """The last three numbers when they multiply; numbers left of them belong to the name ("Pack of 12")."""
    if len(numbers) < 3 or not name:
        return None
    first, second, amount = numbers[-3:]
    if not _multiplies(first, second, amount) or not amount:
        return None
    if "price" in columns and "quantity" in columns and columns.index("price") < columns.index("quantity"):
        first, second = second, first
    rest = " ".join(str(number) for number in numbers[:-3])
    return Item(f"{name} {rest}".strip(), first, second, amount)


def _unglued(line: str) -> Item | None:
    """Some PDFs give a row with no spaces between its cells, "قهوة23.5007.000": only one way of cutting it
    makes quantity x price = amount (2, 3.500, 7.000)."""
    match = _GLUED.fullmatch(without_currency(line).strip()) if len(line) <= MAX_LINE else None
    if not match:
        return None
    text, found = match["numbers"], []
    for q_end in range(1, min(5, len(text))):
        quantity = text[:q_end]
        if not quantity.isdigit() or quantity[0] == "0":
            break
        if rest := re.fullmatch(r"(\d+\.\d{3})(\d+\.\d{3})|(\d+\.\d{2})(\d+\.\d{2})", text[q_end:]):
            price, amount = (Decimal(part) for part in rest.groups() if part)
            if amount and _multiplies(Decimal(quantity), price, amount):
                found.append(Item(match["name"].strip(), Decimal(quantity), price, amount))
    return found[0] if len(found) == 1 else None


def _by_position(name: str, numbers: list[Decimal], columns: list[str], line: str) -> Item:
    """Rows where quantity x price is not the amount: a discount or tax column, or fewer numbers."""
    if len(numbers) >= 4 and _discounted(*numbers[-4:]):
        return Item(name, numbers[-4], numbers[-3], numbers[-1])
    if len(numbers) == 3 and (percent := _PERCENT_ON_LINE.search(normalize(line))):
        quantity, price, amount = numbers
        share = parse_amount(percent[1] or percent[2]) or Decimal(0)
        if any(abs(quantity * price * (100 + change) / 100 - amount) <= CENT for change in (-share, share)):
            return Item(name, quantity, price, amount)
    if len(numbers) == len(columns):
        cells = dict(zip(columns, numbers, strict=True))
        quantity, price, amount = cells.get("quantity"), cells.get("price"), cells.get("amount")
        if amount is None and quantity is not None and price is not None:
            amount = quantity * price
        wrong = None not in (quantity, price, amount) and not _multiplies(quantity, price, amount)
        return Item(name, quantity, price, amount if amount is not None else price,
                    "Quantity x price is not the amount" if wrong else "")
    return Item(name, amount=numbers[-1], check="" if len(numbers) == 1 else "Only the amount could be read")


def _discounted(quantity: Decimal, price: Decimal, discount: Decimal, amount: Decimal) -> bool:
    return bool(discount) and (_multiplies(quantity, price, amount + discount)
                               or abs(quantity * price * (100 - discount) / 100 - amount) <= CENT)


def _drop_line_numbers(items: list[Item]) -> None:
    """ "1 Paper", "2 Ink": the numbers count the rows and are not part of the names."""
    numbers = [match[1] if (match := _LINE_NUMBER.match(item.description)) else None for item in items]
    if numbers == [str(n) for n in range(1, len(items) + 1)]:
        for item in items:
            item.description = _LINE_NUMBER.sub("", item.description)


def _total_of(items: list[Item]) -> Decimal:
    return sum((item.amount for item in items if item.amount is not None), Decimal(0))


def _agrees(items: list[Item], sums: list[Decimal]) -> bool:
    return any(abs(_total_of(items) - expected) <= Decimal("0.02") for expected in sums)


def _compare(items: list[Item], sums: list[Decimal]) -> None:
    if sums and not _agrees(items, sums):
        for item in items:
            item.check = item.check or f"The items add up to {_total_of(items)}, not to {sums[0]}"


def _receipt(lines, folded, is_total, is_label, sums) -> tuple[list[Item], set[int]]:
    """ "Milk 1.20 / Bread 0.80 / TOTAL 2.00": lines right above the first total, if they add up to it."""
    first = next((i for i, line in enumerate(folded) if is_total(line)), None)
    if first is None or not sums:
        return [], set()
    items: list[Item] = []
    used: set[int] = set()
    for i in range(first - 1, -1, -1):
        name, numbers = split_row(lines[i])
        if _NO_NAME.fullmatch(lines[i]):
            continue  # a line of dashes
        if not numbers or sum(ch.isalpha() for ch in name) < 2 or is_label(folded[i]):
            break
        items.insert(0, _verified(name, numbers, []) or Item(name, amount=numbers[-1]))
        used.add(i)
        if _agrees(items, sums):
            return items, used
    return [], set()
