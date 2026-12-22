from pydantic import BaseModel, validator  # type: ignore
from datetime import date
from decimal import Decimal
from typing import Optional
from models.money import plain_number, to_cents
from utils.expense_rules import travel_fund_error
from utils.reference_data import get_expense_categories, get_travel_categories


class Expense(BaseModel):
    date: date
    items: str
    amount: Decimal
    category: str
    traveling_category: Optional[str] = None
    trip: Optional[str] = None
    source_notes: Optional[str] = None
    payment_method: Optional[str] = None
    house_category: Optional[str] = None
    exclude_from_monthly: bool = False
    target_fund_category: Optional[str] = None
    split_fund_category_1: Optional[str] = None
    split_amount_1: Decimal = Decimal("0.00")

    class Config:
        orm_mode = True

    @validator("amount", "split_amount_1", pre=True)
    def amount_as_plain_number(cls, value):
        return plain_number(value)

    @validator("date")
    def date_not_empty(cls, value):
        if not value:
            raise ValueError("Date should not be empty")
        return value

    @validator("items")
    def items_not_empty(cls, value):
        if not value.strip():
            raise ValueError("Items should not be empty")
        return value

    @validator("amount")
    def amount_not_empty(cls, value):
        if value is None:
            raise ValueError("Amount should not be empty")
        return to_cents(value)

    @validator("split_amount_1")
    def split_amount_in_cents(cls, value):
        return to_cents(value or 0)

    @validator("category")
    def category_in_list(cls, value):
        if not value.strip():
            raise ValueError("Category should not be empty")
        if value == "Not Categorized":
            raise ValueError(
                'Category must be defined, "Not Categorized" is not allowed.'
            )
        categories = get_expense_categories()
        if value not in categories:
            raise ValueError(f"Category must be one of {categories}")
        return value

    @validator("traveling_category")
    def traveling_category_in_list(cls, value):
        if value is not None:
            travel_categories = get_travel_categories()
            if value not in travel_categories:
                raise ValueError(
                    f"Traveling category must be one of {travel_categories}"
                )
        return value

    @validator("category")
    def category_traveling_check(cls, value, values):
        traveling_category = values.get("traveling_category")
        if value != "Traveling" and traveling_category is not None:
            raise ValueError(
                "If traveling_category is provided, category must be 'Traveling'"
            )
        return value

    @validator("traveling_category")
    def traveling_category_check(cls, value, values):
        category = values.get("category")
        if value is not None and category != "Traveling":
            raise ValueError(
                "If traveling_category is provided, category must be 'Traveling'"
            )
        if category == "Traveling" and value is None:
            raise ValueError(
                "If category is 'Traveling', traveling_category cannot be None"
            )
        return value

    @validator("trip")
    def trip_check(cls, value, values):
        category = values.get("category")
        if value and category != "Traveling":
            raise ValueError(
                "If trip is provided, category must be 'Traveling'"
            )
        if category == "Traveling" and not value:
            raise ValueError(
                "If category is 'Traveling', trip cannot be empty"
            )
        return value

    @validator("exclude_from_monthly", always=True)
    def travel_is_fund_withdrawal(cls, value, values):
        error = travel_fund_error(values.get("category"), value)
        if error:
            raise ValueError(error)
        return value

    @validator("target_fund_category")
    def fund_required_when_excluded(cls, value, values):
        exclude = values.get("exclude_from_monthly", False)
        if exclude and not value:
            raise ValueError(
                "Target Fund Category is required when 'Fund Withdrawal Required' is checked. "
                "Please select a fund to deduct from, or uncheck 'Fund Withdrawal Required'."
            )
        return value
