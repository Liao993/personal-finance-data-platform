from pydantic import BaseModel, validator # type: ignore
from datetime import date
from decimal import Decimal
from typing import Optional

from models.money import plain_number, to_cents

class Income(BaseModel):
    date: date
    amount: Decimal
    source: str
    payer: Optional[str] = None
    payer_is_new: bool = False
    regular: bool = True
    exclude_from_monthly: bool = False
    fund_category: Optional[str] = None
    notes: Optional[str] = None
    deposit_account: Optional[str] = None

    class Config:
        orm_mode = True

    @validator('amount', pre=True)
    def amount_as_plain_number(cls, value):
        return plain_number(value)

    @validator('date')
    def date_not_empty(cls, value):
        if not value:
            raise ValueError('Date should not be empty')
        return value

    @validator('amount')
    def amount_not_empty(cls, value):
        if value is None:
            raise ValueError('Amount should not be empty')
        return value

    @validator('source')
    def source_not_empty(cls, value):
        if not value.strip():  # Check for whitespace as well
            raise ValueError('Source should not be empty')
        return value

    @validator('amount')
    def amount_is_numeric(cls, value):
        return to_cents(value)

    @validator('notes', pre=True)
    def empty_string_to_none(cls, value):
        return value if value and value.strip() else None


