"""Find single records: "the id of what I spent at the pharmacy", "expense 120",
"when did I last pay the dentist?".

Rules read the question; the search uses the same queries as Admin
(backend/record_filters.py), so a found ID is the one Admin shows. Read-only.
"""
from __future__ import annotations

import datetime as dt
import difflib
import re
from dataclasses import dataclass, field

import pandas as pd  # type: ignore
from backend.record_filters import expense_query, income_query, transaction_query
from modules.money_chat.answer import Answer, NoAnswer
from modules.money_chat.question import (
    ALL_YEARS,
    CATEGORY_WORDS,
    Names,
    Period,
    joined,
    read_names,
    read_periods,
    read_show,
)
from modules.money_chat.short_sql import shown_record_sql
from utils.formatting import money
from utils.marts import read_mart

EXPENSE, INCOME, TRANSACTION = "expense", "income", "transaction"
QUERIES = {EXPENSE: expense_query, INCOME: income_query, TRANSACTION: transaction_query}
TABS = {EXPENSE: "Expenses", INCOME: "Income", TRANSACTION: "Transactions"}
ONE = {EXPENSE: "Expense", INCOME: "Income", TRANSACTION: "Transaction"}
MOST_SHOWN = 50

_ROWS = r"(expenses?|purchases?|transactions?|payments?|deposits?|withdrawals?|transfers?|charges?|bills?|incomes?)"
_FIND = (r"\bids?\b|\b(find|search|look(ing)? (up|for)|locate)\b|\brecords?\b"
         r"|\b(when|what (day|date)) did i\b|\blast time i\b|\bwhen was (my|the) last\b")
_SPENT_AT = (r"\b(spen[dt]\w*|paid|pay|bought|buy|shop\w*|cost|expenses?|purchases?|transactions?|"
             r"payments?|charges?)\b.*\bat\b")
_EXTREME = (rf"\b(biggest|largest|highest|most expensive|smallest|cheapest|latest|last|"
            rf"(most )?recent|newest)\b( \w+)? {_ROWS}\b")
_HOW_MANY = (r"\b((?:top )?\d{1,2} )(?=(biggest|largest|highest|most expensive|smallest|cheapest|latest|last|"
             rf"most recent|recent|newest) (\w+ )?{_ROWS}\b)")
_AMOUNT = r"\$ ?(\d[\d,]*(?:\.\d{1,2})?)|\b(\d[\d,]*\.\d\d)\b|\b(\d[\d,]*) dollars?\b"
_CHANGE = r"\b(add|delete|remove|change|edit|update|insert|undo)\b"
_SPENT_IN = r"\b(spen[dt]\w*|paid|pay|bought|buy|cost|expenses?|purchases?)\b.*\b(in|from|with|to|on|for)\b"
_NOT_A_PLACE = r"\bat (all|once|the moment|home|least|most|the end|the start|risk|work)\b"

# Words that say what you want, not what to search for.
_COMMAND = set("""a about above all am an and any are at below between big biggest bought buy by can
charge charged charges cheapest check cost could date day deposit deposits did do does dollar dollars
each every exact expense expenses expensive find for from fund get give had has have highest how i id
ids in income incomes is it its largest last latest least less list locate look looking made make many
me money more most much my newest number of on one ones only or over paid pay payment payments please
purchase purchases put recent record records search show single smallest spend spending spent store
tell than that the their them these this those time times to total transaction transactions transfer
transfers trip under up visit visited was went were what when where which with withdrawal withdrawals
year years month months go amount amounts bill bills place shop shopped previous past current since
until ago so there ever between before after compare compared vs versus
""".split())


# One ID with the words around it: "expense id 120", "the ID of the expense is 120", "#120".
_KIND_WORDS = {EXPENSE: r"expenses?|purchases?", INCOME: r"incomes?",
               TRANSACTION: r"transactions?|deposits?|withdrawals?|transfers?", "record": r"records?"}
_KIND = "|".join(_KIND_WORDS.values())
_LINK = r"(?:(?:with|whose|has|having|that|the|an?|of|is|are|was|for|number|numbers|no|nr)\b\.?|[\s=:#])*"
_ID = rf"(?:(?:{_KIND})\b{_LINK})?\bids?\b{_LINK}(?:(?:{_KIND})\b{_LINK})?"
_NUMBERED = rf"\b(?:{_KIND})\s*(?:(?:with\s+)?(?:numbers?|nr|no)\b\.?)?[\s:#]*"
_FIRST_ID = re.compile(rf"(?P<said>{_ID})(?P<id>\d{{1,9}})\b(?![.,]\d)|(?P<kind>{_NUMBERED})(?P<number>\d{{1,9}})\b(?![.,]\d)"
                       r"|^\W*(?P<hash>\d{1,9})\W*$|(?<!\w)#\s?(?P<sign>\d{1,9})\b")
_NEXT_ID = re.compile(rf"\s*(?:,|&|/|;|\band\b|\bor\b)[\s,]*(?:and\b|or\b)?\s*(?P<said>(?:(?:{_KIND}|ids?)\b|{_LINK})*?)#?"
                      r"(?P<id>\d{1,9})\b(?![.,]\d)")
MOST_IDS = 20


@dataclass(frozen=True)
class RecordRequest:
    kinds: tuple[str, ...]                    # tried in this order until one has records
    id: int | None = None
    words: tuple[str, ...] = ()
    names: tuple[tuple[str, tuple[str, ...]], ...] = ()
    period: Period = ALL_YEARS
    amounts: tuple[float | None, float | None] = (None, None)
    sort: str = "Date"
    descending: bool = True
    only: int | None = None                   # "the biggest expense" = 1
    each: str | None = None                   # "year" or "month": a total for each
    types: tuple[str, ...] = ()               # "my last deposit" = only deposits
    more_ids: tuple[int, ...] = ()            # "expense 120 and 121": the IDs after the first
    others: tuple[str, ...] = field(default=(), compare=False)  # what to ask apart, as buttons


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def _read_amounts(text: str) -> tuple[float | None, float | None]:
    found = [_number(next(g for g in m.groups() if g)) for m in re.finditer(_AMOUNT, text)]
    if not found:
        return None, None
    if len(found) > 1 and re.search(r"\bbetween\b", text):
        return min(found[:2]), max(found[:2])
    if re.search(r"\b(over|above|more than|at least|bigger than|higher than)\b", text):
        return found[0], None
    if re.search(r"\b(under|below|less than|at most|smaller than|lower than)\b", text):
        return None, found[0]
    return found[0], found[0]


def _without_time(question: str) -> str:
    """The question without dates and amounts, which are read apart."""
    text = re.sub(_AMOUNT, " ", question, flags=re.IGNORECASE)
    months = (r"\b(jan(uary)?|feb(ruary)?|march|mar|april|apr|may|june?|july?|aug(ust)?|sept?(ember)?|"
              r"oct(ober)?|nov(ember)?|dec(ember)?)\b\.?")
    text = re.sub(months + r"(?=\s*(20\d\d|\?|$|,|and|to|vs))", " ", text, flags=re.IGNORECASE)
    text = re.sub(rf"\b(in|of|since|for|from) {months}", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\b20\d\d\b|\bq[1-4]\b", " ", text, flags=re.IGNORECASE)


def _search_words(question: str) -> list[str]:
    """What is left to search for, as typed. A single capital letter is kept:
    in "restaurant A" it is part of the name."""
    quoted = re.search(r"[\"“]([^\"”]+)[\"”]", question)
    if quoted:
        return quoted[1].split()
    words = re.findall(r"[^\W_]+(?:[&'’.-][^\W_]+)*", _without_time(question))
    return [w for i, w in enumerate(words)
            if w.lower() not in _COMMAND or (i and len(w) == 1 and w.isupper() and w != "I")]


def _split_names(question: str, words: list[str], names: Names) -> tuple[dict, list[str]]:
    """Names from your lists become filters; the other words are searched. "restaurants"
    is a category, "restaurant Alba" is a place."""
    found = read_names(question, names)
    if not found:
        return {}, words
    in_names = {part for values in found.values() for v in values
                for part in re.findall(r"[^\W_]+", v.lower())}
    said = " ".join(words).lower()
    for pattern in CATEGORY_WORDS:
        in_names |= {w for m in re.finditer(rf"\b({pattern})\b", said) for w in m[0].split()}
    left = [w for w in words
            if not any(p == w.lower() or re.sub(r"(ing|s)$", "", p) == re.sub(r"(ing|s)$", "", w.lower())
                       for part in re.findall(r"[^\W_]+", w.lower()) for p in in_names)]
    if left and set(found) == {"category"}:
        return {}, words
    return found, left


def _known_store(words: list[str], names: Names) -> bool:
    """One of your expenses has every word, so it is a place and not a topic."""
    said = [_stem(w.lower()) for w in words]
    return bool(said) and any(all(re.search(rf"\b{re.escape(w)}", store) for w in said)
                              for store in names.stores)


def _stem(word: str) -> str:
    return re.sub(r"(?<=\w{4})s$", "", word)


def _each(question: str, periods: list[Period]) -> str | None:
    """A total for each year or month: "each year", "by month", "2024 vs 2025"."""
    show = read_show(question)
    if show in ("year", "month"):
        return show
    return "month" if show == "average" else "year" if len(periods) > 1 else None


def _one_period(periods: list[Period]) -> Period:
    if len(periods) > 1:
        return joined(periods[0], periods[-1])
    return periods[0] if periods else ALL_YEARS


def _kinds(text: str) -> tuple[str, ...]:
    if re.search(r"\b(incomes?|salary|pay ?cheques?|earnings?|dividends?)\b", text):
        return (INCOME,)
    if re.search(r"\b(deposits?|withdrawals?|withdrew|transfers?|transferred)\b", text):
        return (TRANSACTION,)
    if re.search(r"\btransactions?\b", text):
        return (EXPENSE, TRANSACTION)
    return (EXPENSE,)


def _types(text: str) -> tuple[str, ...]:
    """The transaction types a question names; none named = all."""
    return tuple(t for t, word in (("Deposit", r"deposits?"), ("Withdrawal", r"withdrawals?|withdrew"),
                                   ("Transfer In", r"transfers?|transferred"),
                                   ("Transfer Out", r"transfers?|transferred"))
                 if re.search(rf"\b({word})\b", text))


def _kind_of(text: str) -> str | None:
    return next((kind for kind, words in _KIND_WORDS.items() if re.search(rf"\b({words})\b", text)), None)


def read_ids(question: str) -> RecordRequest | None:
    """The records asked for by their ID; None when no ID is named."""
    text = question.lower().replace("_", " ").strip()
    if re.search(_CHANGE, text) or re.search(r"\bhow (do|can|should|to)\b", text) or re.search(_AMOUNT, text):
        return None
    first = _FIRST_ID.search(text)
    if first is None or (first["hash"] and "#" not in text):
        return None
    number = first["id"] or first["number"] or first["hash"] or first["sign"]
    year = re.fullmatch(r"20\d\d", number)
    # "expenses 2025" and "the ids of expenses for 2025" name a year, "expense id 2025" an ID.
    if year and (first["number"] and "#" not in first["kind"]
                 or first["id"] and re.search(r"\bids\b|\b(of|for)\b", first["said"])):
        return None
    kind = _kind_of(first["said"] or first["kind"] or "") or _kind_of(text)
    found, at = [(kind, int(number))], first.end()
    while (after := _NEXT_ID.match(text, at)) and len(found) < MOST_IDS:
        kind = _kind_of(after["said"]) or kind
        found.append((kind, int(after["id"])))
        at = after.end()
    found = list(dict.fromkeys(found))
    kind = found[0][0]
    kinds = (kind,) if kind in QUERIES else tuple(QUERIES)
    same = [i for k, i in found if k == kind]
    return RecordRequest(kinds, id=same[0], more_ids=tuple(same[1:]),
                         others=tuple(f"Show {k} ID {i}" for k, i in found if k != kind))


def read_record_question(question: str, names: Names, today: dt.date) -> RecordRequest | None:
    """None when the question does not ask for single records."""
    how_many = re.search(_HOW_MANY, question, re.IGNORECASE)
    if how_many:  # "my 5 biggest expenses": the 5 is not a word to search for
        question = question[:how_many.start(1)] + question[how_many.end(1):]
    text = question.lower().strip()
    periods = read_periods(question, today)
    if re.search(_CHANGE, text):
        return None
    by_id = read_ids(question)
    if by_id:
        return by_id

    low, high = _read_amounts(text)
    extreme = re.search(_EXTREME, text)
    at_place = re.search(_SPENT_AT, text) is not None and not re.search(_NOT_A_PLACE, text)
    find = re.search(_FIND, text) is not None
    amount = (low or high) and re.search(rf"\b{_ROWS}\b|\b(spent|paid|charged?|cost)\b", text)
    filters, words = _split_names(question, _search_words(question), names)
    in_place = (re.search(_SPENT_IN, text) is not None and not filters
                and _known_store(words, names))
    if not (find or extreme or at_place or amount or in_place):
        return None
    if at_place and not (find or extreme or amount) and not words:
        return None  # "at restaurants": a category, so the metrics know it better
    if find and not (words or filters or extreme or amount or periods):
        return None
    sort, descending, only = "Date", True, None
    if extreme:
        small = extreme[1] in ("smallest", "cheapest")
        if small or extreme[1] in ("biggest", "largest", "highest", "most expensive"):
            sort, descending = "Amount", not small
        plural = re.search(rf"{_ROWS}$", extreme[0])[0].endswith("s")
        only = int(re.search(r"\d+", how_many[1])[0]) or 1 if how_many else 10 if plural else 1
    elif re.search(r"\blast\b.*\?*$", text) and re.search(r"\b(when|what (day|date))\b", text):
        only = 1
    kinds = _kinds(text)
    return RecordRequest(kinds, types=_types(text) if kinds == (TRANSACTION,) else (), words=tuple(words), names=tuple(filters.items()),
                         period=_one_period(periods), amounts=(low, high), sort=sort,
                         descending=descending, only=only,
                         each=None if only else _each(question, periods))


def read_place(question: str, names: Names) -> tuple[tuple[str, ...], tuple]:
    """(words to search for, names to filter on) of a follow-up: "and at Sobeys?"."""
    text = re.sub(r"^\s*(and|what about|how about|now|or|same)\b", "", question, flags=re.IGNORECASE)
    filters, words = _split_names(text, _search_words(text), names)
    return tuple(words), tuple(filters.items())


# --- the answer ---------------------------------------------------------------

def _filters(request: RecordRequest, kind: str) -> dict:
    names = dict(request.names)
    filters = {
        "words": [_stem(w) for w in request.words],
        "date_from": request.period.start, "date_to": request.period.end,
        "amount_min": request.amounts[0], "amount_max": request.amounts[1],
        "sort_by": request.sort, "sort_desc": request.descending,
        "categories": names.get("category"), "trips": names.get("trip"),
        "traveling_categories": names.get("travel_category"), "fund_categories": names.get("fund"),
        "accounts": names.get("account_name"), "deposit_accounts": names.get("account_name"),
        "transaction_types": request.types if kind == TRANSACTION else (),
        "sources": names.get("source"), "payers": names.get("payer"),
    }
    return {name: value for name, value in filters.items() if value}


COLUMNS = {
    EXPENSE: {"id": "ID", "date": "Date", "items": "Item", "amount": "Amount",
              "category": "Category", "source_notes": "Notes", "trip": "Trip",
              "target_fund_category": "Paid by fund"},
    INCOME: {"id": "ID", "date": "Date", "source": "Source", "payer": "Payer", "amount": "Amount",
             "notes": "Notes", "fund_category": "Into fund"},
    TRANSACTION: {"transaction_id": "ID", "date": "Date", "transaction_type": "Type",
                  "amount": "Amount", "fund_category": "Fund", "account_name": "Account",
                  "source_notes": "Notes", "linked_to": "Belongs to"},
}


def _table(rows: pd.DataFrame, kind: str) -> pd.DataFrame:
    table = pd.DataFrame({label: rows[name] for name, label in COLUMNS[kind].items()})
    table["ID"] = table["ID"].astype(str)
    table["Amount"] = [money(v) for v in rows["amount"]]
    table["Date"] = table["Date"].astype(str)
    table = table.astype(object).where(table.notna(), "")
    return table[[c for c in table if c in ("ID", "Date", "Amount") or (table[c] != "").any()]]


def _close_names(words: tuple[str, ...], read) -> list[str]:
    """Names in your expenses that look like what was typed."""
    known = read("SELECT DISTINCT items FROM expense")
    if known is None:
        return []
    names = {str(n).lower(): str(n) for n in known["items"]}
    typed = " ".join(words).lower()
    close = difflib.get_close_matches(typed, names, n=3, cutoff=0.6)
    parts = [n for n in names for part in n.split()
             if any(len(w) > 3 and difflib.SequenceMatcher(None, w.lower(), part).ratio() >= 0.8
                    for w in words)]
    return [names[n] for n in dict.fromkeys([*close, *parts])][:3]


def _totals(rows: pd.DataFrame, kind: str, request: RecordRequest, looked_for: str,
            shown: list[str]) -> Answer:
    """One line per year or month."""
    dates, amounts = pd.to_datetime(rows["date"]), rows["amount"]
    groups = amounts.groupby(dates.dt.strftime("%Y" if request.each == "year" else "%Y-%m"))
    months = dates.dt.to_period("M").nunique()
    return Answer(
        title=TABS[kind], about=f"{looked_for} · per {request.each}",
        values=[("", money(amounts.sum()))],
        lines=[f"Records: {len(rows)}",
               f"Average of the {months} month{'' if months == 1 else 's'} with one: {money(amounts.sum() / months)}"],
        table=pd.DataFrame({
            request.each.capitalize(): list(groups.groups), "Total": [money(v) for v in groups.sum()],
            "Records": [str(v) for v in groups.count()]}), text_table=True,
        page=f"Admin, {TABS[kind]}",
        meaning="Every matching record, whoever paid for it, added up. A dashboard that leaves "
                "some out can show less.", sql=shown)


def _with_id(kind: str, number: int, read) -> pd.DataFrame:
    rows = read(*QUERIES[kind]({"id": number}))
    if rows is None:
        raise NoAnswer("The records could not be read.")
    return rows


def _answer_ids(request: RecordRequest, read) -> Answer | str:
    """One card for an ID, a table for several, and what was not found."""
    ids = (request.id, *request.more_ids)
    kind, found = request.kinds[0], {}
    for kind in request.kinds:
        found = {i: rows for i in ids if len(rows := _with_id(kind, i, read))}
        if found:
            break
    searched = " or ".join(request.kinds)
    missing = [i for i in ids if i not in found]
    lines = []
    for i in missing:
        elsewhere = [k for k in QUERIES if k not in request.kinds and len(_with_id(k, i, read))]
        lines.append(f"There is no {kind if found else searched} with ID {i}" + (
            f", but there is {' and '.join(f'an {k}' if k[0] in 'aeiou' else f'a {k}' for k in elsewhere)} with "
            f"that ID. Ask for “{elsewhere[0]} ID {i}”" if elsewhere else ". It may have been deleted") + ".")
    if not found:
        return " ".join(lines)
    if len(request.kinds) > 1:  # the question did not say which list
        for i in found:
            also = [k for k in request.kinds if k != kind and len(_with_id(k, i, read))]
            if also:
                lines.append(f"ID {i} is also used for {' and '.join(f'an {k}' if k[0] in 'aeiou' else f'a {k}' for k in also)}. "
                             f"Ask for “{also[0]} ID {i}” to see it.")
    rows = pd.concat(found.values(), ignore_index=True)
    table, one = _table(rows, kind), len(rows) == 1
    sql, params = QUERIES[kind]({"id": next(iter(found))})
    shown = shown_record_sql(sql, params, [c for c in COLUMNS[kind] if c != "linked_to"])
    if not one:
        shown = re.sub(r"= \d+", f"IN ({', '.join(map(str, found))})", shown, count=1)
    record = table.iloc[0]
    return Answer(
        title=ONE[kind] if one else TABS[kind], about="ID " + ", ".join(map(str, found)),
        values=[("", money(rows.iloc[0]["amount"]) if one else f"{len(rows)} records")],
        lines=[*([f"{name}: {record[name]}" for name in table if name != "Amount" and record[name]] if one else []),
               *lines],
        table=None if one else table, text_table=True, sql=[shown],
        page=f"Admin, {TABS[kind]} (type the ID in the filter to change a record)",
        meaning="Looked up by ID, with the same query as Admin.")


def answer_records(request: RecordRequest, read=read_mart) -> Answer | str:
    if request.id is not None:
        return _answer_ids(request, read)
    for kind in request.kinds:
        sql, params = QUERIES[kind](_filters(request, kind))
        rows = read(sql, params)
        if rows is None:
            raise NoAnswer("The records could not be read.")
        if len(rows):
            break
    low, high = request.amounts
    amount = (money(low) if low == high else f"{money(low)} to {money(high)}" if low and high
              else f"{money(low)} or more" if low else f"{money(high)} or less") if low or high else ""
    looked_for = " · ".join([p for p in (
        f"“{' '.join(request.words)}”" if request.words else "",
        ", ".join(request.types), *(", ".join(v) for _, v in request.names), amount,
        request.period.label) if p])
    if rows.empty:
        close = _close_names(request.words, read) if request.words else []
        return (f"I found no {' or '.join(request.kinds)} record for {looked_for}."
                + (f" Did you mean {' or '.join(f'“{c}”' for c in close)}?" if close else ""))
    shown = [shown_record_sql(sql, params, [c for c in COLUMNS[kind] if c != "linked_to"])]
    count, total = len(rows), rows["amount"].sum()
    if request.only:
        rows = rows.head(request.only)
    one = len(rows) == 1
    lines = []
    if one:
        record = _table(rows, kind).iloc[0]
        lines += [f"{name}: {record[name]}" for name in record.index if name != "Amount" and record[name]]
    elif not request.only and kind != TRANSACTION:  # deposits and withdrawals don't add up
        lines.append(f"Records: {count}")
        lines.append("Every matching record counts here, whoever paid for it. A dashboard can show less.")
    if request.each and not one and kind != TRANSACTION:
        return _totals(rows, kind, request, looked_for, shown)
    if len(rows) > MOST_SHOWN:
        lines.append(f"The first {MOST_SHOWN} are shown. Add a year or a month to see fewer.")
        rows = rows.head(MOST_SHOWN)
    return Answer(
        title=ONE[kind] if one else TABS[kind], about=looked_for,
        values=[("", money(rows.iloc[0]["amount"]) if one else
                 f"{count if not request.only else len(rows)} records"
                 if request.only or kind == TRANSACTION else money(total))],
        lines=lines, table=None if one else _table(rows, kind), text_table=True,
        page=f"Admin, {TABS[kind]} (type the ID in the filter to change a record)",
        meaning="Searched the item and notes of each record, with the same query as Admin.", sql=shown,
    )
