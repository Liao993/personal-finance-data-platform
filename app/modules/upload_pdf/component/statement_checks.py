"""Above the review table: does each statement add up?"""
from __future__ import annotations

import streamlit as st  # type: ignore

from modules.upload_pdf.reader.checks import MISMATCH
from modules.upload_pdf.reader.extract import StatementResult, describe


def _md(text: str) -> str:
    """Statement text as plain text: "$" would start a formula in Streamlit."""
    for char in "\\$*_`[]~<#:":
        text = text.replace(char, "\\" + char)
    return text


def show_statement_checks(results: list[tuple[str, StatementResult]],
                          problems: list[tuple[str, str]]) -> bool:
    """One line per file. True when every file was read and matches its total."""
    for name, reason in problems:
        st.error(f"**{_md(name)}** was not read. {_md(reason)}")
    for name, result in results:
        line = f"**{_md(name)}**: {_md(describe(result))}"
        if result.payments_left_out:
            line += f" {result.payments_left_out} card payment(s) left out."
        if not result.needs_care:
            st.success(line, icon="✅")
        elif result.check.status == MISMATCH:
            st.error(line + " Compare the rows with the PDF: the layout may have changed.",
                     icon="⚠️")
        else:
            st.warning(line, icon="🔎")
        for warning in result.warnings:
            st.warning(_md(warning))
        if result.ai_rows:
            st.info(f"{result.ai_rows} row(s) were read by the local AI on this computer.")
        if result.ai_problem:
            st.caption(f"Local AI not used: {_md(result.ai_problem)} See RUNBOOK.md, "
                       "'Local AI for statements'.")
        if result.unclear:
            with st.expander(f"{len(result.unclear)} line(s) with money that were not read as "
                             "expenses", expanded=result.check.status == MISMATCH):
                st.caption("If one is a purchase, add it at the bottom of the table.")
                st.code("\n".join(result.unclear), language=None)
    return not problems and all(not result.needs_care for _, result in results)
