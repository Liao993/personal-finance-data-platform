def _squash(text):
    """Upper case without spaces: statements often drop or add spaces."""
    return "".join(str(text).split()).upper()


def categorize_description_with_common_stores(description, common_store_directory):
    """Category of the first rule whose keyword appears in the statement line.
    Spaces and case are ignored on both sides, so a rule typed as
    'CORNER BAKERY' matches 'CORNERBAKERY VICTORIA'."""
    description_squashed = _squash(description)
    for store_name, category in common_store_directory.items():
        keyword = _squash(store_name)
        if keyword and keyword in description_squashed:
            return category
    return None
