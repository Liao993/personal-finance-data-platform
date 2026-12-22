"""Fund transfers / account transfers views on Home (a Sankey of moves)."""
from decimal import Decimal

import streamlit as st  # type: ignore

from modules.cash_flow.flows import transfer_links
from modules.cash_flow.sankey_chart import sankey_figure
from utils.formatting import money


def transfer_view(moves, label, what, explain, spent_into=None):
    links = transfer_links(moves, spent_into)
    if not links:
        st.info(f"No {what} in {label}.")
        return
    total = sum((l.value for l in links), Decimal("0"))
    st.metric(f"Total {what}", money(total))
    st.plotly_chart(sankey_figure(links, height=420, fixed_layout=False), width="stretch")
    st.caption(explain)
