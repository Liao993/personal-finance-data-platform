import streamlit as st  # type: ignore

# Money that is not yours must stand out: big and red (Stage 1).
NOT_YOURS = ("<span style='color:#ff4b4b; font-size:1.35em; font-weight:700'>"
             "not yours</span>")

NOTE_CSS = """
<style>
[class*="st-key-transaction_notes"] p, [class*="st-key-transaction_notes"] li {
    font-size: 1.05rem; }
</style>
"""

# One line per type, shown above the type picker so the choice is clear.
TYPE_GUIDE = (
    "**Which type?**\n"
    "- **Account Transfer**: the same money moves to another bank account (the fund "
    "stays).\n"
    "- **Fund Transfer**: your money changes purpose, e.g. Medium-term → House, or "
    "lending: Medium-term → Loans out (and back when repaid).\n"
    f"- **Deposit / Withdrawal**: money that is {NOT_YOURS} comes in or goes back "
    "(a damage deposit, a loan from a friend, a friend repaying a prepaid).\n"
    "- None of these is income or spending: income goes on **Earning Input**, "
    "spending on the expense pages."
)


def show_notes(text: str, key: str) -> None:
    """Notes as a list, a bit larger than body text."""
    st.markdown(NOTE_CSS, unsafe_allow_html=True)
    with st.container(key=f"transaction_notes_{key}"):
        st.markdown(text, unsafe_allow_html=True)


def transaction_type_guide():
    with st.container(border=True):
        show_notes(TYPE_GUIDE, "guide")


def account_transfer_instruction():
    show_notes(
        "**Account Transfer**\n"
        "- The same money moves between two of your bank accounts (e.g. chequing → "
        "TFSA).\n"
        "- The fund stays the same, so no balance changes.\n"
        "- It writes *Transfer Out* and *Transfer In*; TFSA / RRSP room counts these.\n"
        "- Money that just arrived (pay, interest) goes on Earning Input first; then "
        "use Account Transfer if you move it to another account.",
        "account",
    )


def fund_transfer_instruction():
    show_notes(
        "**Fund Transfer**\n"
        "- Your money changes purpose inside one account: Medium-term → House (a house "
        "cost), Medium-term → Loans out (money you lend), Loans out → Medium-term (paid "
        "back).\n"
        "- It writes a Withdrawal from one fund and a Deposit into the other. Not "
        "income, not spending.\n"
        "- A loan never paid back: a Withdrawal from Loans out (Deposit / Withdrawal).\n"
        "- Withdrawals for expenses paid by a fund are written by the expense form; to "
        "fix one, edit the expense in Admin.",
        "fund",
    )
