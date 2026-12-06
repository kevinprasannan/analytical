"""Paper trading tables (docs/18).

Owner 2026-12-06 — "Plan a paper trading small level we will plan rule and restriction" →
"confirm go". Additive only: four new tables for a simulated account (accounts, orders incl.
rejected ones, fills, per-position stop/target). Nothing here is ever sent to a broker. See
``PaperAccount`` / ``PaperOrder`` / ``PaperFill`` / ``PaperPositionLevel`` in app/db/models.py.

Revision ID: 0013_paper_trading
Revises: 0012_irdai_life_new_business
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op

revision = "0013_paper_trading"
down_revision = "0012_irdai_life_new_business"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_accounts (
            id               BIGSERIAL PRIMARY KEY,
            name             VARCHAR(64) NOT NULL DEFAULT 'default',
            starting_capital NUMERIC(20, 2) NOT NULL,
            rules            JSONB NOT NULL DEFAULT '{}',
            created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_orders (
            id              BIGSERIAL PRIMARY KEY,
            account_id      BIGINT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            symbol          VARCHAR(64) NOT NULL,
            product         VARCHAR(16) NOT NULL,
            side            VARCHAR(4) NOT NULL,
            qty             INTEGER NOT NULL,
            limit_price     NUMERIC(20, 4),
            ltp             NUMERIC(20, 4),
            fill_price      NUMERIC(20, 4),
            stop_loss       NUMERIC(20, 4),
            target          NUMERIC(20, 4),
            status          VARCHAR(12) NOT NULL,
            is_entry        BOOLEAN NOT NULL,
            source          VARCHAR(16) NOT NULL DEFAULT 'MANUAL',
            violations      JSONB,
            instrument_id   INTEGER,
            provider_symbol VARCHAR(64),
            note            TEXT
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_paper_orders_account_created "
        "ON paper_orders (account_id, created_at)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_fills (
            id               BIGSERIAL PRIMARY KEY,
            account_id       BIGINT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
            order_id         BIGINT NOT NULL REFERENCES paper_orders(id) ON DELETE CASCADE,
            ts               TIMESTAMPTZ NOT NULL,
            symbol           VARCHAR(64) NOT NULL,
            product          VARCHAR(16) NOT NULL,
            side             VARCHAR(4) NOT NULL,
            qty              INTEGER NOT NULL,
            price            NUMERIC(20, 4) NOT NULL,
            charges          NUMERIC(20, 2) NOT NULL,
            charge_breakdown JSONB NOT NULL,
            close_reason     VARCHAR(16)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_paper_fills_account_ts ON paper_fills (account_id, ts)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_position_levels (
            id         BIGSERIAL PRIMARY KEY,
            account_id BIGINT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
            symbol     VARCHAR(64) NOT NULL,
            stop_loss  NUMERIC(20, 4),
            target     NUMERIC(20, 4),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT paper_position_levels_identity UNIQUE (account_id, symbol)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS paper_position_levels")
    op.execute("DROP TABLE IF EXISTS paper_fills")
    op.execute("DROP TABLE IF EXISTS paper_orders")
    op.execute("DROP TABLE IF EXISTS paper_accounts")
