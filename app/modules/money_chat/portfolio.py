"""Portfolio questions: what it is worth, its gain, your targets, where new money goes.

Rules read these questions, not the model. The figures come from load_signals()
and utils/portfolio_allocation.py, which the Investment Portfolio Dashboard uses,
so the chat repeats that page. "Where should 1000 dollars go?" is arithmetic on
the owner's own targets, never advice about a product.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

import pandas as pd  # type: ignore
from modules.money_chat.answer import Answer
from modules.money_chat.question import Names, read_names
from utils.formatting import money
from utils.portfolio_allocation import (
    DRIFT_POINTS,
    NO_ACCOUNT_TYPE,
    NO_CLASS,
    NO_FUND,
    gain_summary,
)

VALUE, GAIN, TARGET, NEW_MONEY, BIGGEST = "value", "gain", "target", "new money", "biggest"
PAGE = "Investment Portfolio, Dashboard"
# The card that explains each answer (knowledge/investing.yml).
CARDS = {VALUE: "market_value", GAIN: "gain", TARGET: "rebalancing", NEW_MONEY: "new_money",
         BIGGEST: "market_value"}
GROUPS = {"fund_category": ("Fund", NO_FUND), "asset_class": ("Asset class", NO_CLASS),
          "account_type": ("Account type", NO_ACCOUNT_TYPE), "ticker": ("Holding", "")}

_ABOUT = r"\b(portfolio|invest(ments?|ed)|holdings?|positions?|stocks?|etfs?|shares)\b"
_WORTH = r"\b(worth|(market |total |current )?value|how big|size|how much (is|are|do i have))\b"
_GAINED = (r"\b(gain(s|ed)?|loss(es)?|lost|losing|profits?|returns?|perform\w*|winners?|losers?|best|worst"
           r"|up or down|made)\b")
_TARGETS = (r"\b(on|off|under|over|below|above|from|reach|vs|to) (my |the |its )?targets?\b|\brebalanc\w*"
            r"|\b(asset|my|current|portfolio) (mix|allocation)\b|\btarget (mix|allocation|weights?)\b")
_BIG = r"\b(biggest|largest|top|main)\b( \w+)? (holdings?|positions?|investments?|stocks?|etfs?)\b"
_PLACE = r"\b(invest|put|add|allocate|split|divide|contribute|deposit|goes?|where|spread)\b"
_SUM = r"\$ ?(\d[\d,]*(?:\.\d{1,2})?)( ?k\b)?|\b(\d[\d,]*(?:\.\d{1,2})?)( ?k)? ?(?:dollars?|bucks|cad)\b|\b(\d+)( ?k)\b"
# Asks what a word means or how a number is made: a card.
_MEANING = (r"\b(calculat\w*|comput\w*|mean(s|ing)?|definition|explain|often|difference|rule|recorded?|work(ed|s)? out|count(ed|s)?)\b"
            r"|^what('s| is| are) (an? )?(re-?balancing|asset (allocation|mix)|market value|book value)\W*$"
            r"|\bhow do i (get|change|set|record|add|enter)\b")
# Money already moved, or the stock rule: answered elsewhere.
_ELSEWHERE = (r"(?<!should )(?<!can )\bi (put|bought|sold|invested|deposited|spen[dt]|paid)\b|\bdid i (put|buy|sell|invest|deposit|spend)\b"
              r"|\b(to|should i) (buy|sell)\b|\bsignals?\b|\beps\b|\bp ?/ ?e\b")


@dataclass(frozen=True)
class PortfolioRequest:
    topic: str
    by: str | None = None                # a column of GROUPS
    funds: tuple[str, ...] = ()          # empty = all
    account_type: str | None = None      # TFSA, RRSP ...
    amount: float | None = None          # new money
    past: bool = False                   # asks about another time than now


def _amount(text: str) -> float | None:
    found = re.search(_SUM, text)
    if not found:
        return None
    number = next(found[i] for i in (1, 3, 5) if found[i])
    thousands = any(found[i] for i in (2, 4, 6))
    return float(number.replace(",", "")) * (1000 if thousands else 1) or None


def _by(text: str) -> str | None:
    said = re.search(r"\b(by|per|each|every)\b.*?\b(fund|asset class|class|account( type)?|holding|ticker|stock"
                     r"|etf|position)", text)
    if not said:
        return None
    return {"fund": "fund_category", "asset class": "asset_class", "class": "asset_class",
            "account": "account_type", "account type": "account_type"}.get(said[2], "ticker")


def _account_type(text: str) -> str | None:
    found = re.search(r"\b(tfsa|rrsp|fhsa|resp|non-?registered)\b", text)
    return found and ("Non-registered" if found[1].startswith("non") else found[1].upper())


def read_portfolio_question(question: str, names: Names) -> PortfolioRequest | None:
    """None when the question is not about the portfolio as a whole."""
    text = question.lower().strip()
    if re.search(_MEANING, text) or re.search(_ELSEWHERE, text):
        return None
    amount, account_type = _amount(text), _account_type(text)
    about = re.search(_ABOUT, text) is not None
    if re.search(_PLACE, text) and (re.search(r"\bnew money\b", text)
                                    or amount and re.search(r"\b(should|where|how|invest|allocate)\b", text)):
        topic = NEW_MONEY
    elif re.search(_TARGETS, text):
        topic = TARGET
    elif re.search(_BIG, text):
        topic = BIGGEST
    elif re.search(r"\b(unreali[sz]ed|potential|paper) (gains?|loss(es)?|profits?)\b", text) \
            or about and re.search(_GAINED, text):
        topic = GAIN
    elif re.search(r"\bmarket value\b", text) or re.search(_WORTH, text) and (
            about or account_type and re.search(r"\b(worth|value)\b", text)):
        topic = VALUE
    else:
        return None
    return PortfolioRequest(topic, _by(text), tuple(read_names(question, names).get("fund", ())),
                            account_type, amount, _past(text))


def _past(text: str) -> bool:
    return re.search(r"\b(19|20)\d\d\b|\b(last|previous) (year|month|week)\b|\bago\b", text) is not None


def follow_up_portfolio(question: str, before: PortfolioRequest, names: Names) -> PortfolioRequest | None:
    """ "By fund", "only retirement", "and 2500 dollars?": the same question, changed."""
    text = question.lower().strip()
    if len(text.split()) > 7 or re.search(rf"{_MEANING}|{_ELSEWHERE}", text):
        return None
    by, funds = _by(text), tuple(read_names(question, names).get("fund", ()))
    account_type = _account_type(text)
    amount = _amount(text) if before.topic == NEW_MONEY else None
    if by and before.topic in (TARGET, NEW_MONEY):
        return None
    if before.topic == VALUE and re.search(r"\b(of it|that)\b.*\b(gain|profit)\b", text):
        return replace(before, topic=GAIN)
    if not (by or funds or account_type or amount):
        return None
    if account_type and before.topic in (TARGET, NEW_MONEY) or re.search(
            r"\b(balance|spen[dt]\w*|sav(e|ed|ing)|income|deposits?|withdr\w+)\b", text):
        return None
    return replace(before, by=by or before.by, funds=funds or before.funds,
                   account_type=account_type or before.account_type, amount=amount or before.amount,
                   past=_past(text))


def suggestions(request: PortfolioRequest) -> list[str]:
    if request.topic in (VALUE, GAIN):
        others = [f"By {label.lower()}" for column, (label, _) in GROUPS.items() if column != request.by]
        return [*others[:3], "How is that calculated?"]
    if request.topic == NEW_MONEY and request.amount:
        return [f"And {request.amount * 2:g} dollars?", "How is that calculated?"]
    return ["How does that work?"]


# --- the answer ---------------------------------------------------------------

def _points(value: float) -> str:
    return f"{value:+.2f} points"


def _chosen(holdings: pd.DataFrame, request: PortfolioRequest) -> pd.DataFrame:
    if request.funds:
        holdings = holdings[holdings["fund_category"].isin(request.funds)]
    if request.account_type:
        holdings = holdings[holdings["account_type"].fillna("").str.lower()
                            == request.account_type.lower()]
    return holdings


def _groups(holdings: pd.DataFrame, by: str):
    label, empty = GROUPS[by]
    return label, holdings.groupby(holdings[by].fillna(empty))


def _value(holdings: pd.DataFrame, request: PortfolioRequest) -> dict:
    total = float(holdings["market_value_cad"].sum())
    by = "ticker" if request.topic == BIGGEST else request.by or "asset_class"
    label, groups = _groups(holdings, by)
    sums = groups["market_value_cad"].sum().astype(float).sort_values(ascending=False)
    if request.topic == BIGGEST:
        sums = sums.head(10)
    table = pd.DataFrame({label: list(sums.index), "Value": [money(v) for v in sums],
                          "Share": [f"{v / total * 100 if total else 0:.2f}%" for v in sums]})
    lines = []
    if request.topic == BIGGEST and len(sums):
        lines.append(f"Biggest: {sums.index[0]}, {sums.iloc[0] / total * 100:.2f}% of it")
    missing = holdings[holdings["market_value_cad"].isna()]["ticker"]
    if len(missing):
        lines.append(f"Without a price, so left out: {', '.join(missing)}")
    if holdings["is_auto"].fillna(False).astype(bool).any():
        cash = holdings.loc[holdings["is_auto"] == True, "market_value_cad"].sum()  # noqa: E712
        lines.append(f"Of this, account cash: {money(cash)}")
    return {"title": "Your biggest holdings" if request.topic == BIGGEST else "Portfolio value", "values": [("", money(total))], "lines": lines, "table": table}


def _gain(holdings: pd.DataFrame, request: PortfolioRequest) -> dict:
    whole = gain_summary(holdings)
    known = holdings[holdings["gain_cad"].notna() & (holdings["is_auto"] != True)]  # noqa: E712
    known = known[known["book_value_cad"].astype(float) > 0]
    label, groups = _groups(known, request.by or "ticker")
    rows = sorted(((name, float(g["book_value_cad"].sum()), float(g["gain_cad"].sum()))
                   for name, g in groups), key=lambda row: -row[2])
    lines = [f"{whole['pct']:+.2f}% of the {money(whole['book'])} you paid",
             "You have not cashed this out yet. Dividends are not included."]
    if whole["missing"]:
        lines.append(f"Left out, no book price or no price: {whole['missing']} holding(s)")
    return {"title": "Potential gain", "values": [("", money(whole["gain"]))], "lines": lines,
            "table": pd.DataFrame({label: [r[0] for r in rows], "Gain": [money(r[2]) for r in rows],
                                   "Gain %": [f"{r[2] / r[1] * 100:+.2f}%" for r in rows],
                                   "Paid": [money(r[1]) for r in rows]})}


def _planned(allocation: pd.DataFrame, funds: tuple[str, ...]) -> tuple[pd.DataFrame, list[str]]:
    """(rows of funds with a target, funds without one)."""
    if funds:
        allocation = allocation[allocation["fund"].isin(funds)]
    planned = allocation.groupby("fund")["target_pct"].transform("sum") > 0
    return allocation[planned], sorted(set(allocation[~planned]["fund"]))


def _target(allocation: pd.DataFrame, request: PortfolioRequest) -> dict | str:
    rows, without = _planned(allocation, request.funds)
    if rows.empty:
        return ("No target % is set for " + (", ".join(without) or "this") + " yet. Set it on Investment "
                "Portfolio, Investment Strategy.")
    off = rows[rows["gap_pts"].abs() >= DRIFT_POINTS]
    funds = list(dict.fromkeys(rows["fund"]))
    funds_off = [f for f in funds if f in set(off["fund"])]
    headline = "On target" if not funds_off else (
        "Off target" if len(funds) == 1 else f"{len(funds_off)} of {len(funds)} funds off target")
    lines = []
    if len(off):
        far = off.loc[off["gap_pts"].abs().idxmax()]
        lines.append(f"Furthest off: {far['asset_class']} in {far['fund']}, {_points(far['gap_pts'])}")
    lines.append(f"Counts as off target from a gap of: {DRIFT_POINTS:g} points")
    if without:
        lines.append(f"No target set: {', '.join(without)}")
    return {"title": "Your mix and your targets", "values": [("", headline)], "lines": lines,
            "table": pd.DataFrame({
                "Fund": list(rows["fund"]), "Asset class": list(rows["asset_class"]),
                "Now": [f"{v:.2f}%" for v in rows["actual_pct"]],
                "Target": [f"{v:.2f}%" for v in rows["target_pct"]],
                "Gap": [_points(v) for v in rows["gap_pts"]],
                "To reach it": ["on target" if abs(v) < 0.005 else f"{'Buy' if v > 0 else 'Sell'} {money(abs(v))}"
                                for v in rows["to_trade"]]})}


def split_new_money(rows: pd.DataFrame, amount: float) -> dict[str, float]:
    """{asset class: amount} for one fund's allocation rows, without selling.

    Each class's shortfall = its target % of the fund with the new money, minus
    what it holds. The money is shared in proportion to the shortfalls, so the
    class furthest behind gets the most. The parts add up to the cent."""
    total = float(rows["value"].sum()) + amount
    short = {r.asset_class: max(0.0, r.target_pct / 100 * total - r.value)
             for r in rows.itertuples(index=False)}
    needed = sum(short.values())
    parts = {name: round(amount * gap / needed, 2) for name, gap in short.items() if gap > 0.005}
    if parts:
        most = max(parts, key=parts.get)
        parts[most] = round(parts[most] + amount - sum(parts.values()), 2)
    return {name: part for name, part in parts.items() if part > 0}


def _new_money(allocation: pd.DataFrame, request: PortfolioRequest) -> dict | str:
    if not request.amount:
        return "How much is it? For example: *Where should 1000 dollars of new money go?*"
    rows, without = _planned(allocation, request.funds)
    if rows.empty:
        return ("No target % is set for " + (", ".join(without) or "this") + " yet. Set it on Investment "
                "Portfolio, Investment Strategy.")
    lines, table = [], []
    for fund, part in rows.groupby("fund", sort=False):
        for asset_class, value in sorted(split_new_money(part, request.amount).items(), key=lambda p: -p[1]):
            table.append({"Fund": fund, "Asset class": asset_class, "Amount": money(value),
                          "Part": f"{value / request.amount * 100:.2f}%"})
    funds = list(dict.fromkeys(r["Fund"] for r in table))
    if len(funds) > 1:
        lines.append("Each fund has its own plan, so this shows the split if all of it goes into that fund. "
                     "Name a fund to see one.")
    lines += ["Most goes to what is furthest below your own target. Nothing has to be sold.",
              "This is arithmetic on your own targets, not advice."]
    return {"title": "Where new money goes", "lines": lines, "table": pd.DataFrame(table),
            "values": [("", money(request.amount) if len(funds) > 1 else f"Most to {table[0]['Asset class']}")]}


def answer_portfolio(request: PortfolioRequest, signals: dict) -> Answer | str:
    holdings = _chosen(signals["holdings"], request)
    if holdings.empty and request.topic in (VALUE, GAIN, BIGGEST):
        return "I found no holdings for that on the Investment Portfolio page."
    if request.topic in (TARGET, NEW_MONEY):
        result = (_target if request.topic == TARGET else _new_money)(signals["allocation"], request)
    else:
        result = (_gain if request.topic == GAIN else _value)(holdings, request)
    if isinstance(result, str):
        return result
    prices = holdings["price_date"].dropna() if "price_date" in holdings else []
    about = [*request.funds, *([request.account_type] if request.account_type else []),
             "today" if not len(prices) else f"prices of {pd.Timestamp(max(prices)).date()}"]
    if request.past:
        result["lines"].insert(0, "The app keeps no history of your holdings, so this is today's.")
    return Answer(about=" · ".join(about), text_table=True, page=PAGE,
                  meaning="The same holdings, prices and targets as the Investment Portfolio page, in "
                          "Canadian dollars.", **result)
