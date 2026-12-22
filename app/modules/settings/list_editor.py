"""Admin page, "Categories & accounts" tab: edit the lists the forms use.

One section per list (expense categories, travel categories, payment methods,
funds, accounts, income sources, stores). For each list the owner can:
  - show or hide an item and edit its extra columns (lists are A to Z);
  - add a new item;
  - rename an item: saved records that use it get the new name too;
  - delete an item: records that use it move to another item first.
"""
from __future__ import annotations

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend import settings_backend as sb
from utils.connection import get_db_connection
from utils.constants import ACCOUNT_TYPES, STATEMENT_PARSERS
from utils.funds import FUND_TYPES, NOT_INVESTED_TYPES, PICKERS, TYPE_LABELS
from utils.reference_data import clear_reference_cache

NO_PARSER = "None"
NO_TYPE = "—"
LABEL_TO_TYPE = {label: key for key, label in TYPE_LABELS.items()}

HELP = {
    "expense_categories": (
        "Categories offered in the expense forms. Reports group them as housing "
        "(the monthly house transfer) and non-housing; each category keeps its own bar."
    ),
    "travel_categories": (
        "Categories offered for travel expenses, named by **where you paid**, not what "
        "you bought (card rewards go by store type): wine from a grocery store = "
        "Groceries, at a bar = Dining. Pickers show them A to Z with Others and "
        "(none) last. Renaming a category renames it on every saved expense too."
    ),
    "fund_categories": (
        "Funds you save into and withdraw from. **Type** tells the reports what a "
        "fund is for (many funds can share a type), so you can add or rename funds "
        "without a code change. **% of saving** splits each month's saving on "
        "Monthly Saving (all funds together: 100%). **Adjust order** 1, 2, 3 ...: "
        "fund #1 takes the leftover cent and later edits of a saved month; a short "
        "month cuts funds in this order. **Display order** sets where a fund shows "
        "in tables and lists. Tick one **Trip fund** (default for Traveling "
        "expenses) and one **Short-month cover** fund (pays a month that spent more "
        "than it earned). The monthly home deposit goes to the **House**-type fund. "
        "**Investment fund**: the fund is on Investment Portfolio (its cash in "
        "'Cash on Portfolio' accounts + an Investment Strategy); House and Loans out "
        "start unticked."
    ),
    "income_sources": (
        "Sources offered on **Earning Input**. Tick **Investment** for investment "
        "returns (interest, dividends, capital gains): one-time income from these "
        "sources shows as *Investment* on Home, the rest as *Other money*. "
        "Renaming a source renames it on every saved income too."
    ),
    "income_payers": (
        "Who paid you, only for **Salary** and **Side income** (an employer, a client, "
        "a platform). **Source** says what kind of money it is, **Payer** who paid it. "
        "Leave the payer (not set) on every other income. Renaming a payer renames "
        "it on every saved income too."
    ),
    "asset_classes": (
        "Buckets for the target allocation (Global ETF, Bond ETF, cash ...). Each "
        "holding gets one in ⚙️ Manage Holdings, and each fund a target % per class "
        "in the table below. **Order** sets the order of the columns and charts. "
        "Renaming a class renames it on every holding and target too; hide one you "
        "no longer use. Tick **Account cash** on the class for the automatic CASH "
        "rows (investment funds' money in 'Cash on Portfolio' accounts)."
    ),
    "common_stores": (
        "Stores offered in the **Items** drop-down of the expense form, so you "
        "don't type them each time. **Used in records** counts expenses with "
        "exactly this item name."
    ),
    "accounts": (
        "Your bank and investment accounts. **Label in summary** is the name shown "
        "on Current Saving Status (blank = the account name). **Default spending** "
        "pays fund-covered expenses and receives income; exactly one account has it. "
        "**Cash on Portfolio**: each investment fund's balance in this account (e.g. "
        "chequing) shows as a CASH row on Investment Portfolio, live, nothing to type."
    ),
    "payment_methods": (
        "Cards and other ways you pay. **Statement parser** tells PDF upload "
        "which bank format the card's statements use (leave None for cash, eTransfer, ...)."
    ),
}


def run_in_transaction(work):
    """Open a connection, run work(cursor) in one transaction, commit."""
    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Database connection failed.")
    try:
        with conn.cursor() as cursor:
            result = work(cursor)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _load(table: str) -> list[dict]:
    return run_in_transaction(lambda cursor: sb.fetch_list(cursor, table))


def _column_config(table: str, rows: list[dict]) -> dict:
    config = {
        "name": st.column_config.TextColumn("Name", disabled=True),
        "is_active": st.column_config.CheckboxColumn(
            "Show in forms", help="Untick to hide an item you no longer use."
        ),
        "used_in": st.column_config.NumberColumn(
            "Used in records", disabled=True,
            help="How many saved records use this name.",
        ),
    }
    if sb.spec_for(table).show_sort_order:
        config["sort_order"] = st.column_config.NumberColumn(
            "Order", min_value=0, step=1, format="%d",
            help="Where the item shows in pickers and on the page (smallest first).",
        )
    if table == "expense_categories":
        config["is_system"] = st.column_config.CheckboxColumn(
            "Import only", disabled=True,
            help="Written by an import (not offered in the forms); cannot be hidden.",
        )
    if table == "accounts":
        config["display_name"] = st.column_config.TextColumn("Label in summary")
        config["account_type"] = st.column_config.SelectboxColumn(
            "Type", options=[*ACCOUNT_TYPES, NO_TYPE], required=True,
        )
        config["show_in_summary"] = st.column_config.CheckboxColumn(
            "In summary", help="Show this account on Current Saving Status.",
        )
        config["is_default_spending"] = st.column_config.CheckboxColumn(
            "Default spending",
            help="Pays fund-covered expenses and receives income. Exactly one account.",
        )
        config["portfolio_cash"] = st.column_config.CheckboxColumn(
            "Cash on Portfolio",
            help="Each investment fund's balance in this account (e.g. chequing) shows "
                 "as a CASH row on Investment Portfolio, live from Current Saving.",
        )
    if table == "fund_categories":
        config["fund_type"] = st.column_config.SelectboxColumn(
            "Type", options=[TYPE_LABELS[t] for t in FUND_TYPES], required=True,
            help="What the fund is for. The reports use the type, never the name.",
        )
        config["saving_pct"] = st.column_config.NumberColumn(
            "% of saving", min_value=0.0, max_value=100.0, step=0.01, format="%.2f",
            help="Share of each month's saving (Monthly Saving). All funds together: 100.",
        )
        config["adjust_order"] = st.column_config.NumberColumn(
            "Adjust order", min_value=1, step=1, format="%d",
            help="1 = takes the leftover cent and later edits; short months cut 1 first.",
        )
        config["display_order"] = st.column_config.NumberColumn(
            "Display order", min_value=0, step=1, format="%d",
            help="Where the fund shows in tables and lists (smallest first).",
        )
        help_text = {
            "is_trip_fund": "Default fund for Traveling expenses. One fund.",
            "is_cover_fund": "Pays a short month (Emergency adjustment). One fund.",
        }
        short = {"is_trip_fund": "Trip fund", "is_cover_fund": "Short-month cover"}
        for flag in PICKERS:
            config[flag] = st.column_config.CheckboxColumn(short[flag], help=help_text[flag])
        config["is_investment_fund"] = st.column_config.CheckboxColumn(
            "Investment fund",
            help="On Investment Portfolio: its cash in 'Cash on Portfolio' accounts shows "
                 "as a CASH row, and it has an Investment Strategy. Untick for House, "
                 "Loans out and other money you don't invest.",
        )
    if table == "asset_classes":
        config["portfolio_cash"] = st.column_config.CheckboxColumn(
            "Account cash",
            help="The class of the automatic CASH rows (funds' money in 'Cash on "
                 "Portfolio' accounts, e.g. chequing). One class.",
        )
    if table == "income_sources":
        config["is_investment"] = st.column_config.CheckboxColumn(
            "Investment",
            help="An investment return. One-time income from it shows as Investment on Home.",
        )
    if table == "payment_methods":
        config["statement_parser"] = st.column_config.SelectboxColumn(
            "Statement parser", options=[*STATEMENT_PARSERS, NO_PARSER], required=True,
        )
    return config


def _to_frame(table: str, rows: list[dict]) -> pd.DataFrame:
    spec = sb.spec_for(table)
    sort = ["sort_order"] if spec.show_sort_order else []
    columns = ["id", "name", *sort, "is_active", *spec.extra_columns, "used_in"]
    if spec.has_is_system:
        columns.append("is_system")
    frame = pd.DataFrame(rows, columns=columns)
    if "statement_parser" in frame:
        frame["statement_parser"] = frame["statement_parser"].fillna(NO_PARSER)
    if "account_type" in frame:
        frame["account_type"] = frame["account_type"].fillna(NO_TYPE)
    if "fund_type" in frame:
        frame["fund_type"] = frame["fund_type"].map(lambda t: TYPE_LABELS.get(t or "other"))
    if "saving_pct" in frame:
        frame["saving_pct"] = frame["saving_pct"].astype(float)
    for column in ("adjust_order", "display_order"):
        if column in frame:
            frame[column] = frame[column].astype("Int64")
    if "display_name" in frame:
        frame["display_name"] = frame["display_name"].fillna("")
    return frame.set_index("id")


def _from_frame(frame: pd.DataFrame) -> list[dict]:
    rows = frame.reset_index().to_dict("records")
    for row in rows:
        if row.get("statement_parser") == NO_PARSER:
            row["statement_parser"] = None
        if row.get("account_type") == NO_TYPE:
            row["account_type"] = None
        if "fund_type" in row:
            row["fund_type"] = LABEL_TO_TYPE.get(row["fund_type"], row["fund_type"])
        for column in ("adjust_order", "display_order"):
            if column in row and pd.isna(row[column]):
                row[column] = None
        if row.get("sort_order") is not None and not pd.isna(row["sort_order"]):
            row["sort_order"] = int(row["sort_order"])
    return rows


def _edit_existing(table: str, rows: list[dict]) -> list[dict]:
    """Show the table; returns what it holds right now (as the owner is
    typing), before any Save."""
    edited = st.data_editor(
        _to_frame(table, rows),
        column_config=_column_config(table, rows),
        hide_index=True,
        num_rows="fixed",
        use_container_width=True,
        # Tall enough to show every row without an inner scroll bar.
        height=min(36 * (len(rows) + 1) + 3, 1200),
        key=f"settings_editor_{table}",
    )
    edited_rows = _from_frame(edited)
    if st.button("💾 Save changes", key=f"settings_save_{table}"):
        st.session_state.pop(f"settings_flash_{table}", None)
        try:
            changes = sb.find_changes(table, rows, edited_rows)
        except ValueError as error:
            st.error(str(error))
            return edited_rows
        if not changes:
            st.info("No changes to save.")
            return edited_rows
        try:
            updated = run_in_transaction(lambda cursor: sb.apply_changes(cursor, table, changes))
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing was saved: {error}")
            return edited_rows
        clear_reference_cache()
        st.session_state[f"settings_flash_{table}"] = f"Saved {updated} change(s)."
        st.rerun()
    return edited_rows


def _add_new(table: str, rows: list[dict]) -> None:
    spec = sb.spec_for(table)
    with st.form(f"settings_add_{table}", clear_on_submit=True):
        st.markdown(f"**Add to {spec.label.lower()}**")
        cols = st.columns([3, 2])
        name = cols[0].text_input("Name", key=f"settings_new_name_{table}")
        extras: dict = {}
        if table == "accounts":
            account_type = cols[1].selectbox(
                "Type", [*ACCOUNT_TYPES, NO_TYPE], index=len(ACCOUNT_TYPES),
                key=f"settings_new_type_{table}",
            )
            extras["account_type"] = None if account_type == NO_TYPE else account_type
        if table == "payment_methods":
            parser = cols[1].selectbox(
                "Statement parser", [*STATEMENT_PARSERS, NO_PARSER],
                index=len(STATEMENT_PARSERS), key=f"settings_new_parser_{table}",
            )
            extras["statement_parser"] = None if parser == NO_PARSER else parser
        if table == "fund_categories":
            label = cols[1].selectbox(
                "Type", [TYPE_LABELS[t] for t in FUND_TYPES],
                index=FUND_TYPES.index("other"), key=f"settings_new_fund_type_{table}",
            )
            extras["fund_type"] = LABEL_TO_TYPE[label]
            # House and Loans out money is not invested (Investment Portfolio).
            extras["is_investment_fund"] = extras["fund_type"] not in NOT_INVESTED_TYPES
        if table == "income_sources":
            extras["is_investment"] = cols[1].checkbox(
                "Investment return", key=f"settings_new_investment_{table}",
            )
        submitted = st.form_submit_button("➕ Add")

    if not submitted:
        return
    st.session_state.pop(f"settings_flash_{table}", None)
    try:
        cleaned = sb.clean_name(name, [row["name"] for row in rows])
        # Lists with their own order: a new item goes last.
        order = (max((row.get("sort_order") or 0 for row in rows), default=0) + 10
                 if spec.show_sort_order else 0)
        run_in_transaction(lambda cursor: sb.add_item(cursor, table, cleaned, order,
                                                      extras=extras))
    except ValueError as error:
        st.error(str(error))
        return
    except psycopg2.errors.UniqueViolation:
        st.error("That name is already in the list.")
        return
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was added: {error}")
        return
    clear_reference_cache()
    st.session_state[f"settings_flash_{table}"] = f"Added '{cleaned}'."
    st.rerun()


def _fund_notes(rows: list[dict]) -> None:
    """Say which one-fund jobs have no fund and whether the % add up to 100.

    Reads what the table holds right now (before Save), so it updates as the
    owner types - not just after a Save.
    """
    missing = [label for flag, label in PICKERS.items() if not any(r.get(flag) for r in rows)]
    if missing:
        st.warning(
            f"No fund is ticked as {', '.join(missing)}, so the app uses the old "
            "default fund name for it. Tick one fund in the table."
        )
    total = sum((sb._clean_pct(r.get("saving_pct")) for r in rows), sb.Decimal("0"))
    if total == sb.PCT_TOTAL:
        st.caption("✅ % of saving: the funds add up to 100%.")
    elif total == 0:
        st.caption("% of saving is not set yet (every fund is 0%).")
    else:
        st.warning(
            f"⚠️ % of saving adds up to {total}%, not 100%. Monthly Saving won't let you "
            "save a month until these add up to exactly 100% (or are all 0%). Save won't "
            "go through here either, until you fix it."
        )


def _records_note(table: str) -> str:
    if not sb.NAME_COLUMNS[table]:
        return "Saved expenses keep the item text they were saved with."
    return ("Saved records that use it change too, in one step. Back up first "
            "(./prod.sh dump) when you do this on your real data.")


def _rename(table: str, rows: list[dict], flash_key: str) -> None:
    names = [row["name"] for row in rows]
    st.markdown("**Rename**")
    st.caption(_records_note(table))
    with st.form(f"settings_rename_{table}", clear_on_submit=True):
        old = st.selectbox("Item", names, key=f"settings_rename_old_{table}")
        new = st.text_input("New name", key=f"settings_rename_new_{table}")
        sure = st.checkbox("I understand old records will show the new name.",
                           key=f"settings_rename_sure_{table}")
        submitted = st.form_submit_button("✏️ Rename")
    if not submitted:
        return
    st.session_state.pop(flash_key, None)
    if not sure:
        st.error("Tick the box to confirm first.")
        return
    row = next(r for r in rows if r["name"] == old)
    try:
        cleaned = sb.clean_name(new, [n for n in names if n != old])
        if cleaned == old:
            st.info("That is already its name.")
            return
        counts = run_in_transaction(lambda cursor: sb.rename_item(cursor, table, row, cleaned))
    except ValueError as error:
        st.error(str(error))
        return
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was renamed: {error}")
        return
    clear_reference_cache()
    st.session_state[flash_key] = (
        f"Renamed '{old}' to '{cleaned}' and updated {sum(counts.values())} saved record(s)."
    )
    st.rerun()


def _delete(table: str, rows: list[dict], flash_key: str) -> None:
    names = [row["name"] for row in rows]
    st.markdown("**Delete**")
    old = st.selectbox("Item to delete", names, index=None,
                       placeholder="Pick an item", key=f"settings_delete_old_{table}")
    if old is None:
        return
    row = next(r for r in rows if r["name"] == old)
    blocker = sb.delete_blocker(table, row)
    if blocker:
        st.info(f"{blocker} It cannot be deleted.")
        return
    try:
        used = run_in_transaction(lambda cursor: sb.count_records(cursor, table, old))
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not count the records: {error}")
        return
    move_to = None
    if used:
        st.warning(
            f"'{old}' is used by {used} saved record(s). They move to the item "
            "you pick here, then it is deleted. To keep old records as they are, "
            "untick 'Show in forms' in the table instead."
        )
        move_to = st.selectbox("Move its records to", [n for n in names if n != old],
                               index=None, placeholder="Pick an item",
                               key=f"settings_delete_move_{table}")
    else:
        st.caption(f"'{old}' is not used by any saved record.")
    drop_transfers = False
    if table == "accounts" and move_to:
        try:
            pairs = run_in_transaction(
                lambda cursor: sb.transfers_between(cursor, old, move_to))
        except ValueError as error:
            st.error(str(error))
            return
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Could not check the transfers: {error}")
            return
        if pairs:
            st.warning(
                f"{len(pairs)} account transfer(s) went between '{old}' and '{move_to}'. "
                "Once both are one account they would be transfers to itself, so they "
                "must be deleted (2 rows each). They only moved money between these two "
                "accounts in the same fund, so **no fund balance changes**."
            )
            drop_transfers = st.checkbox(
                f"Also delete these {len(pairs)} transfer(s)",
                key=f"settings_delete_transfers_{table}")
            if not drop_transfers:
                return
    sure = st.checkbox(f"Delete '{old}'" + (f" and move its records to '{move_to}'" if move_to else ""),
                       key=f"settings_delete_sure_{table}")
    if not st.button("🗑️ Delete", key=f"settings_delete_button_{table}",
                     disabled=not sure or (used > 0 and move_to is None)):
        return
    st.session_state.pop(flash_key, None)
    try:
        counts = run_in_transaction(lambda cursor: sb.delete_item(cursor, table, row, move_to, drop_transfers))
    except ValueError as error:
        st.error(str(error))
        return
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was deleted: {error}")
        return
    clear_reference_cache()
    for key in (f"settings_delete_old_{table}", f"settings_delete_move_{table}",
                f"settings_delete_sure_{table}", f"settings_delete_transfers_{table}"):
        st.session_state.pop(key, None)
    dropped = counts.pop("transactions deleted (transfers between the two)", 0)
    moved = sum(counts.values())
    st.session_state[flash_key] = f"Deleted '{old}'" + (
        f" and moved {moved} saved record(s) to '{move_to}'." if moved else "."
    ) + (f" Deleted {dropped} transfer row(s) between them." if dropped else "")
    st.rerun()


def _rename_or_delete(table: str, rows: list[dict]) -> None:
    flash_key = f"settings_flash_{table}"
    with st.expander("✏️ Rename or delete"):
        left, right = st.columns(2)
        with left:
            _rename(table, rows, flash_key)
        with right:
            _delete(table, rows, flash_key)


def list_section(table: str) -> None:
    st.caption(HELP[table])
    # Kept until the next Save or Add: the table can rerun the page once more
    # after a save, which would hide a message shown only once.
    flash = st.session_state.get(f"settings_flash_{table}")
    if flash:
        st.success(flash)
    try:
        rows = _load(table)
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the list: {error}")
        return
    edited_rows = _edit_existing(table, rows)
    if table == "fund_categories":
        # Uses what the table holds right now, so typing a % updates the
        # note at once, before Save.
        _fund_notes(edited_rows)
    _rename_or_delete(table, rows)
    st.divider()
    _add_new(table, rows)


SECTIONS = {
    "Expense categories": "expense_categories",
    "Travel categories": "travel_categories",
    "Payment methods": "payment_methods",
    "Funds": "fund_categories",
    "Accounts": "accounts",
    "Income sources": "income_sources",
    "Income payers": "income_payers",
    "Stores": "common_stores",
}


def categories_and_accounts_page(extra_sections: dict | None = None,
                                 own_sections: dict | None = None) -> None:
    """One tab for every list. extra_sections maps a section label to a
    function drawn after that list (the store rules under Stores);
    own_sections maps a label to a function that draws the whole section
    (Card store groups)."""
    st.subheader("Categories & accounts")
    st.caption(
        "Changes show in the forms right away. Hide an item to keep old records "
        "as they are; rename or delete it to change old records too."
    )
    own_sections = own_sections or {}
    label = st.radio("List", [*SECTIONS, *own_sections], horizontal=True,
                     key="settings_section", label_visibility="collapsed")
    if label in own_sections:
        own_sections[label]()
        return
    list_section(SECTIONS[label])
    if extra_sections and label in extra_sections:
        st.divider()
        extra_sections[label]()
