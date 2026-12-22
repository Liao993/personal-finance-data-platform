import os

from sqlalchemy import bindparam, create_engine, text

from house_sync import HOUSE_CATEGORY, SHEET_TAG, HouseRow


def get_engine():
    db_url = (
        f"postgresql+psycopg2://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}"
        f"@{os.getenv('POSTGRES_HOST', 'db')}:{os.getenv('POSTGRES_PORT', '5432')}"
        f"/{os.getenv('POSTGRES_DB')}"
    )
    return create_engine(db_url)


def fetch_sheet_rows(conn, lock=False):
    """The expense rows that came from the sheet, as (id, HouseRow)."""
    sql = f"""
        SELECT id, date, items, amount, COALESCE(house_category, '') AS house_category
        FROM expense
        WHERE trim(source_notes) = :tag
        ORDER BY id
        {"FOR UPDATE" if lock else ""}
    """
    rows = conn.execute(text(sql), {"tag": SHEET_TAG}).fetchall()
    return [
        (r.id, HouseRow(date=r.date, items=r.items, amount=r.amount, house_category=r.house_category))
        for r in rows
    ]


def apply_plan(conn, plan):
    """Remove, then add, inside the caller's transaction (all or nothing)."""
    removed = 0
    if plan.to_remove:
        result = conn.execute(
            text(
                "DELETE FROM expense WHERE id IN :ids AND trim(source_notes) = :tag"
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": [row_id for row_id, _ in plan.to_remove], "tag": SHEET_TAG},
        )
        removed = result.rowcount
        if removed != len(plan.to_remove):
            raise RuntimeError("House rows changed while syncing; nothing was changed. Try again.")
    if plan.to_add:
        conn.execute(
            text(
                """
                INSERT INTO expense (date, items, amount, category, source_notes, house_category)
                VALUES (:date, :items, :amount, :category, :source_notes, :house_category)
                """
            ),
            [
                {
                    "date": r.date,
                    "items": r.items,
                    "amount": r.amount,
                    "category": HOUSE_CATEGORY,
                    "source_notes": SHEET_TAG,
                    "house_category": r.house_category or None,
                }
                for r in plan.to_add
            ],
        )
    return len(plan.to_add), removed
