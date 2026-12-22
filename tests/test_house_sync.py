"""House sheet sync rules: the sheet is the source of truth (no database)."""
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "etl"))

from house_sync import (  # noqa: E402
    EmptySheetError,
    HouseRow,
    check_safe,
    plan_sync,
    rows_from_frame,
)
from transformed import SheetValueError, sheet_notes, transformation  # noqa: E402


def row(d, item, amount, cat="Mortgage"):
    return HouseRow(date.fromisoformat(d), item, Decimal(amount), cat)


SHEET = [
    row("2024-01-05", "Mortgage payment", "1500.00"),
    row("2024-01-12", "Home insurance", "95.00", "Insurance"),
]


def test_nothing_changes_when_sheet_matches():
    db = [(1, SHEET[0]), (2, SHEET[1])]
    plan = plan_sync(SHEET, db)
    assert not plan.has_changes
    assert plan.unchanged == 2


def test_new_sheet_row_is_added():
    plan = plan_sync(SHEET, [(1, SHEET[0])])
    assert plan.to_add == [SHEET[1]]
    assert plan.to_remove == []


def test_row_deleted_from_sheet_is_removed():
    plan = plan_sync(SHEET[:1], [(1, SHEET[0]), (2, SHEET[1])])
    assert plan.to_add == []
    assert plan.to_remove == [(2, SHEET[1])]


@pytest.mark.parametrize(
    "edited",
    [
        row("2024-01-12", "Home insurance", "120.00", "Insurance"),  # amount
        row("2024-01-13", "Home insurance", "95.00", "Insurance"),  # date
        row("2024-01-12", "Home insurance (annual)", "95.00", "Insurance"),  # item
        row("2024-01-12", "Home insurance", "95.00", "Other"),  # house category
    ],
)
def test_edited_row_replaces_old_version(edited):
    plan = plan_sync([SHEET[0], edited], [(1, SHEET[0]), (2, SHEET[1])])
    assert plan.to_add == [edited]
    assert plan.to_remove == [(2, SHEET[1])]
    assert plan.unchanged == 1
    assert plan.changes == ([], [(SHEET[1], edited)], [])  # shown as one edit


def test_spaces_around_text_do_not_count_as_edit():
    db = [(1, row("2024-01-05", "Mortgage payment  ", "1500.00", "Mortgage "))]
    plan = plan_sync(SHEET[:1], db)
    assert not plan.has_changes


def test_repeated_sheet_row_kept_once_and_reported():
    repeat = row("2024-01-05", "MORTGAGE PAYMENT", "1500.00", "Other")
    plan = plan_sync([SHEET[0], repeat], [(1, SHEET[0])])
    assert not plan.has_changes
    assert plan.sheet_duplicates == [repeat]


def test_empty_sheet_never_wipes_database():
    with pytest.raises(EmptySheetError):
        check_safe([], [(1, SHEET[0])])
    check_safe([], [])  # nothing to lose


def test_fingerprint_changes_with_the_plan():
    a = plan_sync(SHEET, [])
    b = plan_sync(SHEET[:1], [])
    assert a.fingerprint == plan_sync(list(SHEET), []).fingerprint
    assert a.fingerprint != b.fingerprint


def test_transformation_reads_money_as_decimal():
    raw = pd.DataFrame(
        {
            "Date": ["2024-01-05", "2024-02-01"],
            "Item": [" Mortgage payment ", "Snow removal"],
            "Amount": ["$1,500.10", ""],
            "Category": ["Mortgage", "Snow Removal"],
        }
    )
    rows = rows_from_frame(transformation(raw))
    assert rows[0] == row("2024-01-05", "Mortgage payment", "1500.10")
    assert rows[1].amount == Decimal("0.00")
    assert isinstance(rows[0].amount, Decimal)


def sheet(*rows):
    return pd.DataFrame(rows, columns=["Date", "Item", "Amount", "Category"])


def test_price_and_category_edited_together_is_one_edit():
    edited = row("2024-01-12", "Home insurance", "99.00", "Other")
    plan = plan_sync([SHEET[0], edited], [(1, SHEET[0]), (2, SHEET[1])])
    assert plan.changes == ([], [(SHEET[1], edited)], [])


def test_unrelated_rows_are_added_and_removed_not_edited():
    new = row("2024-05-01", "Snow removal", "40.00", "Snow Removal")
    plan = plan_sync([SHEET[0], new], [(1, SHEET[0]), (2, SHEET[1])])
    assert plan.changes == ([new], [], [SHEET[1]])


def test_asks_only_when_many_rows_are_gone():
    many = [row(f"2024-02-{d:02d}", f"Item {d}", f"{d}.00", f"Cat {d}") for d in range(1, 7)]
    db = [(1, SHEET[0]), *((i + 2, r) for i, r in enumerate(many))]
    assert plan_sync([SHEET[0]], db).needs_confirm
    assert not plan_sync([SHEET[0], many[0]], db).needs_confirm
    # Six edits are not six deletions.
    edits = [HouseRow(r.date, r.items, r.amount + 1, r.house_category) for r in many]
    assert not plan_sync([SHEET[0], *edits], db).needs_confirm


def test_unreadable_cells_stop_the_sync_and_name_the_sheet_row():
    raw = sheet(
        ["2024-01-05", "Mortgage payment", "1500", "Mortgage"],
        ["2024-01-12", "Home insurance", "12O.50", "Insurance"],
        ["soon", "Oil", "300", "Oil"],
    )
    with pytest.raises(SheetValueError, match=r"row 3: amount '12O.50'; row 4: date 'soon'"):
        transformation(raw)


@pytest.mark.parametrize("text, amount", [
    ("CA$1,500.10", "1500.10"), ("60 CAD", "60.00"), ("(50)", "-50.00"), ("-$5", "-5.00"),
    (1500, "1500.00"), ("$ -", "0.00"),
])
def test_common_price_formats(text, amount):
    rows = rows_from_frame(transformation(sheet(["2024-01-05", "Oil", text, "Oil"])))
    assert rows[0].amount == Decimal(amount)


def test_undated_rows_are_skipped_and_noted():
    raw = sheet(
        ["2024-01-05", "Oil", "", "Oil"],
        ["", "", "", ""],
        [" ", "Total", "1500", ""],
    )
    assert len(transformation(raw)) == 1
    assert sheet_notes(raw) == {"no_date_rows": [4], "no_amount_rows": [2]}
