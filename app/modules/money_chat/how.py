""" "How was this worked out?": the steps behind an answer, and a query you could
write yourself. Read from the request, so it also works for a saved answer."""
from __future__ import annotations

from modules.money_chat import forecast
from modules.money_chat.conversation import CardRequest
from modules.money_chat.forecast import ForecastRequest
from modules.money_chat.local_model import AVERAGE, TOTAL
from modules.money_chat.market import MarketRequest
from modules.money_chat.portfolio import GAIN, NEW_MONEY, TARGET, PortfolioRequest
from modules.money_chat.question import ALL_YEARS, Period
from modules.money_chat.records import RecordRequest
from modules.money_chat.short_sql import Builder, Built, NotShort
from modules.money_chat.stocks import StockRequest
from modules.money_chat.understand import Request

SAME_CODE = "**Use the same code as the page.** The app calculates this in Python, so there is no single query."


def _today(builder: Builder, name: str, periods: tuple[Period, ...]) -> Period:
    """The last period asked, or today for a balance."""
    time = builder.has_period(name)
    return periods[-1] if time and periods else Period("today")


def _metric(request: Request, builder: Builder, sum_of) -> Built:
    period = _today(builder, request.metric, request.periods)
    group = None if request.show in (TOTAL, AVERAGE) else request.show
    built = builder.build([request.metric], period, request.filters, group, None if group else sum_of)
    steps = list(built.steps)
    if request.show == AVERAGE:
        steps.append("**Divide by the months.** A second query counts the months that have records, and the "
                     "app divides by that.")
    if len(request.periods) > 1 and builder.has_period(request.metric):
        steps.append(f"**Run it once per period.** The query below is for {period.label}; for the others only "
                     "the dates change.")
    return Built(steps, built.sql)


def _records(request: RecordRequest, sql: list[str]) -> Built:
    keep = [*(["the ID"] if request.id else []),
            *(["the words, in the item or the notes (`ILIKE` ignores capitals, `%` means any text)"]
              if request.words else []),
            *(["the names from your lists"] if request.names else []),
            *(["the dates"] if request.period != ALL_YEARS else []),
            *(["the amount"] if any(request.amounts) else [])]
    steps = ["**Choose the table.** Expenses, income and transactions each have their own, with one row per "
             "record.",
             "**Keep the rows you need (`WHERE`).** " + (f"Match {', and '.join(keep)}." if keep else
                                                       "Nothing to leave out here."),
             "**Sort them (`ORDER BY`).** " + ("By amount." if request.sort == "Amount" else "By date.")
             + (f" The app then keeps the first {request.only}." if request.only else "")]
    if request.each:
        steps.append(f"**Add up per {request.each}.** The app does this after reading the rows. In SQL it would be "
                     "`SUM(amount)` with `GROUP BY`.")
    return Built(steps, "\n\n".join(sql))


def _portfolio(request: PortfolioRequest) -> list[str]:
    steps = ["**Read your holdings**, the latest saved price of each one and the exchange rate.",
             "**Work out each value.** Units × price, turned into Canadian dollars."]
    if request.topic == GAIN:
        steps.append("**Subtract what you paid** for the holdings that have a book price.")
    elif request.topic in (TARGET, NEW_MONEY):
        steps.append("**Compare with your targets.** The share of each asset class in its fund, against the "
                     "target % you set on Investment Strategy.")
        if request.topic == NEW_MONEY:
            steps.append("**Share out the new money** in proportion to how far each class is below its target.")
    else:
        steps.append("**Add up by group**, and divide by the total to get the share.")
    return [*steps, SAME_CODE]


def _forecast(request: ForecastRequest, builder: Builder) -> Built:
    if request.changes:
        built = builder.build(["category_spending"], ALL_YEARS, {}, "category")
        return Built([*built.steps, "**Do it for two periods.** The app sets the dates to the last 12 full months "
                      "and the 12 before, and subtracts."], built.sql)
    names = [request.metric] if request.metric else list(forecast.OVERVIEW)
    built = builder.build(names, ALL_YEARS, request.filters, "month")
    return Built([*built.steps, "**Estimate from the months.** The app tries two simple rules on your past "
                  "(the same 12 months again, or half of last year's change on top) and keeps the one that "
                  "was least wrong."], built.sql)


def how(request, sql: list[str], builder: Builder, sum_of: str | None = None) -> Built:
    """The steps and the short query ("" when there is none)."""
    try:
        if isinstance(request, Request):
            return _metric(request, builder, sum_of)
        if isinstance(request, CardRequest) and request.card.metrics:
            names = request.card.metrics
            return builder.build(names, _today(builder, names[0], request.periods), dict(request.filters))
        if isinstance(request, ForecastRequest):
            return _forecast(request, builder)
    except NotShort:
        return Built(["The number is put together from several queries. They are in the full version below."], "")
    if isinstance(request, RecordRequest):
        return _records(request, sql)
    if isinstance(request, PortfolioRequest):
        return Built(_portfolio(request), "")
    if isinstance(request, StockRequest):
        return Built(["**Read your holdings and watch list**, with the latest saved prices, EPS and P/E.",
                      "**Apply your own rule** from Investment Strategy: P/E against normal for stocks, the drop "
                      "from the 52-week high for ETFs.", SAME_CODE], "")
    if isinstance(request, MarketRequest):
        return Built(["**Choose the table.** `mart_market_rates` has one row per public figure, with the latest "
                      "value and the one a year before.",
                      "**Read all rows.** The app picks the figure you asked for."], "\n\n".join(sql))
    return Built([], "")
