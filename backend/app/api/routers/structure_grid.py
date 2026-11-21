"""Market structure per timeframe (docs/07 §4.25, docs/05 §9h).

``GET /instruments/{id}/structure-grid`` — swing highs/lows classified
HH/HL/LH/LL, and the Change of Character (COC, a close-based break of the
tracked swing level) / Change of Structure (COS, confirmed once the
opposite-side swing sequence follows) built on top of them, for each of
5m / 15m / 30m / 1h / 4h / 1D. Pure scan (`analytical_core.structure`),
computed on read, not persisted, not scored. Descriptive — no signal, no
BUY/SELL.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import services
from app.api.deps import get_db
from app.api.errors import not_found
from app.api.schemas.structure_grid import StructureGridResponse

router = APIRouter(prefix="/api/v1", tags=["structure-grid"])


@router.get("/instruments/{instrument_id}/structure-grid", response_model=StructureGridResponse)
def structure_grid(instrument_id: int, db: Session = Depends(get_db)) -> StructureGridResponse:
    res = services.structure_grid(db, instrument_id)
    if res is None:
        raise not_found("instrument")
    return StructureGridResponse.model_validate(res)
