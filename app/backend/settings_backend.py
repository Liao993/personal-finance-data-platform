"""Read and change the pick-lists edited on the Admin page.

Only the tables and columns listed here can be touched, so a page can never
build SQL from user input. Old expense and transaction rows store a list name as
text, so rename_item() and delete_item() change those rows too (NAME_COLUMNS),
in the same transaction as the list.

Functions that write take a cursor; the caller commits or rolls back, so one
Save is one transaction.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from utils.constants import ACCOUNT_TYPES, CODE_USED_NAMES, STATEMENT_PARSERS
from utils.funds import FUND_TYPES, PICKERS, SPENT_INTO_TYPES


@dataclass(frozen=True)
class ListSpec:
    table: str
    label: str
    # Columns the owner may change besides sort_order and is_active.
    extra_columns: tuple[str, ...] = ()
    # SQL that counts how many rows use each name: returns (name, count).
    usage_query: str = ""
    # The table has is_system (rows written by imports, which cannot be hidden).
    has_is_system: bool = False
    defaults: dict = field(default_factory=dict)
    # TRUE/FALSE columns that at most one row may have TRUE (a partial unique
    # index in the database enforces the same).
    single_flags: tuple[str, ...] = ()
    # single_flags that exactly one visible row must have.
    required_flags: tuple[str, ...] = ()
    # Columns whose non-empty values must differ between rows (a partial
    # unique index in the database enforces the same).
    unique_values: tuple[str, ...] = ()
    # ORDER BY for the Admin table (default: A to Z, Other/Others last).
    order_by: str = "lower(name) IN ('other', 'others'), lower(name), name"
    # Show sort_order in the Admin table so the owner sets the order.
    show_sort_order: bool = False


LISTS: dict[str, ListSpec] = {
    "expense_categories": ListSpec(
        table="expense_categories",
        label="Expense categories",
        usage_query="SELECT category, count(*) FROM expense GROUP BY category",
        has_is_system=True,
    ),
    "travel_categories": ListSpec(
        table="travel_categories",
        label="Travel categories",
        usage_query=(
            "SELECT traveling_category, count(*) FROM expense "
            "WHERE traveling_category IS NOT NULL GROUP BY traveling_category"
        ),
    ),
    "fund_categories": ListSpec(
        table="fund_categories",
        label="Funds",
        extra_columns=(
            "fund_type", "saving_pct", "adjust_order", "display_order",
            "is_trip_fund", "is_cover_fund", "is_investment_fund",
        ),
        defaults={
            "fund_type": "other", "saving_pct": Decimal("0"), "adjust_order": None,
            "display_order": None, "is_trip_fund": False, "is_cover_fund": False,
            "is_investment_fund": True,
        },
        single_flags=tuple(PICKERS),
        unique_values=("adjust_order",),
        order_by="display_order NULLS LAST, lower(name), name",
        usage_query=(
            "SELECT fund_category, count(*) FROM transactions "
            "WHERE fund_category IS NOT NULL GROUP BY fund_category"
        ),
    ),
    "payment_methods": ListSpec(
        table="payment_methods",
        label="Payment methods",
        extra_columns=("statement_parser",),
        usage_query=(
            "SELECT payment_method, count(*) FROM expense "
            "WHERE payment_method IS NOT NULL GROUP BY payment_method"
        ),
        defaults={"statement_parser": None},
    ),
    "income_sources": ListSpec(
        table="income_sources",
        label="Income sources",
        extra_columns=("is_investment",),
        usage_query="SELECT source, count(*) FROM income GROUP BY source",
        defaults={"is_investment": False},
    ),
    "income_payers": ListSpec(
        table="income_payers",
        label="Income payers",
        usage_query=(
            "SELECT payer, count(*) FROM income WHERE payer IS NOT NULL GROUP BY payer"
        ),
    ),
    "asset_classes": ListSpec(
        table="asset_classes",
        label="Asset classes",
        usage_query=(
            "SELECT asset_class, count(*) FROM portfolio_holdings "
            "WHERE asset_class IS NOT NULL GROUP BY asset_class"
        ),
        # The owner's own order (sort order), not A to Z.
        order_by="sort_order, lower(name), name",
        show_sort_order=True,
        # The class of the automatic account-cash rows on Investment Portfolio.
        extra_columns=("portfolio_cash",),
        defaults={"portfolio_cash": False},
        single_flags=("portfolio_cash",),
    ),
}

# Accounts are edited in their own Admin tab, not in the Lists tab.
ACCOUNTS = ListSpec(
    table="accounts",
    label="Accounts",
    extra_columns=(
        "display_name", "account_type", "show_in_summary", "is_default_spending",
        "portfolio_cash",
    ),
    usage_query=(
        "SELECT name, count(*) FROM ("
        " SELECT account_name AS name FROM transactions"
        " UNION ALL SELECT transfer_to_account FROM transactions"
        " UNION ALL SELECT deposit_account FROM income"
        " UNION ALL SELECT account_name FROM portfolio_holdings"
        ") used WHERE name IS NOT NULL GROUP BY name"
    ),
    defaults={
        "display_name": None, "account_type": None, "show_in_summary": True,
        "is_default_spending": False, "portfolio_cash": False,
    },
    single_flags=("is_default_spending",),
    required_flags=("is_default_spending",),
)

# Store names offered in the expense form's "Items" drop-down (Admin > Stores).
STORES = ListSpec(
    table="common_stores",
    label="Common stores",
    usage_query="SELECT items, count(*) FROM expense GROUP BY items",
)

FLAG_LABELS = {
    "is_default_spending": "default spending account",
    "portfolio_cash": "class for account cash",
    **{flag: label.lower() for flag, label in PICKERS.items()},
}
UNIQUE_LABELS = {"adjust_order": "Adjust order"}
BOOLEAN_COLUMNS = (
    "show_in_summary", "is_default_spending", "is_investment", "portfolio_cash",
    "is_investment_fund", *PICKERS,
)
PCT_TOTAL = Decimal("100")

MAX_NAME_LENGTH = 255
EDITABLE_BASE_COLUMNS = ("sort_order", "is_active")


def _spec(table: str) -> ListSpec:
    if table == ACCOUNTS.table:
        return ACCOUNTS
    if table == STORES.table:
        return STORES
    if table not in LISTS:
        raise ValueError(f"Unknown list: {table}")
    return LISTS[table]


def spec_for(table: str) -> ListSpec:
    """The ListSpec of a list or of accounts; ValueError for anything else."""
    return _spec(table)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def fetch_list(cursor, table: str) -> list[dict]:
    """Every row of one list (hidden ones too), in display order, with the
    number of records that use each name."""
    spec = _spec(table)
    columns = ["id", "name", "sort_order", "is_active", *spec.extra_columns]
    if spec.has_is_system:
        columns.append("is_system")
    cursor.execute(
        f"SELECT {', '.join(columns)} FROM {spec.table} ORDER BY {spec.order_by}"
    )
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    usage: dict[str, int] = {}
    if spec.usage_query:
        cursor.execute(spec.usage_query)
        usage = {name: count for name, count in cursor.fetchall() if name}
    for row in rows:
        row["used_in"] = usage.get(row["name"], 0)
        if not spec.has_is_system:
            row["is_system"] = False
    return rows


# ---------------------------------------------------------------------------
# Validation (pure: no database, easy to test)
# ---------------------------------------------------------------------------
def clean_name(name: str | None, existing: list[str]) -> str:
    """Trimmed new name, or ValueError when it is empty, too long or already
    in the list (case and spaces ignored, so 'grocery ' matches 'Grocery')."""
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise ValueError("Type a name first.")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise ValueError(f"Names can be at most {MAX_NAME_LENGTH} characters.")
    taken = {" ".join(item.split()).casefold(): item for item in existing}
    if cleaned.casefold() in taken:
        raise ValueError(
            f"'{taken[cleaned.casefold()]}' is already in the list. "
            "If it is hidden, tick 'Show in forms' instead of adding it again."
        )
    return cleaned


def _clean_extra(column: str, value):
    if column == "statement_parser":
        if value in (None, "", "None"):
            return None
        if value not in STATEMENT_PARSERS:
            raise ValueError(f"Statement parser must be one of {', '.join(STATEMENT_PARSERS)}.")
        return value
    if column in BOOLEAN_COLUMNS:
        return bool(value) if value is not None else False
    if column == "display_name":
        label = " ".join(str(value or "").split())
        if len(label) > MAX_NAME_LENGTH:
            raise ValueError(f"Display names can be at most {MAX_NAME_LENGTH} characters.")
        return label or None
    if column == "fund_type":
        if value in (None, "", "None"):
            return "other"
        if value not in FUND_TYPES:
            raise ValueError(f"Type must be one of {', '.join(FUND_TYPES)}.")
        return value
    if column == "saving_pct":
        return _clean_pct(value)
    if column in ("adjust_order", "display_order"):
        return _clean_optional_order(value, UNIQUE_LABELS.get(column, "Display order"),
                                     minimum=1 if column == "adjust_order" else 0)
    if column == "account_type":
        if value in (None, "", "None"):
            return None
        if value not in ACCOUNT_TYPES:
            raise ValueError(f"Account type must be one of {', '.join(ACCOUNT_TYPES)}.")
        return value
    raise ValueError(f"Column {column} cannot be edited.")


def _blank(value) -> bool:
    return value is None or value == "" or (isinstance(value, float) and value != value)


def _clean_pct(value) -> Decimal:
    """A % of monthly saving: 0 to 100 with 2 decimals (blank = 0)."""
    if _blank(value):
        return Decimal("0.00")
    try:
        pct = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError(f"'{value}' is not a percentage.") from None
    if pct < 0 or pct > 100:
        raise ValueError("A % of monthly saving must be between 0 and 100.")
    return pct


def _clean_optional_order(value, label: str, minimum: int) -> int | None:
    if _blank(value):
        return None
    try:
        number = int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a whole number.") from None
    if Decimal(str(value)) != number:
        raise ValueError(f"{label} must be a whole number.")
    if number < minimum or number > 32000:
        raise ValueError(f"{label} must be between {minimum} and 32000.")
    return number


def check_fund_split(rows: list[dict]) -> None:
    """Saving % rules for the Funds table; ValueError when one is broken.

    * the % of all funds add up to 0 (not set yet) or exactly 100;
    * House and Loans out funds get no % (they are not savings);
    * a fund with a % is visible and has an Adjust order;
    * at most one House and one Loans out fund.
    """
    # The reports follow one house fund (it also receives the monthly home
    # deposit) and one loans fund, so at most one fund of each of these types.
    for one_type, label in (("house", "House"), ("loans", "Loans out")):
        names = [r["name"] for r in rows if _clean_extra("fund_type", r.get("fund_type")) == one_type]
        if len(names) > 1:
            raise ValueError(f"Only one fund can have the type {label} (now: {', '.join(names)}).")
    total = Decimal("0")
    for row in rows:
        pct = _clean_pct(row.get("saving_pct"))
        if not pct:
            continue
        name = row["name"]
        if _clean_extra("fund_type", row.get("fund_type")) in SPENT_INTO_TYPES:
            raise ValueError(f"'{name}' is a House or Loans out fund, so it gets no % of saving.")
        if not row.get("is_active"):
            raise ValueError(f"'{name}' has a % of saving, so it must stay visible. Set it to 0 first.")
        if _clean_optional_order(row.get("adjust_order"), "Adjust order", 1) is None:
            raise ValueError(f"'{name}' has a % of saving, so give it an Adjust order (1, 2, 3 ...).")
        total += pct
    if total and total != PCT_TOTAL:
        raise ValueError(
            f"The % of saving add up to {total}%. Make them add up to exactly 100% "
            "(or set them all to 0)."
        )


def set_saving_pcts(cursor, pcts: dict) -> int:
    """Write the Monthly Saving page's % back to Admin ("Make these % my new
    default"). ``pcts`` = {fund name: %} for every fund in the split; they
    must add up to exactly 100. Returns the number of funds changed."""
    cleaned = {name: _clean_pct(pct) or Decimal("0") for name, pct in pcts.items()}
    total = sum(cleaned.values(), Decimal("0"))
    if total != PCT_TOTAL:
        raise ValueError(f"The % add up to {total}%, not 100%.")
    changed = 0
    for name, pct in cleaned.items():
        cursor.execute(
            "UPDATE fund_categories SET saving_pct = %s WHERE name = %s AND saving_pct <> %s",
            (pct, name, pct),
        )
        changed += cursor.rowcount
    return changed


def _clean_sort_order(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError("Order must be a whole number.") from None
    if number < 0 or number > 100000:
        raise ValueError("Order must be between 0 and 100000.")
    return number


def find_changes(table: str, original: list[dict], edited: list[dict]) -> list[dict]:
    """Compare the table before and after editing and return one dict per
    changed row: {'id', 'name', <changed columns>}. Raises ValueError for a
    value that is not allowed, before anything is written."""
    spec = _spec(table)
    editable = (*EDITABLE_BASE_COLUMNS, *spec.extra_columns)
    before = {row["id"]: row for row in original}
    changes: list[dict] = []
    for row in edited:
        old = before.get(row["id"])
        if old is None:
            raise ValueError("The list changed while you were editing. Reload the page.")
        change: dict = {}
        for column in editable:
            if column not in row:  # not shown in the table (e.g. sort_order)
                continue
            new_value = row.get(column)
            if column == "sort_order":
                new_value = _clean_sort_order(new_value)
            elif column == "is_active":
                new_value = bool(new_value)
            else:
                new_value = _clean_extra(column, new_value)
            if new_value != old.get(column):
                change[column] = new_value
        if change.get("is_active") is False and old.get("is_system"):
            raise ValueError(
                f"'{old['name']}' is written by an import and cannot be hidden."
            )
        if change:
            changes.append({"id": old["id"], "name": old["name"], **change})

    _check_single_flags(spec, edited)
    _check_unique_values(spec, edited)
    if table == "fund_categories":
        check_fund_split(edited)

    still_active = [
        row for row in edited if bool(row.get("is_active"))
        and not before[row["id"]].get("is_system")
    ]
    if before and not still_active:
        raise ValueError(f"Keep at least one item in '{spec.label}' visible.")
    return changes


def _item_word(table: str) -> str:
    return {"fund_categories": "fund", "travel_categories": "category",
            "asset_classes": "asset class"}.get(table, "account")


def _check_single_flags(spec: ListSpec, edited: list[dict]) -> None:
    for flag in spec.single_flags:
        marked = [row for row in edited if row.get(flag)]
        label = FLAG_LABELS.get(flag, flag)
        if len(marked) > 1:
            names = ", ".join(row["name"] for row in marked)
            what = _item_word(spec.table)
            raise ValueError(f"Only one {what} can be the {label} (ticked: {names}).")
        if marked and not marked[0].get("is_active"):
            raise ValueError(
                f"'{marked[0]['name']}' is the {label}, so it must stay visible."
            )
        if flag in spec.required_flags and not marked:
            raise ValueError(f"Tick one account as the {label}.")


def _check_unique_values(spec: ListSpec, edited: list[dict]) -> None:
    for column in spec.unique_values:
        seen: dict = {}
        for row in edited:
            value = _clean_extra(column, row.get(column))
            if value is None:
                continue
            label = UNIQUE_LABELS.get(column, column)
            if value in seen:
                raise ValueError(
                    f"'{seen[value]}' and '{row['name']}' both have {label} {value}. "
                    f"Each {label} number can belong to one item only."
                )
            seen[value] = row["name"]
            if not row.get("is_active"):
                raise ValueError(
                    f"'{row['name']}' has {label} {value}, so it must stay visible. "
                    f"Clear its {label} first."
                )


# ---------------------------------------------------------------------------
# Writing (caller commits)
# ---------------------------------------------------------------------------
def apply_changes(cursor, table: str, changes: list[dict]) -> int:
    """UPDATE each changed row. Returns how many rows were updated."""
    spec = _spec(table)
    allowed = set(EDITABLE_BASE_COLUMNS) | set(spec.extra_columns)
    # Moving a single flag (default spending, house deposit) from one row to
    # another: clear it everywhere first, then set it, so the database's
    # one-row-only index never sees two rows ticked at once.
    # Unique numbers (Adjust order) are cleared first in the same way, so two
    # funds can swap them in one save.
    first = [
        {
            "id": c["id"],
            **{f: False for f in spec.single_flags if c.get(f) is False},
            **{u: None for u in spec.unique_values if u in c},
        }
        for c in changes
    ]
    rest = [
        {
            k: v for k, v in c.items()
            if not (k in spec.single_flags and v is False)
            and not (k in spec.unique_values and v is None)
        }
        for c in changes
    ]
    updated_ids: set[int] = set()
    for change in first + rest:
        columns = [c for c in change if c in allowed]
        if not columns:
            continue
        assignments = ", ".join(f"{column} = %s" for column in columns)
        cursor.execute(
            f"UPDATE {spec.table} SET {assignments} WHERE id = %s",
            [change[column] for column in columns] + [change["id"]],
        )
        if cursor.rowcount:
            updated_ids.add(change["id"])
    return len(updated_ids)


def add_item(cursor, table: str, name: str, sort_order: int = 0,
             extras: dict | None = None) -> None:
    """INSERT a new visible list item (lists are shown A to Z; sort_order is
    kept only for old rows). The name must already be cleaned with
    clean_name(); the UNIQUE constraint still guards against a race. New
    accounts never take a single flag (tick it in the table afterwards)."""
    spec = _spec(table)
    extras = {k: v for k, v in (extras or {}).items() if k not in spec.single_flags}
    values = {"name": name, "sort_order": _clean_sort_order(sort_order), "is_active": True}
    for column in spec.extra_columns:
        values[column] = _clean_extra(
            column, (extras or {}).get(column, spec.defaults.get(column))
        )
    columns = list(values)
    cursor.execute(
        f"INSERT INTO {spec.table} ({', '.join(columns)}) "
        f"VALUES ({', '.join(['%s'] * len(columns))})",
        [values[column] for column in columns],
    )


# ---------------------------------------------------------------------------
# Renaming a fund (caller commits; one transaction)
# ---------------------------------------------------------------------------
# Every column that stores a fund name as text.
FUND_NAME_COLUMNS = (
    ("transactions", "fund_category"),
    ("income", "fund_category"),
    ("expense", "target_fund_category"),
    ("expense", "split_fund_category_1"),
    ("portfolio_holdings", "fund_category"),
)

# Every saved-record column that stores a name from each list. Renaming or
# deleting (with "move records to") updates these columns. Common stores are
# only suggestions for the free-text Items field, so they change no records.
NAME_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "expense_categories": (("expense", "category"), ("merchant_rules", "category"),
                           ("store_group_rules", "category")),
    "travel_categories": (("expense", "traveling_category"),
                          ("store_group_rules", "travel_category")),
    "payment_methods": (("expense", "payment_method"),),
    "fund_categories": FUND_NAME_COLUMNS,
    "accounts": (
        ("transactions", "account_name"),
        ("transactions", "transfer_to_account"),
        ("income", "deposit_account"),
        ("portfolio_holdings", "account_name"),
    ),
    "income_sources": (("income", "source"),),
    "income_payers": (("income", "payer"),),
    # fund_asset_targets is a setting, not a record: it follows a rename by
    # ON UPDATE CASCADE and is deleted with its asset class or fund.
    "asset_classes": (("portfolio_holdings", "asset_class"),),
    "common_stores": (),
}


def locked_reason(table: str, row: dict) -> str | None:
    """Why this item cannot be renamed or deleted, or None."""
    _spec(table)
    if row.get("is_system"):
        return f"'{row['name']}' comes from the house-expense import."
    if row["name"] in CODE_USED_NAMES.get(table, ()):
        return f"'{row['name']}' is used by the app's own code."
    return None


def delete_blocker(table: str, row: dict) -> str | None:
    """Why this item cannot be deleted (it may still be renamed), or None."""
    reason = locked_reason(table, row)
    if reason:
        return reason
    for flag in _spec(table).single_flags:
        if row.get(flag):
            what = _item_word(table)
            return (f"'{row['name']}' is the {FLAG_LABELS[flag]}. "
                    f"Tick another {what} for it first.")
    if table == "fund_categories" and row.get("saving_pct"):
        return (f"'{row['name']}' gets {row['saving_pct']}% of monthly saving. "
                "Give its % to other funds first.")
    return None


def _allow_linked_edits(cursor, table: str) -> None:
    """Linked transactions are guarded against direct edits (they follow their
    expense or income). A rename or move changes the same name everywhere at
    once, so it may touch them; the setting only lasts for this transaction."""
    if table == "income_sources" or any(
        record_table == "transactions" for record_table, _ in NAME_COLUMNS[table]
    ):
        cursor.execute("SELECT set_config('app.linked_edit', 'on', true)")


def _refresh_income_deposit_notes(cursor, source: str) -> None:
    """A one-time income's linked Deposit is named after its source when it
    has no notes ('income deposit – <source>'): follow the new name."""
    cursor.execute(
        "UPDATE transactions t SET source_notes = income_deposit_notes(i.notes, i.source) "
        "FROM income i WHERE t.income_id = i.id AND i.source = %s "
        "AND t.source_notes IS DISTINCT FROM income_deposit_notes(i.notes, i.source)",
        [source],
    )


def _update_records(cursor, table: str, old_name: str, new_name: str) -> dict[str, int]:
    """Point every saved record that uses old_name at new_name (an item that
    is already in the list: used when deleting with "move records to").

    The income sync trigger is paused for the income UPDATE: this is a pure
    text change, and the trigger would otherwise rewrite the linked deposit
    transactions (date, amount, note) from the income rows.
    """
    counts: dict[str, int] = {}
    _allow_linked_edits(cursor, table)
    for record_table, column in NAME_COLUMNS[table]:
        if record_table == "income":
            cursor.execute("ALTER TABLE income DISABLE TRIGGER income_transaction_sync_trigger")
        cursor.execute(
            f"UPDATE {record_table} SET {column} = %s WHERE {column} = %s",
            [new_name, old_name],
        )
        counts[f"{record_table}.{column}"] = cursor.rowcount
        if record_table == "income":
            cursor.execute("ALTER TABLE income ENABLE TRIGGER income_transaction_sync_trigger")
    if table == "income_sources":
        _refresh_income_deposit_notes(cursor, new_name)
    return counts


def count_records(cursor, table: str, name: str) -> int:
    """How many saved records (all columns of NAME_COLUMNS) use this name."""
    total = 0
    for record_table, column in NAME_COLUMNS[_spec(table).table]:
        cursor.execute(f"SELECT count(*) FROM {record_table} WHERE {column} = %s", [name])
        total += cursor.fetchone()[0]
    return total


def rename_item(cursor, table: str, row: dict, new_name: str) -> dict[str, int]:
    """Rename a list item and every saved record that uses it, in the caller's
    transaction. new_name must already be cleaned (clean_name). Returns how
    many rows changed per table.column."""
    spec = _spec(table)
    reason = locked_reason(table, row)
    if reason:
        raise ValueError(f"{reason} It cannot be renamed.")
    # Every record column is a foreign key ON UPDATE CASCADE (migration
    # 20261214120000), so renaming the list item renames the records in the
    # same statement. Count them first, and get the guards out of the way
    # before the cascade runs (see _update_records).
    columns = NAME_COLUMNS[spec.table]
    counts: dict[str, int] = {}
    for record_table, column in columns:
        cursor.execute(
            f"SELECT count(*) FROM {record_table} WHERE {column} = %s", [row["name"]]
        )
        found = cursor.fetchone()
        counts[f"{record_table}.{column}"] = found[0] if found else 0
    _allow_linked_edits(cursor, spec.table)
    touches_income = any(record_table == "income" for record_table, _ in columns)
    if touches_income:
        cursor.execute("ALTER TABLE income DISABLE TRIGGER income_transaction_sync_trigger")
    cursor.execute(
        f"UPDATE {spec.table} SET name = %s WHERE id = %s AND name = %s",
        [new_name, row["id"], row["name"]],
    )
    if cursor.rowcount != 1:
        raise ValueError("The list changed while you were editing. Reload the page.")
    if touches_income:
        cursor.execute("ALTER TABLE income ENABLE TRIGGER income_transaction_sync_trigger")
    if spec.table == "income_sources":
        _refresh_income_deposit_notes(cursor, new_name)
    return counts


def rename_fund(cursor, fund_id: int, old_name: str, new_name: str) -> dict[str, int]:
    """Rename a fund and every saved record that uses it."""
    return rename_item(cursor, "fund_categories", {"id": fund_id, "name": old_name}, new_name)


def transfers_between(cursor, account_a: str, account_b: str) -> list[tuple[int, int]]:
    """Account transfers between two accounts, as (Transfer Out id, Transfer In
    id) pairs. The In side is found by transfer_group_id, or for older rows
    without one by the same date, fund and amount on the other account.
    Raises ValueError if a Transfer Out has no partner (deleting half a pair
    would change a balance)."""
    cursor.execute(
        "SELECT transaction_id, account_name, transfer_to_account, date, fund_category, "
        "amount, transfer_group_id FROM transactions "
        "WHERE transaction_type = 'Transfer Out' AND ((account_name = %s AND "
        "transfer_to_account = %s) OR (account_name = %s AND transfer_to_account = %s)) "
        "ORDER BY transaction_id",
        [account_a, account_b, account_b, account_a],
    )
    outs = cursor.fetchall()
    pairs: list[tuple[int, int]] = []
    used: set[int] = set()
    for out_id, _, to_account, day, fund, amount, group in outs:
        cursor.execute(
            "SELECT transaction_id FROM transactions "
            "WHERE transaction_type = 'Transfer In' AND account_name = %s "
            "AND ((%s::uuid IS NOT NULL AND transfer_group_id = %s::uuid) OR "
            "(%s::uuid IS NULL AND date = %s AND fund_category IS NOT DISTINCT FROM %s "
            "AND amount = -(%s::numeric))) "
            "ORDER BY transaction_id",
            [to_account, group, group, group, day, fund, amount],
        )
        partner = next((r[0] for r in cursor.fetchall() if r[0] not in used), None)
        if partner is None:
            raise ValueError(
                f"Transfer row {out_id} ({day}) has no matching Transfer In on "
                f"'{to_account}'. Fix it in Admin > Transactions first."
            )
        used.add(partner)
        pairs.append((out_id, partner))
    return pairs


def delete_transfers(cursor, account_a: str, account_b: str,
                     pairs: list[tuple[int, int]]) -> int:
    """Delete account-transfer pairs between two accounts, in the caller's
    transaction. Each pair is -x and +x in one fund, so the two accounts'
    balance per fund together does not change; this is checked, and a
    difference raises ValueError (the caller's transaction rolls back)."""
    if not pairs:
        return 0
    balance_sql = (
        "SELECT fund_category, sum(amount) FROM transactions "
        "WHERE account_name IN (%s, %s) GROUP BY fund_category"
    )
    cursor.execute(balance_sql, [account_a, account_b])
    before = {fund: total for fund, total in cursor.fetchall()}
    ids = [i for pair in pairs for i in pair]
    cursor.execute("DELETE FROM transactions WHERE transaction_id = ANY(%s)", [ids])
    deleted = cursor.rowcount
    cursor.execute(balance_sql, [account_a, account_b])
    after = {fund: total for fund, total in cursor.fetchall()}
    funds = set(before) | set(after)
    if any((before.get(f) or 0) != (after.get(f) or 0) for f in funds):
        raise ValueError("Deleting these transfers would change a fund balance. "
                         "Nothing was deleted.")
    return deleted


def delete_item(cursor, table: str, row: dict, move_to: str | None = None,
                drop_transfers_between: bool = False) -> dict[str, int]:
    """Delete a list item, in the caller's transaction.

    Records that use it must first move to another item (move_to): an item
    still used by saved records is never deleted, so no record is left with a
    name that is not in the list. Returns how many rows moved per table.column.

    For an account, transfers between it and move_to would become transfers
    to itself; with drop_transfers_between they are deleted first (they only
    moved money between the two accounts, so no fund balance changes).
    """
    spec = _spec(table)
    reason = delete_blocker(table, row)
    if reason:
        raise ValueError(f"{reason} It cannot be deleted.")
    counts: dict[str, int] = {}
    used = count_records(cursor, table, row["name"])
    if used and not move_to:
        raise ValueError(
            f"'{row['name']}' is used by {used} saved record(s). "
            "Pick where to move them, or hide it instead."
        )
    if used:
        if move_to == row["name"]:
            raise ValueError("Pick a different item to move the records to.")
        cursor.execute(f"SELECT 1 FROM {spec.table} WHERE name = %s", [move_to])
        if cursor.fetchone() is None:
            raise ValueError(f"'{move_to}' is not in the list.")
        if spec.table == "accounts":
            pairs = transfers_between(cursor, row["name"], move_to)
            if pairs and not drop_transfers_between:
                raise ValueError(
                    f"{len(pairs)} account transfer(s) go between '{row['name']}' and "
                    f"'{move_to}'. Moving them would make an account transfer to itself: "
                    "tick 'Also delete these transfers' to remove them first."
                )
            if pairs:
                counts["transactions deleted (transfers between the two)"] = \
                    delete_transfers(cursor, row["name"], move_to, pairs)
        counts.update(_update_records(cursor, spec.table, row["name"], move_to))
    chart_key = None
    if spec.table == "expense_categories" and move_to:
        cursor.execute("SELECT chart_key FROM expense_categories WHERE id = %s", [row["id"]])
        found = cursor.fetchone()
        chart_key = found[0] if found else None
    cursor.execute(
        f"DELETE FROM {spec.table} WHERE id = %s AND name = %s", [row["id"], row["name"]]
    )
    if cursor.rowcount != 1:
        raise ValueError("The list changed while you were editing. Reload the page.")
    if chart_key:
        # The charts follow the records: the target takes over the chart key
        # unless it already has one.
        cursor.execute(
            "UPDATE expense_categories SET chart_key = %s WHERE name = %s AND chart_key IS NULL",
            [chart_key, move_to],
        )
    return counts


# ---------------------------------------------------------------------------
# Store -> category rules for PDF upload (merchant_rules, rule_type 'category')
# ---------------------------------------------------------------------------
MAX_KEYWORD_LENGTH = 100


def fetch_category_rules(cursor) -> list[dict]:
    """Every store -> category rule (hidden ones too), in matching order."""
    cursor.execute(
        "SELECT id, keyword, category, sort_order, is_active FROM merchant_rules "
        "WHERE rule_type = 'category' ORDER BY keyword"
    )
    columns = ["id", "keyword", "category", "sort_order", "is_active"]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def clean_keyword(keyword: str | None, existing: list[str]) -> str:
    """Upper-case keyword as it appears on statements (matching ignores case),
    or ValueError when it is empty, too long or already a rule."""
    cleaned = " ".join((keyword or "").split()).upper()
    if not cleaned:
        raise ValueError("Type the store keyword first, as it appears on the statement.")
    if len(cleaned) > MAX_KEYWORD_LENGTH:
        raise ValueError(f"Keywords can be at most {MAX_KEYWORD_LENGTH} characters.")
    if cleaned in {item.upper() for item in existing}:
        raise ValueError(f"There is already a rule for '{cleaned}'. Edit it in the table.")
    return cleaned


def _clean_rule_category(value, categories: list[str]) -> str:
    if value not in categories:
        raise ValueError(f"'{value}' is not an expense category.")
    return value


def find_rule_changes(original: list[dict], edited: list[dict], categories: list[str]) -> list[dict]:
    """Changed rules: {'id', 'keyword', <changed columns>}. Keywords themselves
    are not edited here (hide a rule and add a new one instead)."""
    before = {row["id"]: row for row in original}
    changes: list[dict] = []
    for row in edited:
        old = before.get(row["id"])
        if old is None:
            raise ValueError("The rules changed while you were editing. Reload the page.")
        new = {
            "category": _clean_rule_category(row.get("category"), categories),
            "is_active": bool(row.get("is_active")),
        }
        if "sort_order" in row:
            new["sort_order"] = _clean_sort_order(row.get("sort_order"))
        change = {k: v for k, v in new.items() if v != old.get(k)}
        if change:
            changes.append({"id": old["id"], "keyword": old["keyword"], **change})
    return changes


def apply_rule_changes(cursor, changes: list[dict]) -> int:
    for change in changes:
        columns = [c for c in ("category", "sort_order", "is_active") if c in change]
        assignments = ", ".join(f"{column} = %s" for column in columns)
        cursor.execute(
            f"UPDATE merchant_rules SET {assignments} WHERE id = %s AND rule_type = 'category'",
            [change[column] for column in columns] + [change["id"]],
        )
    return len(changes)


def add_category_rule(cursor, keyword: str, category: str, categories: list[str],
                      sort_order: int = 0) -> None:
    """INSERT a rule; keyword must already be cleaned with clean_keyword()."""
    cursor.execute(
        "INSERT INTO merchant_rules (rule_type, keyword, category, sort_order) "
        "VALUES ('category', %s, %s, %s)",
        [keyword, _clean_rule_category(category, categories), _clean_sort_order(sort_order)],
    )


def delete_category_rule(cursor, rule_id: int) -> None:
    """Delete one store -> category rule. Saved expenses are not touched."""
    cursor.execute(
        "DELETE FROM merchant_rules WHERE id = %s AND rule_type = 'category'", [int(rule_id)]
    )
    if cursor.rowcount != 1:
        raise ValueError("The rule changed while you were editing. Reload the page.")


# ---------------------------------------------------------------------------
# Income payers: fixing old income rows (Admin > Income payers)
# ---------------------------------------------------------------------------
def income_source_usage(cursor) -> list[dict]:
    """Every (source, payer) pair used by income rows, with row count and
    total, most rows first. Payer None = not set yet."""
    cursor.execute(
        "SELECT source, payer, count(*), COALESCE(sum(amount), 0), min(date), max(date) "
        "FROM income GROUP BY source, payer "
        "ORDER BY lower(source), count(*) DESC, lower(coalesce(payer, ''))"
    )
    columns = ["source", "payer", "rows", "total", "first", "last"]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _must_be_in_list(cursor, table: str, name: str, what: str) -> None:
    cursor.execute(f"SELECT 1 FROM {_spec(table).table} WHERE name = %s", [name])
    if cursor.fetchone() is None:
        raise ValueError(f"'{name}' is not in the {what} list. Add it in Admin first.")


def map_income_rows(cursor, old_source: str, old_payer: str | None,
                    new_source: str, new_payer: str | None) -> int:
    """Give every income row with this source and payer (None = not set) the
    new source and payer, in the caller's transaction. Returns rows changed.

    A plain UPDATE: the income trigger keeps each linked deposit in step (its
    notes follow the source). Amount, date and month are unchanged, so no
    monthly saving moves.
    """
    if not new_source:
        raise ValueError("Pick the source these rows should have.")
    _must_be_in_list(cursor, "income_sources", new_source, "income source")
    if new_payer:
        _must_be_in_list(cursor, "income_payers", new_payer, "income payer")
    if new_source == old_source and new_payer == old_payer:
        raise ValueError("That is already their source and payer.")
    cursor.execute(
        "UPDATE income SET source = %s, payer = %s "
        "WHERE source = %s AND payer IS NOT DISTINCT FROM %s",
        [new_source, new_payer, old_source, old_payer],
    )
    return cursor.rowcount


def set_income_payer(cursor, income_ids: list[int], payer: str | None) -> int:
    """Set the payer of these income rows (None = clear it). Returns rows changed."""
    ids = sorted({int(i) for i in income_ids})
    if not ids:
        raise ValueError("No income rows to change.")
    if payer:
        _must_be_in_list(cursor, "income_payers", payer, "income payer")
    cursor.execute(
        "UPDATE income SET payer = %s WHERE id = ANY(%s) AND payer IS DISTINCT FROM %s",
        [payer, ids, payer],
    )
    return cursor.rowcount


# ---------------------------------------------------------------------------
# Card store groups (Admin > Card store groups; dbt applies them later)
# ---------------------------------------------------------------------------
RULE_KINDS = {
    "keyword": "Store keyword",
    "category": "Expense category",
    "travel_category": "Travel category",
}
MAX_GROUP_NAME = 100
NO_GROUP = "Everything else"
# Expenses the card groups look at: every expense except house Sheet rows.
STORE_GROUP_EXPENSES = "e.house_category IS NULL"


def fetch_store_groups(cursor) -> list[dict]:
    """Groups in priority order, with their number of rules."""
    cursor.execute(
        "SELECT g.id, g.name, g.priority, g.is_active, count(r.id) "
        "FROM store_groups g LEFT JOIN store_group_rules r ON r.group_id = g.id "
        "GROUP BY g.id ORDER BY g.priority, g.id"
    )
    columns = ["id", "name", "priority", "is_active", "rules"]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def fetch_store_group_rules(cursor) -> list[dict]:
    """Every rule with its group, in matching order (group priority first)."""
    cursor.execute(
        "SELECT r.id, g.name, g.priority, "
        "CASE WHEN r.keyword IS NOT NULL THEN 'keyword' "
        "WHEN r.category IS NOT NULL THEN 'category' ELSE 'travel_category' END, "
        "coalesce(r.keyword, r.category, r.travel_category), r.is_active "
        "FROM store_group_rules r JOIN store_groups g ON g.id = r.group_id "
        "ORDER BY g.priority, (r.keyword IS NULL), lower(coalesce(r.keyword, r.category, "
        "r.travel_category))"
    )
    columns = ["id", "group", "priority", "kind", "value", "is_active"]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def clean_group_name(name: str | None, existing: list[str]) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise ValueError("Type a group name first.")
    if len(cleaned) > MAX_GROUP_NAME:
        raise ValueError(f"Group names can be at most {MAX_GROUP_NAME} characters.")
    if cleaned.casefold() == NO_GROUP.casefold():
        raise ValueError(f"'{NO_GROUP}' is what expenses with no group show as. Pick another name.")
    if cleaned.casefold() in {e.casefold() for e in existing}:
        raise ValueError(f"'{cleaned}' is already a group.")
    return cleaned


def _clean_priority(value) -> int:
    try:
        number = int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        raise ValueError("Priority must be a whole number (1 = checked first).") from None
    if Decimal(str(value)) != number or number < 1 or number > 1000:
        raise ValueError("Priority must be a whole number from 1 to 1000.")
    return number


def find_group_changes(original: list[dict], edited: list[dict]) -> list[dict]:
    """Changed groups (priority, is_active). Priorities must stay unique."""
    before = {row["id"]: row for row in original}
    seen: dict[int, str] = {}
    changes = []
    for row in edited:
        old = before.get(row["id"])
        if old is None:
            raise ValueError("The groups changed while you were editing. Reload the page.")
        priority = _clean_priority(row.get("priority"))
        if priority in seen:
            raise ValueError(f"'{seen[priority]}' and '{old['name']}' both have priority "
                             f"{priority}. Each group needs its own number.")
        seen[priority] = old["name"]
        change = {k: v for k, v in (("priority", priority),
                                    ("is_active", bool(row.get("is_active"))))
                  if v != old.get(k)}
        if change:
            changes.append({"id": old["id"], "name": old["name"], **change})
    return changes


def apply_group_changes(cursor, changes: list[dict]) -> int:
    """Two steps so two groups can swap priorities in one save (the column is
    UNIQUE): first move changed ones out of the way, then set them."""
    for change in changes:
        if "priority" in change:
            cursor.execute("UPDATE store_groups SET priority = -id WHERE id = %s",
                           [change["id"]])
    for change in changes:
        columns = [c for c in ("priority", "is_active") if c in change]
        cursor.execute(
            f"UPDATE store_groups SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s",
            [change[c] for c in columns] + [change["id"]],
        )
    return len(changes)


def add_store_group(cursor, name: str, priority) -> None:
    """name must already be cleaned with clean_group_name()."""
    cursor.execute("INSERT INTO store_groups (name, priority) VALUES (%s, %s)",
                   [name, _clean_priority(priority)])


def rename_store_group(cursor, group_id: int, new_name: str) -> None:
    cursor.execute("UPDATE store_groups SET name = %s WHERE id = %s", [new_name, int(group_id)])
    if cursor.rowcount != 1:
        raise ValueError("The group changed while you were editing. Reload the page.")


def delete_store_group(cursor, group_id: int) -> None:
    """Delete a group and its rules. Saved expenses never change."""
    cursor.execute("DELETE FROM store_groups WHERE id = %s", [int(group_id)])
    if cursor.rowcount != 1:
        raise ValueError("The group changed while you were editing. Reload the page.")


def clean_rule_value(kind: str, value: str | None, allowed: list[str] | None = None) -> str:
    """A keyword is kept as typed (trimmed, lower case); a category must be in
    its list."""
    if kind not in RULE_KINDS:
        raise ValueError(f"Unknown rule type: {kind}")
    if kind == "keyword":
        cleaned = " ".join((value or "").split()).lower()
        if not cleaned:
            raise ValueError("Type the store keyword first (part of the store name).")
        if len(cleaned) > MAX_KEYWORD_LENGTH:
            raise ValueError(f"Keywords can be at most {MAX_KEYWORD_LENGTH} characters.")
        if not store_key(cleaned):
            raise ValueError("The keyword needs at least one letter or digit.")
        return cleaned
    if not value or (allowed is not None and value not in allowed):
        raise ValueError(f"Pick a {RULE_KINDS[kind].lower()} from the list.")
    return value


def add_store_group_rule(cursor, group_id: int, kind: str, value: str) -> None:
    """value must already be cleaned with clean_rule_value()."""
    cursor.execute(
        f"INSERT INTO store_group_rules (group_id, {kind}) VALUES (%s, %s)",
        [int(group_id), value],
    )


def find_rule_activity_changes(original: list[dict], edited: list[dict]) -> list[dict]:
    before = {row["id"]: row for row in original}
    return [{"id": row["id"], "is_active": bool(row.get("is_active"))}
            for row in edited
            if row["id"] in before and bool(row.get("is_active")) != before[row["id"]]["is_active"]]


def apply_rule_activity(cursor, changes: list[dict]) -> int:
    for change in changes:
        cursor.execute("UPDATE store_group_rules SET is_active = %s WHERE id = %s",
                       [change["is_active"], change["id"]])
    return len(changes)


def delete_store_group_rule(cursor, rule_id: int) -> None:
    cursor.execute("DELETE FROM store_group_rules WHERE id = %s", [int(rule_id)])
    if cursor.rowcount != 1:
        raise ValueError("The rule changed while you were editing. Reload the page.")


def store_key(text: str | None) -> str:
    """Python twin of the database's store_key(): lower case, no spaces,
    apostrophes or hyphens (used to check a keyword before saving)."""
    return "".join(ch for ch in (text or "").lower()
                   if not ch.isspace() and ch not in "'’-")


def match_store_group(cursor, items: str, category: str | None,
                      travel_category: str | None) -> tuple[str, str | None]:
    """(group, rule) for one store, from the database's store_group_match()."""
    cursor.execute("SELECT group_name, rule_text FROM store_group_match(%s, %s, %s)",
                   [items, category, travel_category])
    row = cursor.fetchone()
    return (row[0], row[1]) if row else (NO_GROUP, None)


def store_group_preview(cursor, year: int | None) -> list[dict]:
    """Each group's expenses in a year (None = all years): count and total,
    regular vs travel, the same way dbt will apply the rules."""
    cursor.execute(
        "SELECT coalesce(m.group_name, %s), "
        "count(*), "
        "coalesce(sum(e.amount) FILTER (WHERE e.category <> 'Traveling'), 0), "
        "coalesce(sum(e.amount) FILTER (WHERE e.category = 'Traveling'), 0), "
        "coalesce(sum(e.amount), 0), min(g.priority) "
        "FROM expense e "
        "LEFT JOIN LATERAL store_group_match(e.items, e.category, e.traveling_category) m ON TRUE "
        "LEFT JOIN store_groups g ON g.name = m.group_name "
        f"WHERE {STORE_GROUP_EXPENSES} "
        "AND (%s::int IS NULL OR EXTRACT(YEAR FROM e.date) = %s::int) "
        "GROUP BY 1 ORDER BY min(g.priority) NULLS LAST",
        [NO_GROUP, year, year],
    )
    columns = ["group", "expenses", "regular", "travel", "total"]
    return [dict(zip(columns, row[:5])) for row in cursor.fetchall()]


def unmatched_stores(cursor, year: int | None, limit: int = 30) -> list[dict]:
    """Stores with no group, biggest total first: candidates for a keyword."""
    cursor.execute(
        "SELECT e.items, e.category, count(*), sum(e.amount) "
        "FROM expense e "
        "LEFT JOIN LATERAL store_group_match(e.items, e.category, e.traveling_category) m ON TRUE "
        f"WHERE {STORE_GROUP_EXPENSES} AND m.group_name IS NULL "
        "AND (%s::int IS NULL OR EXTRACT(YEAR FROM e.date) = %s::int) "
        "GROUP BY 1, 2 ORDER BY sum(e.amount) DESC LIMIT %s",
        [year, year, int(limit)],
    )
    columns = ["store", "category", "expenses", "total"]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
