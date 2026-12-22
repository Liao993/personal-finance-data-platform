"""Graphviz diagrams of the money rules on the Home page."""

# Diagrams of the same rules (rendered by st.graphviz_chart in the browser),
# one per kind of money so each stays small.
_DOT_HEAD = """
  rankdir=LR; bgcolor="transparent"; nodesep=0.3; ranksep=0.9;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=12,
        color="#888888", fontcolor="#111111", margin="0.15,0.08"];
  edge [fontname="Helvetica", fontsize=10, color="#999999", fontcolor="#999999"];
"""
FLOW_DIAGRAMS = [
    ("My money", "Income, expenses, the monthly split and moves between funds.", """
digraph mine {""" + _DOT_HEAD + """
  income  [label="Earning Input", fillcolor="#c8e6c9"];
  expense [label="Expense", fillcolor="#ffe0b2"];
  month   [label="Monthly saving", fillcolor="#fff9c4"];
  funds   [label="My saving funds", fillcolor="#bbdefb"];
  house   [label="House fund", fillcolor="#ffcdd2"];
  spent   [label="Spent", fillcolor="#ffcdd2"];
  income -> month [label="monthly earning\\n(not excluded)"];
  income -> funds [label="excluded from\\nmonthly calculation"];
  expense -> month [label="regular"];
  month -> spent [label="regular spending"];
  month -> funds [label="split"];
  month -> house [label="split (house)"];
  funds -> funds [label="Fund Transfer"];
  funds -> house [label="Fund Transfer"];
  funds -> spent [label="expense ticked\\nfund withdrawal"];
}"""),
    ("Owed to me: Loans out", "Lending is money out first; prepaid is an expense first.", """
digraph owed {""" + _DOT_HEAD + """
  funds  [label="My saving funds", fillcolor="#bbdefb"];
  card   [label="Expense paid\\nfor someone", fillcolor="#ffe0b2"];
  loans  [label="Loans out", fillcolor="#f8bbd0"];
  friend [label="They pay\\nme back", fillcolor="#eeeeee"];
  gone   [label="Never paid back", fillcolor="#ffcdd2"];
  funds -> loans [label="lend:\\nFund Transfer"];
  loans -> funds [label="paid back:\\nFund Transfer"];
  loans -> card [label="prepaid: expense\\nticked Loans out", style=dashed];
  friend -> loans [label="they pay back:\\nDeposit", style=dashed];
  loans -> gone [label="lend: Withdrawal\\nprepaid: untick", style=dotted];
}"""),
    ("Not my money", "A damage deposit or a loan from a friend.", """
digraph others {""" + _DOT_HEAD + """
  them  [label="Joe / tenant", fillcolor="#eeeeee"];
  fund  [label="Their fund\\n(e.g. Joe)", fillcolor="#e1bee7"];
  funds [label="My saving funds", fillcolor="#bbdefb"];
  them -> fund [label="Deposit"];
  fund -> them [label="Withdrawal\\n(give it back)"];
  fund -> funds [label="Fund Transfer\\n(use it)", style=dashed];
}"""),
]
