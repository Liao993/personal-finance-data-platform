"""Home page parts: the page list points at real files, money format is shared."""
from decimal import Decimal
from pathlib import Path

from modules.home.content import PAGE_GROUPS, ROUTINE
from utils.formatting import money

APP = Path(__file__).resolve().parents[1] / "app"


def test_every_listed_page_exists():
    paths = [path for _, pages in PAGE_GROUPS for path, *_ in pages]
    paths += [page for *_, page in ROUTINE]
    missing = [p for p in paths if not (APP / p).is_file()]
    assert not missing, f"Home links to pages that don't exist: {missing}"


def test_every_page_file_is_listed():
    listed = {path for _, pages in PAGE_GROUPS for path, *_ in pages}
    on_disk = {f"pages/{p.name}" for p in (APP / "pages").glob("*.py")}
    assert on_disk == listed


def test_money_format():
    assert money(Decimal("1234.5")) == "$1,234.50"
    assert money(Decimal("-5")) == "-$5.00"
    assert money(0) == "$0.00"
    assert money(12.345) == "$12.35" or money(12.345) == "$12.34"  # float rounding
