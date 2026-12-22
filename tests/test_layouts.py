"""Layouts seen on real invoices: tax numbers, due dates, part payments, discounts, glued currencies."""

import pytest

from invoice_reader.fields import extract

LAYOUTS = [  # text, (subtotal, tax, total, date, number)
    ('محل النور\nالرقم الضريبي: 123456789\nالتاريخ: 05/12/2026\nالمجموع الفرعي 100.00'
     '\nضريبة المبيعات 16% 16.00\nالإجمالي 116.00',
     ('100.00', '16.00', '116.00', '2026-12-05', '')),
    ('Shop A\nTax No. 123456789\nDate 05/12/2026\nSubtotal 100\nVAT 16% 16\nTotal 116',
     ('100', '16', '116', '2026-12-05', '')),
    ('Shop A\nVAT Reg. No: 99887766\nDate 05/12/2026\nSubtotal 100\nVAT 16% 16\nTotal 116',
     ('100', '16', '116', '2026-12-05', '')),
    ('Shop A\nDue date: 05/01/2027\nInvoice date: 05/12/2026\nTotal 104.40 JOD',
     (None, None, '104.40', '2026-12-05', '')),
    ('محل\nتاريخ الاستحقاق: 05/01/2027\nتاريخ الفاتورة: 05/12/2026\nالمجموع 5.000',
     (None, None, '5.000', '2026-12-05', '')),
    ('Shop A\nDate: 05/12/2026  Due date: 05/01/2027\nTotal 5.00',
     (None, None, '5.00', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal 104.40 JOD\nTotal paid 50.00\nBalance due 54.40',
     (None, None, '104.40', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nSubtotal 90.00\nVAT 14.40\nTotal 104.40 JOD\nPaid 50.00\nBalance due 54.40',
     ('90.00', '14.40', '104.40', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nSubtotal 100.00\nDiscount 10.00\nTax 14.40\nTotal 104.40',
     ('100.00', '14.40', '104.40', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal 104.40\nTotal discount 10.00',
     (None, None, '104.40', '2026-12-05', '')),
    ('Shop A\nInvoice Number\nINV-2026-0001\nDate 05/12/2026\nTotal 5.00',
     (None, None, '5.00', '2026-12-05', 'INV-2026-0001')),
    ('Shop A\nInvoice INV-2026-0001\nDate 05/12/2026\nTotal 5.00',
     (None, None, '5.00', '2026-12-05', 'INV-2026-0001')),
    ('Shop A\nInvoice No Date Total\nDate 05/12/2026\nTotal 5.00',
     (None, None, '5.00', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal 350.75JOD',
     (None, None, '350.75', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal JOD350.75',
     (None, None, '350.75', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal 1 160,00 EUR',
     (None, None, '1160.00', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal 1\u202f160.00 EUR',
     (None, None, '1160.00', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal -20.00',
     (None, None, '-20.00', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nSubtotal 100.00\nVAT 4% 2.00\nVAT 16% 8.00\nTotal 110.00',
     ('100.00', '10.00', '110.00', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal 0,125',
     (None, None, '0.125', '2026-12-05', '')),
    ('Shop A\nDate 05/12/2026\nTotal - 20.00',
     (None, None, '20.00', '2026-12-05', '')),
    ('Shop A\nTax Invoice No: 4417\nDate 05/12/2026\nTotal 20.00',
     (None, None, '20.00', '2026-12-05', '4417')),
    ('Shop A\nTAX INVOICE 4417\nDate 05/12/2026\nTotal 20.00',
     (None, None, '20.00', '2026-12-05', '4417')),
    ('Shop A\nDue date 05/01/2027\nInvoice date\n05/12/2026\nTotal 20.00',
     (None, None, '20.00', '2026-12-05', '')),
]


@pytest.mark.parametrize("text, expected", LAYOUTS, ids=[text.splitlines()[1][:30] for text, _ in LAYOUTS])
def test_layout(text, expected):
    invoice = extract(text)
    amounts = tuple(None if value is None else str(value) for value in (invoice.subtotal, invoice.tax, invoice.total))
    assert (*amounts, str(invoice.date), invoice.number) == expected
    assert invoice.issues == []


def test_an_amount_that_may_be_cut_is_marked():
    # 1 200.50 can be one amount, or a quantity of 1 and 200.50
    assert extract("Shop\nDate 05/12/2026\nTotal 1 200.50").issues == ["An amount may have its thousands cut off"]
    assert extract("Shop\nDate 05/12/2026\nTotal 3 45.50").issues == []


def test_only_a_due_date():
    invoice = extract("Shop\nDue date: 05/01/2027\nTotal 5.00")
    assert str(invoice.date) == "2027-01-05"
    assert invoice.issues == ["Only a due or delivery date was found"]


def test_vendor_names_that_look_like_labels():
    assert extract("Discount Store\nTotal 5.00").vendor == "Discount Store"
    assert extract("VAT Reg No: 99887766\nBlue Harbor\nTotal 5.00").vendor == "Blue Harbor"
