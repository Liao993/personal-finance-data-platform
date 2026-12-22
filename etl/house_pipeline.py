"""Sync house expenses from the Google Sheet into the database.

    python house_pipeline.py preview          # show what would change (JSON)
    python house_pipeline.py sync             # make the database match the sheet
    python house_pipeline.py apply <id>       # apply that exact preview

`sync` is what the page's button runs. It writes nothing and answers
"confirm" when many rows are gone from the sheet; `apply` then goes ahead, but
only if the changes are still the ones shown. `preview` never writes.
"""
import json
import sys

from extract import extract
from house_sync import check_safe, plan_sync, rows_from_frame
from load import apply_plan, fetch_sheet_rows, get_engine
from transformed import sheet_notes, transformation

# Path to the credentials inside the container
CREDS_PATH = "/service/google_creds.json"


def build_plan(conn, lock=False):
    """The changes to make, and the sheet rows worth a look."""
    raw = extract(CREDS_PATH)
    sheet_rows = rows_from_frame(transformation(raw))
    db_rows = fetch_sheet_rows(conn, lock=lock)
    check_safe(sheet_rows, db_rows)
    return plan_sync(sheet_rows, db_rows), sheet_notes(raw)


def preview():
    with get_engine().connect() as conn:
        plan, notes = build_plan(conn)
    return {**plan.summary(), **notes}


def sync(expected_fingerprint=None):
    """Apply the changes in one transaction (all or nothing)."""
    with get_engine().begin() as conn:
        plan, notes = build_plan(conn, lock=True)
        if expected_fingerprint is None:
            if plan.needs_confirm:
                return {"status": "confirm", **plan.summary(), **notes}
        elif plan.fingerprint != expected_fingerprint:
            raise RuntimeError(
                "The sheet or the database changed since the preview. Nothing was changed; fetch again."
            )
        apply_plan(conn, plan)
    return {"status": "done", **plan.summary(), **notes}


def main(argv):
    try:
        if argv[1:] == ["preview"]:
            result = preview()
        elif argv[1:] == ["sync"]:
            result = sync()
        elif len(argv) == 3 and argv[1] == "apply":
            result = sync(argv[2])
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (ValueError, RuntimeError) as error:  # messages written for the page
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
