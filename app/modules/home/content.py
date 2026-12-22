"""Text shown on the Home page: page list, monthly routine, money rules,
special cases and the record guide. Same rules as MONEY_RULES.md."""

# Pages by what they are for (sidebar order follows this list).
PAGE_GROUPS = [
    ("Record", [
        ("pages/1_Earning_Input.py", "Earning Input", ":material/payments:",
         "Every earning. Tick *exclude from monthly* to send it straight to a fund."),
        ("pages/2_Manual_Expense_Input.py", "Manual Expense", ":material/edit_note:",
         "One expense. Tick *fund withdrawal* when a fund pays for it."),
        ("pages/3_Upload_Expense.py", "Upload Expense", ":material/upload_file:",
         "A card or bank statement, reviewed before saving."),
        ("pages/4_Expense_Source_Checklist.py", "Expense Source Checklist", ":material/checklist:",
         "Tick each card's statement once its month is entered."),
    ]),
    ("Save and move", [
        ("pages/5_Monthly_Saving_Calculation.py", "Monthly Saving", ":material/calculate:",
         "Income minus spending, split into fund deposits."),
        ("pages/6_Transactions.py", "Transactions", ":material/swap_horiz:",
         "Account and fund transfers, plain deposits and withdrawals."),
    ]),
    ("Review", [
        ("pages/7_Current_Saving_Status.py", "Current Saving", ":material/savings:",
         "Balance of each fund and account."),
        ("pages/8_Historical_Stats.py", "Historical Stats", ":material/bar_chart:",
         "Income, spending and saving over time."),
        ("pages/9_Traveling_Spending_Stats.py", "Travel Stats", ":material/flight:",
         "What each trip cost."),
        ("pages/10_House_Expenses.py", "House Expenses", ":material/home:",
         "Synced from the Google Sheet, kept apart."),
        ("pages/11_TFSA_RRSP.py", "TFSA / RRSP", ":material/account_balance:",
         "Contribution room from account transfers."),
        ("pages/12_Investment_Portfolio.py", "Investment Portfolio", ":material/trending_up:",
         "Holdings by fund vs your investment strategy."),
    ]),
    ("Settings and help", [
        ("pages/13_Admin.py", "Admin", ":material/settings:",
         "Fix records, edit categories, funds, accounts."),
        ("pages/14_AI_Chat.py", "AI Chat", ":material/chat:",
         "Ask about your money in plain English."),
    ]),
]

# Monthly routine: (step title, what to do, page to open).
ROUTINE = [
    ("Record income", "Add the month's earnings.", "pages/1_Earning_Input.py"),
    ("Record expenses", "Add or upload them. Mark the ones a fund pays for.",
     "pages/3_Upload_Expense.py"),
    ("Split the saving", "Decide how much each fund gets this month.",
     "pages/5_Monthly_Saving_Calculation.py"),
    ("Move the money", "Make the bank moves, then record them as account transfers.",
     "pages/6_Transactions.py"),
    ("Check balances", "Funds, accounts and TFSA / RRSP room.",
     "pages/7_Current_Saving_Status.py"),
]

# Money rules: (icon, title, bullets). Same rules as MONEY_RULES.md.
RULES = [
    (":material/payments:", "Deposits", [
        "**Monthly income**: income not ticked *exclude from monthly calculation*, "
        "any source (pay, cashback, monthly interest). Only this makes the monthly "
        "saving.",
        "**Investment**: income ticked *exclude from monthly calculation* whose "
        "source is ticked *Investment* in Admin. Goes straight into a fund.",
        "**Other money**: other income ticked *exclude from monthly calculation*, "
        "and money from people. Goes straight into a fund.",
    ]),
    (":material/shopping_cart:", "Expenses", [
        "**Regular spending** = **housing** (the monthly deposit into the House "
        "fund) + **non-housing** (expenses without the fund withdrawal tick).",
        "Ticked *fund withdrawal*: a fund pays, so it stays out of the monthly "
        "saving.",
        "**Travel is never regular spending**: trips are paid from Traveling Funds.",
    ]),
    (":material/calculate:", "Monthly saving", [
        "**Monthly income − regular spending.**",
        "Split across the funds by each fund's **%** (Admin > Funds) on *Monthly "
        "Saving*; each fund gets a *saved from* deposit.",
        "A short month saves $0 and takes the gap from the Short-month cover fund "
        "(Emergency).",
    ]),
    (":material/savings:", "Fund balance", [
        "**Deposits − withdrawals.**",
        "It can go below zero when a fund spends more than it received.",
    ]),
    (":material/sync_alt:", "Fund transfer", [
        "Moves money from one fund to another (*Transactions > Fund Transfer*).",
        "Between saving funds: not income, not spending.",
        "**Into House or Loans out**: counts as spent from that fund (red on the "
        "chart); a move back out undoes it.",
    ]),
    (":material/account_balance:", "Account transfer", [
        "A real bank move inside one fund (*Transfer Out / In*).",
        "Balances don't change; TFSA / RRSP room counts these.",
    ]),
    (":material/handshake:", "Lending (money out first)", [
        "**Lend:** Fund Transfer *your fund → Loans out*.",
        "**Paid back:** Fund Transfer *Loans out → your fund*.",
        "**Never paid back:** *Withdrawal* from Loans out.",
    ]),
    (":material/receipt_long:", "Prepaid (expense first)", [
        "**You pay for someone:** expense with *fund withdrawal* ticked from Loans out.",
        "**Paid back:** *Deposit* into Loans out.",
        "**Never paid back:** untick the fund withdrawal: it becomes your spending.",
    ]),
    (":material/volunteer_activism:", "Not my money", [
        "A damage deposit, a loan to you: *Deposit* when it arrives, *Withdrawal* "
        "when you give it back (*Transactions > Deposit / Withdrawal*).",
        "Never income or spending. Tip: a fund per person (e.g. Joe).",
    ]),
]

# Special cases: (case, what to do). Current rules (MONEY_RULES.md section 3).
SPECIAL_CASES = [
    ("Refund or wrong amount",
     "Edit the expense in *Admin > Expenses* (delete it for a full refund). "
     "Nothing to rerun."),
    ("A split month changes (edit, new row, refund)",
     "The fund first in Admin's **Adjust order** takes the difference in its "
     "*saved from* deposit."),
    ("A month falls short",
     "Deposits are cut in **Adjust order**, each down to $0. The rest is one "
     "withdrawal from the **Short-month cover** fund (\"saved from YYYY MM - "
     "adjustment\"). House is never cut. It happens on its own when you "
     "save the month on *Monthly Saving*: enter the month's expenses as normal "
     "(no fund tick). The Emergency fund is never offered as the fund that pays "
     "an expense."),
    ("Fund withdrawal for an expense",
     "Written by the expense form and kept in sync. Don't add it again on "
     "*Transactions*."),
    ("Rerun Calculation (Monthly Saving)",
     "Only to re-split one month, e.g. the house amount changed. It uses **today's "
     "%** and replaces that month's *saved from* deposits."),
]

# Which page records what: (what happened, where, what it writes).
RECORD_GUIDE = [
    ("Pay or bonus I keep, counted in the month", "Earning Input, *exclude from monthly calculation* **unticked**",
     "Income → monthly saving → *saved from* deposits"),
    ("Money I keep, straight to a fund (stock gain, gift)", "Earning Input, *exclude from monthly calculation* **ticked**",
     "Income + one deposit into the fund"),
    ("Everyday expense", "Expense Input / Upload", "Expense → lowers the monthly saving"),
    ("A fund pays for it (car repair, trip)", "Expense, tick *fund withdrawal*",
     "Expense + one withdrawal from the fund"),
    ("Split the month's saving", "Monthly Saving", "*saved from* deposits per fund"),
    ("Move my money between funds", "Transactions → Fund Transfer", "Withdrawal + deposit pair"),
    ("Move money between bank accounts", "Transactions → Account Transfer",
     "Transfer Out / In (same fund)"),
    ("Lend money (it should come back)", "Fund Transfer → Loans out; back: Loans out → fund",
     "Never back: Withdrawal from Loans out"),
    ("Pay for someone (prepaid)", "Expense ticked from Loans out; back: Deposit into Loans out",
     "Never back: untick the fund withdrawal"),
    ("Money that isn't mine (damage deposit, a loan)", "Transactions → Deposit / Withdrawal",
     "One plain deposit; giving it back = one plain withdrawal"),
]
