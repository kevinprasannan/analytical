"""OI-based option-strategy suggestions (docs/07 §4.13, docs/05 §11.5).

``GET /instruments/{underlying_id}/option-strategies`` — reads the option
chain's per-strike OI / ΔOI / LTP, classifies the positioning into a market
view, and returns candidate option structures (iron condor / fly, strangles,
verticals, 1×2 ratio spreads) with per-leg BUY/SELL + quantity.

**Owner-authorised 2026-09-03 — a bounded revision of decision 15 / hard rule 7.**
Every payload carries ``disclaimer``: illustrative analytical output derived
from open interest, not investment advice, not a recommendation, not an order.
Computed on read; not persisted.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from analytical_core.options.strategy import strategy_book_to_dict
from app.api import services
from app.api.deps import get_db
from app.api.errors import ApiError, not_found
from app.api.schemas.option_strategy import (
    OptionStrategyResponse,
    PayoffRequest,
    PayoffResponse,
)

router = APIRouter(prefix="/api/v1", tags=["option-strategy"])


@router.get(
    "/instruments/{underlying_id}/option-strategies",
    response_model=OptionStrategyResponse,
)
def option_strategies(
    underlying_id: int,
    expiry: date | None = None,
    wing_points: float | None = Query(
        None, gt=0, description="wing width in index points (else strike-steps)"
    ),
    calendars: bool = Query(True, description="load a later expiry so calendars can be offered"),
    db: Session = Depends(get_db),
) -> OptionStrategyResponse:
    if services.get_instrument(db, underlying_id) is None:
        raise not_found("instrument")
    book = services.option_strategies(
        db, underlying_id, expiry=expiry, wing_points=wing_points, calendars=calendars
    )
    if book is None:
        raise not_found("option strategies (no option instruments / no spot / unknown expiry)")
    return OptionStrategyResponse.model_validate(strategy_book_to_dict(book))


@router.post(
    "/instruments/{underlying_id}/option-strategies/payoff",
    response_model=PayoffResponse,
)
def option_strategy_payoff(
    underlying_id: int,
    body: PayoffRequest,
    db: Session = Depends(get_db),
) -> PayoffResponse:
    """Payoff of a hand-built position (docs/05 §11.7, owner-authorised 2026-09-21).

    Each leg is a ledger row: an opening trade, plus a closing ("booked") trade when
    ``exit_price`` is set. An open leg's ``entry_price`` defaults to its live LTP.
    Charges are a flat ``charge_per_trade`` (default 50) per executed trade — every
    opening order and every closing order — so re-opening a strike you booked adds
    another. Returns realised / unrealised / net-now / if-closed-now P&L in rupees,
    the expiry payoff ladder, breakevens, max profit / loss and a lognormal PoP.
    Stateless, computed on read — nothing is stored and nothing is ordered."""
    if services.get_instrument(db, underlying_id) is None:
        raise not_found("instrument")
    try:
        res = services.option_strategy_payoff(
            db,
            underlying_id,
            legs=[lg.model_dump() for lg in body.legs],
            expiry=body.expiry,
            charge_per_trade=body.charge_per_trade,
            lot_size=body.lot_size,
            pad_steps=body.pad_steps,
        )
    except ValueError as exc:
        raise ApiError(422, "Unprocessable Entity", str(exc)) from exc
    if res is None:
        raise not_found("option chain (no option instruments / no spot / unknown expiry)")
    return PayoffResponse.model_validate(res)
