"""Interest rate, inflation and exchange rate: public Bank of Canada figures.

Downloaded by jobs/get_market_data.py and read from dbt's mart_market_rates, so a
question here never goes online. Rules read these questions, not the model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd  # type: ignore
from modules.money_chat.answer import Answer
from utils.marts import read_mart

RATE, INFLATION, DOLLAR = "interest rate", "inflation", "exchange rate"
SQL = "SELECT * FROM {schema}.mart_market_rates"
NOT_YET = ("The Bank of Canada figures are not downloaded yet. Run `./prod.sh get-market-data` once "
           "(on dev: `./dev.sh get-market-data`).")

_RATE = r"\b(interest|policy|overnight|prime|key|lending|bank of canada'?s?) (interest )?rates?\b"
_INFLATION = (r"\binflation rate\b|\b(current|latest|today'?s?|now|high|much|this year'?s?)\b.*\binflation\b"
              r"|\binflation\b.*\b(now|today|current(ly)?|latest|right now|this year|in canada)\b")
_DOLLAR = (r"\bexchange rate\b|\busd ?(/|to|in|vs) ?cad\b|\b(us|american) dollars?\b.*\b(worth|rate|cost|canadian)\b")
# Your own numbers, or how something works.
_NOT_THIS = (r"\b(my|saving|mortgage|tax|portfolio|account|gic)\b|\bwhich exchange rate\b"
             r"|\b(calculat\w*|mean(s|ing)?|explain|recorded?|should|will|forecast)\b")


@dataclass(frozen=True)
class MarketRequest:
    topic: str


def read_market_question(question: str) -> MarketRequest | None:
    text = question.lower()
    if re.search(_NOT_THIS, text):
        return None
    for topic, words in ((INFLATION, _INFLATION), (DOLLAR, _DOLLAR), (RATE, _RATE)):
        if re.search(words, text):
            return MarketRequest(topic)
    return None


def _before(row, text) -> str:
    return "" if pd.isna(row["value_year_before"]) else f", a year before {text(row['value_year_before'])}"


def answer_market(request: MarketRequest, read=read_mart) -> Answer | str:
    df = read(SQL)
    if df is None or df.empty:
        return NOT_YET
    rows = {row["series"]: row for _, row in df.iterrows()}

    def percent(value) -> str:
        return f"{float(value):.2f}%"

    if request.topic == RATE:
        main, other = rows["policy_rate"], rows["prime_rate"]
        title, value = "Bank of Canada policy interest rate", percent(main["value"])
        lines = [f"Policy rate: {percent(main['value'])}{_before(main, percent)}",
                 f"Prime rate at the big banks: {percent(other['value'])}{_before(other, percent)}",
                 "Your own savings account or mortgage has its own rate; ask your bank"]
    elif request.topic == INFLATION:
        main = rows["cpi"]
        if pd.isna(main["change_pct"]):
            return "There is not a full year of consumer prices yet, so inflation can't be worked out."
        title, value = "Inflation in Canada", percent(main["change_pct"])
        lines = [f"Consumer prices in {main['date']:%B %Y} against {main['date_year_before']:%B %Y}",
                 "All items, for all of Canada. Your own costs can rise faster or slower: ask "
                 "“what went up most?”"]
    else:
        main = rows["usd_cad"]
        title, value = "US dollar in Canadian dollars", f"${float(main['value']):.4f}"
        lines = [f"1 US dollar = {float(main['value']):.4f} Canadian dollars"
                 + _before(main, lambda v: f"{float(v):.4f}"),
                 "The Portfolio page uses its own rate, fetched with the prices"]
    return Answer(title=title, about=f"Canada · {main['date']}", values=[("", value)], lines=lines,
                  meaning="Source: Bank of Canada (public data), saved in your database by the download "
                          "job. This question was answered offline.", sql=[SQL.replace("{schema}.", "")],
                  page="bankofcanada.ca/rates")
