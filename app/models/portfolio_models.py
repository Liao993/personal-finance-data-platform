from pydantic import BaseModel, validator  # type: ignore
from typing import Optional
from utils.reference_data import get_accounts, get_asset_classes, get_fund_categories

ASSET_TYPES = ("ETF", "Stock", "Cash")


class Holding(BaseModel):
    ticker: str
    asset_type: str
    account_name: str
    # Units; for Cash the amount (price 1).
    units: float
    currency: str
    notes: Optional[str] = None
    # Fund this holding belongs to (fund_categories.name). None = not set.
    fund_category: Optional[str] = None
    # Asset class (asset_classes.name). None = not set.
    asset_class: Optional[str] = None
    # Average book price per unit, holding currency (broker app). None = unknown.
    avg_book_price: Optional[float] = None

    class Config:
        orm_mode = True

    @validator("ticker")
    def ticker_not_empty(cls, value):
        if not value or not value.strip():
            raise ValueError("Ticker should not be empty")
        return value.strip().upper()

    @validator("asset_type")
    def asset_type_valid(cls, value):
        if value not in ASSET_TYPES:
            raise ValueError(f"Asset type must be one of: {', '.join(ASSET_TYPES)}")
        return value

    @validator("account_name")
    def account_name_valid(cls, value):
        if not value.strip():
            raise ValueError("Account name should not be empty")
        if value not in get_accounts(include_inactive=True):
            raise ValueError(f"Account must be one of: {get_accounts()}")
        return value

    @validator("units")
    def units_positive(cls, value):
        if value is None or value <= 0:
            raise ValueError("Units must be greater than 0")
        return value

    @validator("currency")
    def currency_valid(cls, value):
        if value not in ("CAD", "USD"):
            raise ValueError("Currency must be 'CAD' or 'USD'")
        return value

    @validator("notes", pre=True)
    def empty_string_to_none(cls, value):
        return value if value and value.strip() else None

    @validator("fund_category", pre=True, always=True)
    def fund_category_valid(cls, value):
        if value is None or not str(value).strip():
            return None
        if value not in get_fund_categories(include_inactive=True):
            raise ValueError("Fund must be one of the funds on the Admin page")
        return value

    @validator("asset_class", pre=True, always=True)
    def asset_class_valid(cls, value):
        if value is None or not str(value).strip():
            return None
        if value not in get_asset_classes(include_inactive=True):
            raise ValueError("Asset class must be one of the asset classes on the Admin page")
        return value

    @validator("avg_book_price", pre=True, always=True)
    def avg_book_price_valid(cls, value, values):
        if value is None or value == "":
            return None
        value = float(value)
        if value <= 0:
            raise ValueError("Average book price must be greater than 0 (or empty)")
        if values.get("asset_type") == "Cash":
            return None  # cash: the amount is the book value
        return value
