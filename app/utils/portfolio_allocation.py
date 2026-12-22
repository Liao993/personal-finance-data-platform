"""Portfolio allocation math: actual vs target % by fund, mix by account.

Everything is by today's market value in CAD (holdings' market_value_cad),
never by money deposited: gains stay inside the accounts until cashed out
(MONEY_RULES.md, Portfolio). Pure functions on DataFrames, so tests need no
database.
"""
from __future__ import annotations

import pandas as pd  # type: ignore

NO_FUND = "(No fund)"
NO_CLASS = "(Not set)"
NO_ACCOUNT_TYPE = "(No type)"
# A gap this many % points or more is flagged on the page.
DRIFT_POINTS = 5.0

FUND_COLUMNS = ["fund", "asset_class", "value", "actual_pct", "target_pct",
                "gap_pts", "to_trade"]


def _priced(holdings: pd.DataFrame) -> pd.DataFrame:
    """Holdings with a CAD value, fund and class filled with placeholders."""
    if holdings.empty or "market_value_cad" not in holdings.columns:
        return pd.DataFrame(columns=["fund", "asset_class", "account", "account_type", "value"])
    df = holdings[holdings["market_value_cad"].notna()].copy()
    types = df["account_type"] if "account_type" in df.columns else pd.Series(None, index=df.index)
    return pd.DataFrame({
        "fund": df["fund_category"].fillna(NO_FUND),
        "asset_class": df["asset_class"].fillna(NO_CLASS),
        "account": df["account_name"],
        "account_type": types.fillna(NO_ACCOUNT_TYPE),
        "value": df["market_value_cad"].astype(float),
    })


# ---------------------------------------------------------------------------
# Account cash (chequing ...): read-only CASH rows, live from Current Saving
# ---------------------------------------------------------------------------
CASH_TICKER = "CASH"
AUTO_CASH_NOTE = "Live from Current Saving (account ticked Cash on Portfolio)"


def account_cash_holdings(cash: pd.DataFrame) -> pd.DataFrame:
    """mart_portfolio_account_cash rows as holdings: ticker CASH, type Cash,
    CAD, units = market value = the fund's balance in the account; no book
    value or gain (never bought). is_auto=True marks them read-only (never
    stored)."""
    columns = ["id", "ticker", "asset_type", "account_name", "units", "currency",
               "notes", "fund_category", "asset_class", "avg_book_price",
               "current_price", "market_value", "high_52w", "account_type",
               "market_value_cad", "book_value", "book_value_cad", "gain_cad", "is_auto"]
    if cash is None or cash.empty:
        return pd.DataFrame(columns=columns)
    amount = pd.to_numeric(cash["balance"], errors="coerce").astype(float)
    nothing = pd.Series([None] * len(cash), index=cash.index, dtype="object")
    return pd.DataFrame({
        "id": nothing,
        "ticker": CASH_TICKER,
        "asset_type": "Cash",
        "account_name": cash["account_name"],
        "units": amount,
        "currency": "CAD",
        "notes": AUTO_CASH_NOTE,
        "fund_category": cash["fund"],
        "asset_class": cash["asset_class"].where(cash["asset_class"].notna(), None),
        "avg_book_price": float("nan"),
        "current_price": 1.0,
        "market_value": amount,
        "high_52w": float("nan"),
        "account_type": cash["account_type"],
        "market_value_cad": amount,
        "book_value": float("nan"),
        "book_value_cad": float("nan"),
        "gain_cad": float("nan"),
        "is_auto": True,
    }, columns=columns).reset_index(drop=True)


def with_account_cash(holdings: pd.DataFrame, cash: pd.DataFrame) -> pd.DataFrame:
    """Typed holdings plus the automatic account-cash rows (is_auto)."""
    auto = account_cash_holdings(cash)
    typed = holdings.assign(is_auto=False) if not holdings.empty else holdings
    if auto.empty:
        return typed
    if typed.empty:
        return auto
    return pd.concat([typed, auto], ignore_index=True, sort=False)


def targets_by_fund(targets: pd.DataFrame) -> dict[str, dict[str, float]]:
    """{fund: {asset class: target %}} from fund_asset_targets rows."""
    result: dict[str, dict[str, float]] = {}
    for row in targets.itertuples(index=False):
        result.setdefault(row.fund_category, {})[row.asset_class] = float(row.target_pct)
    return result


def _ordered(names, order: list[str] | None, last: str) -> list[str]:
    """names in `order` first (as listed), then the rest A to Z, `last` last."""
    rank = {name: i for i, name in enumerate(order or [])}
    return sorted(set(names), key=lambda n: (n == last, rank.get(n, len(rank)), n.lower()))


def fund_allocation(holdings: pd.DataFrame, targets: pd.DataFrame,
                    class_order: list[str] | None = None,
                    fund_order: list[str] | None = None) -> pd.DataFrame:
    """One row per fund and asset class that has a value or a target.

    actual_pct = class value / fund value; gap_pts = actual - target (+ = over
    target); to_trade = target value - actual value (+ = buy, - = sell).
    A fund with no targets gets target 0 everywhere (the page says so).
    """
    df = _priced(holdings)
    goals = targets_by_fund(targets)
    values = df.groupby(["fund", "asset_class"])["value"].sum()
    rows = []
    for fund in _ordered(set(df["fund"]) | set(goals), fund_order, NO_FUND):
        if fund in values.index.get_level_values(0):
            fund_values = values[fund]
        else:
            fund_values = pd.Series(dtype=float)
        total = float(fund_values.sum())
        fund_goals = goals.get(fund, {})
        classes = set(fund_values.index) | set(fund_goals)
        for asset_class in _ordered(classes, class_order, NO_CLASS):
            value = float(fund_values.get(asset_class, 0.0))
            actual = value / total * 100 if total else 0.0
            target = fund_goals.get(asset_class, 0.0)
            rows.append({
                "fund": fund, "asset_class": asset_class, "value": value,
                "actual_pct": actual, "target_pct": target,
                "gap_pts": actual - target,
                "to_trade": target / 100 * total - value,
            })
    return pd.DataFrame(rows, columns=FUND_COLUMNS)


def account_mix(holdings: pd.DataFrame, by: str,
                order: list[str] | None = None, group: str = "account",
                group_order: list[str] | None = None) -> pd.DataFrame:
    """Accounts as rows, `by` ("fund" or "asset_class") as columns, % of each
    account's market value; plus a "Value" column (CAD).

    group="account_type" puts accounts of the same type (Admin: Cash,
    Non-registered, TFSA, RRSP) on one row, in `group_order`, (No type) last.
    """
    df = _priced(holdings)
    if df.empty:
        return pd.DataFrame()
    table = df.pivot_table(index=group, columns=by, values="value",
                           aggfunc="sum", fill_value=0.0)
    last = NO_FUND if by == "fund" else NO_CLASS
    table = table[_ordered(table.columns, order, last)]
    if group == "account_type":
        table = table.loc[_ordered(table.index, group_order, NO_ACCOUNT_TYPE)]
    totals = table.sum(axis=1)
    pct = table.div(totals.where(totals != 0), axis=0).mul(100).fillna(0.0)
    pct.insert(0, "Value", totals)
    pct.index.name = "Account"
    pct.columns.name = None
    return pct


def account_mix_columns(mix: pd.DataFrame, total_label: str = "Total") -> pd.DataFrame:
    """`account_mix` turned around: funds / asset classes as rows, accounts as
    columns, plus a last `total_label` row, so each column adds up to 100%."""
    if mix.empty:
        return pd.DataFrame()
    table = mix.drop(columns="Value").T
    table.loc[total_label] = table.sum()
    table.columns.name = None
    return table


def strategy_total(targets: dict) -> float:
    """Sum of one fund's target % ({asset class: pct})."""
    return float(sum(float(pct or 0) for pct in targets.values()))


def strategy_ok(targets: dict) -> bool:
    """One fund's strategy is valid when it adds up to 100 (0.01 tolerance)
    or is all 0 (no strategy)."""
    total = strategy_total(targets)
    return total == 0 or abs(total - 100) <= 0.005


def gain_summary(holdings: pd.DataFrame) -> dict:
    """Potential gain / loss (not cashed out) of the holdings that have a book value and a price
    (automatic account-cash rows left out):
    {'book': CAD, 'gain': CAD, 'pct': % of book, 'missing': holdings left out}.
    Dividends are not included (they are not recorded)."""
    if holdings.empty or "gain_cad" not in holdings.columns:
        return {"book": 0.0, "gain": 0.0, "pct": 0.0, "missing": 0}
    if "is_auto" in holdings.columns:
        # Account cash (chequing) was never bought: left out of book cost and
        # gain %, so idle cash doesn't water the % down.
        holdings = holdings[~holdings["is_auto"].fillna(False).astype(bool)]
    known = holdings[holdings["gain_cad"].notna()]
    book = float(known["book_value_cad"].sum())
    gain = float(known["gain_cad"].sum())
    return {"book": book, "gain": gain, "pct": gain / book * 100 if book else 0.0,
            "missing": int(len(holdings) - len(known))}


# ---------------------------------------------------------------------------
# Dip-buy signals (ETFs vs 52-week high, stocks vs avg book price)
# ---------------------------------------------------------------------------
def dip_step(from_high_pct, steps: list[tuple[float, float]]):
    """The deepest step reached: (step number from 1, drop %, buy %), or None.

    from_high_pct = latest price vs 52-week high, in % (−9.5 = 9.5% below).
    A step is reached when the price is at least its drop % below the high.
    """
    if from_high_pct is None or pd.isna(from_high_pct):
        return None
    reached = None
    for number, (drop_pct, buy_pct) in enumerate(sorted(steps), start=1):
        if -from_high_pct >= drop_pct - 1e-9:
            reached = (number, drop_pct, buy_pct)
    return reached


def _buy_text(step) -> str:
    return f"Step {step[0]} · buy {step[2]:g}%"


# ---------------------------------------------------------------------------
# Individual stocks (2026-12-21): quality gate, then value zones = today's
# P/E vs the stock's normal P/E (5-year median, or the owner's own on the
# watch list). Zones are the 'Stock' ladder: at least drop % below normal ->
# buy %. Above normal: Wait up to pe_wait_above_pct, then Avoid adding.
# ETFs keep the 52-week-high steps.
# ---------------------------------------------------------------------------
PASS, FAIL, UNKNOWN, MANUAL = "pass", "fail", "unknown", "manual"
EPS_DEFAULTS = {"eps_min_growth_pct": 0.0, "pe_wait_above_pct": 10.0, "near_buy_pct": 5.0}
WAIT_ZONE, AVOID_ZONE = "Wait", "Avoid adding"


def _val(row, name):
    value = row.get(name) if hasattr(row, "get") else None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(value) else value


def stock_quality(row, limits: dict | None = None) -> tuple[str, str]:
    """Quality gate (don't buy just because P/E fell): (pass / fail /
    unknown / manual, short reason). Passes when EPS > 0 and the earnings
    outlook is not getting worse (forward EPS >= trailing EPS, or yearly EPS
    growth >= the minimum %). "P/E not reliable" ticked = manual."""
    lim = {**EPS_DEFAULTS, **(limits or {})}
    # == True: a stock that is not on the watch list has NaN here, which is not a tick.
    if hasattr(row, "get") and row.get("pe_unreliable") == True:  # noqa: E712
        return MANUAL, "P/E not reliable: check EV/EBITDA or free cash flow"
    eps = _val(row, "eps_trailing")
    if eps is None:
        return UNKNOWN, "no EPS data"
    if eps <= 0:
        return FAIL, "EPS ≤ 0 (no profit)"
    forward, growth = _val(row, "eps_forward"), _val(row, "eps_growth_pct")
    if forward is None and growth is None:
        return UNKNOWN, "no earnings outlook data"
    if ((forward is not None and forward >= eps)
            or (growth is not None and growth >= lim["eps_min_growth_pct"])):
        return PASS, "EPS ✓"
    return FAIL, "earnings outlook getting worse"


def pe_today(row) -> tuple[float | None, float | None, str]:
    """(today's P/E, the EPS it uses, 'forward' / 'trailing'): forward P/E
    when Yahoo has a positive forward EPS, else trailing."""
    price = _val(row, "current_price")
    forward, trailing = _val(row, "eps_forward"), _val(row, "eps_trailing")
    if price and forward and forward > 0:
        return price / forward, forward, "forward"
    if price and trailing and trailing > 0:
        return price / trailing, trailing, "trailing"
    return None, None, ""


def normal_pe(row) -> float | None:
    """The owner's normal P/E (watch list) if typed, else the 5-year median."""
    own = _val(row, "normal_pe")
    return own if own and own > 0 else _val(row, "normal_pe_5y")


def zone_name(number: int, count: int) -> str:
    """Zone 1 = the shallowest: Moderate buy ... Strong buy (deepest)."""
    if count <= 1:
        return "Buy"
    if number == count:
        return "Strong buy"
    return "Moderate buy" if number == 1 else "Buy"


def price_levels(row, steps: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """[(buy-below price, buy %), ...] for each step, shallowest first.
    ETF: 52-week high × (1 − drop). Stock: normal P/E × (1 − drop) × the EPS
    today's P/E uses. Empty when the figures are missing."""
    ladder = sorted(steps)
    if row.get("asset_type") == "ETF":
        high = _val(row, "high_52w")
        return [(high * (1 - d / 100), b) for d, b in ladder] if high else []
    if row.get("asset_type") == "Stock":
        normal = normal_pe(row)
        _, eps, _ = pe_today(row)
        return [(normal * (1 - d / 100) * eps, b) for d, b in ladder] if normal and eps else []
    return []


SIGNAL_COLUMNS = ("from_high_pct", "from_book_pct", "fund_share_pct", "over_cap",
                  "capped_step", "quality", "quality_note", "wait_step", "buy_more",
                  "eps_weak", "pe_now", "pe_basis", "normal_pe_used", "pe_vs_normal_pct",
                  "zone", "buy_pct", "buy_below", "next_below", "next_buy_pct", "near",
                  "dip_step", "dip_action", "gain_pct")


def add_dip_signals(holdings: pd.DataFrame, steps: list[tuple[float, float]],
                    stock_steps: list[tuple[float, float]] | None = None,
                    stock_cap_pct: float | None = None,
                    eps_limits: dict | None = None) -> pd.DataFrame:
    """Adds the signal columns (SIGNAL_COLUMNS):

    * ETFs: from_high_pct = latest price vs 52-week high; dip_step = deepest
      `steps` step reached.
    * Stocks: quality (stock_quality); pe_now / normal_pe_used /
      pe_vs_normal_pct; zone (Moderate buy / Buy / Strong buy from
      `stock_steps`, else Wait / Avoid adding); dip_step = zone number when
      it is a buy zone and the stock passes. eps_weak = quality failed (or
      P/E not reliable): don't add; wait_step = the zone it reached anyway.
      buy_more = a stock in a buy zone that passes.
    * fund_share_pct / over_cap (stocks above stock_cap_pct of their fund):
      no signal, capped_step = the zone it reached. Size cap first.
    * buy_pct / buy_below = the step or zone the row is in (else the
      nearest one), next_below / next_buy_pct = the next deeper one; near =
      not at a buy price yet but within near_buy_pct % of it.
    * dip_action (text), gain_pct (gain / book). Cash gets no signal."""
    lim = {**EPS_DEFAULTS, **(eps_limits or {})}
    stock_steps = stock_steps or []
    df = holdings.copy()
    if df.empty:
        for col in SIGNAL_COLUMNS:
            df[col] = pd.Series(dtype="object")
        return df
    etf = df["asset_type"] == "ETF"
    stock = df["asset_type"] == "Stock"
    def num(col):
        if col not in df:
            return pd.Series(float("nan"), index=df.index)
        return pd.to_numeric(df[col], errors="coerce")

    high = num("high_52w")
    price = num("current_price")
    book = num("avg_book_price")
    df["from_high_pct"] = ((price / high - 1) * 100).where(etf & high.gt(0))
    df["from_book_pct"] = ((price / book - 1) * 100).where(stock & book.gt(0))

    mv = num("market_value_cad")
    fund = (df["fund_category"].fillna("(No fund)") if "fund_category" in df
            else pd.Series("", index=df.index))
    fund_total = mv.groupby(fund).transform("sum")
    ticker = df["ticker"] if "ticker" in df else pd.Series(df.index, index=df.index)
    ticker_in_fund = mv.groupby([fund, ticker]).transform("sum")
    df["fund_share_pct"] = (ticker_in_fund / fund_total * 100).where(stock & fund_total.gt(0))
    cap = stock_cap_pct if stock_cap_pct and stock_cap_pct > 0 else None
    df["over_cap"] = df["fund_share_pct"].gt(cap).fillna(False) if cap else False

    names = [c for c in SIGNAL_COLUMNS if c not in
             ("from_high_pct", "from_book_pct", "fund_share_pct", "over_cap", "gain_pct")]
    out = {name: [] for name in names}

    def add(**values):
        defaults = {"buy_more": False, "eps_weak": False, "near": False, "dip_action": "",
                    "quality_note": "", "pe_basis": "", "zone": ""}
        for name in names:
            out[name].append(values.get(name, defaults.get(name)))

    for i in range(len(df)):
        row = df.iloc[i]
        row_price = _val(row, "current_price")
        if bool(etf.iloc[i]):
            ladder = sorted(steps)
            value = df["from_high_pct"].iloc[i]
            hit = dip_step(value, ladder)
            levels = price_levels(row, ladder)
            add(dip_step=hit[0] if hit else None,
                dip_action=_buy_text(hit) if hit else ("Hold" if pd.notna(value) else ""),
                **_levels(levels, hit[0] if hit else 0, row_price, lim, hit is None))
            continue
        if not bool(stock.iloc[i]):
            add()
            continue
        ladder = sorted(stock_steps)
        status, note = stock_quality(row, lim)
        pe, _, basis = pe_today(row)
        normal = normal_pe(row)
        vs = (pe / normal - 1) * 100 if pe and normal else None
        hit = dip_step(vs, ladder) if vs is not None and vs <= 1e-9 else None
        if hit:
            zone = zone_name(hit[0], len(ladder))
        elif vs is None:
            zone = ""
        else:
            zone = WAIT_ZONE if vs <= lim["pe_wait_above_pct"] + 1e-9 else AVOID_ZONE
        levels = price_levels(row, ladder)
        common = dict(quality=status, quality_note=note, pe_now=pe, pe_basis=basis,
                      normal_pe_used=normal, pe_vs_normal_pct=vs, zone=zone,
                      **_levels(levels, hit[0] if hit else 0, row_price, lim,
                                hit is None and status == PASS))
        vs_text = (f"P/E {abs(vs):.0f}% {'below' if vs < 0 else 'above'} normal"
                   if vs is not None else "")
        if bool(df["over_cap"].iloc[i]):
            share = df["fund_share_pct"].iloc[i]
            reached = f"{zone} · " if hit else ""
            add(dip_action=f"{reached}Over cap {share:.0f}% · don't add",
                capped_step=hit[0] if hit else None, **common)
        elif status in (FAIL, MANUAL):
            label = "Check by hand" if status == MANUAL else "Don't add"
            add(dip_action=f"{label} · {note}", wait_step=hit[0] if hit else None,
                eps_weak=True, **common)
        elif status == UNKNOWN:
            add(dip_action=f"No signal · {note}", **common)
        elif normal is None or pe is None:
            add(dip_action="No signal · no normal P/E yet (type it on the watch list)",
                **common)
        elif hit:
            add(dip_action=f"{zone} · buy {hit[2]:g}% · {vs_text}", dip_step=hit[0],
                buy_more=True, **common)
        else:
            add(dip_action=f"{zone} · {vs_text}", **common)
    for name, values in out.items():
        df[name] = values
    if "gain_cad" in df and "book_value_cad" in df:
        book_cad = pd.to_numeric(df["book_value_cad"], errors="coerce")
        df["gain_pct"] = (pd.to_numeric(df["gain_cad"], errors="coerce") / book_cad * 100).where(book_cad.gt(0))
    else:
        df["gain_pct"] = None
    return df


def _levels(levels, step: int, price, lim: dict, may_be_near: bool) -> dict:
    """buy_below / buy_pct for step (or the first level when step is 0),
    next_below / next_buy_pct for the next deeper one, near flag."""
    if not levels:
        return {}
    index = max(step, 1) - 1
    below, pct = levels[index]
    deeper = max(step, 1)
    nxt = levels[deeper] if deeper < len(levels) else (None, None)
    near = bool(may_be_near and price and below and step == 0
                and price <= below * (1 + lim["near_buy_pct"] / 100) + 1e-9)
    return {"buy_below": below, "buy_pct": pct, "next_below": nxt[0],
            "next_buy_pct": nxt[1], "near": near}


def is_signal(row) -> bool:
    """A buy signal: an ETF dip step or a stock buy zone, not blocked."""
    step = row.get("dip_step")
    return step is not None and pd.notna(step)


# ---------------------------------------------------------------------------
# Watch list (2026-12-21): holdings are always included; the list adds
# other tickers and per-ticker P/E settings.
# ---------------------------------------------------------------------------
WATCH_ACCOUNT = "(watch list)"
WATCH_SETTINGS = ("normal_pe", "pe_unreliable", "watch_notes")


def with_watchlist(holdings: pd.DataFrame, watch: pd.DataFrame) -> pd.DataFrame:
    """Holdings get their watch-list settings (normal P/E, P/E not reliable,
    notes) by ticker; active watch-list tickers not held are added as rows
    without units or value (is_watch=True, account "(watch list)")."""
    df = holdings.copy()
    if "is_watch" not in df:
        df["is_watch"] = False
    if watch is None or watch.empty:
        for col in WATCH_SETTINGS:
            if col not in df:
                df[col] = None
        return df
    w = watch.rename(columns={"notes": "watch_notes"})
    w = w[w["is_active"].fillna(True).astype(bool)] if "is_active" in w else w
    settings = w.set_index("ticker")[list(WATCH_SETTINGS)]
    held = df["ticker"] if "ticker" in df else pd.Series(dtype=str)
    for col in WATCH_SETTINGS:
        df[col] = held.map(settings[col]) if not df.empty else pd.Series(dtype="object")
    extra = w[~w["ticker"].isin(set(held))].copy()
    if extra.empty:
        return df
    extra["account_name"] = WATCH_ACCOUNT
    extra["is_watch"] = True
    extra["units"] = float("nan")
    extra["market_value_cad"] = float("nan")
    extra = extra.drop(columns=[c for c in ("is_active",) if c in extra])
    if df.empty:
        return extra.reset_index(drop=True)
    return pd.concat([df, extra], ignore_index=True, sort=False)


# Dashboard holdings table: sort label -> (raw column, default order). Default
# order: numbers high to low (dips: deepest first), text A to Z.
HOLDING_SORTS = {
    "Action (deepest dip first)": ("dip_step", "desc"),
    "Potential gain / loss": ("gain_cad", "desc"),
    "Gain / loss %": ("gain_pct", "desc"),
    "From 52-wk high (furthest below first)": ("from_high_pct", "asc"),
    "From avg book (furthest below first)": ("from_book_pct", "asc"),
    "% of fund (stocks)": ("fund_share_pct", "desc"),
    "Market value": ("market_value_cad", "desc"),
    "Book value": ("book_value_cad", "desc"),
    "Ticker": ("ticker", "text"),
    "Fund": ("fund_category", "text"),
    "Account": ("account_name", "text"),
    "Asset class": ("asset_class", "text"),
    "Type": ("asset_type", "text"),
}
FILTER_COLUMNS = {"Fund": "fund_category", "Account": "account_name",
                  "Asset class": "asset_class", "Type": "asset_type"}
BLANK_LABELS = {"Fund": "(No fund)", "Account": "(No account)",
                "Asset class": "(Not set)", "Type": "(No type)"}
NO_SIGNAL = "No signal"
OVER_CAP = "Over cap"
EPS_WEAK = "Don't add (quality)"
BUY_MORE = "Stock buy zone"
# All / ETFs / Individual stocks switch on All holdings (2026-12-21).
KINDS = {"All": None, "ETFs": "ETF", "Individual stocks": "Stock"}


def action_group(row) -> str:
    """Filter label for the Action column: Over cap / EPS weak / Buy more / Step N / Hold / no signal."""
    if row.get("over_cap") == True:  # noqa: E712 (numpy bool)
        return OVER_CAP
    if row.get("eps_weak") == True:  # noqa: E712
        return EPS_WEAK
    if row.get("buy_more") == True:  # noqa: E712
        return BUY_MORE
    zone = row.get("zone")
    if zone in (WAIT_ZONE, AVOID_ZONE):
        return zone
    step = row.get("dip_step")
    if step is not None and pd.notna(step):
        return f"Step {int(step)}"
    return "Hold" if row.get("dip_action") == "Hold" else NO_SIGNAL


def filter_values(df: pd.DataFrame, label: str) -> list:
    """Choices for one filter (blank shown as its label), A to Z."""
    return sorted(df[FILTER_COLUMNS[label]].fillna(BLANK_LABELS[label]).astype(str).unique(),
                  key=str.lower)


def filter_and_sort_holdings(df: pd.DataFrame, filters: dict | None = None, actions=None,
                             sort_label: str | None = None, reverse: bool = False,
                             under_target_only: bool = False,
                             kind: str = "All") -> pd.DataFrame:
    """filters: {filter label: [chosen values]} (empty = all); actions: chosen
    action_group labels (empty = all); kind: a KINDS label (ETFs / Individual
    stocks keep only that asset type). Sort by HOLDING_SORTS[sort_label] in its
    default order (reverse flips it); blanks always last."""
    out = df.copy()
    asset_type = KINDS.get(kind)
    if asset_type and not out.empty:
        out = out[out["asset_type"] == asset_type]
    for label, chosen in (filters or {}).items():
        if chosen:
            col = out[FILTER_COLUMNS[label]].fillna(BLANK_LABELS[label]).astype(str)
            out = out[col.isin(chosen)]
    if actions and not out.empty:
        out = out[out.apply(action_group, axis=1).isin(actions)]
    if under_target_only and "class_gap_pts" in out:
        out = out[pd.to_numeric(out["class_gap_pts"], errors="coerce").lt(0)]
    if sort_label in HOLDING_SORTS and not out.empty:
        col, order = HOLDING_SORTS[sort_label]
        if col in out.columns:
            if order == "text":
                key = out[col].where(out[col].notna(), None)
                key = key.map(lambda v: v.lower() if isinstance(v, str) else None)
            else:
                key = pd.to_numeric(out[col], errors="coerce")
            ascending = order != "desc"
            if reverse:
                ascending = not ascending
            out = out.assign(_k=key).sort_values("_k", ascending=ascending,
                                                 na_position="last", kind="stable")
            out = out.drop(columns="_k")
    return out


def strategy_signals(signals: pd.DataFrame, allocation: pd.DataFrame,
                     funds: list | None = None, classes: list | None = None,
                     under_target_only: bool = False) -> pd.DataFrame:
    """Dip-buy signals joined to the fund's strategy (2026-12-15): one row
    per fund + ticker that reached a step (or was blocked by the size cap),
    with that asset class's actual vs target in the fund (gap_pts, to_trade).

    funds / classes: keep only these (empty = all). under_target_only: keep
    only classes below their target in that fund. Order: fund order of
    `allocation`, then deepest step first."""
    cols = ["fund", "ticker", "asset_class", "asset_type", "dip_step", "capped_step",
            "wait_step", "buy_more", "eps_weak", "quality_note", "pe_now",
            "normal_pe_used", "buy_below", "dip_action", "depth_pct", "measure", "reference_price",
            "gap_pts", "to_trade", "target_pct", "actual_pct"]
    if signals.empty:
        return pd.DataFrame(columns=cols)
    waiting = (signals["wait_step"].notna() if "wait_step" in signals
               else pd.Series(False, index=signals.index))
    # A step / zone reached: to buy, or blocked (size cap, quality gate).
    hits = signals[signals["dip_step"].notna() | signals["capped_step"].notna()
                   | waiting].copy()
    if hits.empty:
        return pd.DataFrame(columns=cols)
    hits["fund"] = hits["fund_category"].fillna(NO_FUND)
    hits["asset_class"] = hits["asset_class"].fillna(NO_CLASS)
    stock = hits["asset_type"] == "Stock"
    def col(name):
        return hits[name] if name in hits else pd.Series(float("nan"), index=hits.index)

    hits["depth_pct"] = col("pe_vs_normal_pct").where(stock, col("from_high_pct"))
    hits["measure"] = ["normal P/E" if s else "52-week high" for s in stock]
    hits["reference_price"] = col("normal_pe_used").where(stock, col("high_52w"))
    for name, default in (("wait_step", None), ("buy_more", False), ("eps_weak", False),
                          ("quality_note", ""), ("pe_now", None), ("normal_pe_used", None),
                          ("buy_below", None), ("pe_vs_normal_pct", None)):
        if name not in hits:
            hits[name] = default
    # Rank: deepest step / zone first.
    hits["_rank"] = (pd.to_numeric(hits["dip_step"], errors="coerce")
                     .fillna(pd.to_numeric(hits["capped_step"], errors="coerce"))
                     .fillna(pd.to_numeric(hits["wait_step"], errors="coerce"))
                     .fillna(0))
    hits = (hits.sort_values(["_rank", "depth_pct"], ascending=[False, True])
                .drop_duplicates(["fund", "ticker"]))
    plan = (allocation[["fund", "asset_class", "gap_pts", "to_trade", "target_pct", "actual_pct"]]
            if not allocation.empty else
            pd.DataFrame(columns=["fund", "asset_class", "gap_pts", "to_trade",
                                  "target_pct", "actual_pct"]))
    out = hits.merge(plan, on=["fund", "asset_class"], how="left")
    if funds:
        out = out[out["fund"].isin(funds)]
    if classes:
        out = out[out["asset_class"].isin(classes)]
    if under_target_only:
        out = out[pd.to_numeric(out["gap_pts"], errors="coerce").lt(0)]
    fund_rank = {f: i for i, f in enumerate(dict.fromkeys(allocation["fund"]))} if not allocation.empty else {}
    out = out.assign(_f=out["fund"].map(fund_rank).fillna(len(fund_rank)))
    out = out.sort_values(["_f", "_rank", "depth_pct"], ascending=[True, False, True], kind="stable")
    return out[cols].reset_index(drop=True)


def add_class_gap(holdings: pd.DataFrame, allocation: pd.DataFrame) -> pd.DataFrame:
    """class_gap_pts per holding = its asset class's gap vs target in its fund
    (actual - target, % points; negative = under target)."""
    df = holdings.copy()
    if df.empty or allocation.empty:
        df["class_gap_pts"] = pd.Series(float("nan"), index=df.index)
        return df
    key = pd.DataFrame({"fund": df["fund_category"].fillna(NO_FUND),
                        "asset_class": df["asset_class"].fillna(NO_CLASS)}, index=df.index)
    gaps = allocation.set_index(["fund", "asset_class"])["gap_pts"]
    df["class_gap_pts"] = [gaps.get((f, c), float("nan"))
                           for f, c in zip(key["fund"], key["asset_class"])]
    return df


def top_to_watch(signals: pd.DataFrame, allocation: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    """The n buy signals most worth acting on (2026-12-15): classes under
    target first, then deepest step (a "Buy more" stock without a dip counts
    as step 0), then deepest drop. Over-cap stocks and EPS-weak stocks are
    left out. `signals` = the holdings left after the table's filters."""
    rows = strategy_signals(signals, allocation)
    rows = rows[rows["dip_step"].notna() | rows["buy_more"].fillna(False).astype(bool)].copy()
    if rows.empty:
        return rows
    rows["_under"] = pd.to_numeric(rows["gap_pts"], errors="coerce").lt(0)
    rows["_step"] = pd.to_numeric(rows["dip_step"], errors="coerce").fillna(0)
    rows = rows.sort_values(["_under", "_step", "depth_pct"],
                            ascending=[False, False, True], kind="stable", na_position="last")
    rows = rows.drop(columns="_step")
    return rows.drop(columns="_under").head(n).reset_index(drop=True)
