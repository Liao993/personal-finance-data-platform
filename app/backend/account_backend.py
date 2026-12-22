"""Account lookups backed by the accounts table."""


def get_default_spending_account(cursor) -> str:
    """Name of the account that pays fund-covered expenses.

    Raises ValueError when none is marked, so the caller can tell the owner
    instead of writing rows under a wrong account name.
    """
    cursor.execute(
        "SELECT name FROM accounts WHERE is_default_spending AND is_active"
    )
    row = cursor.fetchone()
    if not row or not row[0]:
        raise ValueError(
            "No default spending account is set. Mark one account as the "
            "default spending account first."
        )
    return row[0]
