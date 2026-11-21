"""Fyers charges / MTF interest reporting tables (docs/17).

Owner 2026-10-24 — "i have fyers login i need to analysis my trade book and
Charges and MTF charges only". Three new tables, entirely separate from the
instrument/engine schema (no FK to ``instruments`` — Fyers' own symbol
strings don't map to this app's ``contract_key`` convention): ``fyers_trades``
(Trade History), ``fyers_charges`` (day-wise Charges Report), and
``fyers_ledger_entries`` (Ledger Report, with ``is_mtf``/``is_mtf_interest``
derived at sync time). Nothing here is scored or read by any existing
screen; it's a standalone owner-facing report.

``0001_phase1_baseline`` builds the baseline with ``Base.metadata.create_all``
against the *current* models (``app/db/models.py`` now includes
``FyersTrade``/``FyersCharge``/``FyersLedgerEntry``), so on a fresh DB these
tables already exist — hence ``IF NOT EXISTS``, same pattern as 0005-0008.

Revision ID: 0009_fyers_tables
Revises: 0008_option_data_archive
Create Date: 2026-10-24
"""

from __future__ import annotations

from alembic import op

revision = "0009_fyers_tables"
down_revision = "0008_option_data_archive"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS fyers_trades (
            id                 BIGSERIAL PRIMARY KEY,
            trade_number       TEXT NOT NULL,
            order_number       TEXT NOT NULL,
            exchange_order_no  TEXT,
            symbol             TEXT NOT NULL,
            description        TEXT,
            exchange           INTEGER,
            segment            INTEGER,
            side               INTEGER NOT NULL,
            product_type       TEXT NOT NULL,
            traded_qty         INTEGER NOT NULL,
            trade_price        NUMERIC(18, 4) NOT NULL,
            trade_value        NUMERIC(18, 4) NOT NULL,
            traded_at          DATE NOT NULL,
            fetched_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fyers_trades_identity UNIQUE (trade_number)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS fyers_charges (
            id                   BIGSERIAL PRIMARY KEY,
            trade_date           DATE NOT NULL,
            segment_type         INTEGER NOT NULL DEFAULT 0,
            brokerage            NUMERIC(18, 4) NOT NULL,
            transaction_charges  NUMERIC(18, 4) NOT NULL,
            gst                  NUMERIC(18, 4) NOT NULL,
            ipft                 NUMERIC(18, 4) NOT NULL,
            sebi_toc             NUMERIC(18, 4) NOT NULL,
            stamp_duty           NUMERIC(18, 4) NOT NULL,
            stt                  NUMERIC(18, 4) NOT NULL,
            total                NUMERIC(18, 4) NOT NULL,
            turnover             NUMERIC(18, 4) NOT NULL,
            fetched_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT fyers_charges_identity UNIQUE (trade_date, segment_type)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS fyers_ledger_entries (
            id                BIGSERIAL PRIMARY KEY,
            entry_date        DATE NOT NULL,
            transaction_type  TEXT NOT NULL,
            description       TEXT NOT NULL,
            credit_amount     NUMERIC(18, 4) NOT NULL,
            debit_amount      NUMERIC(18, 4) NOT NULL,
            running_balance   NUMERIC(18, 4) NOT NULL,
            is_mtf            BOOLEAN NOT NULL,
            is_mtf_interest   BOOLEAN NOT NULL,
            fetched_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
            -- found live 2026-10-24: (entry_date, running_balance) alone
            -- collided on two genuinely different same-day entries that
            -- happened to land on the same running balance; widened to
            -- the full row content (see app/db/models.py FyersLedgerEntry)
            CONSTRAINT fyers_ledger_identity UNIQUE (
                entry_date, transaction_type, description,
                credit_amount, debit_amount, running_balance
            )
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_fyers_trades_traded_at ON fyers_trades (traded_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_fyers_trades_symbol ON fyers_trades (symbol)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_fyers_ledger_entries_mtf "
        "ON fyers_ledger_entries (is_mtf_interest) WHERE is_mtf_interest"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS fyers_ledger_entries")
    op.execute("DROP TABLE IF EXISTS fyers_charges")
    op.execute("DROP TABLE IF EXISTS fyers_trades")
