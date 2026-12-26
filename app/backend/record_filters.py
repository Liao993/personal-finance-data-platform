"""SQL for the Admin tabs' filters (Income, Transactions, Expenses).

Pure functions: each takes the filter dict the page builds and returns
(sql, params). Empty values mean "no filter": None, "", an empty list,
or "All". Amounts compare the absolute value, so a withdrawal of -50 matches
"50 to 100".

Each filter can carry an operator under "<name>_op" (default: the first one).
Text: contains / does not contain / is / is not, upper/lower case ignored.
Lists: is / is not. Amount ("amount_op"): between / not between. The "not"
operators keep rows where the field is empty: an expense without a note does
not contain "refund".
"""
from __future__ import annotations

import re

from utils.travel_paid_by import others_paid_sql

# Transactions: what a row is linked to.
LINK_KINDS = {
    "Expense (fund withdrawal)": "t.expense_id IS NOT NULL",
    "Income (direct deposit)": "t.income_id IS NOT NULL",
    "Monthly saving split": (
        "t.expense_id IS NULL AND t.income_id IS NULL "
        "AND t.source_notes LIKE 'saved from%%'"
    ),
    "Not linked": (
        "t.expense_id IS NULL AND t.income_id IS NULL "
        "AND COALESCE(t.source_notes, '') NOT LIKE 'saved from%%'"
    ),
}

FUND_MOVEMENT_SQL = (
    "(COALESCE(t.fund_transfer, FALSE) "
    "OR COALESCE(t.source_notes, '') ILIKE 'Fund transfer%%')"
)


CONTAINS, NOT_CONTAINS, IS, IS_NOT = "contains", "does not contain", "is", "is not"
BETWEEN, NOT_BETWEEN = "between", "not between"
TEXT_OPERATORS = [CONTAINS, NOT_CONTAINS, IS, IS_NOT]
LIST_OPERATORS = [IS, IS_NOT]
AMOUNT_OPERATORS = [BETWEEN, NOT_BETWEEN]


# Sort choices per tab: label -> SQL expression (a fixed list, never user
# text). Text sorts ignore upper/lower case. Empty values always go last,
# and ties keep the newest record first (date, then id).
INCOME_SORTS = {
    "Date": "i.date",
    "Amount": "i.amount",
    "Source": "LOWER(i.source)",
    "Payer": "LOWER(i.payer)",
    "Deposit account": "LOWER(i.deposit_account)",
    "Fund": "LOWER(i.fund_category)",
}
TRANSACTION_SORTS = {
    "Date": "t.date",
    "Amount": "ABS(t.amount)",
    "Type": "t.transaction_type",
    "Account": "LOWER(t.account_name)",
    "Fund": "LOWER(t.fund_category)",
    "Trip": "LOWER(NULLIF(t.trip, ''))",
}
EXPENSE_SORTS = {
    "Date": "e.date",
    "Amount": "e.amount",
    "Category": "LOWER(e.category)",
    "Items": "LOWER(e.items)",
    "Payment method": "LOWER(e.payment_method)",
    "Fund": "LOWER(e.target_fund_category)",
    "Trip": "LOWER(NULLIF(e.trip, ''))",
}


def order_by(filters: dict, sorts: dict, date_col: str, id_col: str) -> str:
    """ORDER BY for the picked sort (default: Date, newest first)."""
    expression = sorts.get(filters.get("sort_by") or "Date", sorts["Date"])
    direction = "ASC" if filters.get("sort_desc") is False else "DESC"
    parts = [f"{expression} {direction} NULLS LAST"]
    if expression != date_col:
        parts.append(f"{date_col} DESC")
    parts.append(f"{id_col} DESC")
    return " ORDER BY " + ", ".join(parts)


def _empty(value) -> bool:
    return value is None or value == "" or value == "All" or value == [] or value == ()


def _negated(clause: str) -> str:
    """Rows where the clause is false or unknown (an empty field)."""
    return f"(({clause}) IS NOT TRUE)"


def _like_text(text: str) -> str:
    """Typed text as a literal LIKE pattern: % and _ mean themselves."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class _Where:
    def __init__(self):
        self.clauses: list[str] = []
        self.params: list = []

    def add(self, clause: str, *params):
        self.clauses.append(clause)
        self.params.extend(params)

    def eq(self, column: str, value):
        if not _empty(value):
            self.add(f"{column} = %s", value)

    def any_of(self, column: str, filters: dict, name: str):
        """A list filter: is / is not one of the names; '(none)' = NULL."""
        values = filters.get(name)
        if _empty(values):
            return
        names = [v for v in values if v != "(none)"]
        parts, params = [], []
        if names:
            parts.append(f"{column} = ANY(%s)")
            params.append(names)
        if "(none)" in values:
            parts.append(f"{column} IS NULL")
        self.add_listed("(" + " OR ".join(parts) + ")", filters, name, *params)

    def add_listed(self, clause: str, filters: dict, name: str, *params):
        """Add a list filter's clause, turned around when its operator is "is not"."""
        if filters.get(f"{name}_op") == IS_NOT:
            clause = _negated(clause)
        self.add(clause, *params)

    def text(self, column: str, filters: dict, name: str):
        """A text filter: contains / does not contain / is / is not."""
        value = str(filters.get(name) or "").strip()
        if not value:
            return
        operator = filters.get(f"{name}_op") or CONTAINS
        if operator in (IS, IS_NOT):
            clause, param = f"LOWER(TRIM({column})) = LOWER(%s)", value
        else:
            clause, param = f"{column} ILIKE %s", f"%{_like_text(value)}%"
        if operator in (IS_NOT, NOT_CONTAINS):
            clause = _negated(clause)
        self.add(clause, param)

    def words(self, columns: list[str], filters: dict):
        """Every word of `words` is in at least one of the columns (AI Chat's search)."""
        for word in filters.get("words") or []:
            if len(word) <= 2:  # "A" is a name of its own, not every word with an a
                clause, value = "{} ~* %s", rf"\m{re.escape(word)}\M"
            else:
                clause, value = "{} ILIKE %s", f"%{_like_text(word)}%"
            self.add("(" + " OR ".join(clause.format(column) for column in columns) + ")",
                     *[value] * len(columns))

    def flag(self, column: str, value):
        """value: True / False / None (both)."""
        if value is not None:
            self.add(f"COALESCE({column}, FALSE) = %s", bool(value))

    def date_range(self, column: str, filters: dict):
        if filters.get("date_from"):
            self.add(f"{column} >= %s", filters["date_from"])
        if filters.get("date_to"):
            self.add(f"{column} <= %s", filters["date_to"])

    def amount_range(self, column: str, filters: dict):
        parts, params = [], []
        if filters.get("amount_min"):
            parts.append(f"ABS({column}) >= %s")
            params.append(filters["amount_min"])
        if filters.get("amount_max"):
            parts.append(f"ABS({column}) <= %s")
            params.append(filters["amount_max"])
        if not parts:
            return
        clause = " AND ".join(parts)
        self.add(_negated(clause) if filters.get("amount_op") == NOT_BETWEEN else clause,
                 *params)

    def sql(self) -> str:
        return (" WHERE " + " AND ".join(self.clauses)) if self.clauses else ""


def income_query(filters: dict) -> tuple[str, list]:
    w = _Where()
    w.date_range("i.date", filters)
    w.eq("i.id", filters.get("id"))
    w.words(["i.source", "i.payer", "i.notes"], filters)
    w.any_of("i.source", filters, "sources")
    w.text("i.source", filters, "source_contains")
    w.any_of("i.payer", filters, "payers")
    w.text("i.notes", filters, "notes_contains")
    w.flag("i.regular", filters.get("regular"))
    w.any_of("i.deposit_account", filters, "deposit_accounts")
    w.flag("i.exclude_from_monthly", filters.get("exclude_from_monthly"))
    w.any_of("i.fund_category", filters, "fund_categories")
    w.amount_range("i.amount", filters)
    sql = (
        "SELECT i.id, i.date, i.amount, i.payer, i.source, i.regular, i.notes, "
        "i.deposit_account, i.exclude_from_monthly, i.fund_category, "
        "(SELECT min(t.transaction_id) FROM transactions t WHERE t.income_id = i.id) "
        "AS linked_transaction_id "
        "FROM income i" + w.sql() + order_by(filters, INCOME_SORTS, "i.date", "i.id")
    )
    return sql, w.params


def transaction_query(filters: dict) -> tuple[str, list]:
    w = _Where()
    w.date_range("t.date", filters)
    w.eq("t.transaction_id", filters.get("id"))
    w.words(["t.source_notes", "t.account_name", "t.fund_category", "t.trip"], filters)
    w.any_of("t.transaction_type", filters, "transaction_types")
    w.any_of("t.account_name", filters, "accounts")
    w.any_of("t.transfer_to_account", filters, "transfer_to_accounts")
    w.any_of("t.fund_category", filters, "fund_categories")
    if filters.get("fund_movement") is not None:
        w.add(f"{FUND_MOVEMENT_SQL} = %s", bool(filters["fund_movement"]))
    links = [LINK_KINDS[k] for k in filters.get("linked_to") or [] if k in LINK_KINDS]
    if links:
        w.add_listed("(" + " OR ".join(f"({c})" for c in links) + ")", filters, "linked_to")
    w.text("t.source_notes", filters, "notes_contains")
    # '(none)' also finds trips stored as an empty text.
    w.any_of("NULLIF(t.trip, '')", filters, "trips")
    w.amount_range("t.amount", filters)
    sql = (
        "SELECT t.transaction_id, t.date, t.account_name, t.transaction_type, t.amount, "
        "t.fund_category, t.source_notes, t.transfer_to_account, t.trip, "
        f"{FUND_MOVEMENT_SQL} AS fund_transfer, "
        "CASE WHEN t.expense_id IS NOT NULL THEN 'Expense #' || t.expense_id "
        "WHEN t.income_id IS NOT NULL THEN 'Income #' || t.income_id "
        "WHEN t.source_notes LIKE 'saved from%%' THEN 'Monthly saving split' "
        "ELSE '' END AS linked_to, "
        "t.income_id, t.expense_id, t.transfer_group_id "
        "FROM transactions t" + w.sql()
        + order_by(filters, TRANSACTION_SORTS, "t.date", "t.transaction_id")
    )
    return sql, w.params


def expense_query(filters: dict) -> tuple[str, list]:
    """Admin Expenses rows. Traveling rows get paid_by: Me / Others /
    Me + others, from the funds they were withdrawn from (utils.travel_paid_by)."""
    w = _Where()
    w.date_range("e.date", filters)
    w.eq("e.id", filters.get("id"))
    w.words(["e.items", "e.source_notes"], filters)
    w.text("e.items", filters, "items_contains")
    w.text("e.source_notes", filters, "notes_contains")
    w.any_of("e.category", filters, "categories")
    w.any_of("e.traveling_category", filters, "traveling_categories")
    w.any_of("e.trip", filters, "trips")
    w.any_of("e.payment_method", filters, "payment_methods")
    w.flag("e.exclude_from_monthly", filters.get("fund_withdrawal"))
    funds = filters.get("fund_categories")
    if not _empty(funds):
        # "is not" = neither the primary nor the secondary fund is one of these.
        w.add_listed("(e.target_fund_category = ANY(%s) OR e.split_fund_category_1 = ANY(%s))",
                     filters, "fund_categories", list(funds), list(funds))
    w.amount_range("e.amount", filters)
    # Notes, trip and funds come right after the amount so they are visible
    # without scrolling the table sideways.
    others = others_paid_sql("e")
    paid_by = (
        "CASE WHEN e.category <> 'Traveling' THEN NULL "
        f"WHEN {others} <= 0 THEN 'Me' "
        f"WHEN {others} >= e.amount THEN 'Others' "
        "ELSE 'Me + others' END AS paid_by, "
    )
    sql = (
        "SELECT e.id, e.date, e.items, e.amount, e.category, e.source_notes, e.trip, "
        "e.target_fund_category, " + paid_by +
        "e.traveling_category, e.payment_method, "
        "e.exclude_from_monthly, e.split_fund_category_1, e.split_amount_1, "
        "(SELECT string_agg('#' || t.transaction_id, ', ' ORDER BY t.transaction_id) "
        "FROM transactions t WHERE t.expense_id = e.id) AS linked_transactions, "
        "COALESCE((SELECT SUM(ABS(t.amount)) FROM transactions t "
        "WHERE t.expense_id = e.id), 0) AS linked_transaction_total "
        "FROM expense e" + w.sql() + order_by(filters, EXPENSE_SORTS, "e.date", "e.id")
    )
    return sql, w.params
