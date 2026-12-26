"""Historical Stats: compare years and spot trends.

Home answers "where did the money go in this period"; this page compares
periods. Two rows of cards (every % is a % of monthly earning), four
charts, then the yearly money in = money out check and the months that are
not fully split. Every rule comes from utils/money_rules.py and
the data from the raw tables (backend/historical_backend.py).
"""
from __future__ import annotations

from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.historical_backend import (
    fetch_month_facts, fetch_spending_by_category_month,
)
from modules.historical import charts
from modules.historical.view_data import (
    category_month_frame,
    ALL_YEARS, MONTHLY_EARNING, PAYER_NOT_SET, category_frame, combined_split, dollar_frame, fund_breakdown,
    fund_table_frame, income_frame,
    kpi_keys, kpi_period, not_split_months, saving_trend_frame, select,
    spending_frame, withdrawn, years_with_data,
)
from utils import money_rules as rules
from utils.chart_categories import get_chart_names
from utils.reference_data import get_income_color_names
from utils.funds import (
    LONG_TERM_TYPES, ROLES, SPENT_INTO_TYPES, display_order_names, funds_of_types,
    get_fund_settings, get_funds,
)

AVERAGE, TOTALS = "Average per month", "Totals"
HOUSING_SPLIT, BY_CATEGORY = "Housing vs non-housing", "By category"
ZERO = Decimal("0")

# Two rows of four cards: labels on one line, short captions.
KPI_CSS = """
<style>
[class*="st-key-historical_kpis"] [data-testid="stMetricValue"] { font-size: 1.75rem; }
[class*="st-key-historical_kpis"] [data-testid="stMetricLabel"] p {
    font-size: 1.05rem; white-space: nowrap; }
[class*="st-key-historical_kpis"] [data-testid="stMarkdownContainer"] li {
    font-size: 0.92rem; margin-bottom: 0.1rem; }
[class*="st-key-historical_kpis"] [data-testid="stMarkdownContainer"] ul {
    padding-left: 1.1rem; margin-bottom: 0; }
/* Card details toggle: a slim, borderless row under the number (dark or light theme). */
[class*="st-key-historical_kpis"] [data-testid="stExpander"] details {
    border: none; border-top: 1px solid rgba(128, 128, 128, 0.25);
    border-radius: 0; background: transparent; }
[class*="st-key-historical_kpis"] [data-testid="stExpander"] summary {
    padding: 0.35rem 0 0.2rem 0; opacity: 0.75; background: transparent; }
[class*="st-key-historical_kpis"] [data-testid="stExpander"] summary:hover { opacity: 1; }
[class*="st-key-historical_kpis"] [data-testid="stExpander"] summary p {
    font-size: 0.88rem; }
[class*="st-key-historical_kpis"] [data-testid="stExpanderDetails"] {
    padding: 0.1rem 0 0.2rem 0; }
</style>
"""


def saving_fund_order() -> list[str]:
    """Saving funds (not House or Loans out) in their Admin Display order."""
    settings = get_fund_settings()
    spent = set(funds_of_types(settings, SPENT_INTO_TYPES))
    return [f for f in display_order_names(settings) if f not in spent]


def not_savings_funds(funds) -> list[str]:
    """House and Loans out funds (by type), plus the built-in names."""
    return list(dict.fromkeys([*funds_of_types(get_fund_settings(), SPENT_INTO_TYPES),
                               *funds.spent_into]))


def _money(value) -> str:
    return charts.money(float(value))


def md(text: str) -> str:
    """Escape $ for Streamlit markdown: two $ signs would start a math formula."""
    return text.replace("$", "\\$")


def _change(now: float, before: float) -> str | None:
    if not before:
        return None
    return f"{(now - before) / abs(before) * 100:+.2f}%"


def _bullets(lines) -> str:
    """Markdown bullets; a (text, [sub lines]) item gets indented sub bullets."""
    out = []
    for line in lines:
        if isinstance(line, tuple):
            text, subs = line
            out.append(f"- {text}")
            out.extend(f"    - {sub}" for sub in subs)
        else:
            out.append(f"- {line}")
    return md("\n".join(out))


def _count(lines) -> str:
    """How many lines a card's details hold, sub bullets included."""
    n = sum(1 + len(line[1]) if isinstance(line, tuple) else 1 for line in lines)
    return f"{n} line" + ("" if n == 1 else "s")


def _kpis(sel, chart_names) -> None:
    (now, cats, months), before = kpi_period(sel)
    n = months if sel.average else 1
    prev_n = (before[2] if sel.average else 1) if before else 1
    funds = get_funds()
    settings = get_fund_settings()
    retirement_funds = funds_of_types(settings, ("long_term",)) or [funds.retirement]
    long_term_funds = funds_of_types(settings, LONG_TERM_TYPES) or [funds.retirement,
                                                                      funds.medium_term]
    regular_cats, fund_cats = _split_cats(sel)
    by_fund = fund_breakdown(sel)

    def val(amount) -> float:
        return rules.per_month(amount, n)

    def m(amount) -> str:
        return _money(val(amount))

    def cat(cats_, *keys) -> Decimal:
        return sum((cats_.get(chart_names[k], ZERO) for k in keys), ZERO)

    def of(amount, whole, words) -> str:
        p = charts.pct(rules.share(amount, whole))
        return f"{p} of {words}" if p else f"no {words}"

    def of_earning(amount) -> str:
        return of(amount, now.earning, "earning")

    def from_funds(paid: dict[str, Decimal]) -> list[str]:
        """One line per fund that paid, largest first."""
        return [f"From {f}: {m(a)}" for f, a in sorted(paid.items(), key=lambda x: -x[1])
                if a]

    def funds_of(*keys) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for k in keys:
            rules.add_amounts(out, by_fund.get(chart_names[k], {}))
        return out

    def spend_lines(regular: Decimal, paid: dict[str, Decimal]) -> list:
        return [f"From earning: {m(regular)} ({of_earning(regular)})", *from_funds(paid)]

    # Total cash
    cash_lines = [f"Earning: {m(now.earning)}", f"Emergency fund: {m(now.drawdown)}"]

    # Regular spending
    drawn = min(now.drawdown, now.regular_spending)
    from_earning = now.regular_spending - drawn
    all_paid: dict[str, Decimal] = dict(now.house_from_by_fund)
    for fund_amounts in by_fund.values():
        rules.add_amounts(all_paid, fund_amounts)
    non_housing_line = f"Non-housing: {m(now.non_housing)}"
    if before:
        nh_change = _change(val(now.non_housing),
                            rules.per_month(before[0].non_housing, prev_n))
        if nh_change:
            non_housing_line += f" ({nh_change} vs {sel.kpi_key - 1})"
    spend = [f"Housing: {m(now.housing)}", non_housing_line,
             f"From earning: {m(from_earning)} ({of_earning(from_earning)})"]
    if drawn:
        spend.append(f"From Emergency fund: {m(drawn)} (covered "
                     f"{charts.pct(rules.share(drawn, now.regular_spending))} of spending)")
    if now.paid_from_funds:
        spend.append((f"Not included, paid from funds: {m(now.paid_from_funds)}",
                      [line.removeprefix("From ") for line in from_funds(all_paid)]))

    # Monthly saving
    long_term = rules.long_term_saving(now, *long_term_funds)
    saving_lines = [
        f"{of_earning(now.fund_saving)} (saving rate)",
        f"{' + '.join(long_term_funds)}: {m(long_term)} ({of_earning(long_term)} · "
        f"{of(long_term, now.fund_saving, 'saving')})",
    ]

    # Retirement
    retire_saved = sum((now.saved_by_fund.get(f, ZERO) for f in retirement_funds), ZERO)
    retire_one_time = sum((now.direct_income_by_fund.get(f, ZERO) for f in retirement_funds),
                          ZERO)
    moved = rules.moved_in_by_fund(now, retirement_funds)
    retire_lines = [f"From earning: {m(retire_saved)} ({of_earning(retire_saved)})"]
    if retire_one_time:
        retire_lines.append(f"One-time income: {m(retire_one_time)}")
    for fund, amount in sorted(moved.items(), key=lambda x: -x[1]):
        retire_lines.append(f"Moved in from {fund}: {m(amount)}" if amount > 0
                            else f"Moved out to {fund}: -{m(-amount)}")

    # Housing: the monthly deposit from earning, with its change vs the year
    # before (Stage 6a); the card's own change counts fund moves into House too.
    housing_lines = spend_lines(now.housing, now.house_from_by_fund)
    if before:
        deposit_change = _change(val(now.housing), rules.per_month(before[0].housing, prev_n))
        if deposit_change:
            housing_lines.insert(1, f"Monthly deposit vs {sel.kpi_key - 1}: {deposit_change}")

    groups = {"grocery": ("grocery",), "car": ("car", "gas"),
              "giving": ("donation", "gifts")}
    # (title, amount, amount the year before, lines, definition, delta colour, suffix)
    # Card colours, in the same order: charts.CARD_COLORS.
    row1 = [
        ("Total cash", now.total_cash, lambda t, c: t.earning, cash_lines,
         "Monthly earning (income not ticked \"exclude from monthly\", any source) + "
         "money the Emergency fund paid in a short month (Emergency withdrawals with no "
         "linked expense). Withdrawals from other funds are not counted. The change "
         "compares earning with the year before.", "normal", " earning"),
        ("Regular spending", now.regular_spending, lambda t, c: t.regular_spending, spend,
         "Everyday spending from the monthly budget.\n"
         "- **Housing**: the monthly deposit into the House fund.\n"
         "- **Non-housing**: expenses without the fund withdrawal tick (travel never "
         "counts).\n"
         "- **Not included**: spending paid from funds (expenses with the fund withdrawal "
         "tick, fund transfers into House). They are on the Housing and category cards.\n\n"
         "The % uses only the part paid from earning.", "inverse", ""),
        ("Monthly saving", now.fund_saving, lambda t, c: t.fund_saving, saving_lines,
         "\"Saved from\" deposits into every fund except House: the money you saved in, "
         "like the Monthly saving bars in the Saving rate chart.\n"
         "- **Saving rate** = monthly saving ÷ monthly earning.\n"
         "- **Long-term** = funds of type Medium-term and Long-term: % of earning and % "
         "of monthly saving.\n\n"
         "Withdrawals are not taken off, and moving money between funds later does not "
         "change this: it is still in your funds.", "normal", ""),
        ("Retirement saving", rules.retirement_total(now, retirement_funds),
         lambda t, c: rules.retirement_total(t, retirement_funds), retire_lines,
         "Money that went into the Long-term (retirement) funds:\n"
         "- **From earning**: \"saved from\" deposits.\n"
         "- **One-time income** paid straight in.\n"
         "- **Moved in** by fund transfer from other saving funds, minus moved back "
         "out.\n\n"
         "The % uses only the part saved from earning.", "normal", ""),
    ]
    row2 = [
        ("Housing", now.housing + now.house_from_funds,
         lambda t, c: t.housing + t.house_from_funds,
         housing_lines,
         "Monthly deposit into the House fund (from earning) + money moved into House "
         "from other funds (minus moves back). The % uses only the part from earning; "
         "\"Monthly deposit vs\" compares only the monthly deposit with the year before. "
         "Detail on House Expenses.", "inverse", ""),
    ]
    titles = {"grocery": "Grocery", "car": "Car (incl. gas)", "giving": "Giving"}  # group label
    for key, names in groups.items():
        lines = spend_lines(cat(regular_cats, *names), funds_of(*names))
        if len(names) > 1:
            lines.append(("By category", [f"{chart_names[k]}: {m(cat(cats, k))}"
                                          for k in names]))
        row2.append((
            titles[key], cat(cats, *names), (lambda names_: lambda t, c: cat(c, *names_))(names),
            lines,
            "Categories " + " and ".join(chart_names[k] for k in names)
            + ": regular spending (from earning) + expenses paid from a fund. The % uses "
              "only the part from earning.",
            "normal" if key == "giving" else "inverse", "",
        ))
    st.markdown(KPI_CSS + charts.card_css(), unsafe_allow_html=True)
    card_names = iter(charts.CARD_COLORS)
    show_all = st.toggle(
        "Show all card details", key="historical_kpi_details",
        help="Off: each card shows its number, with its breakdown behind a Details "
             "toggle. On: every breakdown is open.")
    for i, row in enumerate((row1, row2)):
        cols = st.container(key=f"historical_kpis_{i}").columns(len(row))
        for col, (title, amount, fn, lines, help_text, color, suffix) in zip(cols, row):
            value = val(amount)
            delta, arrow = None, "auto"
            if before:
                old = rules.per_month(fn(*before[:2]), prev_n)
                delta = _change(rules.per_month(fn(now, cats), n), old)
                delta = delta + suffix if delta else None
                if not old and value:
                    # Nothing the year before: same "new" as the category chart.
                    delta, color, arrow = f"new (nothing in {sel.kpi_key - 1})", "off", "off"
            with col.container(border=True, height="stretch",
                               key=f"historical_card_{next(card_names)}"):
                st.metric(title, _money(value), delta=delta, delta_color=color,
                          delta_arrow=arrow, help=md(help_text))
                if show_all:
                    st.markdown(_bullets(lines))
                else:
                    with st.expander(f"Details ({_count(lines)})"):
                        st.markdown(_bullets(lines))
    if months:
        what = "all years" if sel.kpi_key == ALL_YEARS else str(sel.kpi_key)
        st.caption(f"Cards: {what}, {months} month(s) with data, "
                   + ("average per month." if sel.average else "totals.")
                   + " Every % is a % of monthly earning, counting only the part paid "
                     "from earning. Hover ? for what each card counts; open Details for "
                     "the breakdown."
                   + ("" if sel.kpi_key == ALL_YEARS else f" Change is vs {sel.kpi_key - 1}."))


def _split_cats(sel):
    return combined_split(sel.year_view, kpi_keys(sel))


CHECK_TOTAL = "rgba(127, 127, 127, 0.18)"


def _check_table(sel, facts, funds) -> None:
    house_fund = funds.house
    st.markdown(
        "**Read it top to bottom:** where the money came from, then where it ended "
        "(spent, or kept in your funds).\n"
        "- **New money**: what arrived this year.\n"
        "- **Taken from your savings**: money already in a fund (saved this year or "
        "earlier) and spent this year, e.g. a car repair or a house top-up. It is on "
        "both sides."
    )
    years = sorted(sel.year_view.totals)
    if sel.kpi_key != ALL_YEARS:
        years = [sel.kpi_key]
    checks = {y: rules.money_check(sel.year_view.totals[y]) for y in years}
    # (group shown on its first row, line, amount per year, is a total row)
    rows: list[tuple[str, str, dict, bool]] = []

    def block(group: str, part: str, total_label: str | None) -> None:
        labels = list(dict.fromkeys(l.label for c in checks.values()
                                    for l in getattr(c, part)))
        for i, label in enumerate(labels):
            amounts = {str(y): float(sum((l.amount for l in getattr(c, part)
                                          if l.label == label), ZERO))
                       for y, c in checks.items()}
            rows.append((group if i == 0 else "", label, amounts, False))
        if total_label:
            rows.append(("", total_label, {str(y): float(c.total(getattr(c, part)))
                                           for y, c in checks.items()}, True))

    block("Money in", "new_money", "New money this year")
    block("", "from_savings", "Taken from your savings")
    rows.append(("", "Total money in", {str(y): float(c.total(c.money_in))
                                        for y, c in checks.items()}, True))
    block("Spent", "spent", "Total spent")
    block("Kept", "saved", "Total kept in your funds")
    rows.append(("Check", "Not split yet (in - spent - kept), 0 when every month is split",
                 {str(y): float(c.not_split) for y, c in checks.items()}, True))
    df = pd.DataFrame([{"": g, "Line": label, **amounts} for g, label, amounts, _ in rows])
    totals = [is_total for *_, is_total in rows]
    styled = (df.style
              .format({str(y): "${:,.2f}" for y in years})
              .apply(lambda r: [f"background-color: {CHECK_TOTAL}; font-weight: bold"
                                if totals[r.name] else "" for _ in r], axis=1))
    st.dataframe(styled, hide_index=True, width="stretch", height=35 * (len(df) + 1) + 3,
                 column_config={"": st.column_config.TextColumn(width="small"),
                                "Line": st.column_config.TextColumn(width="large")})
    _fund_table(sel, funds)
    gaps = not_split_months(facts, house_fund, set(years))
    label = (f"Months not fully split ({len(gaps)})" if not gaps.empty
             else "Months not fully split: none, every month adds up")
    with st.expander(label):
        st.caption("Total cash - regular spending - saved into funds, per month. Above 0: "
                   "money not split into funds yet (Monthly Saving Calculation). Below 0: "
                   "split more than the month had. The current month is normal here "
                   "until you split it.")
        if not gaps.empty:
            view = gaps.assign(month=gaps["month"].map(lambda m: m.strftime("%Y-%m")))
            view = view.rename(columns={"month": "Month", "total_cash": "Total cash",
                                        "spending": "Regular spending",
                                        "saved": "Saved into funds", "gap": "Not split"})
            money_cols = ["Total cash", "Regular spending", "Saved into funds", "Not split"]
            st.dataframe(view, hide_index=True, width="stretch", column_config={
                c: st.column_config.NumberColumn(format="$%,.2f") for c in money_cols})


def _fund_table(sel, funds) -> None:
    what = "all years" if sel.kpi_key == ALL_YEARS else str(sel.kpi_key)
    st.subheader(f"Your funds in {what}")
    st.markdown(
        "Per saving fund:\n"
        "- **Deposits** = every deposit into the fund (saved from earning, one-time "
        "income, money other people put in) + money moved in from another saving fund "
        "− money moved out to another saving fund. A move between funds is not "
        "spending.\n"
        "- **Withdrawals** = spending paid from the fund, the Emergency fund for short "
        "months, trips (Traveling Funds), and money moved into House or "
        f"{funds.loans} (minus any moved back).\n"
        "- **Net change** = Deposits − Withdrawals. For **All years** it equals the "
        "fund's balance on Current Saving Status.\n"
        f"- House and {funds.loans} are not savings, so they are not listed."
    )
    order = saving_fund_order()
    df = fund_table_frame(sel, not_savings_funds(funds), order)
    if df.empty:
        st.info("No money went into or out of a saving fund in this period.")
        return
    money_cols = [c for c in df.columns if c != "Fund"]
    total = {"Fund": "Total", **{c: df[c].sum() for c in money_cols}}
    df = pd.concat([df, pd.DataFrame([total])], ignore_index=True)
    last = len(df) - 1
    signed = lambda v: f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"  # noqa: E731
    styled = (df.style.format({c: signed for c in money_cols})
              .apply(lambda r: [f"background-color: {CHECK_TOTAL}; font-weight: bold"
                                if r.name == last else "" for _ in r], axis=1))
    st.dataframe(styled, hide_index=True, width="stretch")


def income_color_names(facts, by: str) -> list[str]:
    """Sources (or payers) used in any year, in the order they were added on
    Admin: each keeps one chart colour whatever period is picked, and unused
    list entries take no colour."""
    pos = 1 if by == "source" else 5  # facts.income: month, source, ..., payer
    used = {row[pos] for row in facts.income if len(row) > pos}
    return [name for name in get_income_color_names(by) if name in used]


def _income_expander(facts, sel) -> None:
    df = income_frame(facts, sel)
    with st.expander("Income by source or payer"):
        if df.empty:
            st.info("No income in this period.")
            return
        by_label = st.segmented_control(
            "Group by", ["Source", "Payer"], default="Source", key="historical_income_by",
            help="Source = what kind of money (Salary, Dividend ...). Payer = who paid "
                 "it (Company A, Bank A ...). Set payers on Admin > Income payers.",
        ) or "Source"
        by = by_label.lower()
        st.caption("Type comes from the \"Exclude from monthly calculation\" tick on "
                   "Earning Input: not ticked = monthly earning (part of the month's "
                   "budget), ticked = one-time, paid straight into a fund. Recurring is "
                   "the \"Regular income\" tick.")
        table = df.groupby([by, "type", "recurring"], as_index=False)["amount"].sum()
        table = table.sort_values(["type", "amount"], ascending=[True, False]).rename(columns={
            by: by_label, "type": "Type", "recurring": "Recurring", "amount": "Amount"})
        st.dataframe(table, hide_index=True, width="stretch",
                     column_config={"Amount": st.column_config.NumberColumn(format="$%,.2f")})
        if by == "payer" and (df["payer"] == PAYER_NOT_SET).any():
            st.caption("(not set) = income saved before payers existed. Fill them on "
                       "Admin > Categories & accounts > Income payers.")
        earning = df[df["type"] == MONTHLY_EARNING]
        if earning[by].nunique() >= 2:
            st.caption(f"Monthly earning by {by}")
            names = income_color_names(facts, by)
            st.plotly_chart(charts.income_chart(earning, sel.labels, by=by, names=names),
                            width="stretch")


def historical_page() -> None:
    st.set_page_config(page_title="Historical Stats", page_icon="💰", layout="wide")
    st.title("Historical Stats")
    st.caption("Travel and Loans out are left out of this page. Trips are paid from "
               "Traveling Funds and shown on Traveling Spending Stats; money saved into "
               "Traveling Funds still counts as saving. Loans out (money lent, or paid "
               "for a friend) is money owed to you: lending, repayments and expenses "
               "paid from it are not spending or income here (Home shows them).")

    funds = get_funds()
    facts = fetch_month_facts()
    if facts is None:
        st.warning("Could not read the database.")
        return
    years = years_with_data(facts)
    if not years:
        st.info("No income, spending or saving recorded yet.")
        return

    c1, c2 = st.columns([3, 2])
    picked = c1.segmented_control(
        "Period", [ALL_YEARS, *[str(y) for y in years]], default=ALL_YEARS,
        key="historical_period",
    ) or ALL_YEARS
    mode = c2.segmented_control(
        "Amounts", [AVERAGE, TOTALS], default=TOTALS, key="historical_mode",
    ) or TOTALS
    year = ALL_YEARS if picked == ALL_YEARS else int(picked)
    sel = select(facts, funds.house, year, average=(mode == AVERAGE),
                 loans_fund=funds.loans)
    if not sel.keys:
        st.info(f"No data in {picked}.")
        return
    by = "per year" if year == ALL_YEARS else "per month"
    st.caption(
        f"View: **{picked}**, {by} · "
        + ("average per month" if sel.average or year != ALL_YEARS else "totals")
    )

    chart_names = get_chart_names()
    _kpis(sel, chart_names)
    _income_expander(facts, sel)

    unit = "/mo" if (sel.average and year == ALL_YEARS) else ""
    role_by_fund = {getattr(funds, role): role for role in ROLES}
    fund_order = saving_fund_order()
    all_funds = list(dict.fromkeys(
        fund_order + sorted({f for t in sel.view.totals.values() for f in t.saved_by_fund})))
    colors = charts.fund_colors(all_funds, role_by_fund)

    st.header("Spending", divider="gray")
    top_left, top_right = st.columns(2)
    with top_left:
        chart1 = st.segmented_control(
            "Chart", [HOUSING_SPLIT, BY_CATEGORY], default=HOUSING_SPLIT,
            key="historical_chart1", label_visibility="collapsed") or HOUSING_SPLIT
        if chart1 == HOUSING_SPLIT:
            st.subheader("Spending: housing vs non-housing")
            st.caption(md("$ and % of that bar's total spending · solid = paid from "
                          "earning (housing = monthly transfer to the house account) · "
                          "hatched = paid from a fund, on top of the part it belongs to"))
            st.plotly_chart(charts.spending_chart(spending_frame(sel), unit),
                            width="stretch")
        else:
            st.subheader("Regular spending by category")
            st.caption(md("The monthly budget per " + ("month" if year != ALL_YEARS
                          else "year") + ": Housing (the monthly house deposit) + each "
                          "non-housing category, from earning only (no fund withdrawals, "
                          "no travel) · hover for $ and % of that bar's regular spending"))
            by_cat = category_month_frame(
                sel, fetch_spending_by_category_month(),
                [chart_names["grocery"], chart_names["food_outside"], chart_names["car"]])
            if by_cat.empty:
                st.info("No regular spending in this period.")
            else:
                st.plotly_chart(charts.category_month_chart(
                    by_cat, unit, sel.labels, fixed={
                        chart_names["grocery"]: charts.GROCERY_COLOR,
                        chart_names["car"]: charts.CAR_COLOR,
                        chart_names["donation"]: charts.DONATION_COLOR,
                    }), width="stretch")

    with top_right:
        st.subheader("Spending by category (non-housing)")
        st.caption(md("**From earning only**: adds up to the non-housing part of the "
                      "Regular spending card. Spending paid from a fund (e.g. a car "
                      "bought from Medium-term) is not here, so one big purchase can't "
                      "change every %; it is the hatched part of the chart on the left "
                      "and on the category cards."))
        first = [chart_names["grocery"], chart_names["food_outside"], chart_names["car"]]
        cats = category_frame(sel, first)
        compare, as_amount = None, False
        if year == ALL_YEARS:
            show = st.segmented_control("Show", ["%", "Amount"], default="%",
                                        key="historical_cat_show",
                                        label_visibility="collapsed") or "%"
            as_amount = show == "Amount"
            st.caption(("Cell = $ spent" + (" per month" if sel.average else "")
                        if as_amount else "Cell = % of that year's non-housing spending")
                       + " · hover for both")
            cat_unit = "/mo" if sel.average else ""
        else:
            compare = str(year - 1) if (year - 1) in sel.year_view.totals else None
            st.caption(f"{year} · {'$ per month' if sel.average else 'total $'} · % of "
                       "non-housing spending"
                       + (f" · change vs {year - 1}, same category: ▲ up, ▼ down, "
                          f"new = nothing in {year - 1}" if compare else ""))
            cat_unit = "/mo" if sel.average else ""
        if cats.empty:
            st.info("No non-housing spending in this period.")
        else:
            st.plotly_chart(charts.category_chart(cats, cat_unit, compare,
                                                  as_amount=as_amount),
                            width="stretch")
    st.header("Cash flow: monthly earning + Emergency fund", divider="gray")
    st.markdown("Your month-to-month cash flow: what you earned (plus the Emergency "
                "fund in a short month), what you spent from it and what you saved. "
                "Fund transfers and spending paid from funds are not in these two "
                "charts.")
    bottom_left, bottom_right = st.columns(2)
    with bottom_left:
        st.subheader("Where each dollar of cash went")
        st.caption("100% = Total cash (earning + Emergency fund) · hover for $")
        dollars = dollar_frame(sel, fund_order)
        if dollars.empty:
            st.info("No Total cash in this period.")
        else:
            st.plotly_chart(charts.dollar_chart(dollars, colors, unit),
                            width="stretch")
    with bottom_right:
        st.subheader("Saving rate")
        long_term_funds = (funds_of_types(get_fund_settings(), LONG_TERM_TYPES)
                           or [funds.retirement, funds.medium_term])
        medium_funds = funds_of_types(get_fund_settings(), ("medium_term",)) or [funds.medium_term]
        long_term = f"Long-term ({' + '.join(long_term_funds)})"
        st.caption("Bars: earning, regular spending and monthly saving ($, left axis) · "
                   "lines: % of "
                   "earning saved (deposits only, right axis)"
                   + ("" if year == ALL_YEARS else " · hover for %"))
        trend = saving_trend_frame(sel, *long_term_funds)
        st.plotly_chart(charts.saving_trend_chart(trend, unit, long_term), width="stretch")
        taken = withdrawn(sel, *medium_funds)
        what = "all years" if year == ALL_YEARS else str(year)
        st.caption(md(f"Taken from {' + '.join(medium_funds)} in {what}: **{_money(taken)}**"))

    st.header("Money in = money out", divider="gray")
    _check_table(sel, facts, funds)



historical_page()
