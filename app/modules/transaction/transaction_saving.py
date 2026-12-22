from datetime import datetime
import streamlit as st  # type: ignore
from backend.transaction_backend import insert_transactions_data
from models.transaction_models import Transaction


def process_transactions_and_save(transactions):
    validated_transactions = []
    for transaction_data in transactions:
        try:
            transaction = Transaction(
                date=transaction_data.get("Transaction Date"),
                account_name=transaction_data.get("Account Name"),
                transaction_type=transaction_data.get("Transaction Type"),
                amount=transaction_data.get("Amount"),
                fund_category=transaction_data.get("Usable Fund Category"),
                source_notes=transaction_data.get("Notes"),
                transfer_to_account=transaction_data.get("Transfer To Account"),
                fund_transfer=transaction_data.get(
                    "Fund Balance Movement",
                    transaction_data.get("Fund Transfer", False),
                ),
                transfer_group_id=transaction_data.get("Transfer Group ID"),
                others_money=bool(transaction_data.get("Not Income / Expense", False)),
            )
            validated_data = transaction.dict()
            validated_transactions.append(validated_data)
        except Exception as e:
            st.error(
                f"Validation or insertion error for transaction: "
                f"{transaction_data}. Error: {e}"
            )
            return False
    success = insert_transactions_data(validated_transactions)
    if not success:
        st.error("Failed to save the transaction pair.")
    return success


def transaction_savings_action(returned_transaction_data):
    if returned_transaction_data:
        success = process_transactions_and_save(returned_transaction_data)
        return success
    else:
        st.warning("No transaction data was available to save.")
        return False
