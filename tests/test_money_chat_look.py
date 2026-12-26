"""AI Chat's cards and "How was this worked out?", without a database."""
import datetime as dt

import pandas as pd
import pytest
from modules.money_chat import look
from modules.money_chat.answer import Answer
from modules.money_chat.how import how
from modules.money_chat.local_model import AVERAGE
from modules.money_chat.question import ALL_YEARS, year_period
from modules.money_chat.short_sql import Builder, NotShort, literal, shown_record_sql
from modules.money_chat.show import ready_table
from modules.money_chat.understand import Request


def metric(name, measure=None, expr=None, ratio=None, parts=(), own=None):
    named = [{"name": p} for p in parts]
    return {"name": name, "label": name.capitalize(),
            "filter": {"where_filters": [{"where_sql_template": own}]} if own else None,
            "type_params": {"measure": {"name": measure} if measure else None, "expr": expr, "metrics": named,
                            "numerator": {"name": ratio[0]} if ratio else None,
                            "denominator": {"name": ratio[1]} if ratio else None}}


def model(alias, measures, time="month", dims=(), entities=()):
    return {"primary_entity": alias, "defaults": {"agg_time_dimension": "day"}, "entities": list(entities),
            "node_relation": {"alias": alias, "schema_name": "dbt"},
            "dimensions": [{"name": "day", "expr": time}, *({"name": d, "expr": None} for d in dims)],
            "measures": [{"name": n, "agg": "sum", "expr": e} for n, e in measures]}


def case(part):
    return f"CASE WHEN part = '{part}' THEN amount ELSE 0 END"


BUILDER = Builder({
    "metrics": [metric("earned", "earned"), metric("spent", "spent"), metric("balance", "balance",
                own="{{ Dimension('fund_key__fund_type') }} <> 'house'"),
                metric("left", expr="earned - spent", parts=("earned", "spent")),
                metric("rate", ratio=("left", "earned")), metric("mixed", expr="earned + balance",
                                                                parts=("earned", "balance"))],
    "semantic_models": [
        model("parts", [("earned", case("in")), ("spent", case("out"))], dims=("category",)),
        model("balances", [("balance", None)], time="(CURRENT_DATE)", dims=("fund",),
              entities=[{"name": "fund_key", "type": "foreign", "expr": "fund"}]),
        model("funds", [], entities=[{"name": "fund_key", "type": "primary", "expr": "fund"}])]})


def test_short_query_has_every_part_of_the_question():
    built = BUILDER.build(["rate"], year_period(2025), {"category": ("Joe's",)}, "month")
    assert "FROM dbt.parts" in built.sql and "NULLIF(SUM(CASE WHEN part = 'in'" in built.sql
    assert "BETWEEN '2025-01-01' AND '2025-12-31'" in built.sql and "IN ('Joe''s')" in built.sql
    assert built.sql.endswith("GROUP BY 1\nORDER BY 1")
    words = " ".join(built.steps)
    assert "Left = Earned - Spent; Rate = Left ÷ Earned" in words and "`part = 'out'`" in words


def test_a_metric_filter_becomes_a_join():
    sql = BUILDER.build(["balance"], ALL_YEARS).sql
    assert "JOIN dbt.funds USING (fund)" in sql and "WHERE fund_type <> 'house'" in sql


def test_no_short_query_over_two_tables():
    with pytest.raises(NotShort):
        BUILDER.build(["mixed"], ALL_YEARS)
    built = how(Request("mixed", "total", (ALL_YEARS,), {}), [], BUILDER)
    assert built.sql == "" and built.steps


def test_steps_say_what_the_app_does_after_the_query():
    built = how(Request("spent", AVERAGE, (year_period(2024), year_period(2025)), {}), [], BUILDER)
    assert "Divide by the months" in built.steps[-2] and "only the dates change" in built.steps[-1]


def test_record_search_is_shown_with_its_values():
    sql = shown_record_sql("SELECT e.id, (SELECT 1 FROM transactions t WHERE t.expense_id = e.id) FROM expense e "
                           "WHERE e.items ILIKE %s AND e.date >= %s ORDER BY e.date", ["%joe's%", dt.date(2025, 1, 1)],
                           ["id", "date"])
    assert sql == ("SELECT id, date\nFROM expense e\nWHERE e.items ILIKE '%joe''s%'\n  AND e.date >= '2025-01-01'\n"
                   "ORDER BY e.date")
    assert literal(["a", 1]) == "ARRAY['a', 1]"


def test_cards_escape_what_you_typed():
    html = look.card("<b>x</b>", lines=["Date: 2025-01-01", "A **bold** <i>note</i>"],
                     body=look.table(pd.DataFrame({"Item": ["<script>"], "Amount": ["$1.00"]})))
    assert "<script>" not in html and "&lt;b&gt;" in html and "<b>bold</b>" in html
    assert "<td class='number'>$1.00</td>" in html and "class='line'" in html


def test_tables_say_months_and_formats():
    table = pd.DataFrame({"Month": ["2025-01", "2025-02"], "Rate": [0.5, None], "Saved": [10.0, 20.0]})
    shown = ready_table(Answer("Rate", "2025", [("2025", "50.00%")], table=table, percent=True))
    assert shown.values.tolist() == [["Jan 2025", "50.00%", "$10.00"], ["Feb 2025", "no data", "$20.00"]]
    two = pd.DataFrame({"Month": ["01 Jan"], "2024": [0.5], "2025": [0.6]})
    shown = ready_table(Answer("Rate", "", [("2024", ""), ("2025", "")], table=two, percent=True))
    assert shown.values.tolist() == [["Jan", "50.00%", "60.00%"]]
