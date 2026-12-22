"""
live_price_fetch.py — price fetch for the Investment Portfolio page.

Reads every distinct ticker in portfolio_holdings, fetches today's price
 and 52-week high from yfinance and saves the price into etf_prices (one
row per ticker per day, so the days add up to a price history). Individual
stocks also get their EPS figures (trailing / forward EPS, P/E, PEG, EPS
growth) for the EPS check. The live USD->CAD exchange rate is stored under
the reserved ticker FX_TICKER in the same table.

Stocks also get their 5-year median P/E (the "normal P/E" of the value
zones). Tickers = holdings + the active watch list.

Run by the 🔄 Fetch Live Prices button and by the daily job
(`python -m jobs.daily_report`, scheduled with `./prod.sh schedule-prices`).
"""
import math

import pandas as pd  # type: ignore
import yfinance as yf  # type: ignore
import psycopg2  # type: ignore
from datetime import date
from utils.connection import get_db_connection  # type: ignore
from backend.portfolio_backend import FX_TICKER


def fetch_distinct_tickers(asset_type: str | None = None) -> list:
    """Every unique ticker held or on the active watch list (optionally of one
    asset type), so we only fetch what's needed. Cash has no market price."""
    conn = get_db_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor()
        params: list = []
        held = "SELECT ticker, asset_type FROM portfolio_holdings WHERE asset_type <> 'Cash'"
        watched = ("SELECT ticker, asset_type FROM watchlist WHERE is_active"
                   if _has_table(cursor, "watchlist") else "")
        sql = f"SELECT DISTINCT ticker FROM ({held}{' UNION ' + watched if watched else ''}) t"
        if asset_type:
            sql += " WHERE asset_type = %s"
            params.append(asset_type)
        cursor.execute(sql + " ORDER BY ticker", params)
        return [row[0] for row in cursor.fetchall()]
    except psycopg2.Error:
        return []
    finally:
        cursor.close()
        conn.close()


def fetch_live_price(ticker: str):
    """
    Fetches today's most recent close price for a single ticker (or FX
    pair, e.g. 'USDCAD=X') via yfinance. Returns float on success, None on
    failure (ticker delisted, network error, rate limit, etc). Never
    raises — callers should treat None as "skip this one".
    """
    try:
        hist = yf.Ticker(ticker).history(period="1d")
        if hist.empty:
            return None
        return float(hist["Close"].iloc[-1])
    except Exception:
        return None


def _has_table(cursor, name: str) -> bool:
    cursor.execute("SELECT to_regclass(%s) IS NOT NULL", [f"public.{name}"])
    return bool(cursor.fetchone()[0])


def _naive(index):
    """A DatetimeIndex without time zone (Yahoo sends exchange-local times)."""
    index = pd.DatetimeIndex(pd.to_datetime(index))
    return index.tz_localize(None) if index.tz is not None else index


# Fewer quarterly P/E points than this (2 years): no normal P/E.
MIN_PE_POINTS = 8


def normal_pe_from(closes, reported_eps):
    """5-year median P/E: for each quarterly report in the last 5 years with a
    positive trailing 12-month EPS (that quarter + the 3 before), the close on
    or after the report day / that EPS. None with under MIN_PE_POINTS points.

    closes: daily closes (DatetimeIndex); reported_eps: quarterly reported EPS
    (DatetimeIndex, any order; NaN = not reported yet)."""
    if closes is None or reported_eps is None or len(closes) == 0:
        return None
    eps = pd.to_numeric(pd.Series(reported_eps), errors="coerce").dropna()
    if eps.empty:
        return None
    eps.index = _naive(eps.index)
    ttm = eps.sort_index().rolling(4).sum().dropna()
    prices = pd.Series(closes).dropna()
    prices.index = _naive(prices.index)
    prices = prices.sort_index()
    start = prices.index[-1] - pd.Timedelta(days=round(5 * 365.25))
    points = []
    for day, earnings in ttm.items():
        if earnings <= 0 or day < start:
            continue
        after = prices[prices.index >= day]
        if after.empty:
            continue
        points.append(float(after.iloc[0]) / float(earnings))
    if len(points) < MIN_PE_POINTS:
        return None
    return round(float(pd.Series(points).median()), 2)


def fetch_normal_pe(ticker: str):
    """A stock's 5-year median P/E from Yahoo (5 years of prices + quarterly
    reported EPS), or None. Never raises."""
    try:
        stock = yf.Ticker(ticker)
        closes = stock.history(period="5y")["Close"]
        dates = stock.get_earnings_dates(limit=28)
        if dates is None or "Reported EPS" not in dates:
            return None
        return normal_pe_from(closes, dates["Reported EPS"])
    except Exception:
        return None


def upsert_normal_pe(ticker: str, value) -> bool:
    conn = get_db_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO portfolio_ticker_meta (ticker, normal_pe_5y) VALUES (%s, %s) "
            "ON CONFLICT (ticker) DO UPDATE SET normal_pe_5y = EXCLUDED.normal_pe_5y",
            (ticker, value))
        conn.commit()
        return True
    except psycopg2.Error:
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def high_from_history(hist):
    """(52-week high, its date) from a 1-year daily history: the highest
    daily High. (None, None) when the history has no High column or rows."""
    if hist is None or hist.empty or "High" not in hist:
        return None, None
    highs = hist["High"].dropna()
    if highs.empty:
        return None, None
    when = highs.idxmax()
    return float(highs.max()), (when.date() if hasattr(when, "date") else None)


def fetch_price_and_high(ticker: str):
    """(latest close, 52-week high, date of that high) from one 1-year
    daily history call. Any part can be None; never raises."""
    try:
        hist = yf.Ticker(ticker).history(period="1y")
        if hist.empty:
            return None, None, None
        high, when = high_from_history(hist)
        return float(hist["Close"].dropna().iloc[-1]), high, when
    except Exception:
        return None, None, None


def _number(value):
    """A finite float, or None (Yahoo sends None, 'Infinity' or NaN for gaps)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def eps_from_info(info: dict | None, price: float | None = None) -> dict:
    """EPS figures for the EPS check from a yfinance `Ticker.info` dict.

    Growth is yearly EPS growth in % (Yahoo gives a fraction: 0.12 = 12%).
    P/E falls back to price / trailing EPS when Yahoo has none and EPS > 0.
    Missing figures are None; never raises."""
    info = info or {}
    trailing = _number(info.get("trailingEps"))
    forward = _number(info.get("forwardEps"))
    pe = _number(info.get("trailingPE"))
    if pe is None and price and trailing and trailing > 0:
        pe = price / trailing
    peg = _number(info.get("trailingPegRatio"))
    if peg is None:
        peg = _number(info.get("pegRatio"))
    growth = _number(info.get("earningsGrowth"))
    if growth is None:
        growth = _number(info.get("earningsQuarterlyGrowth"))
    return {
        "eps_trailing": trailing,
        "eps_forward": forward,
        "pe_ratio": round(pe, 2) if pe is not None else None,
        "peg_ratio": round(peg, 2) if peg is not None else None,
        "eps_growth_pct": round(growth * 100, 2) if growth is not None else None,
    }


def fetch_eps(ticker: str, price: float | None = None) -> dict | None:
    """EPS figures for one stock from Yahoo Finance, or None on any failure."""
    try:
        figures = eps_from_info(yf.Ticker(ticker).info, price)
    except Exception:
        return None
    return figures if any(v is not None for v in figures.values()) else None


def upsert_eps(ticker: str, figures: dict) -> bool:
    """Store a stock's EPS figures on its portfolio_ticker_meta row."""
    conn = get_db_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO portfolio_ticker_meta (ticker, eps_trailing, eps_forward, pe_ratio,
                                               peg_ratio, eps_growth_pct, eps_as_of)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (ticker) DO UPDATE
            SET eps_trailing = EXCLUDED.eps_trailing,
                eps_forward = EXCLUDED.eps_forward,
                pe_ratio = EXCLUDED.pe_ratio,
                peg_ratio = EXCLUDED.peg_ratio,
                eps_growth_pct = EXCLUDED.eps_growth_pct,
                eps_as_of = EXCLUDED.eps_as_of
            """,
            (ticker, figures["eps_trailing"], figures["eps_forward"], figures["pe_ratio"],
             figures["peg_ratio"], figures["eps_growth_pct"], date.today()),
        )
        conn.commit()
        return True
    except psycopg2.Error:
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def upsert_52w_high(ticker: str, high: float, when) -> bool:
    """Store the 52-week high on the ticker's portfolio_ticker_meta row."""
    conn = get_db_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO portfolio_ticker_meta (ticker, high_52w, high_52w_date, high_52w_as_of)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (ticker) DO UPDATE
            SET high_52w = EXCLUDED.high_52w,
                high_52w_date = EXCLUDED.high_52w_date,
                high_52w_as_of = EXCLUDED.high_52w_as_of
            """,
            (ticker, high, when, date.today()),
        )
        conn.commit()
        return True
    except psycopg2.Error:
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def upsert_latest_price(ticker: str, price: float) -> bool:
    """
    Stores today's price per ticker (or FX pair): one row per day, so a
    second fetch on the same day overwrites it via ON CONFLICT and earlier
    days stay as the price history.
    """
    conn = get_db_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO etf_prices (ticker, price_date, close)
            VALUES (%s, %s, %s)
            ON CONFLICT (ticker, price_date)
            DO UPDATE SET close = EXCLUDED.close
            """,
            (ticker, date.today(), price),
        )
        conn.commit()
        return True
    except psycopg2.Error:
        conn.rollback()
        return False
    finally:
        cursor.close()
        conn.close()


def run_manual_price_fetch() -> dict:
    """
    Orchestrates the whole button click: get tickers you own, fetch each
    one's live price, save it — then fetch the live USD->CAD FX rate too,
    so every chart's CAD-equivalent totals stay current. Returns a summary
    dict so the page can show a clear success/error message instead of
    guessing what happened.
    """
    tickers = fetch_distinct_tickers()

    result = {
        "total": len(tickers),
        "success": 0,
        "failed": [],
        "tickers_fetched": [],
        "fx_rate": None,
        "fx_fetched": False,
        "eps_fetched": [],
        "eps_failed": [],
        "normal_pe_missing": [],
    }
    stocks = set(fetch_distinct_tickers("Stock"))

    for ticker in tickers:
        # One call gives today's price and the 52-week high (dip-buy steps).
        price, high, when = fetch_price_and_high(ticker)
        if high is not None:
            upsert_52w_high(ticker, high, when)
        if price is None:
            result["failed"].append(ticker)
            continue

        if upsert_latest_price(ticker, price):
            result["success"] += 1
            result["tickers_fetched"].append((ticker, price))
        else:
            result["failed"].append(ticker)
        if ticker in stocks:
            figures = fetch_eps(ticker, price)
            if figures and upsert_eps(ticker, figures):
                result["eps_fetched"].append(ticker)
            else:
                result["eps_failed"].append(ticker)
            normal = fetch_normal_pe(ticker)
            if normal is not None:
                upsert_normal_pe(ticker, normal)
            else:
                result["normal_pe_missing"].append(ticker)

    # FX rate — fetched every click regardless of how many holdings exist,
    # since it's needed for CAD-equivalent totals across the whole dashboard.
    fx_rate = fetch_live_price(FX_TICKER)
    if fx_rate is not None and upsert_latest_price(FX_TICKER, fx_rate):
        result["fx_rate"] = fx_rate
        result["fx_fetched"] = True

    return result