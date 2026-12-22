from decimal import Decimal as D

from modules.cash_flow.flows import (
    FROM_EARLIER, INCOME_GROUP, INVESTMENT_GROUP,
    KEPT_IN_FUNDS, MONTHLY_SAVING, NOT_SPLIT, PEOPLE_GROUP,
    REGULAR_SPENDING, SAVING, WITHDRAWAL, deposit_group,
    SPENT_FROM_FUNDS, CashFlowTotals, cash_flow_links, direct_to_fund,
    extra_split, monthly_saving, overspent,
    transfer_links,
)


def as_map(links):
    return {(l.source, l.target): l.value for l in links}


def totals(**kw):
    base = dict(
        counted_income={INCOME_GROUP: D("5000")},
        regular_spending={"Daily Expenses": D("2500"), "Bills": D("500")},
        saved_by_fund={"Travel": D("500"), "Retirement": D("1500")},
    )
    base.update(kw)
    return CashFlowTotals(**base)


def test_income_splits_into_spending_and_saving():
    t = totals()
    links = as_map(cash_flow_links(t))
    assert monthly_saving(t) == D("2000")
    assert links[(INCOME_GROUP, REGULAR_SPENDING)] == D("3000")
    assert links[(INCOME_GROUP, MONTHLY_SAVING)] == D("2000")
    assert links[(REGULAR_SPENDING, "Bills")] == D("500")
    assert links[(MONTHLY_SAVING, "Travel")] == D("500")
    assert links[(MONTHLY_SAVING, "Retirement")] == D("1500")
    assert (MONTHLY_SAVING, NOT_SPLIT) not in links


def test_every_node_balances():
    t = totals(
        excluded_income={INCOME_GROUP: D("900")},
        direct_income_by_fund={"Retirement": D("900")},
        other_deposits_by_fund={"Family": D("300")},
        withdrawals_by_fund={"Travel": D("800"), "Retirement": D("100")},
    )
    links = cash_flow_links(t)
    inflow, outflow = {}, {}
    for l in links:
        outflow[l.source] = outflow.get(l.source, 0) + l.value
        inflow[l.target] = inflow.get(l.target, 0) + l.value
    for node in set(inflow) & set(outflow):
        assert inflow[node] == outflow[node], node


def test_fund_withdrawals_and_kept():
    t = totals(withdrawals_by_fund={"Travel": D("800")},
               direct_income_by_fund={"Retirement": D("900")},
               other_deposits_by_fund={"Family": D("300")})
    links = as_map(cash_flow_links(t))
    assert links[(direct_to_fund(PEOPLE_GROUP), "Retirement")] == D("900")
    assert links[(direct_to_fund(PEOPLE_GROUP), "Family")] == D("300")
    assert links[("Travel", SPENT_FROM_FUNDS)] == D("800")
    # Travel got 500 and spent 800: 300 came from earlier savings.
    assert links[(FROM_EARLIER, "Travel")] == D("300")
    assert ("Travel", KEPT_IN_FUNDS) not in links
    assert links[("Retirement", KEPT_IN_FUNDS)] == D("2400")
    assert links[("Family", KEPT_IN_FUNDS)] == D("300")


def test_saving_not_yet_split():
    links = as_map(cash_flow_links(totals(saved_by_fund={})))
    assert links[(MONTHLY_SAVING, NOT_SPLIT)] == D("2000")


def test_split_more_than_saving():
    links = as_map(cash_flow_links(totals(saved_by_fund={"Travel": D("2500")})))
    t = totals(saved_by_fund={"Travel": D("2500")})
    assert extra_split(t) == D("500")
    # No extra bar on the left: only the three deposit kinds start a flow.
    assert {l.source for l in cash_flow_links(t)} <= {INCOME_GROUP, MONTHLY_SAVING,
                                                    REGULAR_SPENDING, "Travel"}


def test_overspent_month_has_no_saving():
    t = totals(counted_income={INCOME_GROUP: D("2000")}, saved_by_fund={})
    links = as_map(cash_flow_links(t))
    assert links[(INCOME_GROUP, REGULAR_SPENDING)] == D("2000")
    assert overspent(t) == D("1000")
    assert (INCOME_GROUP, MONTHLY_SAVING) not in links


def test_empty_period_has_no_links():
    assert cash_flow_links(CashFlowTotals()) == []


def test_transfer_links_sum_pairs_and_skip_same_place():
    links = transfer_links([
        ("Emergency", "Medium-term", D("200")),
        ("Emergency", "Medium-term", D("-300")),
        ("Travel", "Travel", D("50")),
    ])
    assert len(links) == 1
    assert links[0].value == D("500")
    assert links[0].source.strip() == "Emergency"
    assert links[0].target.strip() == "Medium-term"
    assert links[0].source != links[0].target


def test_excluded_income_and_money_from_people_keep_their_own_flows():
    t = totals(direct_income_by_fund={"Retirement": D("900")},
               direct_income_by_group_fund={(INVESTMENT_GROUP, "Retirement"): D("600")},
               other_deposits_by_fund={"Retirement": D("100")})
    links = as_map(cash_flow_links(t))
    assert links[(direct_to_fund(INVESTMENT_GROUP), "Retirement")] == D("600")
    # Not found by group, plus money from people: other money (not monthly).
    assert links[(direct_to_fund(PEOPLE_GROUP), "Retirement")] == D("400")


def test_spending_group_named_like_a_fund_gets_its_own_node():
    t = totals(regular_spending={"Others": D("100")},
               saved_by_fund={"Others": D("50")})
    links = as_map(cash_flow_links(t))
    assert links[(REGULAR_SPENDING, "Others (spending)")] == D("100")
    assert links[(MONTHLY_SAVING, "Others")] == D("50")


def test_each_deposit_group_keeps_its_own_flow():
    t = totals(
        counted_income={INCOME_GROUP: D("5000"), INVESTMENT_GROUP: D("200")},
        excluded_income={INCOME_GROUP: D("900")},
        direct_income_by_fund={"Retirement": D("900")},
        other_deposits_by_fund={"Family": D("300")},
        regular_spending={"Daily": D("3000")},
        saved_by_fund={"Travel": D("2200")},
    )
    links = as_map(cash_flow_links(t))
    # Counted income is shared out in proportion: 5000 / 5200 and 200 / 5200.
    assert links[(INCOME_GROUP, REGULAR_SPENDING)] == D("2884.62")
    assert links[(INVESTMENT_GROUP, REGULAR_SPENDING)] == D("115.38")
    assert links[(INCOME_GROUP, MONTHLY_SAVING)] == D("2115.38")
    assert links[(INVESTMENT_GROUP, MONTHLY_SAVING)] == D("84.62")
    # Income excluded from monthly never comes out of Monthly income.
    assert (direct_to_fund(INCOME_GROUP), "Retirement") not in links
    assert links[(direct_to_fund(PEOPLE_GROUP), "Retirement")] == D("900")
    assert links[(direct_to_fund(PEOPLE_GROUP), "Family")] == D("300")
    assert not any("All deposits" in key for key in links)


def test_deposit_group_from_the_exclude_tick_then_the_source():
    # Counted monthly = monthly income, whatever the source (monthly interest).
    assert deposit_group("Interest Earning") == INCOME_GROUP
    assert deposit_group("Capital Gain") == INCOME_GROUP
    assert deposit_group("Salary") == INCOME_GROUP
    assert deposit_group("Interest Earning", excluded=True) == INVESTMENT_GROUP
    assert deposit_group("Salary", excluded=True) == PEOPLE_GROUP
    assert deposit_group("Capital Gain", excluded=True) == INVESTMENT_GROUP


def test_transfer_into_house_fund_is_drawn_as_spending():
    links = transfer_links([
        ("Medium-term", "House", D("5000")),
        ("Medium-term", "Retirement", D("1000")),
    ], spent_into="House")
    kinds = {l.target.strip(): l.kind for l in links}
    assert kinds == {"House": WITHDRAWAL, "Retirement": SAVING}


def test_transfer_into_loans_out_is_red_like_house_and_repaid_is_green():
    links = transfer_links([
        ("Medium-term", "House", D("5000")),
        ("Medium-term", "Loans out", D("2000")),
        ("Loans out", "Medium-term", D("500")),
    ], spent_into=("House", "Loans out"))
    kinds = {(l.source.strip(), l.target.strip()): l.kind for l in links}
    assert kinds == {("Medium-term", "House"): WITHDRAWAL,
                     ("Medium-term", "Loans out"): WITHDRAWAL,
                     ("Loans out", "Medium-term"): SAVING}


def test_deposit_group_uses_the_admin_investment_list():
    # Sources ticked "Investment" in Admin decide the group, not fixed names.
    assert deposit_group("Crypto", True, {"Crypto"}) == INVESTMENT_GROUP
    assert deposit_group("Interest Earning", True, {"Crypto"}) == PEOPLE_GROUP
    assert deposit_group("Crypto", False, {"Crypto"}) == INCOME_GROUP
