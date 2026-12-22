"""Charts find categories by chart key, so renaming a category needs no code change."""
import re
from pathlib import Path

from utils import chart_categories as cc

APP = Path(__file__).resolve().parents[1] / "app"
CHART_FILES = [
    *sorted((APP / "modules/historical").glob("*.py")),
    APP / "pages/8_Historical_Stats.py",
]


def test_rows_override_defaults():
    names = cc.names_from_rows([("car", "Cars"), ("unknown", "X")])
    assert names["car"] == "Cars"
    assert names["grocery"] == "Grocery"
    assert "unknown" not in names


def test_lookup_uses_current_names():
    # conftest: the fake database renamed Car to Cars.
    assert cc.by_key("grocery", "car") == ["Grocery", "Cars"]
    assert cc.colors_by_name({"car": "#000", "Others": "#111"}) == {"Cars": "#000", "Others": "#111"}


def test_charts_do_not_hard_code_category_names():
    names = "|".join(re.escape(name) for name in cc.DEFAULT_NAMES.values())
    pattern = re.compile(rf"""(["'])(?:{names})\1""")
    offenders = []
    for path in CHART_FILES:
        for number, line in enumerate(path.read_text().splitlines(), 1):
            # A KPI tile's own title is a label, not a category lookup.
            if '"name": "' in line or "# group label" in line:
                continue
            if pattern.search(line):
                offenders.append(f"{path.name}:{number}: {line.strip()}")
    assert not offenders, "Use utils.chart_categories instead:\n" + "\n".join(offenders)
