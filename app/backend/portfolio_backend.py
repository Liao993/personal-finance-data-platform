import streamlit as st  # type: ignore
from utils.connection import get_db_connection  # type: ignore
import psycopg2  # type: ignore
import pandas as pd  # type: ignore

# Reserved "ticker" used to store the latest USD->CAD FX rate inside the
# same etf_prices table that holds security prices. This avoids a schema
# migration — etf_prices already allows any VARCHAR(20) ticker and only
# requires (ticker, price_date) to be unique, and the live-fetch button
# already only writes ticker/price_date/close.
FX_TICKER = "USDCAD=X"


def _table_exists(cursor, table_name: str) -> bool:
    cursor.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
    return cursor.fetchone()[0] is not None


def _get_latest_usd_cad_rate(cursor):
    """
    Reads the most recently fetched USD->CAD rate from etf_prices, where
    it's stored under the reserved ticker FX_TICKER. Returns None if
    etf_prices doesn't exist yet, or no rate has been fetched yet.
    """
    if not _table_exists(cursor, "etf_prices"):
        return None
    cursor.execute(
        """
        SELECT close FROM etf_prices
        WHERE ticker = %s
        ORDER BY price_date DESC
        LIMIT 1
        """,
        (FX_TICKER,),
    )
    row = cursor.fetchone()
    return float(row[0]) if row and row[0] is not None else None


def fetch_usd_cad_rate():
    """
    Public helper so the UI (banners, captions) can show the FX rate
    currently being used for CAD-equivalent calculations, without pulling
    the whole holdings DataFrame.
    """
    conn = get_db_connection()
    if not conn:
        return None
    try:
        cursor = conn.cursor()
        return _get_latest_usd_cad_rate(cursor)
    except psycopg2.Error:
        return None
    finally:
        cursor.close()
        conn.close()


def add_book_values(df: pd.DataFrame, usd_cad_rate) -> None:
    """book_value (holding currency), book_value_cad and gain_cad (market value
    − book value, CAD) per holding. Cash: book value = the amount. Unknown
    average book price = empty. USD book values use TODAY's rate (no past
    exchange rates are kept), so gains on USD holdings are approximate."""
    is_cash = df["asset_type"] == "Cash"
    price = df["avg_book_price"].where(~is_cash, 1.0)
    df["book_value"] = df["units"] * price
    rate = pd.Series(
        [1.0 if c == "CAD" else (usd_cad_rate if c == "USD" and usd_cad_rate else None)
         for c in df["currency"]],
        index=df.index, dtype="float64",
    )
    df["book_value_cad"] = df["book_value"] * rate
    df["gain_cad"] = df["market_value_cad"].astype("float64") - df["book_value_cad"]


def fetch_all_holdings(account_filter: str = None) -> pd.DataFrame:
    """
    Fetches all holdings joined to the latest known price for each ticker,
    plus a market_value_cad column normalized to CAD so percentages and
    totals are comparable across USD and CAD holdings.

    No cost basis / gain-loss is computed — holdings are bought in batches
    without a tracked purchase price, so this returns live market value only.

    Defensive: checks etf_prices exists before joining to it. If it doesn't
    exist yet, current_price, market_value, and market_value_cad come back
    as NULL rather than raising "relation does not exist".
    """
    conn = get_db_connection()
    if not conn:
        st.info("Database connection failed, cannot retrieve data.")
        return pd.DataFrame()
    try:
        cursor = conn.cursor()

        if _table_exists(cursor, "etf_prices"):
            base_query = """
                WITH latest_price AS (
                    SELECT DISTINCT ON (ticker)
                        ticker, close AS latest_close, price_date
                    FROM etf_prices
                    WHERE ticker != %s
                    ORDER BY ticker, price_date DESC
                )
                SELECT
                    h.id,
                    h.ticker,
                    h.asset_type,
                    h.account_name,
                    h.units,
                    h.currency,
                    h.etf_category,
                    h.stock_category,
                    h.purpose,
                    h.notes,
                    h.fund_category,
                    h.asset_class,
                    h.avg_book_price,
                    -- Cash: units = the amount, so the price is 1.
                    CASE WHEN h.asset_type = 'Cash' THEN 1 ELSE lp.latest_close END
                        AS current_price,
                    lp.price_date,
                    h.units * CASE WHEN h.asset_type = 'Cash' THEN 1
                                   ELSE lp.latest_close END AS market_value,
                    m.high_52w,
                    m.high_52w_date,
                    m.high_52w_as_of,
                    m.eps_trailing,
                    m.eps_forward,
                    m.pe_ratio,
                    m.peg_ratio,
                    m.eps_growth_pct,
                    m.eps_as_of,
                    m.normal_pe_5y,
                    acc.account_type
                FROM portfolio_holdings h
                LEFT JOIN latest_price lp ON lp.ticker = h.ticker
                LEFT JOIN portfolio_ticker_meta m ON m.ticker = h.ticker
                LEFT JOIN accounts acc ON acc.name = h.account_name
            """
            params = [FX_TICKER]
        else:
            # etf_prices doesn't exist yet — return holdings with NULL
            # price/value instead of crashing.
            base_query = """
                SELECT
                    h.id,
                    h.ticker,
                    h.asset_type,
                    h.account_name,
                    h.units,
                    h.currency,
                    h.etf_category,
                    h.stock_category,
                    h.purpose,
                    h.notes,
                    h.fund_category,
                    h.asset_class,
                    h.avg_book_price,
                    NULL::NUMERIC AS current_price,
                    NULL::DATE AS price_date,
                    NULL::NUMERIC AS market_value,
                    NULL::NUMERIC AS high_52w,
                    NULL::DATE AS high_52w_date,
                    NULL::DATE AS high_52w_as_of,
                    NULL::NUMERIC AS eps_trailing,
                    NULL::NUMERIC AS eps_forward,
                    NULL::NUMERIC AS pe_ratio,
                    NULL::NUMERIC AS peg_ratio,
                    NULL::NUMERIC AS eps_growth_pct,
                    NULL::DATE AS eps_as_of,
                    NULL::NUMERIC AS normal_pe_5y,
                    acc.account_type
                FROM portfolio_holdings h
                LEFT JOIN accounts acc ON acc.name = h.account_name
            """
            params = []

        if account_filter:
            base_query += " WHERE h.account_name ILIKE %s"
            params.append(f"%{account_filter}%")
        base_query += " ORDER BY h.account_name, h.ticker"

        cursor.execute(base_query, params)
        cols = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        df = pd.DataFrame(rows, columns=cols)

        # Ensure numeric columns are floats (psycopg2 returns Decimal for NUMERIC)
        for col in ("units", "current_price", "market_value", "avg_book_price", "high_52w",
                    "eps_trailing", "eps_forward", "pe_ratio", "peg_ratio",
                    "eps_growth_pct", "normal_pe_5y"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # --- CAD-normalized market value, used by every chart's % math ---
        usd_cad_rate = _get_latest_usd_cad_rate(cursor)
        if not df.empty:
            def _to_cad(row):
                if pd.isna(row["market_value"]):
                    return None
                if row["currency"] == "CAD":
                    return row["market_value"]
                if row["currency"] == "USD" and usd_cad_rate:
                    return row["market_value"] * usd_cad_rate
                return None  # USD holding but no FX rate fetched yet

            df["market_value_cad"] = df.apply(_to_cad, axis=1)
            add_book_values(df, usd_cad_rate)
        else:
            for col in ("market_value_cad", "book_value", "book_value_cad", "gain_cad"):
                df[col] = pd.Series(dtype="float64")

        return df
    except psycopg2.Error as e:
        st.error(f"Error retrieving holdings: {e}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


def fetch_last_price_update():
    """
    Returns the most recent price_date across all SECURITY tickers in
    etf_prices (excludes the reserved FX_TICKER row), formatted as a
    string. Returns None if etf_prices doesn't exist yet or has no
    security rows.
    """
    conn = get_db_connection()
    if not conn:
        return None
    try:
        cursor = conn.cursor()
        if not _table_exists(cursor, "etf_prices"):
            return None

        cursor.execute(
            "SELECT MAX(price_date) FROM etf_prices WHERE ticker != %s",
            (FX_TICKER,),
        )
        result = cursor.fetchone()
        if result and result[0]:
            return str(result[0])
        return None
    except psycopg2.Error:
        return None
    finally:
        cursor.close()
        conn.close()

# ---------------------------------------------------------------------------
# Target allocation: % of each fund's market value per asset class
# ---------------------------------------------------------------------------
def fetch_investment_funds() -> list[str]:
    """Funds ticked "Investment fund" in Admin > Funds (visible ones)."""
    conn = get_db_connection()
    if not conn:
        return []
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT name FROM fund_categories WHERE is_investment_fund AND is_active"
            )
            return [row[0] for row in cursor.fetchall()]
    except psycopg2.Error as e:
        st.error(f"Error reading investment funds: {e}")
        return []
    finally:
        conn.close()


def fetch_account_cash() -> pd.DataFrame:
    """Each investment fund's balance in accounts ticked "Cash on Portfolio"
    (mart_portfolio_account_cash, live from Current Saving). Empty when none."""
    from utils.marts import read_mart  # late import: keeps this module light for tests

    df = read_mart(
        "SELECT fund, account_name, account_type, asset_class, balance "
        "FROM {schema}.mart_portfolio_account_cash ORDER BY account_name, fund"
    )
    if df is None:
        return pd.DataFrame(columns=["fund", "account_name", "account_type",
                                     "asset_class", "balance"])
    return df


def fetch_targets() -> pd.DataFrame:
    """fund_category, asset_class, target_pct (Decimal) for every saved target."""
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame(columns=["fund_category", "asset_class", "target_pct"])
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT fund_category, asset_class, target_pct "
            "FROM fund_asset_targets ORDER BY fund_category, asset_class"
        )
        return pd.DataFrame(cursor.fetchall(),
                            columns=["fund_category", "asset_class", "target_pct"])
    except psycopg2.Error as e:
        st.error(f"Error retrieving targets: {e}")
        return pd.DataFrame(columns=["fund_category", "asset_class", "target_pct"])
    finally:
        conn.close()


def write_fund_targets(cursor, fund: str, targets: dict) -> None:
    """Replace one fund's targets with `targets` = {asset class: pct}. 0% is
    stored as no row; other funds are untouched. The caller commits."""
    cursor.execute("DELETE FROM fund_asset_targets WHERE fund_category = %s", [fund])
    for asset_class, pct in sorted(targets.items()):
        if pct and pct > 0:
            cursor.execute(
                "INSERT INTO fund_asset_targets (fund_category, asset_class, target_pct) "
                "VALUES (%s, %s, %s)",
                [fund, asset_class, pct],
            )


def save_fund_targets(fund: str, targets: dict) -> bool:
    conn = get_db_connection()
    if not conn:
        st.error("Database connection failed, strategy not saved.")
        return False
    try:
        write_fund_targets(conn.cursor(), fund, targets)
        conn.commit()
        return True
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error saving the strategy: {e}")
        return False
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Manage Holdings table: validate every row, then save in one transaction
# ---------------------------------------------------------------------------
HOLDING_FIELDS = ("ticker", "asset_type", "account_name", "units", "currency",
                  "fund_category", "asset_class", "avg_book_price", "notes")
# A "lot" is the same ticker in the same account, fund, class and currency:
# two such rows can be merged into one (units added up).
LOT_KEY = ("ticker", "asset_type", "account_name", "fund_category", "asset_class",
           "currency")


def _blank(value):
    """None for empty cells (NaN, None, '')."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str) and not value.strip():
        return None
    return value


def find_holding_changes(original: list[dict], edited: list[dict]):
    """Compare the table before and after editing.

    Returns (inserts, updates, deletes, errors): inserts = validated dicts,
    updates = (id, validated dict) for changed rows, deletes = ids gone from
    the table, errors = ["Row N (TICKER): message", ...]. When errors is not
    empty nothing should be saved.
    """
    from pydantic import ValidationError  # type: ignore
    from models.portfolio_models import Holding

    before = {int(row["id"]): row for row in original}
    kept: set[int] = set()
    inserts, updates, errors = [], [], []
    for number, row in enumerate(edited, start=1):
        values = {field: _blank(row.get(field)) for field in HOLDING_FIELDS}
        if all(values[f] is None for f in ("ticker", "units", "account_name")):
            continue  # an empty new row
        row_id = _blank(row.get("id"))
        label = f"Row {number} ({values['ticker'] or 'no ticker'})"
        try:
            holding = Holding(**{k: v for k, v in values.items() if v is not None}).dict()
        except ValidationError as error:
            for problem in error.errors():
                field = problem["loc"][0] if problem["loc"] else "row"
                errors.append(f"{label}: {field}: {problem['msg']}")
            if row_id is not None:
                kept.add(int(row_id))
            continue
        if row_id is None:
            inserts.append(holding)
            continue
        row_id = int(row_id)
        kept.add(row_id)
        old = before.get(row_id, {})
        old_values = {f: _blank(old.get(f)) for f in HOLDING_FIELDS}
        for number_field in ("units", "avg_book_price"):
            if old_values[number_field] is not None:
                old_values[number_field] = float(old_values[number_field])
        if any(holding[f] != old_values[f] for f in HOLDING_FIELDS):
            updates.append((row_id, holding))
    deletes = sorted(set(before) - kept)
    return inserts, updates, deletes, errors


def apply_holding_changes(cursor, inserts, updates, deletes) -> int:
    """Write the changes; the caller commits (one Save = one transaction)."""
    columns = ", ".join(HOLDING_FIELDS)
    for holding in inserts:
        cursor.execute(
            f"INSERT INTO portfolio_holdings ({columns}) "
            f"VALUES ({', '.join(['%s'] * len(HOLDING_FIELDS))})",
            [holding[f] for f in HOLDING_FIELDS],
        )
    for row_id, holding in updates:
        cursor.execute(
            "UPDATE portfolio_holdings SET "
            + ", ".join(f"{f} = %s" for f in HOLDING_FIELDS) + " WHERE id = %s",
            [holding[f] for f in HOLDING_FIELDS] + [row_id],
        )
    for row_id in deletes:
        cursor.execute("DELETE FROM portfolio_holdings WHERE id = %s", [row_id])
    return len(inserts) + len(updates) + len(deletes)


def duplicate_lots(df: pd.DataFrame) -> list[list[int]]:
    """Groups of holding ids that are the same lot (LOT_KEY), 2+ rows each."""
    if df.empty:
        return []
    keyed = df.assign(**{k: df[k].fillna("") for k in LOT_KEY})
    groups = keyed.groupby(list(LOT_KEY))["id"].apply(lambda ids: sorted(int(i) for i in ids))
    return [ids for ids in groups if len(ids) > 1]


def merge_lots(cursor, groups: list[list[int]]) -> int:
    """Keep the first row of each group with the units added up and the notes
    joined; delete the others. The caller commits."""
    merged = 0
    for ids in groups:
        keep, rest = ids[0], ids[1:]
        cursor.execute(
            "UPDATE portfolio_holdings h SET "
            "units = s.units, notes = NULLIF(s.notes, '') "
            "FROM (SELECT SUM(units) AS units, "
            "      string_agg(DISTINCT notes, '; ') AS notes "
            "      FROM portfolio_holdings WHERE id = ANY(%s)) s "
            "WHERE h.id = %s",
            [ids, keep],
        )
        cursor.execute("DELETE FROM portfolio_holdings WHERE id = ANY(%s)", [rest])
        merged += len(rest)
    return merged


# ---------------------------------------------------------------------------
# Dip-buy steps (ETFs): % below the 52-week high -> % of the dip reserve
# ---------------------------------------------------------------------------
def fetch_dip_steps(asset_type: str = "ETF") -> list[tuple[float, float]]:
    """[(drop %, buy %), ...] for 'ETF' (vs 52-week high) or 'Stock' (vs avg
    book price), from the smallest drop to the deepest."""
    conn = get_db_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT drop_pct, buy_pct FROM dip_buy_steps "
                       "WHERE asset_type = %s ORDER BY drop_pct", [asset_type])
        return [(float(d), float(b)) for d, b in cursor.fetchall()]
    except psycopg2.Error as e:
        st.error(f"Error retrieving dip-buy steps: {e}")
        return []
    finally:
        conn.close()


def write_dip_steps(cursor, steps: list[tuple], asset_type: str = "ETF") -> None:
    """Replace that type's steps with `steps` = [(drop %, buy %), ...]. Caller commits."""
    cursor.execute("DELETE FROM dip_buy_steps WHERE asset_type = %s", [asset_type])
    for drop_pct, buy_pct in sorted(steps):
        cursor.execute(
            "INSERT INTO dip_buy_steps (asset_type, drop_pct, buy_pct) VALUES (%s, %s, %s)",
            [asset_type, drop_pct, buy_pct],
        )


STOCK_CAP = "stock_max_pct_of_fund"
def fetch_portfolio_setting(name: str, default: float | None = None) -> float | None:
    """A named number from portfolio_settings (default when missing)."""
    conn = get_db_connection()
    if not conn:
        return default
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM portfolio_settings WHERE name = %s", [name])
        row = cursor.fetchone()
        return float(row[0]) if row else default
    except psycopg2.Error as e:
        st.error(f"Error retrieving setting {name}: {e}")
        return default
    finally:
        cursor.close()
        conn.close()


def write_portfolio_setting(cursor, name: str, value: float) -> None:
    cursor.execute(
        "INSERT INTO portfolio_settings (name, value) VALUES (%s, %s) "
        "ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value",
        [name, value],
    )


# Stock value zones (MONEY_RULES.md s.5): setting -> default. The zones
# themselves are dip_buy_steps rows with asset_type 'Stock'.
EPS_SETTINGS = {
    "eps_min_growth_pct": 0.0,
    "pe_wait_above_pct": 10.0,
    "near_buy_pct": 5.0,
}


def fetch_eps_limits() -> dict:
    """{setting name: value} for the quality gate, Wait / Avoid and "close"."""
    return {name: fetch_portfolio_setting(name, default)
            for name, default in EPS_SETTINGS.items()}


# ---------------------------------------------------------------------------
# Watch list (2026-12-21): tickers besides the holdings + per-ticker P/E
# settings. Holdings are always included; never typed twice.
# ---------------------------------------------------------------------------
WATCH_COLUMNS = ["ticker", "asset_type", "fund_category", "asset_class", "normal_pe",
                 "pe_unreliable", "notes", "is_active"]


def fetch_watchlist() -> pd.DataFrame:
    """Watch-list rows with the latest price, 52-week high, EPS figures and
    5-year median P/E of each ticker (empty frame when the table is missing)."""
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame(columns=WATCH_COLUMNS)
    try:
        cursor = conn.cursor()
        if not _table_exists(cursor, "watchlist"):
            return pd.DataFrame(columns=WATCH_COLUMNS)
        cursor.execute(
            """
            WITH latest_price AS (
                SELECT DISTINCT ON (ticker) ticker, close AS latest_close, price_date
                FROM etf_prices
                ORDER BY ticker, price_date DESC
            )
            SELECT w.ticker, w.asset_type, w.fund_category, w.asset_class, w.normal_pe,
                   w.pe_unreliable, w.notes, w.is_active,
                   COALESCE(m.currency, CASE WHEN w.ticker LIKE '%%.%%' THEN 'CAD' ELSE 'USD' END)
                       AS currency,
                   lp.latest_close AS current_price, lp.price_date,
                   m.high_52w, m.eps_trailing, m.eps_forward, m.pe_ratio, m.peg_ratio,
                   m.eps_growth_pct, m.eps_as_of, m.normal_pe_5y
            FROM watchlist w
            LEFT JOIN latest_price lp ON lp.ticker = w.ticker
            LEFT JOIN portfolio_ticker_meta m ON m.ticker = w.ticker
            ORDER BY w.ticker
            """
        )
        cols = [desc[0] for desc in cursor.description]
        df = pd.DataFrame(cursor.fetchall(), columns=cols)
        for col in ("normal_pe", "current_price", "high_52w", "eps_trailing", "eps_forward",
                    "pe_ratio", "peg_ratio", "eps_growth_pct", "normal_pe_5y"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df
    except psycopg2.Error as e:
        st.error(f"Error retrieving the watch list: {e}")
        return pd.DataFrame(columns=WATCH_COLUMNS)
    finally:
        cursor.close()
        conn.close()


def clean_watchlist(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Rows from the editor -> (clean rows, problems). Ticker upper-cased and
    trimmed, required, unique; type ETF or Stock; normal P/E empty or > 0."""
    clean, problems, seen = [], [], set()
    for number, row in enumerate(rows, start=1):
        ticker = str(row.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        if ticker in seen:
            problems.append(f"Row {number}: {ticker} is listed twice.")
            continue
        seen.add(ticker)
        asset_type = row.get("asset_type") or "Stock"
        if asset_type not in ("ETF", "Stock"):
            problems.append(f"Row {number}: type must be ETF or Stock.")
            continue
        normal = _blank(row.get("normal_pe"))
        if normal is not None:
            try:
                normal = round(float(normal), 2)
            except (TypeError, ValueError):
                normal = -1
            if normal <= 0:
                problems.append(f"Row {number}: normal P/E must be a number above 0 (or empty).")
                continue
        clean.append({
            "ticker": ticker, "asset_type": asset_type,
            "fund_category": _blank(row.get("fund_category")),
            "asset_class": _blank(row.get("asset_class")),
            "normal_pe": normal,
            "pe_unreliable": bool(row.get("pe_unreliable") or False),
            "notes": _blank(row.get("notes")),
            "is_active": bool(True if row.get("is_active") is None else row.get("is_active")),
        })
    return clean, problems


def write_watchlist(cursor, rows: list[dict]) -> None:
    """Replace the watch list with `rows` (from clean_watchlist). Caller commits."""
    cursor.execute("DELETE FROM watchlist")
    for row in rows:
        cursor.execute(
            "INSERT INTO watchlist (ticker, asset_type, fund_category, asset_class, normal_pe, "
            "pe_unreliable, notes, is_active) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            [row[c] for c in WATCH_COLUMNS],
        )
