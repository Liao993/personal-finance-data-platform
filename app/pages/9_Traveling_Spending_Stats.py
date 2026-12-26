import streamlit as st  # type: ignore

from backend.trip_backend import fetch_trip_rows
from modules.traveling_stats.components.compare_view import compare_view
from modules.traveling_stats.components.trip_category_chart import category_chart
from modules.traveling_stats.middle_layer.select_trip import selected_the_trip
from modules.traveling_stats.middle_layer.trip_summary import (
    category_breakdown, trip_kpis, trip_table,
)
from utils.funds import get_funds

st.set_page_config(page_title="Traveling Stats", page_icon="💰", layout="wide")


def _card(label: str, value: float, note: str, color: str | None = None) -> None:
    value_text = f"${value:,.2f}"
    if color:
        value_text = f":{color}[{value_text}]"
    with st.container(border=True):
        st.markdown(f"#### {label}")
        st.markdown(f"# {value_text}")
        st.markdown(f"**{note}**")


def traveling_stats():
    st.title("Traveling Stats")
    trip = selected_the_trip()
    if trip is None:
        return
    this_trip, compare = st.tabs(["This trip", "Compare trips"])
    with this_trip:
        _this_trip(trip)
    with compare:
        compare_view(trip)


def _this_trip(trip: str) -> None:
    rows = fetch_trip_rows(trip)
    if rows.empty:
        st.warning("No spending in the selected trip.")
        return

    me_label = f"Me ({get_funds().travel})"
    others_label = "Others (other funds)"
    k = trip_kpis(rows)
    col1, col2, col3 = st.columns(3)
    with col1:
        _card("Trip total", k["total"], f"{len(rows)} expenses")
    with col2:
        _card(me_label, k["me"], f"{k['me_pct']:.2f}% of trip", "blue")
    with col3:
        _card(others_label, k["others"], f"{k['others_pct']:.2f}% of trip", "orange")
    st.markdown(
        "Me or others comes from the fund each expense was withdrawn from: the travel fund "
        "(or no withdrawal, as on old trips) is me; any other fund, for example money friends "
        "paid in advance, is others."
    )

    st.subheader("Trip spending by category")
    st.markdown("Blue = me, orange = others, in $. After each bar: the category total and its "
                "% of the trip total. Click a bar to list its expenses below.")
    breakdown = category_breakdown(rows)
    chart_key = f"trip_chart_{trip}_{st.session_state.get('trip_chart_reset', 0)}"
    event = st.plotly_chart(
        category_chart(breakdown, me_label, others_label),
        use_container_width=True, key=chart_key, on_select="rerun", selection_mode="points",
    )
    points = (event or {}).get("selection", {}).get("points", []) if event else []
    picked = sorted({p.get("y") for p in points if p.get("y")})

    st.subheader("Trip expenses")
    table = trip_table(rows)
    if picked:
        table = table[table["traveling_category"].fillna("Others").isin(picked)]
        col1, col2 = st.columns([4, 1])
        col1.markdown(f"Showing **{', '.join(picked)}** only.")
        if col2.button("Show all categories"):
            st.session_state["trip_chart_reset"] = st.session_state.get("trip_chart_reset", 0) + 1
            st.rerun()
    st.markdown(f"**{len(table)} expenses** · ${table['amount'].sum():,.2f}")
    st.dataframe(
        table.drop(columns=["trip"]),
        hide_index=True, use_container_width=True,
        column_config={
            "date": st.column_config.DateColumn("Date"),
            "items": "Items",
            "amount": st.column_config.NumberColumn("Amount", format="$%.2f"),
            "traveling_category": "Category",
            "paid_by": "Paid by",
            "paid_by_me": st.column_config.NumberColumn("Me", format="$%.2f"),
            "paid_by_others": st.column_config.NumberColumn("Others", format="$%.2f"),
            "target_fund_category": "Fund",
            "split_fund_category_1": "Second fund",
            "split_amount_1": st.column_config.NumberColumn("Second fund $", format="$%.2f"),
            "payment_method": "Payment method",
            "source_notes": "Notes",
            "id": st.column_config.NumberColumn("Expense id", format="%d"),
        },
    )
    st.download_button(
        "Download CSV", table.to_csv(index=False).encode("utf-8"),
        file_name=f"{trip}.csv", mime="text/csv",
    )


if __name__ == "__main__":
    traveling_stats()
