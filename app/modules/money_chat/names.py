"""The names a question can mention, read from your own lists (nothing is sent
anywhere: the model runs on this computer and does not even see the lists)."""
from __future__ import annotations

from modules.money_chat.question import Names
from utils.marts import mart_sql
from utils.reference_data import _fetch_rows  # cached for a few minutes


def _column(sql: str) -> tuple[str, ...]:
    return tuple(row[0] for row in _fetch_rows(mart_sql(sql)))


def read_tickers() -> dict[str, str | None]:
    """{ticker: company name} of the holdings and the active watch list."""
    return dict(_fetch_rows(
        "SELECT t.ticker, m.display_name FROM ("
        "SELECT ticker FROM portfolio_holdings WHERE asset_type IN ('Stock', 'ETF') "
        "UNION SELECT ticker FROM watchlist WHERE is_active) t "
        "LEFT JOIN portfolio_ticker_meta m USING (ticker) ORDER BY t.ticker"))


def read_all_names() -> Names:
    return Names(
        # House and Traveling (system categories) have metrics of their own.
        categories=dict(_fetch_rows(mart_sql(
            "SELECT category, chart_key FROM {schema}.dim_expense_categories "
            "WHERE NOT is_system ORDER BY category"))),
        funds=dict(_fetch_rows(mart_sql(
            "SELECT fund, fund_type FROM {schema}.dim_funds ORDER BY fund"))),
        sources=_column("SELECT source FROM {schema}.dim_income_sources ORDER BY source"),
        payers=_column("SELECT DISTINCT payer FROM {schema}.sem_money_parts "
                       "WHERE payer IS NOT NULL ORDER BY payer"),
        trips=_column("SELECT trip FROM {schema}.mart_travel_trips ORDER BY trip"),
        travel_categories=_column("SELECT DISTINCT travel_category FROM {schema}.sem_travel "
                                  "ORDER BY travel_category"),
        accounts=_column("SELECT account_name FROM {schema}.dim_accounts ORDER BY account_name"),
        stores=_column("SELECT DISTINCT lower(text) FROM expense, "
                       "LATERAL (VALUES (items), (source_notes)) AS t(text) "
                       "WHERE text IS NOT NULL AND source_notes IS DISTINCT FROM 'House_Sheet'"),
    )
