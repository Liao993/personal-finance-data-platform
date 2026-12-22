import streamlit as st # type: ignore
from datetime import date
from utils.reference_data import get_setting_amount
from utils.reference_data import (
    get_accounts,
    get_default_spending_account,
    get_fund_categories,
    get_income_payers,
    get_income_sources,
    index_of,
)

NOT_SET = "(not set)"
NEW_PAYER = "➕ New payer…"


def payer_name(picked: str | None, typed: str | None, existing: list[str]) -> tuple[str | None, bool]:
    """(payer, is_new) from the drop-down and the "new payer" box. A typed
    name that is already in the list (case and spaces ignored) is that payer."""
    if picked != NEW_PAYER:
        return (None if picked in (None, NOT_SET) else picked), False
    cleaned = " ".join((typed or "").split())
    if not cleaned:
        return None, False
    for name in existing:
        if " ".join(name.split()).casefold() == cleaned.casefold():
            return name, False
    return cleaned[:255], True


# The exclude tick is easy to miss: bigger label, and a blue note (not a
# warning: ticking it is not an error, just something to be sure about).
EXCLUDE_CSS = """
<style>
[class*="st-key-income_exclude_box"] label p { font-size: 1.4rem !important; }
</style>
"""
EXCLUDE_NOTE = (
    "Only for money that goes straight into a fund and is not part of this month's "
    "budget, usually large passive income. Leave it unticked for salary, side hustle, "
    "cashback, tax refunds."
)


def income_input_form(edit_mode_form_key, review_data_key):

    review_button = False

    form_version = st.session_state.get("income_form_version", 0)
    source_options = get_income_sources() or ["Other"]
    fund_options = get_fund_categories() or ["Others"]
    payers = get_income_payers()
    exclude_key = f"income_exclude_from_monthly_{form_version}"
    st.session_state.setdefault(exclude_key, False)

    st.markdown(EXCLUDE_CSS, unsafe_allow_html=True)
    with st.container(key="income_exclude_box"):
        exclude_from_monthly = st.checkbox(
            "**Exclude from monthly calculation** (straight into a fund)",
            key=exclude_key,
            help="Ticked: one-time income, not part of this month's budget. It is saved as a "
                 "Deposit into the fund you pick. Unticked: monthly earning, split on Monthly "
                 "Saving.",
        )
    st.info(EXCLUDE_NOTE, icon=":material/info:")

    selected_fund_category = None
    if exclude_from_monthly:
        selected_fund_category = st.selectbox(
            "Fund it goes into",
            options=fund_options,
            key=f"income_fund_category_{form_version}",
            help="The Deposit is written into this fund.",
        )

    with st.form(f"income_form_{form_version}"):
        income_date = st.date_input("Date", value=date.today())
        income_amount = st.number_input("Earning Amount", min_value=0.0, format="%.2f", value=float(get_setting_amount("biweekly_income")))

        selected_source = st.selectbox(
            "Source (what kind of money)", source_options,
            key=f"income_source_{form_version}",
            help="Edit this list on Admin > Categories & accounts > Income sources.",
        )
        income_source = selected_source

        payer_col, new_col = st.columns(2)
        picked_payer = payer_col.selectbox(
            "Payer (who paid you)",
            [NOT_SET, *payers, NEW_PAYER],
            key=f"income_payer_{form_version}",
            help="Who paid you: only for Salary and Side income (an employer, a client, "
                 "a platform). Leave it (not set) for everything else.",
        )
        typed_payer = new_col.text_input(
            f"New payer name (with {NEW_PAYER})", key=f"income_new_payer_{form_version}",
            help="Only used when the payer is set to the new-payer option; added to the "
                 "payer list when you save.",
        )
        st.caption("**Source** = what kind of money (Salary, Dividend, Tax return ...). "
                   "**Payer** = who paid it (Company A, Bank A, Stock XYZ ...), only for "
                   "Salary and Side income. Never put a company or bank name in Source.")

        notes_input = st.text_input("Notes", "")
        notes = notes_input if notes_input else None  # Set notes to None if empty string

        income_regular = st.checkbox("Regular Income", value=True)

        # Deposit account selector
        # Default to the account marked as the default spending account
        account_options = get_accounts()
        deposit_account = st.selectbox(
            "Deposit Into Account",
            options=account_options,
            index=index_of(account_options, get_default_spending_account()),
            help=(
                "Choose which account receives this earning. Only income excluded from monthly "
                "calculation creates a linked Deposit transaction."
            ),
        )

        review_button = st.form_submit_button("Review")

    if review_button:
        payer, payer_is_new = payer_name(picked_payer, typed_payer, payers)
        if picked_payer == NEW_PAYER and not payer:
            st.error("Type the new payer's name, or pick a payer from the list.")
            return False
        st.session_state[review_data_key] = {
            "payer": payer,
            "payer_is_new": payer_is_new,
            "date": income_date,
            "amount": income_amount,
            "source": income_source,
            "regular": income_regular,
            "exclude_from_monthly": exclude_from_monthly,
            "fund_category": selected_fund_category,
            "notes": notes,
            "deposit_account": deposit_account,
        }
        st.session_state[edit_mode_form_key] = False
        st.session_state['data_saved_income'] = False
        st.rerun()

    return review_button
