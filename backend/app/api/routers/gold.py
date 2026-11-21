"""``GET /gold/daily`` — day-wise gold in USD and INR (docs/07 §4.28).

Reads the reference series loaded by ``python -m app.gold.loader load`` (INDEX-type, untracked
instruments — also usable as the Astro ``underlying``). Descriptive only; no signal, no BUY/SELL.
An empty ``series[*].n`` means the loader has not been run — that is a 200, not an error.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.errors import ApiError
from app.api.schemas.gold import GoldDailyResponse
from app.gold.daily import SORT_KEYS, gold_daily

router = APIRouter(prefix="/api/v1", tags=["gold"])


@router.get("/gold/daily", response_model=GoldDailyResponse)
def gold_daily_table(
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query(
        "-d",
        description="d | usd | usdinr | inr | goldbees | mcx | <col>_chg; '-' = desc; empties last",
    ),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> GoldDailyResponse:
    token = sort[1:] if sort.startswith("-") else sort
    if token not in SORT_KEYS:
        raise ApiError(422, "Unprocessable Entity", f"sort must be one of {sorted(SORT_KEYS)}")
    return GoldDailyResponse(
        **gold_daily(
            db, start=start, end=end, sort=sort, limit=limit, offset=offset, cache_ttl=60.0
        )
    )
