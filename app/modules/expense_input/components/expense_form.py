import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
from datetime import date
from utils.css import drop_down_list
from utils.reference_data import (
    get_common_stores,
    get_expense_categories,
    get_expense_fund_categories,
    get_payment_methods,
    get_travel_categories,
    index_of,
)
from modules.expense_input.middle_layer.common_items_combined import common_items_combined
from backend.trip_backend import fetch_all_trips
from utils.funds import get_funds
from utils.trip_names import TRIP_FORMAT_HELP, trip_name_warning

NO_TRAVEL_CATEGORY = "(none)"
TRAVEL_CATEGORY_HELP = (
    "Name it by **where you paid**, not what you bought (card rewards go by store "
    "type): wine from a grocery store = Groceries, wine at a bar = Dining."
)


def travel_options(categories: list[str]) -> list:
    """Travel category picker: the list (A to Z, Others last), then no category."""
    return [*categories, None]


def travel_label(value) -> str:
    return NO_TRAVEL_CATEGORY if value is None else str(value)


def validate_manual_expense_review(expense_data: dict) -> bool:
    is_traveling = (
        expense_data.get("category") == "Traveling"
        or expense_data.get("traveling_category") is not None
    )
    if not is_traveling:
        return True

    issues = []
    if expense_data.get("category") != "Traveling":
        issues.append("If a Traveling Category is selected, Category must be Traveling.")
    if not expense_data.get("traveling_category"):
        issues.append("Traveling expenses must have a Traveling Category selected.")
    if not expense_data.get("trip"):
        issues.append("Traveling expenses must have a Trip selected or entered.")
    if not expense_data.get("exclude_from_monthly"):
        issues.append("Traveling expenses must have Fund Withdrawal Required checked.")
    if not expense_data.get("target_fund_category"):
        issues.append("Traveling expenses must have a Primary Target Fund selected.")

    secondary_fund = expense_data.get("split_fund_category_1")
    secondary_amount = float(expense_data.get("split_amount_1") or 0.0)
    total_amount = float(expense_data.get("amount") or 0.0)

    if secondary_fund and secondary_amount <= 0:
        issues.append("Secondary Target Fund needs a Secondary Amount greater than 0.")
    if not secondary_fund and secondary_amount > 0:
        issues.append("Secondary Amount needs a Secondary Target Fund selected.")
    if secondary_fund and secondary_amount >= total_amount:
        issues.append("Secondary Amount must be smaller than the total expense amount.")

    for issue in issues:
        st.warning(issue)

    return not issues


def expense_form(edit_mode_form, data_saved_key, expense_data_key):

    review_button = False

    form_version = st.session_state.get("expense_form_version", 0)
    with st.form(f"expense_form_{form_version}"):
        drop_down_list()
        st.markdown(
            """
            <style>
            .stAlert p { font-size: 22px !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )

        expense_date     = st.date_input("Date", value=date.today())
        expense_common_items = st.selectbox(
            "Items", get_common_stores(), key="common_item_select"
        )
        expense_items    = st.text_input(
            "Items (if not in common store list), such as LOCAL BAKERY 123",
            key="custom_item_input",
        )
        expense_amount   = st.number_input(
            "Amount", min_value=0.0, format="%.2f", value=100.00
        )
        category_options = get_expense_categories()
        expense_category = st.selectbox(
            "Category", category_options, index=index_of(category_options, "Food Outside")
        )
        how_paid         = st.selectbox("Payment Method", get_payment_methods())
        source_notes     = st.text_input("Notes (Optional)")

        with st.expander("Traveling Section", expanded=False):
            st.markdown(
                '<div style="font-size:30px; color: #ff9900; padding: 10px; border-radius: 5px;">Traveling Section</div>',
                unsafe_allow_html=True,
            )
            travel_choices = travel_options(get_travel_categories())
            traveling      = st.selectbox(
                "Traveling Category (where you paid)", travel_choices,
                index=len(travel_choices) - 1, format_func=travel_label,
                help=TRAVEL_CATEGORY_HELP,
            )
            existing_trips = fetch_all_trips()
            trip_options   = existing_trips + ["Add New Trip"]
            selected_trip  = st.selectbox(
                "Select Trip", options=[None] + trip_options
            )
            trip_input_new = st.text_input(
                "If 'Add New Trip' is selected, enter here: " + TRIP_FORMAT_HELP
            )

            if selected_trip == "Add New Trip":
                trip_input = trip_input_new
            else:
                trip_input = selected_trip

            trip = trip_input if trip_input else None

        with st.expander("Fund Withdrawal Section", expanded=False):
            st.markdown(
                '<div style="font-size:30px; color: #ff9900; padding: 10px; border-radius: 5px;">Fund Category Withdrawal Section</div>',
                unsafe_allow_html=True,
            )
            st.caption(
                "Tick when a fund pays instead of this month's budget: a car repair from "
                "Medium-term, a trip from Traveling Funds, or **paying for someone** "
                "(pick **Loans out**; their repayment is a Deposit into Loans out on "
                "Transactions)."
            )
            exclude_from_monthly = st.checkbox(
                "Fund Withdrawal Required (this amount will be excluded from monthly expense)"
            )
            # Defaults to the travel fund: a trip expense paid from it is "me".
            # Pick another fund (e.g. money friends paid in advance) for "others".
            fund_options = [None] + get_expense_fund_categories()
            target_fund_category = st.selectbox(
                "Primary Target Fund Category",
                fund_options,
                index=index_of(fund_options, get_funds().travel),
                key="target_fund_category",
                help="Traveling: the travel fund = paid by me; any other fund = paid by others.",
            )

            with st.expander("Split Allocation (Optional)", expanded=False):
                split_fund_category_1 = st.selectbox(
                    "Secondary Target Fund Category (Optional)",
                    [None] + get_expense_fund_categories(),
                    key="split_fund_category_1",
                )
                split_amount_1 = st.number_input(
                    "Amount (Secondary)",
                    min_value=0.0,
                    format="%.2f",
                    value=0.0,
                    key="split_amount_1",
                )

        # Resolve final items value
        expense_common_items = st.session_state.get("common_item_select")
        expense_items_val    = st.session_state.get("custom_item_input")
        final_expense_items  = common_items_combined(expense_common_items, expense_items_val)

        review_button = st.form_submit_button("Review")

        if review_button:
            expense_data = {
                "date":                           expense_date,
                "amount":                         expense_amount,
                "category":                       expense_category,
                "items":                          final_expense_items,
                "payment_method":                 how_paid,
                "source_notes":                   source_notes,
                "traveling_category":             traveling,
                "trip":                           trip,
                "exclude_from_monthly":           exclude_from_monthly,
                # Funds only matter for a fund withdrawal; the default fund
                # pick is not saved on a regular expense.
                "target_fund_category":           target_fund_category if exclude_from_monthly else None,
                "split_fund_category_1":          split_fund_category_1 if exclude_from_monthly else None,
                "split_amount_1":                 split_amount_1 if exclude_from_monthly else 0.0,
            }
            if not validate_manual_expense_review(expense_data):
                st.stop()
            if selected_trip == "Add New Trip":
                name_warning = trip_name_warning(trip)
                if name_warning:
                    st.warning(name_warning)
                    st.stop()

            st.session_state[expense_data_key] = expense_data
            st.session_state[edit_mode_form] = False
            st.session_state[data_saved_key] = False
            st.rerun()

    return review_button
