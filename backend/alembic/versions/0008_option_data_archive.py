"""Cold-storage archive tables for rolled-off option OHLCV/OI (docs/03).

Owner 2026-09-28 — "Option chain need to move one by one near expiry old
expiry data no need to show if its much more data data need to move
historical data", then explicitly picked "archive to a separate table/DB,
then delete from the live tables" when asked how. A live check found 874
untracked (rolled-off) OPTION instruments already carrying 3M+ ``ohlcv_bars``
rows and 3M+ ``open_interest`` rows, dwarfing the 372 still-tracked ones.

Adds ``ohlcv_bars_archive`` / ``open_interest_archive`` — same shape as
``ohlcv_bars`` / ``open_interest`` plus ``archived_at`` — that
``app.ops.archive`` moves rows into (then deletes from the live tables) for
OPTION instruments that are ``is_tracked = false`` and expired more than a
grace period ago. Never scored, never read by any live endpoint; kept only
so the history isn't lost outright. Reuses the existing ``timeframe`` PG
enum type (created by 0001) rather than a new one.

``0001_phase1_baseline`` builds the baseline with ``Base.metadata.create_all``
against the *current* models (``app/db/models.py`` now includes
``OhlcvBarArchive``/``OpenInterestArchive``), so on a fresh DB these tables
already exist — hence ``IF NOT EXISTS``, a no-op there and additive on a
pre-existing DB (docs/05` §9b / `docs/07` pattern already used by 0005/0006/0007).

Revision ID: 0008_option_data_archive
Revises: 0007_candles_analysis_key
Create Date: 2026-09-28
"""

from __future__ import annotations

from alembic import op

revision = "0008_option_data_archive"
down_revision = "0007_candles_analysis_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ohlcv_bars_archive (
            id             BIGSERIAL PRIMARY KEY,
            instrument_id  BIGINT NOT NULL REFERENCES instruments(id) ON DELETE RESTRICT,
            timeframe      timeframe NOT NULL,
            ts             TIMESTAMPTZ NOT NULL,
            open           NUMERIC(18, 4) NOT NULL,
            high           NUMERIC(18, 4) NOT NULL,
            low            NUMERIC(18, 4) NOT NULL,
            close          NUMERIC(18, 4) NOT NULL,
            volume         BIGINT NOT NULL,
            provider       TEXT NOT NULL,
            is_final       BOOLEAN NOT NULL,
            ingested_at    TIMESTAMPTZ NOT NULL,
            archived_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT bar_archive_identity UNIQUE (instrument_id, timeframe, ts, provider)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS open_interest_archive (
            id                  BIGSERIAL PRIMARY KEY,
            instrument_id       BIGINT NOT NULL REFERENCES instruments(id) ON DELETE RESTRICT,
            timeframe           timeframe NOT NULL,
            ts                  TIMESTAMPTZ NOT NULL,
            oi                  BIGINT NOT NULL,
            provider_oi_change  BIGINT,
            provider            TEXT NOT NULL,
            is_final            BOOLEAN NOT NULL,
            archived_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT oi_archive_identity UNIQUE (instrument_id, timeframe, ts, provider)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_ohlcv_bars_archive_instrument "
        "ON ohlcv_bars_archive (instrument_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_open_interest_archive_instrument "
        "ON open_interest_archive (instrument_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS open_interest_archive")
    op.execute("DROP TABLE IF EXISTS ohlcv_bars_archive")
