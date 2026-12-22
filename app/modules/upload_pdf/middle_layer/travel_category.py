from utils.reference_data import get_merchant_keywords


def categorize_description_travel(description):
    """Return "Traveling" for a statement line that looks like travel, else None.

    A line ending in a region code that is not a home region is travel, unless
    it is a known local bill (not_travel rules). A hotel booking site is always
    travel. With no home region set up, region codes are ignored.
    """
    home_regions = get_merchant_keywords("home_region")
    not_travel = get_merchant_keywords("not_travel")
    description_upper = description.upper()
    last_two_letters = description[-2:]
    if (
        home_regions
        and last_two_letters not in home_regions
        and not any(word in description_upper for word in not_travel)
    ):
        return "Traveling"
    if any(word in description_upper for word in get_merchant_keywords("hotel")):
        return "Traveling"
    return None
