"""Admin > Categories & accounts > Card store groups.

Card reward groups (Sobeys brand, Loblaws brand, Gas, Hotel ...): which group
each expense falls in, so you can check each group went on the card that earns
most for it. Rules only: no expense row is ever changed. The database function
store_group_match() applies them (the preview below; dbt's int_expense_labelled).
"""
from __future__ import annotations

import datetime as dt

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend import settings_backend as sb
from modules.settings.list_editor import run_in_transaction
from utils.reference_data import get_expense_categories, get_travel_categories

FLASH = "store_groups_flash"
ALL_YEARS = "All years"


def _flash(message: str) -> None:
    st.session_state[FLASH] = message
    st.rerun()


def _run(work, failure: str):
    try:
        return run_in_transaction(work)
    except ValueError as error:
        st.error(str(error))
    except psycopg2.errors.UniqueViolation:
        st.error("That is already there.")
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"{failure}: {error}")
    return None


def _groups_table(groups: list[dict]) -> None:
    st.markdown("**Groups** (priority 1 is checked first; the first group with a "
                "matching rule wins)")
    frame = pd.DataFrame(groups, columns=["id", "name", "priority", "is_active", "rules"])
    edited = st.data_editor(
        frame.set_index("id"),
        column_config={
            "name": st.column_config.TextColumn("Group", disabled=True),
            "priority": st.column_config.NumberColumn(
                "Priority", min_value=1, max_value=1000, step=1, format="%d",
                help="1 = checked first. Sobeys and Loblaws come before Other groceries, "
                     "so their stores never fall into Other groceries."),
            "is_active": st.column_config.CheckboxColumn(
                "Active", help="Untick to stop using the group and all its rules."),
            "rules": st.column_config.NumberColumn("Rules", disabled=True),
        },
        hide_index=True, num_rows="fixed", use_container_width=True,
        height=min(36 * (len(groups) + 1) + 3, 800), key="store_groups_editor",
    )
    if st.button("💾 Save groups", key="store_groups_save"):
        try:
            changes = sb.find_group_changes(groups, edited.reset_index().to_dict("records"))
        except ValueError as error:
            st.error(str(error))
            return
        if not changes:
            st.info("No changes to save.")
            return
        if _run(lambda c: sb.apply_group_changes(c, changes), "Nothing was saved") is not None:
            _flash(f"Saved {len(changes)} group change(s).")


def _add_or_change_group(groups: list[dict]) -> None:
    names = [g["name"] for g in groups]
    with st.expander("➕ Add, rename or delete a group"):
        left, mid, right = st.columns(3)
        with left, st.form("store_group_add", clear_on_submit=True):
            st.markdown("**Add a group**")
            name = st.text_input("Name")
            next_priority = max([g["priority"] for g in groups] or [0]) + 1
            priority = st.number_input("Priority", min_value=1, max_value=1000,
                                       value=min(next_priority, 1000), step=1)
            if st.form_submit_button("➕ Add group"):
                try:
                    cleaned = sb.clean_group_name(name, names)
                except ValueError as error:
                    st.error(str(error))
                else:
                    if _run(lambda c: sb.add_store_group(c, cleaned, priority),
                            "Nothing was added") is not None:
                        _flash(f"Added group '{cleaned}'.")
        with mid, st.form("store_group_rename", clear_on_submit=True):
            st.markdown("**Rename a group**")
            old = st.selectbox("Group", names, key="store_group_rename_old")
            new = st.text_input("New name")
            if st.form_submit_button("✏️ Rename") and old:
                try:
                    cleaned = sb.clean_group_name(new, [n for n in names if n != old])
                except ValueError as error:
                    st.error(str(error))
                else:
                    gid = next(g["id"] for g in groups if g["name"] == old)
                    if _run(lambda c: sb.rename_store_group(c, gid, cleaned),
                            "Nothing was renamed") is not None:
                        _flash(f"Renamed '{old}' to '{cleaned}'.")
        with right:
            st.markdown("**Delete a group**")
            old = st.selectbox("Group to delete", names, index=None,
                               placeholder="Pick a group", key="store_group_delete_old")
            if old:
                group = next(g for g in groups if g["name"] == old)
                sure = st.checkbox(f"Delete '{old}' and its {group['rules']} rule(s)",
                                   key="store_group_delete_sure")
                if st.button("🗑️ Delete", key="store_group_delete", disabled=not sure):
                    if _run(lambda c: sb.delete_store_group(c, group["id"]),
                            "Nothing was deleted") is not None:
                        st.session_state.pop("store_group_delete_old", None)
                        st.session_state.pop("store_group_delete_sure", None)
                        _flash(f"Deleted group '{old}'. Its expenses now fall in the next "
                               "matching group or Everything else.")


def _rules_table(groups: list[dict], rules: list[dict]) -> None:
    st.markdown("**Rules**")
    st.caption("A **store keyword** matches when the store name contains it, ignoring "
               "upper/lower case, spaces, apostrophes and hyphens (\"sobey\" matches "
               "Sobey's, SOBEYS #12). A **category** rule catches every expense of that "
               "expense or travel category. Within a group, keywords are listed first.")
    if rules:
        frame = pd.DataFrame(rules, columns=["id", "group", "priority", "kind", "value",
                                             "is_active"])
        frame["kind"] = frame["kind"].map(sb.RULE_KINDS)
        edited = st.data_editor(
            frame.drop(columns=["priority"]).set_index("id"),
            column_config={
                "group": st.column_config.TextColumn("Group", disabled=True),
                "kind": st.column_config.TextColumn("Rule type", disabled=True),
                "value": st.column_config.TextColumn("Keyword or category", disabled=True),
                "is_active": st.column_config.CheckboxColumn("Active"),
            },
            hide_index=True, num_rows="fixed", use_container_width=True,
            height=min(36 * (len(rules) + 1) + 3, 700), key="store_group_rules_editor",
        )
        if st.button("💾 Save rules", key="store_group_rules_save"):
            changes = sb.find_rule_activity_changes(rules, edited.reset_index().to_dict("records"))
            if not changes:
                st.info("No changes to save.")
            elif _run(lambda c: sb.apply_rule_activity(c, changes),
                      "Nothing was saved") is not None:
                _flash(f"Saved {len(changes)} rule change(s).")
    else:
        st.info("No rules yet.")

    names = [g["name"] for g in groups]
    left, right = st.columns(2)
    with left:
        st.markdown("**Add a rule**")
        group = st.selectbox("Group", names, key="store_rule_group")
        kind_label = st.radio("Rule type", list(sb.RULE_KINDS.values()), horizontal=True,
                              key="store_rule_kind")
        kind = next(k for k, v in sb.RULE_KINDS.items() if v == kind_label)
        allowed = None
        if kind == "keyword":
            value = st.text_input("Store keyword (part of the store name)",
                                  key="store_rule_keyword", placeholder="e.g. foodland")
        else:
            allowed = (get_expense_categories(include_inactive=True) if kind == "category"
                       else get_travel_categories())
            value = st.selectbox(kind_label, allowed, key=f"store_rule_{kind}")
        if st.button("➕ Add rule", key="store_rule_add") and group:
            try:
                cleaned = sb.clean_rule_value(kind, value, allowed)
            except ValueError as error:
                st.error(str(error))
            else:
                gid = next(g["id"] for g in groups if g["name"] == group)
                if _run(lambda c: sb.add_store_group_rule(c, gid, kind, cleaned),
                        "Nothing was added") is not None:
                    st.session_state.pop("store_rule_keyword", None)
                    _flash(f"Added {kind_label.lower()} '{cleaned}' to {group}.")
    with right:
        st.markdown("**Delete a rule**")
        labels = {f"{r['group']} · {sb.RULE_KINDS[r['kind']].lower()} '{r['value']}'": r["id"]
                  for r in rules}
        picked = st.selectbox("Rule", list(labels), index=None, placeholder="Pick a rule",
                              key="store_rule_delete")
        if picked and st.button("🗑️ Delete rule", key="store_rule_delete_go"):
            if _run(lambda c: sb.delete_store_group_rule(c, labels[picked]),
                    "Nothing was deleted") is not None:
                st.session_state.pop("store_rule_delete", None)
                _flash(f"Deleted rule {picked}.")


def _try_a_store() -> None:
    st.markdown("**Try a store**")
    c1, c2, c3 = st.columns(3)
    store = c1.text_input("Store name as on the expense", key="store_try_name",
                          placeholder="SOBEYS #123 OTTAWA")
    category = c2.selectbox("Expense category", [None, *get_expense_categories(include_inactive=True)],
                            format_func=lambda v: "(none)" if v is None else v, key="store_try_cat")
    travel = c3.selectbox("Travel category", [None, *get_travel_categories()],
                          format_func=lambda v: "(none)" if v is None else v, key="store_try_travel")
    if not (store or category or travel):
        return
    found = _run(lambda c: sb.match_store_group(c, store, category, travel), "Could not check")
    if found:
        group, rule = found
        st.success(f"Group: **{group}**" + (f" (rule: {rule})" if rule else
                                             " (no rule matches)"))


def _preview() -> None:
    st.markdown("**Preview on your expenses**")
    st.caption("Every expense except house Sheet rows, travel included, grouped with "
               "the rules above. Nothing is saved.")
    this_year = dt.date.today().year
    years = [ALL_YEARS, *range(this_year, this_year - 6, -1)]
    picked = st.selectbox("Year", years, index=1, key="store_preview_year")
    year = None if picked == ALL_YEARS else int(picked)
    summary = _run(lambda c: sb.store_group_preview(c, year), "Could not build the preview")
    if summary is None:
        return
    if not summary:
        st.info("No expenses in this year.")
        return
    df = pd.DataFrame(summary)
    for column in ("regular", "travel", "total"):
        df[column] = df[column].astype(float)
    money = st.column_config.NumberColumn(format="$%,.2f")
    st.dataframe(df.rename(columns={"group": "Group", "expenses": "Expenses",
                                    "regular": "Regular", "travel": "Travel",
                                    "total": "Total"}),
                 hide_index=True, use_container_width=True,
                 column_config={"Regular": money, "Travel": money, "Total": money})
    st.download_button("⬇️ Download CSV", df.to_csv(index=False).encode(),
                       file_name=f"store_groups_{picked}.csv".replace(" ", "_"),
                       mime="text/csv", key="store_preview_csv")
    unmatched = _run(lambda c: sb.unmatched_stores(c, year), "Could not list stores") or []
    if unmatched:
        with st.expander(f"Biggest stores in {sb.NO_GROUP} (add a keyword if one belongs "
                         "to a group)"):
            u = pd.DataFrame(unmatched)
            u["total"] = u["total"].astype(float)
            st.dataframe(u.rename(columns={"store": "Store", "category": "Category",
                                           "expenses": "Expenses", "total": "Total"}),
                         hide_index=True, use_container_width=True,
                         column_config={"Total": money})


def store_groups_page() -> None:
    st.caption(
        "Card reward groups: which group each expense falls in, so you can check each "
        "group went on the card that earns most for it. These are rules, not data: "
        "no expense ever changes, and a new store needs no code change, just a keyword "
        "here. Expenses that match no rule are **Everything else**."
    )
    if flash := st.session_state.pop(FLASH, None):
        st.success(flash)
    try:
        groups = run_in_transaction(sb.fetch_store_groups)
        rules = run_in_transaction(sb.fetch_store_group_rules)
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the store groups: {error}")
        return
    _groups_table(groups)
    _add_or_change_group(groups)
    st.divider()
    _rules_table(groups, rules)
    st.divider()
    _try_a_store()
    st.divider()
    _preview()
