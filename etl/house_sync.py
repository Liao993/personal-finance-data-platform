"""Decide how to make the database match the house-expense Google Sheet.

The sheet is the only source of truth for house expenses. Every row the sync
writes is tagged source_notes = 'House_Sheet', and the sync only ever touches
rows with that tag. Each run compares the sheet with those rows:

- a sheet row with no matching database row is added;
- a database row with no matching sheet row is removed;
- an edited sheet row is both: the old version is removed, the new one added.

Rows match on date, item, amount and house category. For display, a removed and
an added row that differ in one field only (or keep the date and one other
field) are reported together as one edit. This file holds no
database code, so the rules can be tested on their own.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

SHEET_TAG = "House_Sheet"
HOUSE_CATEGORY = "House"

# More rows than this gone from the sheet: ask before removing them here.
MAX_REMOVED_WITHOUT_ASKING = 5


@dataclass(frozen=True)
class HouseRow:
    date: date
    items: str
    amount: Decimal
    house_category: str

    @property
    def match_key(self):
        return (self.date, self.items.strip(), self.amount, self.house_category.strip())

    @property
    def unique_key(self):
        """The key the database's duplicate protection uses for these rows."""
        return (self.date, self.items.strip().lower(), self.amount)

    def as_dict(self):
        return {
            "date": self.date.isoformat(),
            "items": self.items,
            "amount": str(self.amount),
            "house_category": self.house_category,
        }


@dataclass
class SyncPlan:
    to_add: list[HouseRow] = field(default_factory=list)
    to_remove: list[tuple[int, HouseRow]] = field(default_factory=list)
    unchanged: int = 0
    sheet_duplicates: list[HouseRow] = field(default_factory=list)

    @property
    def has_changes(self):
        return bool(self.to_add or self.to_remove)

    @property
    def changes(self):
        """(added rows, edited (old, new) pairs, removed rows), for display."""
        return pair_edits(self.to_add, [row for _, row in self.to_remove])

    @property
    def needs_confirm(self):
        return len(self.changes[2]) > MAX_REMOVED_WITHOUT_ASKING

    @property
    def fingerprint(self):
        """Short id of exactly these changes, so Apply does what Preview showed."""
        payload = {
            "add": sorted(json.dumps(r.as_dict(), sort_keys=True) for r in self.to_add),
            "remove": sorted(row_id for row_id, _ in self.to_remove),
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]

    def summary(self):
        added, edited, removed = self.changes
        return {
            "added": [r.as_dict() for r in added],
            "edited": [{"old": o.as_dict(), "new": n.as_dict()} for o, n in edited],
            "removed": [r.as_dict() for r in removed],
            "unchanged": self.unchanged,
            "sheet_duplicates": [r.as_dict() for r in self.sheet_duplicates],
            "fingerprint": self.fingerprint,
        }


def _edit_score(old, new):
    """How surely `new` is an edit of `old`: equal fields, 0 = not an edit."""
    same = [a == b for a, b in zip(old.match_key, new.match_key)]
    return sum(same) if sum(same) >= 3 or (same[0] and sum(same) == 2) else 0


def pair_edits(to_add, to_remove):
    """Split the changes into added rows, edited (old, new) pairs and removed rows."""
    candidates = sorted(
        (-score, abs((new.date - old.date).days), o, n)
        for o, old in enumerate(to_remove)
        for n, new in enumerate(to_add)
        if (score := _edit_score(old, new))
    )
    pair_of_old, used_new = {}, set()
    for _, _, o, n in candidates:
        if o not in pair_of_old and n not in used_new:
            pair_of_old[o] = n
            used_new.add(n)
    return (
        [row for n, row in enumerate(to_add) if n not in used_new],
        [(to_remove[o], to_add[n]) for o, n in sorted(pair_of_old.items())],
        [row for o, row in enumerate(to_remove) if o not in pair_of_old],
    )


def rows_from_frame(df_clean) -> list[HouseRow]:
    return [
        HouseRow(
            date=r.date,
            items=str(r.items),
            amount=Decimal(str(r.amount)).quantize(Decimal("0.01")),
            house_category=str(r.house_category),
        )
        for r in df_clean.itertuples(index=False)
    ]


def drop_sheet_duplicates(rows):
    """Keep the first of rows the database would see as the same expense.

    The database refuses two expenses with the same date, item (ignoring case)
    and amount from the same source, so a repeated sheet row can only be
    stored once. Give real repeat payments a different item text.
    """
    seen, kept, dropped = set(), [], []
    for row in rows:
        if row.unique_key in seen:
            dropped.append(row)
        else:
            seen.add(row.unique_key)
            kept.append(row)
    return kept, dropped


def plan_sync(sheet_rows, db_rows) -> SyncPlan:
    """sheet_rows: list[HouseRow]; db_rows: list[(id, HouseRow)] tagged House_Sheet."""
    kept, dropped = drop_sheet_duplicates(sheet_rows)
    available = defaultdict(list)
    for row_id, row in sorted(db_rows, key=lambda x: x[0]):
        available[row.match_key].append((row_id, row))

    plan = SyncPlan(sheet_duplicates=dropped)
    for row in kept:
        if available[row.match_key]:
            available[row.match_key].pop(0)
            plan.unchanged += 1
        else:
            plan.to_add.append(row)
    plan.to_remove = sorted(
        (pair for pairs in available.values() for pair in pairs), key=lambda x: x[0]
    )
    return plan


class EmptySheetError(RuntimeError):
    pass


def check_safe(sheet_rows, db_rows):
    """Never wipe the house data because the sheet came back empty."""
    if not sheet_rows and db_rows:
        raise EmptySheetError(
            "The house sheet returned no rows, so nothing was changed. "
            "Check the sheet name and that the sheet is shared with the service account."
        )
