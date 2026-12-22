"""Uploaded statements -> review table -> database."""
from __future__ import annotations

import pandas as pd
import streamlit as st  # type: ignore

from modules.upload_pdf.component.statement_checks import show_statement_checks
from modules.upload_pdf.middle_layer.categorize import categorize
from modules.upload_pdf.pipeline.display import display_editable_dataframe
from modules.upload_pdf.reader.extract import StatementResult, extract_statement
from modules.upload_pdf.reader.pdf_lines import UnreadablePdf

BATCH_KEY = "upload_pipeline_batch_key"
DATA_KEY = "upload_pipeline_data"
RESULTS_KEY = "upload_pipeline_results"


def rows_for_review(result: StatementResult, payment_method: str, filename: str) -> pd.DataFrame:
    """One review row per expense, with a first guess of the category."""
    rows, seen = [], {}
    for expense in result.expenses:
        # Two equal purchases on one day are both real when the bank prints
        # both; the note keeps the duplicate check from stopping the save.
        key = (expense.date, expense.items.lower(), expense.amount)
        seen[key] = seen.get(key, 0) + 1
        rows.append({
            "date": expense.date,
            "items": expense.items,
            "amount": float(expense.amount),  # table only; saved as Decimal (models/)
            "category": categorize(expense.items),
            "traveling_category": None,
            "trip": None,
            "source_notes": f"Same-day purchase {seen[key]}" if seen[key] > 1 else None,
            "payment_method": payment_method,
            "injection_source": filename,  # stored: where the row came from
        })
    return pd.DataFrame(rows)


def _batch_key(pdf_files, payment_method_by_file):
    """Identify one upload batch so Streamlit reruns do not re-extract PDFs."""
    return tuple(
        (file.file_id, file.name, payment_method_by_file[file.file_id]) for file in pdf_files
    )


def _read_all(pdf_files, payment_method_by_file):
    frames, results, problems = [], [], []
    for file in pdf_files:
        with st.spinner(f"Reading {file.name}..."):
            try:
                result = extract_statement(file, file.name)
            except UnreadablePdf as error:
                problems.append((file.name, str(error)))
                continue
            except Exception as error:
                problems.append((file.name, f"Could not be read ({type(error).__name__}: {error})."))
                continue
        results.append((file.name, result))
        frame = rows_for_review(result, payment_method_by_file[file.file_id], file.name)
        if not frame.empty:
            frames.append(frame)
    data = pd.concat(frames, ignore_index=True) if frames else None
    return data, results, problems


def pipeline(pdf_files, payment_method_by_file) -> bool:
    """Draw the review step. True once the rows are saved."""
    batch_key = _batch_key(pdf_files, payment_method_by_file)
    if st.session_state.get(BATCH_KEY) != batch_key:
        data, results, problems = _read_all(pdf_files, payment_method_by_file)
        st.session_state[BATCH_KEY] = batch_key
        st.session_state[DATA_KEY] = data
        st.session_state[RESULTS_KEY] = (results, problems)

    data = st.session_state[DATA_KEY]
    all_good = show_statement_checks(*st.session_state[RESULTS_KEY])
    if data is None:
        st.error("No expense rows were found in the uploaded statements. Nothing was saved.")
        return False
    return display_editable_dataframe(data, needs_care=not all_good)
