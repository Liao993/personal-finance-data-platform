"""Stock questions: EPS, P/E and buy signals of your holdings and watch list.

Rules read these questions, not the model: the words are few and clear, and a
ticker must be read exactly. The figures and the signal come from
load_signals(), which the Investment Portfolio Dashboard and the daily report
use too, so the chat repeats your own rule and never gives advice of its own.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

import pandas as pd  # type: ignore
from modules.money_chat.answer import Answer
from modules.money_chat.question import is_follow_up
from utils.portfolio_allocation import is_signal

EPS, PE, SIGNAL = "eps", "pe", "signal"
PAGE = "Investment Portfolio, Dashboard, All holdings"

_EPS = r"\beps\b|\bearnings? per share\b"
_PE = r"\bp ?/ ?e\b|\bpe ratios?\b|\bprice[- ]to[- ]earnings?\b"
_SIGNAL = (r"\b(buy|sell|dip)[- ]?(signal|step|zone|price|level)s?\b|\bworth buying\b"
           r"|\bbuy below\b|\b52[- ]?w(ee)?k high\b")
_STOCKS, _ETFS = r"\b(stocks?|shares?|compan(y|ies))\b", r"\betfs?\b"
_LISTS = r"\b(tickers?|watch ?list|portfolio|holdings?)\b"
# Only about a stock when a stock word or a ticker is there too ("buy a car" is not).
_TRADE = r"\b(buy|sell|add|signals?|cheap|expensive|(over|under)valued|prices?)\b"
# Money you already moved: a question for the metrics.
_MONEY = r"\b(did|have) i\b|\bi (spen[dt]|paid|pay|bought|sold|invest(ed)?)\b"
# Every word of a stock question that is not a name.
_KNOWN = set("""a about above add all am an and any are at be below buy buying can cheap
close compare current currently do does dip each earning earnings eps etf etfs every
expensive for forward from give good have high higher highest holding holdings how i if in is it its
latest level list low lower lowest me month much my need normal now of on or over overvalued own
p e pe per portfolio price prices ratio ratios right sell share shares should show signal
signals step steps stock stocks tell than that the their them there these they this ticker
tickers time to today trailing undervalued up us versus vs watch watchlist week what whats when
which with worth year you zone zones 12 52 company companies""".split())
_SUFFIXES = r"\b(inc|corp(oration)?|ltd|limited|co|company|plc|etf|the)\b"


@dataclass(frozen=True)
class StockRequest:
    topic: str | None                # None: a ticker is named, but not what about it
    tickers: tuple[str, ...] = ()    # empty = all
    kind: str | None = None          # "Stock" or "ETF" only
    unknown: str = ""                # a name that is not one of yours
    past: bool = False               # asks about another time than now
    selling: bool = False


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.lower()))


def _said(question: str, ticker: str, name: str | None, about_stocks: bool) -> bool:
    symbol = ticker.split(".")[0]
    shouting = question.isupper()
    if re.search(rf"(?<!\w){re.escape(symbol)}(?!\w)", question) and not shouting:
        return True
    # In small letters a ticker can be a normal word (COST, ALL), so the
    # question must be about stocks already.
    if not about_stocks:
        return False
    text = _plain(question)
    if symbol.lower() not in _KNOWN and re.search(rf"\b{re.escape(symbol.lower())}\b", text):
        return True
    words = _plain(re.sub(_SUFFIXES, " ", (name or "").lower())).split()
    if not words:
        return False
    return " ".join(words) in text or (
        len(words[0]) > 3 and re.search(rf"\b{re.escape(words[0])}\b", text) is not None)


def read_stock_question(question: str, tickers: dict[str, str | None],
                        before: StockRequest | None = None) -> StockRequest | None:
    """None when the question is not about a stock or ETF. ``tickers`` =
    {ticker: company name} of your holdings and watch list."""
    text = question.lower()
    listed = re.search(f"{_STOCKS}|{_ETFS}|{_LISTS}", text) is not None
    if re.search(_EPS, text):
        topic = EPS
    elif re.search(_PE, text) or (listed and re.search(r"\bpe\b", text)):
        topic = PE
    elif re.search(_SIGNAL, text) or (listed and re.search(_TRADE, text)):
        topic = SIGNAL
    else:
        topic = None
    if re.search(_MONEY, text):
        return None
    about = topic is not None or re.search(r"\b(buy|sell)\b", text) is not None
    named = tuple(t for t, name in tickers.items() if _said(question, t, name, about))
    if topic is None and named and re.search(_TRADE, text):
        topic = SIGNAL
    past = re.search(r"\b(19|20)\d\d\b|\b(last|previous|since|ago|history|was|were)\b", text) is not None
    selling = re.search(r"\bsell(ing)?\b", text) is not None
    if before and is_follow_up(question) and (topic or named or past):
        return replace(before, topic=topic or before.topic, tickers=named or before.tickers,
                       kind=None if named else before.kind, unknown="", past=past,
                       selling=selling)
    if topic is None:
        return StockRequest(None, named) if named else None
    stock, etf = re.search(_STOCKS, text), re.search(_ETFS, text)
    kind = None if named or bool(stock) == bool(etf) else "Stock" if stock else "ETF"
    left = [] if named else [w for w in re.findall(r"[^\W_]+(?:\.[A-Za-z]+)?", question)
                             if w.lower() not in _KNOWN and not w.isdigit()]
    return StockRequest(topic, named, kind, " ".join(left), past, selling)


# --- the answer ---------------------------------------------------------------

def _number(value) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(value) else value


def _price(value, currency) -> str:
    value = _number(value)
    if value is None:
        return "no data"
    sign = "-" if value < 0 else ""
    return f"{sign}{'US$' if currency == 'USD' else '$'}{abs(value):,.2f}"


def _pe(row) -> str:
    pe = _number(row["pe_now"])
    return "no data" if pe is None else f"{pe:.1f} ({row['pe_basis']})"


def _versus_normal(row) -> str:
    gap = _number(row["pe_vs_normal_pct"])
    if gap is None:
        return "no data"
    return f"{abs(gap):.0f}% {'below' if gap < 0 else 'above'}"


def _signal(row) -> str:
    """The same words as the page's Action column."""
    return row["dip_action"] or "No signal"


def _lines(row, topic: str) -> list[str]:
    currency = row["currency"]
    normal = _number(row["normal_pe_used"])
    stock = row["asset_type"] == "Stock"
    if not stock and topic != SIGNAL:
        return [f"{row['ticker']} is an ETF. Your rule for ETFs uses the 52-week high, "
                "so the app keeps no EPS or P/E for it."]
    lines = []
    if topic == EPS:
        growth = _number(row["eps_growth_pct"])
        lines = [f"Forward EPS (next year, expected): {_price(row['eps_forward'], currency)}",
                 "Yearly EPS growth: " + ("no data" if growth is None else f"{growth:+.2f}%"),
                 f"P/E now: {_pe(row)}"]
    elif topic == PE or stock:
        lines = [f"P/E now: {_pe(row)}"] if topic == SIGNAL else []
        lines += [f"Normal P/E: {'no data' if normal is None else f'{normal:.1f}'}",
                  f"Compared with normal: {_versus_normal(row)}"]
        if topic == PE:
            lines.append(f"EPS (12 months): {_price(row['eps_trailing'], currency)}")
    if topic == SIGNAL:
        if not stock and (depth := _number(row["from_high_pct"])) is not None:
            lines.append(f"{abs(depth):.2f}% below its 52-week high "
                         f"({_price(row['high_52w'], currency)})")
        lines.insert(0, f"Price: {_price(row['current_price'], currency)}")
        if _number(row["buy_below"]) is not None:
            lines.append(f"Buy below: {_price(row['buy_below'], currency)}")
        if _number(row["next_below"]) is not None:
            lines.append(f"Next level: {_number(row['next_buy_pct']):g}% below "
                         f"{_price(row['next_below'], currency)}")
    return lines


def _headline(row, topic: str) -> str:
    if topic == SIGNAL:
        return _signal(row)
    if row["asset_type"] != "Stock":
        return "Not used for ETFs"
    return _price(row["eps_trailing"], row["currency"]) if topic == EPS else _pe(row)


def _table(rows: pd.DataFrame, topic: str) -> pd.DataFrame:
    each = [row for _, row in rows.iterrows()]
    table = {"Ticker": rows["ticker"].tolist()}
    if rows["ticker"].duplicated().any():  # the size cap is per fund
        table["Fund"] = rows["fund_category"].fillna("(No fund)").tolist()
    if topic == EPS:
        table |= {"EPS (12 months)": [_price(r["eps_trailing"], r["currency"]) for r in each],
                  "Forward EPS": [_price(r["eps_forward"], r["currency"]) for r in each]}
    elif topic == PE:
        table |= {"P/E now": [_pe(r) for r in each],
                  "Normal P/E": ["no data" if (n := _number(r["normal_pe_used"])) is None
                                 else f"{n:.1f}" for r in each],
                  "Compared with normal": [_versus_normal(r) for r in each]}
    else:
        table |= {"Signal": [_signal(r) for r in each],
                  "Price": [_price(r["current_price"], r["currency"]) for r in each],
                  "Buy below": [_price(r["buy_below"], r["currency"]) for r in each]}
    return pd.DataFrame(table)


TITLES = {EPS: "EPS, last 12 months", PE: "P/E", SIGNAL: "Buy signal"}
MEANINGS = {
    EPS: "Earnings per share: the company's profit of the last 12 months divided by its shares.",
    PE: "Price divided by earnings per share. Forward uses the expected EPS, trailing the last "
        "12 months. Normal P/E is your own from the watch list, else the 5-year median.",
    SIGNAL: "Your rule from the Investment Strategy page. Stocks: earnings check, then P/E "
            "compared with normal, then the size cap. ETFs: how far the price is below the "
            "52-week high.",
}


def _as_of(rows: pd.DataFrame, topic: str) -> str:
    dates = pd.to_datetime(rows["eps_as_of" if topic == EPS else "price_date"],
                           errors="coerce").dropna()
    if dates.empty:
        return "not fetched yet"
    first, last = f"{dates.min():%Y-%m-%d}", f"{dates.max():%Y-%m-%d}"
    return f"fetched {last}" if first == last else f"fetched {first} to {last}"


def answer_stocks(request: StockRequest, signals: pd.DataFrame) -> Answer | str:
    """The card, or a sentence when there is nothing to show. ``signals`` =
    load_signals()["signals"]."""
    if request.topic is None:
        return (f"I know the EPS, P/E and buy signal of {', '.join(request.tickers)}. For its "
                "value or gain, open Investment Portfolio.")
    topic = request.topic
    rows = signals[signals["asset_type"].isin(["Stock", "ETF"])]
    if request.tickers:
        rows = rows[rows["ticker"].isin(request.tickers)]
    elif request.kind or topic != SIGNAL:
        rows = rows[rows["asset_type"] == (request.kind or "Stock")]
    if request.kind == "ETF" and topic != SIGNAL:
        return "Your rule for ETFs uses the 52-week high, so the app keeps no EPS or P/E for them."
    rows = rows.drop_duplicates(["fund_category", "ticker"])
    if rows.empty:
        return "There is nothing to show: no matching ticker in your holdings or watch list."
    buying = rows.apply(is_signal, axis=1).astype(bool)
    order = pd.DataFrame({"buy": ~buying, "near": ~rows["near"].eq(True), "ticker": rows["ticker"]})
    rows = rows.loc[order.sort_values(["buy", "near", "ticker"]).index]

    notes = []
    if request.unknown:
        notes.append(f"I don't know “{request.unknown}”, so this shows all of yours. To ask "
                     "about another ticker, add it to the watch list on Investment Strategy.")
    if request.past:
        notes.append("The app keeps only the latest EPS and P/E, so this is not from another date.")
    if request.selling:
        notes.append("Your rule only says when to buy. It has no sell signal.")
    one = len(rows) == 1
    if one:
        row = rows.iloc[0]
        headline, lines = _headline(row, topic), _lines(row, topic)
    elif topic == SIGNAL:
        buys = list(dict.fromkeys(rows.loc[buying[rows.index], "ticker"]))
        headline = f"{len(buys)} at a buy price"
        lines = [", ".join(buys)] if buys else []
    else:
        headline, lines = f"{rows['ticker'].nunique()} tickers", []
    if topic == SIGNAL:
        notes.append("This follows your own rule. It is not advice.")
    who = ", ".join(dict.fromkeys(rows["ticker"])) if request.tickers else (
        "your ETFs" if request.kind == "ETF" else
        "your stocks" if request.kind == "Stock" or topic != SIGNAL else "your stocks and ETFs")
    return Answer(
        title=TITLES[topic], about=f"{who} · {_as_of(rows, topic)}",
        values=[("", headline)], lines=[*lines, *notes],
        table=None if one else _table(rows, topic), text_table=True,
        page=PAGE, meaning=MEANINGS[topic],
    )
