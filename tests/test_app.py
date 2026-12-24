import datetime
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_page_opens_without_files():
    at = AppTest.from_file(APP).run(timeout=60)
    assert not at.exception
    assert at.title[0].value.endswith("Invoice Reader")


def test_samples_fill_the_table():
    at = AppTest.from_file(APP).run(timeout=60)
    at.button[0].click().run(timeout=120)
    assert not at.exception
    table = at.dataframe[0].value if at.dataframe else at.get("arrow_data_frame")[0].value
    rows = {row["File"]: row for row in table.to_dict("records")}

    english = rows["english-invoice.pdf"]
    assert english["Vendor"] == "Blue Harbor Supplies Ltd."
    assert english["Total"] == 67.86
    assert english["Read by"] == "PDF text"

    arabic = rows["arabic-invoice.pdf"]
    assert arabic["Total"] == 9.57
    assert arabic["Date"] == datetime.date(2026, 1, 5)
    assert arabic["Currency"] == "JOD"

    items = at.dataframe[1].value if len(at.dataframe) > 1 else at.get("arrow_data_frame")[1].value
    paper = items[items["Item"] == "Printer paper A4"].to_dict("records")[0]
    assert (paper["Quantity"], paper["Unit price"], paper["Amount"]) == (3, 4.5, 13.5)
