"""House Expenses cards: totals, the mortgage split and operating costs.

Neutral cards with a color strip on top, so they read well in the dark and the
light theme. Overview and Mortgage have a color per card; Operating costs use
the two KPI card colors of utils/card_colors.py.
"""
from decimal import Decimal
from html import escape

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
from utils.card_colors import DETAIL, MAIN
from utils.formatting import money
from utils.reference_data import get_mortgage_history, get_setting_amount

ALL_YEARS = "All years"

CARD_CSS = """<style>
.house-grid {display: grid; gap: 14px; margin-bottom: 14px; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));}
.house-grid.wide {grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));}
.house-grid.four {grid-template-columns: repeat(4, minmax(0, 1fr));}
@media (max-width: 1200px) {.house-grid.four {grid-template-columns: repeat(2, minmax(0, 1fr));}}
@media (max-width: 640px) {.house-grid.four {grid-template-columns: 1fr;}}
.house-card {padding: 16px 18px; border: 1px solid rgba(128,128,128,.28); border-top: 4px solid var(--c);
  border-radius: 10px; overflow-x: auto; background: rgba(128,128,128,.08);}
.house-card .title {font-size: 1.1rem; font-weight: 600; line-height: 1.3;}
.house-card .value {font-size: 1.9rem; font-weight: 700; line-height: 1.3; margin-top: 4px;}
.house-card .muted {font-size: 1.02rem; opacity: .88;}
.house-card .note {font-size: 1rem; opacity: .88; margin-top: 8px; line-height: 1.4;}
.house-card .line {display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0 10px; margin-top: 8px; font-size: 1.08rem;}
.house-card .line span:last-child {font-weight: 600; font-variant-numeric: tabular-nums;}
.house-card .line i {font-style: normal; font-weight: 400; opacity: .85; margin-left: 8px;}
.house-card table {width: 100%; border-collapse: collapse; margin: 8px 0 0; font-variant-numeric: tabular-nums;}
.house-card th, .house-card td {border: 0; border-bottom: 1px solid rgba(128,128,128,.25);
  padding: 9px 6px; text-align: right; font-size: 1.08rem;}
.house-card th {font-weight: 600; opacity: .88; font-size: 1rem;}
.house-card th:first-child, .house-card td:first-child {text-align: left;}
</style>"""


def to_decimal(value):
    return value if isinstance(value, Decimal) else Decimal(str(value))


def money_sum(series):
    return to_decimal(series.sum())


def annualized(value, months_between):
    return value / months_between * 12


def percentage(part, total):
    if total == 0:
        return Decimal("0")
    return part / total * 100


def _card(title, value, detail, color, note="", lines=()):
    """One card: headline amount (None = not known), detail, optional lines
    (label, amount, % or None) and note."""
    line_html = "".join(
        f"<div class='line'><span>{label}</span><span>{money(amount)}"
        f"{'' if pct is None else f'<i>{pct:.2f}%</i>'}</span></div>"
        for label, amount, pct in lines
    )
    note_html = f"<div class='note'>{note}</div>" if note else ""
    return (
        f"<div class='house-card' style='--c:{color}'>"
        f"<div class='title'>{title}</div><div class='value'>{'–' if value is None else money(value)}</div>"
        f"<div class='muted'>{detail}</div>{line_html}{note_html}</div>"
    )


def _history_card(rows, color):
    body = "".join(
        f"<tr><td>{year}</td><td>{money(principal)}</td><td>{money(interest)}</td>"
        f"<td>{money(principal + interest)}</td>"
        f"<td>{percentage(principal, principal + interest):.2f}%</td></tr>"
        for year, principal, interest in reversed(rows)
    )
    return (
        f"<div class='house-card' style='--c:{color}'>"
        "<div class='title'>Principal and interest by year</div>"
        "<table><thead><tr><th>Year</th><th>Principal</th><th>Interest</th><th>Total</th>"
        f"<th>Principal %</th></tr></thead><tbody>{body}</tbody></table></div>"
    )


def _show(cards, wide=False, four=False):
    css_class = "house-grid" + (" wide" if wide else "") + (" four" if four else "")
    st.markdown(f"<div class='{css_class}'>{''.join(cards)}</div>", unsafe_allow_html=True)


def build_mortgage_history_rows(total_principal_paid, total_interest_paid, current_year, history=None):
    """Rows (year, principal, interest): the recorded finished years from
    mortgage_yearly, then the current year as what the totals leave over."""
    history = get_mortgage_history() if history is None else history
    history_rows = []
    recorded_principal = Decimal("0")
    recorded_interest = Decimal("0")

    for year in sorted(history):
        principal = history[year]["principal"]
        interest = history[year]["interest"]
        recorded_principal += principal
        recorded_interest += interest
        history_rows.append((year, principal, interest))

    current_principal = total_principal_paid - recorded_principal
    current_interest = total_interest_paid - recorded_interest
    if current_principal != 0 or current_interest != 0:
        history_rows.append((current_year, current_principal, current_interest))

    return history_rows


def latest_mortgage_year(expense, fallback_year):
    if "year" not in expense.columns:
        return fallback_year

    mortgage_years = expense.loc[expense["house_category"] == "Mortgage", "year"].dropna()
    if mortgage_years.empty:
        return fallback_year

    return int(mortgage_years.max())


def house_start_date(expense):
    """The date of the first house expense, else today."""
    if "date" in expense.columns and expense["date"].notna().any():
        return pd.to_datetime(expense["date"]).min()
    return pd.to_datetime("today")


def cost_totals(expense) -> dict[str, Decimal]:
    """Each house cost total of these rows. Extra Mortgage is never a cost."""
    category, summary = expense["house_category"], expense["house_summary_category"]

    def total(mask):
        return money_sum(expense[mask]["amount"])

    cash_paid = total(category != "Extra Mortgage")
    mortgage = total(category == "Mortgage")
    return {
        "cash_paid": cash_paid,
        "mortgage": mortgage,
        "operating": cash_paid - mortgage,
        "maintenance": total(summary.isin(["Regular Expenses", "Tax"])),
        "repairs": total(summary == "Repairs"),
        "other": total(summary == "Other"),
        "energy": total(category.isin(["Electricity", "Oil"])),
        "electricity": total(category == "Electricity"),
        "oil": total(category == "Oil"),
        "water": total(category == "Water & Sewage"),
    }


def true_house_cost(costs, principal) -> Decimal | None:
    """Cash paid without the principal; None when mortgage was paid but its
    principal is not known."""
    if principal is None:
        return None if costs["mortgage"] else costs["cash_paid"]
    return costs["cash_paid"] - principal


def plus_interest(costs, principal) -> dict[str, Decimal | None]:
    """Operating cost and regular maintenance with the mortgage interest added;
    None when mortgage was paid but its principal is not known."""
    if principal is None:
        interest = None if costs["mortgage"] else Decimal("0")
    else:
        interest = costs["mortgage"] - principal
    return {
        f"{key}_interest": None if interest is None else costs[key] + interest
        for key in ("operating", "maintenance")
    }


def regular_bills(expense) -> str:
    """The categories behind Regular maintenance, biggest first: 'Oil, Internet'."""
    regular = expense[expense["house_summary_category"] == "Regular Expenses"]
    amounts = regular["amount"].astype(float).groupby(regular["house_category"]).sum()
    return ", ".join(amounts.sort_values(ascending=False).index)


def principal_by_year(history_rows) -> dict[int, Decimal]:
    totals: dict[int, Decimal] = {}
    for year, principal, _ in history_rows:
        totals[int(year)] = totals.get(int(year), Decimal("0")) + principal
    return totals


def _period(expense, house_moves, principal) -> dict:
    """The Overview and Operating costs amounts of one period."""
    costs = cost_totals(expense)
    return {
        **costs,
        "deposit": money_sum(house_moves["amount"]),
        "true_cost": true_house_cost(costs, principal),
        **plus_interest(costs, principal),
    }


def _year_picker(years) -> int | None:
    """The year for Overview and Operating costs; None = all years."""
    column, _ = st.columns([1, 3])
    picked = column.selectbox(
        "Year", [ALL_YEARS, *years], key="house_cost_year",
        help="Applies to Overview and Operating costs. The mortgage section always shows all years.",
    )
    return None if picked == ALL_YEARS else picked


def annual_kpi(expense, transaction):
    st.markdown(CARD_CSS, unsafe_allow_html=True)
    house_moves = transaction[transaction["fund_category"] == "House"]

    # Months from the first house expense until today, both months included.
    start_date, today = house_start_date(expense), pd.to_datetime("today")
    months = (today.year - start_date.year) * 12 + (today.month - start_date.month) + 1

    # Principal paid = loan - balance left (Admin), without the extra payments.
    extra_mortgage = money_sum(expense[expense["house_category"] == "Extra Mortgage"]["amount"])
    principal = get_setting_amount("mortgage_total") - get_setting_amount("mortgage_left") - extra_mortgage
    totals = _period(expense, house_moves, principal)
    interest = totals["mortgage"] - principal
    history = build_mortgage_history_rows(
        principal, interest, latest_mortgage_year(expense, today.year)
    )

    expense_years = expense["year"].astype(int)
    move_years = pd.to_datetime(house_moves["date"]).dt.year
    year = _year_picker(sorted(expense_years.unique().tolist(), reverse=True))
    principals = principal_by_year(history)

    def of_year(wanted):
        return _period(
            expense[expense_years == wanted], house_moves[move_years == wanted], principals.get(wanted)
        )

    if year is None:
        shown, before = totals, None
    else:
        shown = of_year(year)
        before = of_year(year - 1) if (expense_years == year - 1).any() else None

    def card(title, key, color, note="", lines=()):
        """All years: the yearly average. One year: the year before, to compare."""
        value = shown[key]
        if year is None:
            detail = f"{money(annualized(value, months))} a year on average"
        elif value is None:
            detail, note = "", f"Add the {year} principal on Admin, Mortgage &amp; income."
        elif before is None or before[key] is None:
            detail = f"in {year}"
        else:
            detail = f"{year - 1}: {money(before[key])}"
        return _card(title, value, detail, color, note, lines)

    period = "all years" if year is None else str(year)
    st.subheader(f"Overview, {period}")
    _show([
        card("House income deposit", "deposit", "#d97706", "Money in the House fund minus money out."),
        card("Total cash paid", "cash_paid", "#dc2626",
             "Mortgage payments plus operating costs. Extra Mortgage is left out."),
        card("True house cost", "true_cost", "#db2777",
             "Interest plus operating costs. Principal is left out."),
    ])

    bills = escape(regular_bills(expense if year is None else expense[expense_years == year]))
    st.subheader(f"Operating costs, {period}")
    _show([
        card("Total operating cost", "operating", MAIN,
             "Regular maintenance + tax, repairs, and move-in, furniture + other."),
        card("Total operating cost + interest", "operating_interest", MAIN,
             "Adds the mortgage interest. Same amount as True house cost."),
        card("Regular maintenance + tax", "maintenance", MAIN,
             f"The bills that come back every year: {bills + ', ' if bills else ''}and property tax. "
             "No repairs, no mortgage interest."),
        card("Regular maintenance + tax + interest", "maintenance_interest", MAIN,
             "What the house costs in a normal year, before repairs and furniture."),
    ], four=True)
    _show([
        card("Repairs", "repairs", DETAIL),
        card("Move-in, furniture + other", "other", DETAIL),
        card("Energy", "energy", DETAIL, "Part of regular maintenance.", lines=[
            ("Electricity", shown["electricity"], None),
            ("Oil", shown["oil"], None),
        ]),
        card("Water &amp; sewage", "water", DETAIL, "Part of regular maintenance."),
    ], four=True)

    def average(value):
        return f"{money(annualized(value, months))} a year on average"

    st.subheader("Mortgage, all years")
    st.markdown(
        "Payments come from the Google Sheet. The principal and interest split comes from "
        "Admin > Mortgage & income, so the Year above does not change this section."
    )
    cash_paid, mortgage, operating = totals["cash_paid"], totals["mortgage"], totals["operating"]
    _show([
        _card("Total mortgage paid", mortgage, average(mortgage), "#ca8a04", lines=[
            ("Principal", principal, percentage(principal, mortgage)),
            ("Interest", interest, percentage(interest, mortgage)),
        ]),
        _card("Where the cash went", cash_paid, average(cash_paid), "#4f46e5", lines=[
            ("Principal", principal, percentage(principal, cash_paid)),
            ("Interest", interest, percentage(interest, cash_paid)),
            ("Operating cost", operating, percentage(operating, cash_paid)),
        ]),
    ], wide=True)
    _show([_history_card(history, "#0f766e")], wide=True)
