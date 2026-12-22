from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, validator  # type: ignore
from typing import Optional

from models.money import plain_number, to_cents
from utils.constants import transaction_type_database
from utils.reference_data import get_accounts, get_fund_categories


class Transaction(BaseModel):
    date: datetime
    account_name: str
    transaction_type: str
    amount: Decimal
    fund_category: str
    source_notes: Optional[str] = None
    transfer_to_account: Optional[str] = None
    fund_transfer: bool = False
    transfer_group_id: Optional[str] = None
    # A plain deposit / withdrawal of money that is not mine (damage deposit,
    # a loan): never income or spending (MONEY_RULES.md).
    others_money: bool = False

    class Config:
        orm_mode = True

    @validator("amount", pre=True)
    def amount_as_plain_number(cls, value):
        return plain_number(value)

    @validator("date")
    def date_not_empty(cls, value):
        if not value:
            raise ValueError("Date should not be empty")
        return value

    @validator("account_name")
    def account_name_not_empty(cls, value):
        if not value.strip():
            raise ValueError("Account name should not be empty")
        if value not in get_accounts():
            raise ValueError(f"Account must be one of: {get_accounts()}")
        return value

    @validator("transaction_type")
    def transaction_type_not_empty(cls, value):
        if not value.strip():
            raise ValueError("Transaction type should not be empty")
        if value not in transaction_type_database:
            raise ValueError(
                f"Transaction type must be one of: {transaction_type_database}"
            )
        return value

    @validator("fund_category")
    def fund_category_not_empty(cls, value):
        if not value.strip():
            raise ValueError("Fund category should not be empty")
        if value not in get_fund_categories():
            raise ValueError(
                f"Fund category must be one of: {get_fund_categories()}"
            )
        return value

    @validator("amount")
    def amount_not_empty(cls, value):
        if value is None:
            raise ValueError("Amount should not be empty")
        return value

    @validator("amount")
    def amount_is_numeric(cls, value):
        return to_cents(value)

    @validator("transfer_to_account", pre=True)
    def empty_string_to_none_transfer_account(cls, value):
        return value if value and value.strip() else None

    @validator("source_notes", pre=True)
    def empty_string_to_none_source_notes(cls, value):
        return value if value and value.strip() else None
