"""One color per kind of house cost, the same in every chart and panel.

Mid-tone hues that read on the dark and the light theme. Panels tint their
background with the same color at low opacity. The KPI cards have
their own colors (kpi.py).
"""

NEUTRAL = "#7b8794"
MORTGAGE = "#d28e05"
REGULAR = "#0aa03a"
TAX = "#338ced"
REPAIRS = "#8b78ea"
MOVE_IN = "#e24d8b"
ENERGY = "#e76624"
WATER = "#00a888"

TYPE_COLORS = {
    "Mortgage": MORTGAGE, "Extra Mortgage": MORTGAGE, "Regular Expenses": REGULAR,
    "Repairs": REPAIRS, "Tax": TAX, "Other": MOVE_IN,
}
CATEGORY_COLORS = {
    "Mortgage": MORTGAGE, "Tax": TAX, "Electricity": ENERGY, "Oil": ENERGY,
    "Insurance": REGULAR, "Internet": REGULAR, "Snow Removal": REGULAR,
    "Water & Sewage": WATER, "Repair": REPAIRS,
}


def color_of(label: str) -> str:
    """The color of a type or category; totals and "Others" are gray."""
    return TYPE_COLORS.get(label) or CATEGORY_COLORS.get(label) or NEUTRAL
