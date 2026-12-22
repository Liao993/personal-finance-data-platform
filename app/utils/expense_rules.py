"""Business rules for expenses that every form and the Admin editor share."""
from __future__ import annotations

TRAVEL_CATEGORY = "Traveling"

TRAVEL_NEEDS_FUND_MESSAGE = (
    "Traveling expenses are paid from a fund: tick 'Fund Withdrawal Required' "
    "and pick the fund (usually the travel fund)."
)


def travel_fund_error(category: str | None, exclude_from_monthly: bool) -> str | None:
    """Error message when a Traveling expense is not a fund withdrawal, else None."""
    if category == TRAVEL_CATEGORY and not exclude_from_monthly:
        return TRAVEL_NEEDS_FUND_MESSAGE
    return None
