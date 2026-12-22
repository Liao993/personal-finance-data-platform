import streamlit as st  # type: ignore


def _card(label: str, amount: str, colour: str, big: bool = False) -> str:
    size = (22, 26) if big else (20, 24)
    return (f"<p style='font-size: {size[0]}px; color: {colour};'><b>{label}</b></p>"
            f"<p style='font-size: {size[1]}px; color: {colour};'><b>{amount}</b></p>")


def display_saving_kpis(pool, amounts: dict, colors: dict, pcts: dict | None = None) -> None:
    """Total card, then one card per fund in the split (Admin Display order),
    in the fund's chart colour."""
    st.markdown("<h1 style='text-align: center;'>Saving Overview</h1>", unsafe_allow_html=True)

    # Below 0 = the month spent more than it earned (the cover fund pays).
    pool = float(pool)
    short = pool < 0
    cards = [_card("Short (from Emergency)" if short else "Total",
                   f"-${-pool:,.2f}" if short else f"${pool:,.2f}",
                   "#e05a5a" if short else "green", big=True)]
    for fund, amount in amounts.items():
        pct = (pcts or {}).get(fund)
        label = f"{fund} ({float(pct):.2f}%)" if pct is not None else fund
        cards.append(_card(label, f"${float(amount):,.2f}", colors.get(fund, "#8a8a8a")))

    # One row, Total plus every fund in the split (2026-12-13).
    for col, card in zip(st.columns(len(cards)), cards):
        col.markdown(card, unsafe_allow_html=True)
