"""First guess of a row's category, from the rules in Admin > Stores."""
from __future__ import annotations

from modules.upload_pdf.middle_layer.common_category import (
    categorize_description_with_common_stores,
)
from modules.upload_pdf.middle_layer.travel_category import categorize_description_travel
from utils.reference_data import get_merchant_category_rules

NOT_CATEGORIZED = "Not Categorized"


def categorize(description: str) -> str:
    """Travel first, then the store keywords. The travel category and the trip
    are picked in the review table."""
    return (
        categorize_description_travel(description)
        or categorize_description_with_common_stores(description, get_merchant_category_rules())
        or NOT_CATEGORIZED
    )
