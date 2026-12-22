"""The expense editor only updates the expense; the database trigger keeps
its linked fund withdrawals in step (checked in scripts/ci/check_linked_transactions.sql).

No database: a fake connection records the SQL the editor sends.
"""
import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from modules.record_editor import expense_editor  # noqa: E402


class FakeCursor:
    def __init__(self, log):
        self.log = log

    def execute(self, query, params=None):
        self.log.append((" ".join(query.split()), params))

    def fetchone(self):
        return (date(2030, 1, 10), "Grocery", True)

    def close(self):
        pass


class FakeConn:
    def __init__(self):
        self.log = []
        self.committed = False

    def cursor(self):
        return FakeCursor(self.log)

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def conn(monkeypatch):
    fake = FakeConn()
    monkeypatch.setattr(expense_editor, "get_db_connection", lambda: fake)
    return fake


def edit(exclude, amount=450.0, fund="Emergency Funds", split_fund=None, split=0.0):
    return expense_editor.update_expense(
        1, date(2030, 2, 5), "Laptop", amount, "Others", None, None, "Cash", "",
        exclude, fund if exclude else None, split_fund, split,
    )


def touches_transactions(conn):
    return [q for q, _ in conn.log if "transactions" in q.lower()]


@pytest.mark.parametrize("exclude", [True, False])
def test_editor_leaves_linked_withdrawals_to_the_database(conn, exclude):
    assert edit(exclude, amount=450.0, fund="Medium-term Saving")
    assert touches_transactions(conn) == []
    update = [p for q, p in conn.log if q.startswith("UPDATE expense")]
    assert len(update) == 1 and conn.committed


def test_split_fund_is_saved_on_the_expense(conn):
    assert edit(True, amount=450.0, split_fund="Traveling Funds", split=100.0)
    (params,) = [p for q, p in conn.log if q.startswith("UPDATE expense")]
    assert params[-4:-1] == ("Emergency Funds", "Traveling Funds", 100.0)


def test_unticking_clears_the_funds_on_the_expense(conn):
    assert edit(False)
    (params,) = [p for q, p in conn.log if q.startswith("UPDATE expense")]
    assert params[-5:-1] == (False, None, None, 0.0)
