import streamlit as st # type: ignore
from modules.expense_input.components.expense_form import expense_form
from modules.expense_input.components.recent_expenses import recent_expenses
from modules.expense_input.components.review_data import review_data_print_out
from modules.expense_input.middle_layer.confirmed_data_handling import confirmed_data_handling
from modules.saving_feedback import show_saving_changes
from modules.expense_checklist.entered_so_far import entered_so_far
from modules.expense_input.components.quick_reference import quick_reference

st.set_page_config(page_title="Expense Input", page_icon="💸", layout='wide')

edit_mode_form = 'edit_mode_expense'
data_saved_key = 'data_saved_expense'
expense_data_key = 'expense_data'


def reset_manual_expense_state():
    for key in [
        expense_data_key,
        "common_item_select",
        "custom_item_input",
        "target_fund_category",
        "split_fund_category_1",
        "split_amount_1",
    ]:
        st.session_state.pop(key, None)
    st.session_state["expense_form_version"] = (
        st.session_state.get("expense_form_version", 0) + 1
    )
    st.session_state[edit_mode_form] = True
    st.session_state[data_saved_key] = False


def expense_input_page():
    st.markdown(
        "<h1 style='color: #2e86c1; text-align: center;'>Please Input Your Daily Expense</h1>",
        unsafe_allow_html=True,
    )

    quick_reference("manual", extra=[
        ("A trip", "This page > Traveling Section",
         "Pick the trip and category; tick fund withdrawal: travel fund = you paid, "
         "another fund = others paid."),
    ])

    # ── Session state init ────────────────────────────────────────────────
    if edit_mode_form not in st.session_state:
        st.session_state[edit_mode_form] = True
    if data_saved_key not in st.session_state:
        st.session_state[data_saved_key] = False
    if expense_data_key not in st.session_state:
        st.session_state[expense_data_key] = {}

    if st.session_state.pop("manual_expense_success_message", None):
        st.success("Expense data successfully saved.")
        show_saving_changes("expense_input")

    # ── Show the form ─────────────────────────────────────────────────────
    if st.session_state[edit_mode_form]:
        entered_so_far("expense_input")
        expense_form(edit_mode_form, data_saved_key, expense_data_key)

        st.write("---")
        recent_expenses()

    # ── Review mode ───────────────────────────────────────────────────────
    else:
        if not st.session_state.get(data_saved_key, False):
            reviewed_data = review_data_print_out(expense_data_key, edit_mode_form, data_saved_key)
            col1, col2 = st.columns(2)
            with col1:
                confirm_button = st.button("Confirm")
            with col2:
                edit_button = st.button("Edit")

            if confirm_button:
                confirmed_data_handling(reviewed_data, data_saved_key)

            if edit_button:
                st.session_state[edit_mode_form] = True
                st.session_state[data_saved_key] = False
                st.rerun()

        elif st.session_state.get(data_saved_key, True):
            st.session_state["manual_expense_success_message"] = True
            reset_manual_expense_state()
            st.rerun()


if __name__ == "__main__":
    expense_input_page()
