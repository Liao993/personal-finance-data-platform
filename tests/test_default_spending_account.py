import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from backend.account_backend import get_default_spending_account  # noqa: E402


class FakeCursor:
    def __init__(self, row):
        self.row = row

    def execute(self, query, params=None):
        assert "is_default_spending" in query

    def fetchone(self):
        return self.row


def test_returns_the_marked_account():
    assert get_default_spending_account(FakeCursor(("Main Chequing",))) == "Main Chequing"


@pytest.mark.parametrize("row", [None, (None,), ("",)])
def test_raises_when_no_account_is_marked(row):
    with pytest.raises(ValueError, match="default spending account"):
        get_default_spending_account(FakeCursor(row))
