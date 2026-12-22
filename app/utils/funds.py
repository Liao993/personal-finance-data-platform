"""Funds, their types and settings (Admin > Categories & accounts > Funds).

Every fund has a **type**, one of a fixed list the code knows (FUND_TYPES).
Many funds can share a type. Reports use the type, never a fund's name, so the
owner can add, rename or delete funds without a code change.

Two jobs need exactly one fund, ticked in Admin (PICKERS):
  * trip fund           default fund for Traveling expenses, "Me" on Travel
  * cover fund          where a short month's Emergency "- adjustment"
                        withdrawal comes from
The monthly home deposit goes to the first House-type fund (display order).

Older code asks for a fund by its former *role* (``get_funds().travel``).
``Funds`` keeps those names and fills them from the types and pickers:
travel -> trip fund, emergency -> cover fund, house / retirement /
medium_term / family / loans -> first fund of that type in display order. The database helper ``fund_name_for_role`` follows the same
mapping.

If no fund qualifies (a brand-new database), the name the app used before is
used instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import psycopg2  # type: ignore

# Types, in the order they are offered and shown by default.
FUND_TYPES = (
    "emergency", "short_term", "medium_term", "long_term",
    "family", "house", "loans", "other",
)
TYPE_LABELS = {
    "emergency": "Emergency",
    "short_term": "Short-term",
    "medium_term": "Medium-term",
    "long_term": "Long-term (retirement)",
    "family": "Family",
    "house": "House",
    "loans": "Loans out",
    "other": "Other",
}
# Money moved into these types is spending (house) or lent (loans), not saving.
SPENT_INTO_TYPES = ("house", "loans")
# New funds of these types start unticked "Investment fund" (Investment
# Portfolio): money toward the house or lent out is not invested.
NOT_INVESTED_TYPES = SPENT_INTO_TYPES
# Long-term saving on Historical = these types (2026-12-12).
LONG_TERM_TYPES = ("medium_term", "long_term")
# Never offered as the fund that pays an expense (2026-12-15): a short
# month is covered by the automatic "- adjustment" withdrawal, so ticking an
# everyday expense as paid from Emergency would be a mistake.
NOT_FOR_EXPENSES_TYPES = ("emergency",)

# Admin tick columns for the jobs that need exactly one fund.
PICKERS = {
    "is_trip_fund": "Trip fund",
    "is_cover_fund": "Short-month cover fund",
}

# Former roles, still used as attribute names of Funds.
ROLES = ("retirement", "medium_term", "travel", "emergency", "family", "house", "loans")

# Roles the app works without (no warning when no fund has them).
OPTIONAL_ROLES = ("loans", "family")

ROLE_LABELS = {
    "retirement": "Retirement",
    "medium_term": "Medium-term saving",
    "travel": "Travel",
    "emergency": "Emergency",
    "family": "Family support",
    "house": "House",
    "loans": "Loans out (money lent)",
}

# How each former role is found now: a picker column or a fund type.
ROLE_SOURCE = {
    "travel": ("picker", "is_trip_fund"),
    "house": ("type", "house"),
    "emergency": ("picker", "is_cover_fund"),
    "retirement": ("type", "long_term"),
    "medium_term": ("type", "medium_term"),
    "family": ("type", "family"),
    "loans": ("type", "loans"),
}

# Names used before roles existed; only a fallback when no fund qualifies.
DEFAULT_NAMES = {
    "retirement": "Retirement Saving",
    "medium_term": "Medium-term Saving",
    "travel": "Traveling Funds",
    "emergency": "Emergency Funds",
    "family": "Family Support",
    "house": "House",
    "loans": "Loans out",
}

SETTINGS_QUERY = (
    "SELECT name, fund_type, saving_pct, adjust_order, display_order, "
    "is_trip_fund, is_cover_fund, is_active "
    "FROM fund_categories ORDER BY display_order NULLS LAST, lower(name), name"
)
SETTINGS_COLUMNS = (
    "name", "fund_type", "saving_pct", "adjust_order", "display_order",
    "is_trip_fund", "is_cover_fund", "is_active",
)


@dataclass(frozen=True)
class FundSetting:
    name: str
    fund_type: str = "other"
    saving_pct: Decimal = Decimal("0")
    adjust_order: int | None = None
    display_order: int | None = None
    is_trip_fund: bool = False
    is_cover_fund: bool = False
    is_active: bool = True


@dataclass(frozen=True)
class Funds:
    retirement: str
    medium_term: str
    travel: str
    emergency: str
    family: str
    house: str
    # Money lent to other people: spent when it goes out (MONEY_RULES.md).
    loans: str = DEFAULT_NAMES["loans"]

    @property
    def spent_into(self) -> tuple[str, str]:
        """Funds whose incoming fund transfers are spending, not saving."""
        return (self.house, self.loans)

    @property
    def saving(self) -> tuple[str, str, str]:
        """Funds counted as saving in the R / M / T totals."""
        return (self.retirement, self.medium_term, self.travel)

    @property
    def display(self) -> tuple[str, str, str, str]:
        """Funds shown on Current Saving Status, in display order."""
        return (self.retirement, self.medium_term, self.travel, self.emergency)


def settings_from_rows(rows) -> list[FundSetting]:
    """FundSetting per row of SETTINGS_QUERY (tuples or dicts), in the given order."""
    settings = []
    for row in rows:
        values = dict(zip(SETTINGS_COLUMNS, row)) if not isinstance(row, dict) else dict(row)
        values = {k: v for k, v in values.items() if k in SETTINGS_COLUMNS}
        values["saving_pct"] = Decimal(str(values.get("saving_pct") or 0))
        for flag in (*PICKERS, "is_active"):
            if flag in values:
                values[flag] = bool(values[flag])
        settings.append(FundSetting(**values))
    return settings


def _sort_key(setting: FundSetting):
    order = setting.display_order
    return (order is None, order if order is not None else 0, setting.name.lower(), setting.name)


def funds_from_settings(settings: list[FundSetting]) -> Funds:
    """The former role names, from fund types and pickers."""
    ordered = sorted(settings, key=_sort_key)
    names = dict(DEFAULT_NAMES)
    for role, (kind, key) in ROLE_SOURCE.items():
        if kind == "picker":
            match = next((s for s in ordered if getattr(s, key)), None)
        else:
            match = next((s for s in ordered if s.fund_type == key), None)
        if match:
            names[role] = match.name
    return Funds(**names)


def get_fund_settings() -> list[FundSetting]:
    """Every fund (hidden ones too) with its settings, in display order."""
    from utils import reference_data  # late import: reference_data imports streamlit

    try:
        rows = reference_data._fetch_rows(SETTINGS_QUERY)
    except (RuntimeError, psycopg2.Error):
        rows = ()
    return settings_from_rows(rows)


def get_funds() -> Funds:
    """The current name of every built-in fund (cached with the pick-lists)."""
    return funds_from_settings(get_fund_settings())


def funds_of_types(settings: list[FundSetting], types) -> list[str]:
    """Names of the funds whose type is in ``types``, in display order."""
    return [s.name for s in sorted(settings, key=_sort_key) if s.fund_type in types]


def expense_fund_names(names: list[str], settings: list[FundSetting],
                       keep: str | None = None) -> list[str]:
    """``names`` without the funds an expense may not be paid from (Emergency
    type). ``keep`` stays in, so an old row that already uses one still shows."""
    blocked = set(funds_of_types(settings, NOT_FOR_EXPENSES_TYPES)) - {keep}
    return [name for name in names if name not in blocked]


def display_order_names(settings: list[FundSetting]) -> list[str]:
    """Every fund name in display order (Loans out type always last)."""
    ordered = sorted(settings, key=_sort_key)
    return ([s.name for s in ordered if s.fund_type != "loans"]
            + [s.name for s in ordered if s.fund_type == "loans"])
