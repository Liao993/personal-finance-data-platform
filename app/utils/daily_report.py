"""The daily "what to buy" report (2026-12-21): the same signals as the
Investment Portfolio Dashboard, laid out as three lists:

1. Worth buying today: ETFs at a dip step, stocks in a P/E buy zone that pass
   the quality gate (size cap respected).
2. Close to a buy price: within near_buy_pct % above the first buy price.
3. Cheap but don't add: reached a step / zone but blocked (size cap,
   quality gate, P/E not reliable).

Each line: buy % (of your dip reserve), today's price, the buy-below price to
set the order at, the next deeper level, and one reason.

Privacy: the report is e-mailed, so it holds only public quotes and
percentages: ticker, fund and asset class names, steps and zones, market
prices and the buy-below prices worked out from them, EPS figures, and % points
vs the fund's target. Never holding values, units, the price you paid,
balances or account names. Pure functions on DataFrames: tests need no
database."""
from __future__ import annotations

from datetime import date
from html import escape

import pandas as pd  # type: ignore

GROUPS = (("buy", "🟢 Worth buying today"),
          ("near", "🟡 Close to a buy price"),
          ("skip", "🔴 Cheap but don't add"))


def _num(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(value) else value


def _money(value, currency) -> str:
    value = _num(value)
    if value is None:
        return "—"
    return f"{'US$' if currency == 'USD' else '$'}{value:,.2f}"


def _signal(row) -> str:
    if row["group"] == "near":
        return "Close to a buy price"
    if row["asset_type"] == "Stock":
        return row.get("zone") or "—"
    step = _num(row.get("dip_step"))
    return f"Dip step {int(step)}" if step else "—"


def _why(row) -> str:
    """One reason, in plain words."""
    parts = []
    if row["asset_type"] == "ETF":
        depth = _num(row.get("from_high_pct"))
        if depth is not None:
            parts.append(f"{abs(depth):.1f}% below its 52-week high "
                         f"({_money(row.get('high_52w'), row.get('currency'))})")
    else:
        pe, normal = _num(row.get("pe_now")), _num(row.get("normal_pe_used"))
        vs = _num(row.get("pe_vs_normal_pct"))
        if pe and normal and vs is not None:
            parts.append(f"{row.get('pe_basis') or ''} P/E {pe:.1f} vs normal {normal:.1f} "
                         f"({abs(vs):.0f}% {'below' if vs < 0 else 'above'})".strip())
        if row["group"] == "buy":
            parts.append("EPS ✓")
    if row["group"] == "skip":
        if _num(row.get("capped_step")) is not None:
            parts.append("don't add: over your size cap for one stock in this fund")
        else:
            parts.append(f"don't add: {row.get('quality_note')}")
    gap, target = _num(row.get("gap_pts")), _num(row.get("target_pct"))
    if row["group"] != "skip" and gap is not None and target:
        cls = row.get("asset_class")
        parts.append(f"{cls} {abs(gap):.1f} pts under target" if gap < 0
                     else f"{cls} already {gap:.1f} pts over target: buy less or skip")
    return "; ".join(p for p in parts if p)


def report_rows(signals: pd.DataFrame, allocation: pd.DataFrame) -> pd.DataFrame:
    """One row per fund + ticker in a group (buy / near / skip), with the
    columns the e-mail shows. Under-target classes and deeper steps first."""
    columns = ["group", "ticker", "asset_type", "fund", "asset_class", "signal",
               "buy_pct", "price", "buy_below", "next_level", "why"]
    if signals is None or signals.empty:
        return pd.DataFrame(columns=columns)
    df = signals[signals["asset_type"].isin(["ETF", "Stock"])].copy()
    if df.empty:
        return pd.DataFrame(columns=columns)

    def flag(name):
        if name not in df:
            return pd.Series(False, index=df.index)
        return df[name].fillna(False).astype(bool)

    def has(name):
        return df[name].notna() if name in df else pd.Series(False, index=df.index)

    buy = has("dip_step")
    skip = ~buy & (has("capped_step") | (flag("eps_weak") & has("wait_step")))
    near = ~buy & ~skip & flag("near")
    df["group"] = None
    df.loc[buy, "group"] = "buy"
    df.loc[near, "group"] = "near"
    df.loc[skip, "group"] = "skip"
    df = df[df["group"].notna()].copy()
    if df.empty:
        return pd.DataFrame(columns=columns)
    df["fund"] = df["fund_category"].fillna("(watch list)") if "fund_category" in df else "(watch list)"
    df["asset_class"] = df["asset_class"].fillna("(Not set)") if "asset_class" in df else "(Not set)"
    df = df.drop_duplicates(["fund", "ticker"])
    if allocation is not None and not allocation.empty:
        plan = allocation[["fund", "asset_class", "gap_pts", "target_pct"]]
        df = df.merge(plan, on=["fund", "asset_class"], how="left")
    else:
        df["gap_pts"], df["target_pct"] = float("nan"), float("nan")
    currency = df["currency"] if "currency" in df else pd.Series(None, index=df.index)
    df["signal"] = [_signal(r) for _, r in df.iterrows()]
    df["price"] = [_money(p, c) for p, c in zip(df["current_price"], currency)]
    df["buy_below_text"] = [_money(p, c) for p, c in zip(df["buy_below"], currency)]
    df["next_level"] = [
        f"{_num(b):g}% below {_money(p, c)}" if _num(p) and _num(b) is not None else "—"
        for p, b, c in zip(df["next_below"], df["next_buy_pct"], currency)]
    df["why"] = [_why(r) for _, r in df.iterrows()]
    order = {"buy": 0, "near": 1, "skip": 2}
    df["_g"] = df["group"].map(order)
    df["_under"] = pd.to_numeric(df["gap_pts"], errors="coerce").lt(0)
    df["_step"] = pd.to_numeric(df["dip_step"], errors="coerce").fillna(0)
    df["_dist"] = (pd.to_numeric(df["current_price"], errors="coerce")
                   / pd.to_numeric(df["buy_below"], errors="coerce"))
    df = df.sort_values(["_g", "_under", "_step", "_dist"],
                        ascending=[True, False, False, True], kind="stable", na_position="last")
    # Buy % of the level shown: the step / zone reached, or (close) the first one.
    df["buy_pct"] = [f"{_num(b):g}%" if g != "skip" and _num(b) is not None else "—"
                     for g, b in zip(df["group"], df["buy_pct"])]
    df["buy_below"] = df["buy_below_text"]
    return df[columns].reset_index(drop=True)


HEADERS = ["Ticker", "Signal", "Buy %", "Price", "Buy below", "Next level", "Why"]


def build_report(rows: pd.DataFrame, as_of: date, failed: list | None = None) -> dict | None:
    """{'subject', 'text', 'html', 'buys'} for the e-mail, or None when
    nothing is worth buying today (no e-mail that day)."""
    if rows.empty or not (rows["group"] == "buy").any():
        return None
    buys = rows[rows["group"] == "buy"]
    tickers = ", ".join(dict.fromkeys(buys["ticker"]))
    subject = (f"Portfolio: {len(buys)} worth buying ({tickers}) · {as_of:%b %d}")
    text = [f"Daily portfolio signals, {as_of:%A %B %d, %Y}"]
    cell = "padding:6px 10px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top"
    html = [f"<h3 style='margin-bottom:4px'>Daily portfolio signals, {as_of:%A %B %d, %Y}</h3>",
            "<p style='margin-top:0;color:#666'>Buy % = share of your dip reserve. Set your "
            "limit order at the <b>Buy below</b> price; the next level is the deeper zone.</p>"]
    for key, title in GROUPS:
        part = rows[rows["group"] == key]
        if part.empty:
            continue
        text += ["", title.upper()]
        html.append(f"<h4 style='margin:16px 0 6px'>{title}</h4>")
        html.append("<table style='border-collapse:collapse;font-size:14px'><tr>"
                    + "".join(f"<th style='{cell};background:#f3f3f3'>{h}</th>" for h in HEADERS)
                    + "</tr>")
        for _, r in part.iterrows():
            kind = "stock" if r["asset_type"] == "Stock" else "ETF"
            head = f"{r['ticker']} ({kind}) · {r['fund']} · {r['asset_class']}"
            text.append(f"- {head}: {r['signal']}, buy {r['buy_pct']}, price {r['price']}, "
                        f"buy below {r['buy_below']}, next {r['next_level']}. {r['why']}")
            values = [f"<b>{escape(r['ticker'])}</b><br><span style='color:#666;font-size:12px'>"
                      f"{escape(kind)} · {escape(str(r['fund']))}</span>",
                      escape(r["signal"]), escape(r["buy_pct"]), escape(r["price"]),
                      f"<b>{escape(r['buy_below'])}</b>", escape(r["next_level"]),
                      escape(r["why"])]
            html.append("<tr>" + "".join(f"<td style='{cell}'>{v}</td>" for v in values) + "</tr>")
        html.append("</table>")
    note = ("Advice only, from the rules on your Investment Portfolio page: ETFs vs their "
            "52-week high; stocks by the quality gate (EPS > 0, outlook not worse) and P/E vs "
            "their normal P/E; size cap first. Buy in stages, one zone's % at a time. "
            "Prices may be up to a day old.")
    if failed:
        note += f" No price today for: {', '.join(failed)}."
    text += ["", note]
    html.append(f"<p style='color:#666;font-size:12px;margin-top:16px'>{escape(note)}</p>")
    return {"subject": subject, "text": "\n".join(text), "html": "\n".join(html),
            "buys": len(buys)}
