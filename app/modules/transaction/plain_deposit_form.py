"""Transactions page, "Deposit / Withdrawal": money that lands in a fund but
is not mine (a damage deposit, a loan from a friend), and giving it back.

- Deposit: one plain Deposit into the fund you pick. No income row: it is not
  income.
- Withdrawal: one plain Withdrawal from the fund you pick. No expense row: it
  is not spending.

Both rows are flagged ``others_money`` so the reports never count them as
income, spending or the Emergency fund. Rules: MONEY_RULES.md.
"""
from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import streamlit as st  # type: ignore

from modules.transaction.transaction_instruction import NOT_YOURS, show_notes
from modules.transaction.transaction_review import record_saving_transaction
from utils.reference_data import (
    get_accounts, get_default_spending_account, get_fund_categories, index_of,
)

DEPOSIT = "Deposit"
WITHDRAWAL = "Withdrawal"


def build_plain_transaction(kind: str, transaction_date, account_name: str,
                            fund: str, amount, notes: str | None = None) -> dict:
    """One plain deposit or withdrawal (withdrawals are stored negative)."""
    if kind not in (DEPOSIT, WITHDRAWAL):
        raise ValueError(f"Unknown type: {kind}")
    if not fund:
        raise ValueError("Pick a fund.")
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value <= 0:
        raise ValueError("Amount must be greater than zero.")
    return {
        "transaction_date": transaction_date,
        "account_name": account_name,
        "transaction_type": kind,
        "amount": value if kind == DEPOSIT else -value,
        "fund_category": fund,
        "source_notes": (notes or "").strip() or None,
        "others_money": True,
    }


def plain_deposit_instruction() -> None:
    show_notes(
        f"**Deposit / Withdrawal**: money that is {NOT_YOURS}\n"
        "- **Deposit** when it comes in: a damage deposit, a loan from Joe, a friend "
        "repaying what you prepaid (Deposit into Loans out).\n"
        "- **Withdrawal** when it goes back: return the deposit, repay Joe, or write "
        "off a loan never repaid (Withdrawal from Loans out).\n"
        "- Never income or spending.\n"
        "- Tip: a fund per person (e.g. 'Joe', 'Tenant deposit', added in Admin) shows "
        "how much of theirs you still hold. To use the money, move it with a Fund "
        "Transfer.",
        "plain",
    )


def plain_deposit_form() -> None:
    form_version = st.session_state.get("transaction_form_version", 0)
    accounts, funds = get_accounts(), get_fund_categories()
    if not accounts or not funds:
        st.error("Add at least one account and one fund first.")
        return

    st.subheader("Record money that is not yours (not income, not spending)")
    kind = st.radio("Type", [DEPOSIT, WITHDRAWAL], horizontal=True,
                    key=f"plain_kind_{form_version}")
    transaction_date = st.date_input("Date", datetime.now().date(),
                                     key=f"plain_date_{form_version}")
    account = st.selectbox("Account", accounts,
                           index=index_of(accounts, get_default_spending_account()),
                           key=f"plain_account_{form_version}")
    fund = st.selectbox("Fund", funds, key=f"plain_fund_{form_version}")
    amount = st.number_input("Amount", min_value=0.0, step=0.01, format="%.2f",
                             key=f"plain_amount_{form_version}")
    notes = st.text_input("Notes (e.g. damage deposit from tenant)",
                          key=f"plain_notes_{form_version}")

    if st.button(f"Record {kind.lower()}"):
        try:
            row = build_plain_transaction(kind, transaction_date, account, fund,
                                          amount, notes)
        except ValueError as exc:
            st.error(str(exc))
            return
        record_saving_transaction(
            row["transaction_date"], row["account_name"], row["transaction_type"],
            row["amount"], row["fund_category"], source_notes=row["source_notes"],
            others_money=True,
        )
        st.session_state["show_the_form"] = False
        st.rerun()
