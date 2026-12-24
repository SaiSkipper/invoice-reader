"""Invoice Reader: upload invoices or receipts, download one Excel sheet."""

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from invoice_reader.excel import COLUMNS, ITEM_COLUMNS, to_excel
from invoice_reader.fields import extract
from invoice_reader.reading import MAX_FILE_BYTES, MAX_PAGES, ReadError, read_file

MAX_FILES = 20
SAMPLES = Path(__file__).parent / "samples"
SOURCE = "https://github.com/SaiSkipper/invoice-reader"


def read_one(name: str, data: bytes) -> tuple[dict, str, list[dict]]:
    """One row for the table, the raw text that was read, and a row for each item."""
    row = dict.fromkeys(COLUMNS)
    row.update({"File": name, "Vendor": "", "Invoice no.": "", "Currency": "", "Check": ""})
    try:
        reading = read_file(name, data)
    except ReadError as error:
        row["Check"] = str(error)
        row["Read by"] = "Not read"
        return row, "", []
    invoice = extract(reading.text)
    row.update({
        "Vendor": invoice.vendor,
        "Invoice no.": invoice.number,
        "Date": invoice.date,
        "Subtotal": _number(invoice.subtotal),
        "Discount": _number(invoice.discount),
        "Shipping": _number(invoice.shipping),
        "Tax": _number(invoice.tax),
        "Total": _number(invoice.total),
        "Currency": invoice.currency,
        "Check": "; ".join(invoice.issues),
        "Read by": reading.method,
    })
    items = [{
        "File": name,
        "Invoice no.": invoice.number,
        "Item": item.description,
        "Quantity": _number(item.quantity),
        "Unit price": _number(item.unit_price),
        "Amount": _number(item.amount),
        "Check": item.check,
    } for item in invoice.items]
    return row, reading.text, items


def _number(value):
    return None if value is None else float(value)


def read_all(files: list[tuple[str, bytes]]) -> list[tuple[dict, str, list[dict]]]:
    """Read each file once per visit. Results live only in this visitor's session."""
    done = st.session_state.setdefault("done", {})
    results = []
    progress = st.progress(0.0, text="Reading…")
    for index, (name, data) in enumerate(files, start=1):
        key = hashlib.sha256(data).hexdigest() + name
        if key not in done:
            done[key] = read_one(name, data)
        results.append(done[key])
        progress.progress(index / len(files), text=f"Read {index} of {len(files)}")
    progress.empty()
    return results


def main() -> None:
    st.set_page_config(page_title="Invoice Reader", page_icon="🧾", layout="wide")
    st.title("🧾 Invoice Reader")
    st.write(
        "Upload invoices or receipts, as PDFs or phone photos, in **Arabic or English**. "
        "Get the vendor, number, date, amounts and items of each one in a single Excel file."
    )
    st.caption(
        f"Files are read in memory and never saved. Up to {MAX_FILES} files, "
        f"{MAX_FILE_BYTES // (1024 * 1024)} MB each, {MAX_PAGES} pages per PDF."
    )

    uploads = st.file_uploader(
        "Invoices or receipts",
        type=["pdf", "png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
    )
    if st.button("No invoices at hand? Try the samples"):
        st.session_state["samples"] = True

    if uploads:
        files = [(upload.name, upload.getvalue()) for upload in uploads]
    elif st.session_state.get("samples"):
        files = [(path.name, path.read_bytes()) for path in sorted(SAMPLES.iterdir()) if path.is_file()]
    else:
        files = []

    if len(files) > MAX_FILES:
        st.warning(f"Only the first {MAX_FILES} files are read.")
        files = files[:MAX_FILES]
    if not files:
        st.markdown(f"[Source code on GitHub]({SOURCE})")
        return

    results = read_all(files)
    rows = [row for row, _, _ in results]
    items = [item for _, _, found in results for item in found]
    to_check = sum(1 for row in rows if row["Check"])
    left, middle, right = st.columns(3)
    left.metric("Files read", len(rows))
    middle.metric("Items read", len(items))
    right.metric("Need a check", to_check)

    st.write("Fix anything that looks wrong right in the table, then download.")
    batch = hashlib.sha256("".join(row["File"] + text for row, text, _ in results).encode()).hexdigest()
    edited = st.data_editor(
        pd.DataFrame(rows, columns=COLUMNS),
        hide_index=True,
        width="stretch",
        disabled=["File", "Read by"],
        column_config={
            "Date": st.column_config.DateColumn(format="YYYY-MM-DD"),
            **{name: st.column_config.NumberColumn(format="%.3f")
               for name in ("Subtotal", "Discount", "Shipping", "Tax", "Total")},
            "Check": st.column_config.TextColumn(width="large"),
        },
        # Corrections belong to these files: other files start with a clean table.
        key="table-" + batch,
    )
    edited_items = None
    if items:
        st.write("What was bought, line by line. It goes on a second sheet, **Items**.")
        edited_items = st.data_editor(
            pd.DataFrame(items, columns=ITEM_COLUMNS),
            hide_index=True,
            width="stretch",
            disabled=["File"],
            column_config={
                "Item": st.column_config.TextColumn(width="large"),
                "Quantity": st.column_config.NumberColumn(format="%g"),
                "Unit price": st.column_config.NumberColumn(format="%.3f"),
                "Amount": st.column_config.NumberColumn(format="%.3f"),
            },
            key="items-" + batch,
        )
    st.download_button(
        "⬇️ Download Excel",
        data=to_excel(edited.to_dict("records"),
                      edited_items.to_dict("records") if edited_items is not None else None),
        file_name="invoices.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
    )

    with st.expander("See the text read from each file"):
        for row, text, _ in results:
            st.markdown(f"**{row['File']}** · {row['Read by']}")
            st.text(text or "(nothing)")

    st.markdown(f"[Source code on GitHub]({SOURCE})")


main()
