"""Add fyers_trades.segment_type for the equity/FNO filter (docs/17).

Owner 2026-10-24 — "need a filter equity and FNO". Confirmed live that
Fyers' Trade History response field ``segment`` uses a different code
scheme (``10``/``11`` seen live) from the request-side ``segment_type``
filter (1 equity / 2 equity-derivatives-"FNO"), so it can't be decoded
after the fact — ``segment_type`` is populated at sync time from which
request fetched the trade instead. Existing rows get ``0`` (legacy/
unknown) until the next `analytical-fyers sync` re-populates them with a
real value (the sync was switched to fetch segment_type 1 and 2
separately in the same change).

Revision ID: 0010_fyers_segment_type
Revises: 0009_fyers_tables
Create Date: 2026-10-24
"""

from __future__ import annotations

from alembic import op

revision = "0010_fyers_segment_type"
down_revision = "0009_fyers_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE fyers_trades ADD COLUMN IF NOT EXISTS "
        "segment_type INTEGER NOT NULL DEFAULT 0"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE fyers_trades DROP COLUMN IF EXISTS segment_type")
