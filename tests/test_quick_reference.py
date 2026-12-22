"""The expense pages' quick reference follows MONEY_RULES.md section 2."""
from modules.expense_input.components.quick_reference import RULES, rules_frame


def test_lists_every_case_the_owner_asked_for():
    cases = " ".join(case for case, _, _ in RULES)
    for case in ("Everyday expense", "A fund pays", "Prepaid for a friend",
                 "Lend cash from savings", "Money that isn't yours", "Reward points"):
        assert case in cases


def test_prepaid_goes_to_loans_out_and_is_never_deleted():
    rows = {case.strip(): (where, how) for case, where, how in RULES}
    assert "Loans out" in rows["Prepaid for a friend"][1]
    assert rows["↳ friend pays you back"] == ("Transactions > Deposit / Withdrawal",
                                              "Deposit into Loans out.")
    assert "Don't delete" in rows["↳ never pays back"][1]


def test_page_rows_come_last():
    df = rules_frame([("A trip", "Here", "Pick the trip")])
    assert list(df.columns) == ["What happened", "Where", "What to do"]
    assert df.iloc[-1].tolist() == ["A trip", "Here", "Pick the trip"]
    assert len(df) == len(RULES) + 1
