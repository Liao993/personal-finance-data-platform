from __future__ import annotations

import streamlit as st  # type: ignore

from modules.record_editor.expense_editor import expense_editor_page
from modules.record_editor.income_editor import income_editor
from modules.record_editor.transaction_editor import transaction_editor
from modules.settings.list_editor import categories_and_accounts_page
from modules.settings.money_editor import money_settings_page
from modules.settings.payer_mapping import fix_old_income_section
from modules.settings.store_groups_editor import store_groups_page
from modules.settings.stores_editor import store_rules_section

st.set_page_config(page_title="Admin", page_icon="⚙️", layout="wide")


st.title("Admin")
st.caption(
    "Edit records (income, transactions, expenses) and the lists the forms use. "
    "Filter, review, then edit or delete. Transactions linked to an expense or "
    "income follow that record; paired transfers update together."
)
tab_income, tab_transactions, tab_expenses, tab_lists, tab_money = st.tabs(
    ["Income", "Transactions", "Expenses", "Categories & accounts", "Mortgage & income"]
)
with tab_income:
    income_editor()
with tab_transactions:
    transaction_editor()
with tab_expenses:
    expense_editor_page()
with tab_lists:
    categories_and_accounts_page({"Stores": store_rules_section,
                                  "Income payers": fix_old_income_section},
                                 {"Card store groups": store_groups_page})
with tab_money:
    money_settings_page()
