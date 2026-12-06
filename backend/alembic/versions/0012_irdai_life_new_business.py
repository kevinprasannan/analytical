"""IRDAI life-insurance monthly new-business figures (insurance master data).

Owner 2026-11-25 — "Insurance & Through basic web crawler can we put some real data" → IRDAI
industry data, "its master data for pull up and fill". Additive only: one new reference table,
filled by ``scripts/fetch_irdai_life.py`` + ``python -m app.insurance.loader load``. See
``IrdaiLifeNewBusiness`` in app/db/models.py.

Revision ID: 0012_irdai_life_new_business
Revises: 0011_fyers_realized_pnl
Create Date: 2026-11-25
"""

from __future__ import annotations

from alembic import op

revision = "0012_irdai_life_new_business"
down_revision = "0011_fyers_realized_pnl"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS irdai_life_new_business (
            id                 BIGSERIAL PRIMARY KEY,
            as_of              DATE NOT NULL,
            entity             VARCHAR(160) NOT NULL,
            entity_kind        VARCHAR(16) NOT NULL,
            category           VARCHAR(48) NOT NULL,
            fyp_month          NUMERIC(20, 6),
            fyp_ytd            NUMERIC(20, 6),
            fyp_ytd_share_pct  NUMERIC(20, 6),
            policies_month     NUMERIC(20, 2),
            policies_ytd       NUMERIC(20, 2),
            lives_month        NUMERIC(20, 2),
            lives_ytd          NUMERIC(20, 2),
            sum_assured_month  NUMERIC(20, 6),
            sum_assured_ytd    NUMERIC(20, 6),
            source_file        VARCHAR(128),
            loaded_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT irdai_life_nb_identity UNIQUE (as_of, entity, category)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS irdai_life_new_business")
