"""Holdings with their buy signals, as the Investment Portfolio Dashboard and
the daily report (jobs/daily_report.py) both use them, so the page and the
email always agree (MONEY_RULES.md s.5 Investment Portfolio)."""
from __future__ import annotations

import pandas as pd  # type: ignore

from backend.portfolio_backend import (STOCK_CAP, fetch_account_cash, fetch_all_holdings,
                                       fetch_dip_steps, fetch_eps_limits,
                                       fetch_portfolio_setting, fetch_targets,
                                       fetch_watchlist)
from utils.funds import display_order_names, get_fund_settings
from utils.portfolio_allocation import (add_class_gap, add_dip_signals, fund_allocation,
                                        with_account_cash, with_watchlist)
from utils.reference_data import get_asset_classes


def portfolio_orders() -> tuple[list[str], list[str]]:
    """(asset classes in the owner's order, funds in display order)."""
    return (get_asset_classes(include_inactive=True),
            display_order_names(get_fund_settings()))


def holdings_with_cash() -> pd.DataFrame:
    """Typed holdings + each investment fund's cash in accounts ticked "Cash on
    Portfolio" (read-only, live from Current Saving; never stored)."""
    return with_account_cash(fetch_all_holdings(), fetch_account_cash())


def load_signals() -> dict:
    """Everything the Dashboard needs: holdings (with account cash), signals
    (holdings + active watch-list tickers not held, with signal columns and
    class gap), allocation (by fund, holdings only), targets, the ladders and
    limits, and the orders."""
    holdings = holdings_with_cash()
    classes, funds = portfolio_orders()
    steps = fetch_dip_steps("ETF")
    stock_steps = fetch_dip_steps("Stock")
    stock_cap = fetch_portfolio_setting(STOCK_CAP, 5.0)
    targets = fetch_targets()
    limits = fetch_eps_limits()
    signals = add_dip_signals(with_watchlist(holdings, fetch_watchlist()), steps,
                              stock_steps, stock_cap, limits)
    allocation = fund_allocation(holdings, targets, classes, funds)
    return {
        "holdings": holdings, "signals": add_class_gap(signals, allocation),
        "allocation": allocation, "targets": targets, "classes": classes,
        "funds": funds, "steps": steps, "stock_steps": stock_steps,
        "stock_cap": stock_cap, "limits": limits,
    }
