import streamlit as st # type: ignore
from modules.transaction.transaction_form import transaction_form
from modules.transaction.fund_transfer_form import fund_transfer_form
from modules.transaction.plain_deposit_form import (
    plain_deposit_form,
    plain_deposit_instruction,
)
from modules.transaction.transaction_instruction import (
    account_transfer_instruction,
    transaction_type_guide,
    fund_transfer_instruction,
)
from modules.transaction.transaction_review import display_recorded_transactions
from modules.transaction.transaction_saving import transaction_savings_action
from backend.transaction_backend import LAST_ROWS_LIMIT, fetch_last_transaction_data

st.set_page_config(page_title="Transactions", page_icon="🔁", layout="wide")


def reset_transaction_page_state():
    st.session_state["show_the_form"] = True
    st.session_state["recorded_transactions"] = []
    # Apply this before the radio widget is created on the next rerun. Setting
    # transfer_mode here would modify a widget after it was instantiated.
    st.session_state["reset_transfer_mode"] = True
    st.session_state["transaction_form_version"] = (
        st.session_state.get("transaction_form_version", 0) + 1
    )


def transaction_actions_page():
    st.markdown("<h1 style='text-align: center; color: #16a085'>Transactions</h1>", unsafe_allow_html=True)

    if st.session_state.pop("reset_transfer_mode", False):
        st.session_state["transfer_mode"] = "Account Transfer"

    transaction_type_guide()
    transfer_mode = st.radio(
        "Type",
        ["Account Transfer", "Fund Transfer", "Deposit / Withdrawal"],
        index=0,
        horizontal=True,
        key="transfer_mode",
        help=(
            "Account Transfer moves money between accounts in one fund. "
            "Fund Transfer moves money between funds in one account. "
            "Deposit / Withdrawal records money that is not yours landing in a fund "
            "(a damage deposit, a loan) and giving it back: never income or spending."
        ),
    )
    if transfer_mode == "Account Transfer":
        account_transfer_instruction()
    elif transfer_mode == "Fund Transfer":
        fund_transfer_instruction()
    else:
        plain_deposit_instruction()

    if 'show_the_form' not in st.session_state:
        st.session_state['show_the_form'] = True

    if 'recorded_transactions' not in st.session_state:
        st.session_state['recorded_transactions'] = []

    if st.session_state.pop("transaction_success_message", None):
        st.success("Transaction recorded successfully.")

    if st.session_state['show_the_form']:
        if transfer_mode == "Account Transfer":
            transaction_form()
        elif transfer_mode == "Fund Transfer":
            fund_transfer_form()
        else:
            plain_deposit_form()
        st.write("---")
        # The newest rows of the type picked above, to see what was just saved.
        last_transaction_data = fetch_last_transaction_data(transfer_mode)
        st.markdown(f"**Last {LAST_ROWS_LIMIT} rows: {transfer_mode}**")
        if last_transaction_data.empty:
            st.caption("None yet.")
        else:
            view = last_transaction_data.assign(amount=last_transaction_data["amount"].map(
                lambda v: f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"))
            st.dataframe(
                view.rename(columns={
                    "date": "Date", "account_name": "Account",
                    "fund_category": "Fund", "transaction_type": "Type",
                    "amount": "Amount", "source_notes": "Notes",
                    "transaction_id": "ID",
                }),
                hide_index=True, width="stretch",
                column_config={"Amount": st.column_config.TextColumn(width="small")},
            )
        st.caption("To search or fix older rows, use **Admin > Transactions**.")

    else:
        
        data = display_recorded_transactions()
        col1, col2 = st.columns([3, 1])
        with col1:
            submitted = st.button("Submit Transactions")
            if submitted:
                success = transaction_savings_action(data)
                if success:
                    st.session_state["transaction_success_message"] = True
                    reset_transaction_page_state()
                    st.rerun()
                else:
                    st.error("Failed to record transaction. Please check the data.")
                    reset_transaction_page_state()
                    st.rerun()
        with col2:
            edit_button = st.button("Edit Transactions")
            if edit_button:
                reset_transaction_page_state()
                st.rerun()
    
if __name__ == "__main__":
    transaction_actions_page()
