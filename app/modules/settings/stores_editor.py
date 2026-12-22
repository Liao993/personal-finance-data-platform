"""Admin page, Categories & accounts > Stores: the store -> category rules
used by PDF statement upload (the common store list itself is drawn by
list_editor.list_section)."""
from __future__ import annotations

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend import settings_backend as sb
from modules.settings.list_editor import run_in_transaction
from utils.reference_data import clear_reference_cache, get_expense_categories

FLASH = "settings_flash_rules"


def _category_rules() -> None:
    st.markdown("**Store → category (PDF statement upload)**")
    st.caption(
        "When a statement line contains the keyword (upper or lower case does not "
        "matter), the upload picks this category. When several keywords match, the "
        "longest one wins, so SUPERSTORE GAS beats SUPERSTORE. Old expenses are never changed."
    )
    flash = st.session_state.get(FLASH)
    if flash:
        st.success(flash)
    categories = get_expense_categories(include_system=True, include_inactive=True)
    try:
        rows = run_in_transaction(sb.fetch_category_rules)
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the rules: {error}")
        return

    if rows:
        frame = pd.DataFrame(rows, columns=["id", "keyword", "category", "is_active"])
        edited = st.data_editor(
            frame.set_index("id"),
            column_config={
                "keyword": st.column_config.TextColumn("Keyword on statement", disabled=True),
                "category": st.column_config.SelectboxColumn(
                    "Category", options=categories, required=True),
                "is_active": st.column_config.CheckboxColumn(
                    "Active", help="Untick to stop using a rule."),
            },
            hide_index=True,
            num_rows="fixed",
            use_container_width=True,
            height=min(36 * (len(rows) + 1) + 3, 1200),
            key="settings_rules_editor",
        )
        if st.button("💾 Save rules", key="settings_rules_save"):
            st.session_state.pop(FLASH, None)
            try:
                changes = sb.find_rule_changes(
                    rows, edited.reset_index().to_dict("records"), categories)
            except ValueError as error:
                st.error(str(error))
                return
            if not changes:
                st.info("No changes to save.")
                return
            try:
                run_in_transaction(lambda cursor: sb.apply_rule_changes(cursor, changes))
            except (RuntimeError, psycopg2.Error) as error:
                st.error(f"Nothing was saved: {error}")
                return
            clear_reference_cache()
            st.session_state[FLASH] = f"Saved {len(changes)} rule change(s)."
            st.rerun()
    else:
        st.info("No store rules yet. Add the first one below.")

    active = get_expense_categories()
    with st.form("settings_rules_add", clear_on_submit=True):
        st.markdown("**Add a store rule**")
        c1, c2 = st.columns([3, 2])
        keyword = c1.text_input("Keyword on statement", placeholder="e.g. COSTCO")
        category = c2.selectbox("Category", active)
        submitted = st.form_submit_button("➕ Add rule")
    if not submitted:
        return
    st.session_state.pop(FLASH, None)
    try:
        cleaned = sb.clean_keyword(keyword, [r["keyword"] for r in rows])
        run_in_transaction(
            lambda cursor: sb.add_category_rule(cursor, cleaned, category, categories=categories))
    except ValueError as error:
        st.error(str(error))
        return
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was added: {error}")
        return
    clear_reference_cache()
    st.session_state[FLASH] = f"Added rule {cleaned} → {category}."
    st.rerun()


def _delete_rule() -> None:
    try:
        rows = run_in_transaction(sb.fetch_category_rules)
    except (RuntimeError, psycopg2.Error):
        return
    if not rows:
        return
    labels = {f"{r['keyword']} → {r['category']}": r["id"] for r in rows}
    with st.form("settings_rules_delete", clear_on_submit=True):
        st.markdown("**Delete a store rule**")
        choice = st.selectbox("Rule", list(labels), index=None, placeholder="Pick a rule")
        submitted = st.form_submit_button("🗑️ Delete rule")
    if not submitted or choice is None:
        return
    st.session_state.pop(FLASH, None)
    try:
        run_in_transaction(lambda cursor: sb.delete_category_rule(cursor, labels[choice]))
    except ValueError as error:
        st.error(str(error))
        return
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was deleted: {error}")
        return
    clear_reference_cache()
    st.session_state[FLASH] = f"Deleted rule {choice}. Old expenses are unchanged."
    st.rerun()


def store_rules_section() -> None:
    """Shown under Stores in the Categories & accounts tab."""
    _category_rules()
    _delete_rule()
