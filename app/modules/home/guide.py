"""The help sections under the chart on Home: routine, rules, record guide, pages."""
import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from modules.home.content import PAGE_GROUPS, RECORD_GUIDE, ROUTINE, RULES, SPECIAL_CASES
from modules.home.diagrams import FLOW_DIAGRAMS


def routine_section():
    st.subheader("Monthly routine")
    cols = st.columns(len(ROUTINE))
    for i, (col, (title, text, page)) in enumerate(zip(cols, ROUTINE), start=1):
        with col.container(border=True, height="stretch"):
            st.badge(f"Step {i}", color="blue")
            st.markdown(f"**{title}**")
            st.caption(text)
            st.page_link(page, label="Open", icon=":material/arrow_forward:")


def rules_section():
    st.subheader("How my money flows")
    for row in range(0, len(RULES), 3):
        cols = st.columns(3)
        for col, (icon, title, bullets) in zip(cols, RULES[row:row + 3]):
            with col.container(border=True, height="stretch"):
                st.markdown(f"#### {icon} {title}")
                st.markdown("\n".join(f"- {b}" for b in bullets))
    st.info(
        "**Kept apart:** house expenses come from the Google Sheet, and the "
        "portfolio is entered by hand. When you cash out an investment, record "
        "the gain on *Earning Input* with *exclude from monthly calculation* "
        "ticked, into the fund it goes to.",
        icon=":material/info:",
    )
    _record_guide()
    with st.expander("Special cases: refunds, short months, reruns"):
        st.table(pd.DataFrame(SPECIAL_CASES, columns=["Case", "What happens / what to do"])
                 .set_index("Case"))


def _record_guide():
    st.subheader("Which page records what")
    diagram, table = st.tabs(["Diagram", "Step by step"])
    with diagram:
        st.markdown("- **Colours:** blue = your saving funds, red = spent, pink = owed "
                    "to you, purple = someone else's money.\n"
                    "- **Lines:** dashed = prepaid and optional moves, dotted = never "
                    "paid back.")
        for title, note, dot in FLOW_DIAGRAMS:
            with st.container(border=True):
                st.markdown(f"**{title}** · {note}")
                st.graphviz_chart(dot, use_container_width=True)
    with table:
        st.table({
            "What happened": [w for w, _, _ in RECORD_GUIDE],
            "Where to record it": [p for _, p, _ in RECORD_GUIDE],
            "What it writes": [r for _, _, r in RECORD_GUIDE],
        })


def pages_section():
    st.subheader("Pages")
    cols = st.columns(len(PAGE_GROUPS))
    for col, (group, pages) in zip(cols, PAGE_GROUPS):
        with col:
            st.markdown(f"**{group}**")
            for path, label, icon, purpose in pages:
                with st.container(border=True):
                    st.page_link(path, label=f"**{label}**", icon=icon)
                    st.caption(purpose)
