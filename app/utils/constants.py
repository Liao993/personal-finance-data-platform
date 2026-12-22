"""Fixed values that are rules of the code, not personal data.

Lists the owner edits (categories, accounts, stores, ...) and personal figures
live in database tables; read them through utils/reference_data.py.
"""

# Directions of a row in transactions and cashflow (the Pydantic models accept
# only these).
transaction_type_database = ["Deposit", "Withdrawal", "Transfer Out", "Transfer In"]

# PDF statement parsers in app/modules/upload_pdf/pipeline/pipeline.py; the
# payment_methods.statement_parser CHECK constraint allows the same names.
STATEMENT_PARSERS = ["Bank_A", "Bank_B", "Bank_C"]

# accounts.account_type values (same list as the chk_account_type constraint).
# Cash = chequing, HISA, savings and notice accounts. Investment Portfolio >
# By account can group accounts by these four, in this order.
ACCOUNT_TYPES = ["Cash", "Non-registered", "TFSA", "RRSP"]

# Built-in fund names are looked up by role: see utils/funds.py.

# List names the code itself checks for (the expense forms open the travel
# section for 'Traveling'). Admin cannot rename or delete them. The travel
# categories PDF upload uses are ticks on the list (Admin), not fixed names.
CODE_USED_NAMES = {
    "expense_categories": ("Traveling",),
}

