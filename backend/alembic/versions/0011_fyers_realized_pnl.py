"""Fyers realised P&L table (docs/17).

Owner 2026-10-24 — "add P/L and daya wise and stock wise" — a deliberate
reversal of this module's original "Charges and MTF charges only" scope,
recorded as such. One row per (close_date, symbol, segment_type) from
Fyers' Realised P&L Report; ``close_date`` is which day was queried, not a
field the response itself carries (confirmed live it has none) — see
``FyersRealizedPnl``'s own docstring in app/db/models.py.

Revision ID: 0011_fyers_realized_pnl
Revises: 0010_fyers_segment_type
Create Date: 2026-10-24
"""

from __future__ import annotations

from alembic import op

revision = "0011_fyers_realized_pnl"
down_revision = "0010_fyers_segment_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS fyers_realized_pnl (
            id             BIGSERIAL PRIMARY KEY,
            close_date     DATE NOT NULL,
            symbol         TEXT NOT NULL,
            segment_type   INTEGER NOT NULL,
            segment_name   TEXT,
            exchange_name  TEXT,
            buy_qty        INTEGER NOT NULL,
            buy_rate       NUMERIC(18, 4) NOT NULL,
            sell_qty       INTEGER NOT NULL,
            sell_rate      NUMERIC(18, 4) NOT NULL,
            realized_pnl   NUMERIC(18, 4) NOT NULL,
            fetched_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fyers_realized_pnl_identity UNIQUE (close_date, symbol, segment_type)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_fyers_realized_pnl_close_date "
        "ON fyers_realized_pnl (close_date)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_fyers_realized_pnl_symbol ON fyers_realized_pnl (symbol)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS fyers_realized_pnl")
