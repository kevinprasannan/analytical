"""Paper trading (docs/18, owner-authorised 2026-12-06). Simulated only: user-entered orders
checked against the user's own rules, filled at the live price ± slippage; positions
auto-close only on the user's own stop / target / square-off. **No broker order, ever.**
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.errors import ApiError, not_found
from app.api.schemas.paper import (
    PaperAccountOut,
    PaperFillOut,
    PaperLevelsIn,
    PaperOrderIn,
    PaperOrderOut,
    PaperOrderResponse,
    PaperPositionOut,
    PaperRulesIn,
    PaperStatsOut,
)
from app.paper import service as svc
from app.paper.market import PaperInstrumentError
from app.paper.model import Product, Side

_TABLES_OK = False


def _db(db: Session = Depends(get_db)) -> Session:
    """``get_db`` plus a one-time check that migration 0013 has been applied — otherwise a
    clear 503 instead of a raw "relation does not exist" 500."""
    global _TABLES_OK
    if not _TABLES_OK:
        if not inspect(db.get_bind()).has_table("paper_accounts"):
            raise ApiError(
                503,
                "Service Unavailable",
                "paper-trading tables missing — apply migration 0013 (alembic upgrade head)",
            )
        _TABLES_OK = True
    return db


router = APIRouter(prefix="/api/v1", tags=["paper"])


def _d(v: float | None) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _f(v) -> float | None:
    return None if v is None else float(v)


def _order_out(o) -> PaperOrderOut:
    return PaperOrderOut(
        id=o.id,
        created_at=o.created_at,
        symbol=o.symbol,
        product=o.product,
        side=o.side,
        qty=o.qty,
        limit_price=_f(o.limit_price),
        ltp=_f(o.ltp),
        fill_price=_f(o.fill_price),
        stop_loss=_f(o.stop_loss),
        target=_f(o.target),
        status=o.status,
        is_entry=o.is_entry,
        source=o.source,
        violations=o.violations or [],
        note=o.note,
    )


def _floatify(d: dict) -> dict:
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in d.items()}


@router.get("/paper/account", response_model=PaperAccountOut)
def paper_account(db: Session = Depends(_db)) -> PaperAccountOut:
    return PaperAccountOut(**_floatify(svc.account_summary(db)))


@router.put("/paper/rules", response_model=PaperAccountOut)
def paper_rules(body: PaperRulesIn, db: Session = Depends(_db)) -> PaperAccountOut:
    try:
        svc.update_rules(db, body.model_dump(exclude_none=True))
    except (ValueError, TypeError) as exc:
        raise ApiError(422, "Unprocessable Entity", f"invalid rule value: {exc}") from exc
    return PaperAccountOut(**_floatify(svc.account_summary(db)))


@router.post("/paper/orders", response_model=PaperOrderResponse)
def paper_place_order(body: PaperOrderIn, db: Session = Depends(_db)) -> PaperOrderResponse:
    """Place a paper order. A rule breach is **not** an HTTP error: the order is stored as
    ``REJECTED`` and returned with ``accepted=false`` and its violations."""
    try:
        res = svc.place_order(
            db,
            symbol=body.symbol,
            product=Product(body.product),
            side=Side(body.side),
            qty=body.qty,
            limit_price=_d(body.limit_price),
            stop_loss=_d(body.stop_loss),
            target=_d(body.target),
            note=body.note,
        )
    except PaperInstrumentError as exc:
        raise ApiError(422, "Unprocessable Entity", str(exc)) from exc
    return PaperOrderResponse(accepted=res.accepted, order=_order_out(res.order))


@router.get("/paper/orders", response_model=list[PaperOrderOut])
def paper_orders(
    status: str | None = Query(None, pattern="^(FILLED|REJECTED)$"),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(_db),
) -> list[PaperOrderOut]:
    return [_order_out(o) for o in svc.orders_view(db, status=status, limit=limit)]


@router.get("/paper/positions", response_model=list[PaperPositionOut])
def paper_positions(db: Session = Depends(_db)) -> list[PaperPositionOut]:
    return [PaperPositionOut(**_floatify(p)) for p in svc.positions_view(db)]


@router.patch("/paper/positions/{symbol}", response_model=PaperPositionOut)
def paper_set_levels(
    symbol: str, body: PaperLevelsIn, db: Session = Depends(_db)
) -> PaperPositionOut:
    """Set / clear the stop-loss and target on an open position (both fields replace)."""
    p = svc.set_levels(db, symbol, _d(body.stop_loss), _d(body.target))
    if p is None:
        raise not_found(f"open paper position {symbol}")
    view = next(x for x in svc.positions_view(db) if x["symbol"] == symbol)
    return PaperPositionOut(**_floatify(view))


@router.post("/paper/positions/{symbol}/close", response_model=PaperOrderResponse)
def paper_close(symbol: str, db: Session = Depends(_db)) -> PaperOrderResponse:
    try:
        res = svc.close_position(db, symbol)
    except PaperInstrumentError as exc:
        raise ApiError(422, "Unprocessable Entity", str(exc)) from exc
    if res is None:
        raise not_found(f"open paper position {symbol}")
    return PaperOrderResponse(accepted=res.accepted, order=_order_out(res.order))


@router.get("/paper/fills", response_model=list[PaperFillOut])
def paper_fills(
    limit: int = Query(500, ge=1, le=5000), db: Session = Depends(_db)
) -> list[PaperFillOut]:
    return [PaperFillOut(**_floatify(f)) for f in svc.fills_view(db, limit=limit)]


@router.get("/paper/stats", response_model=PaperStatsOut)
def paper_stats(db: Session = Depends(_db)) -> PaperStatsOut:
    return PaperStatsOut(**_floatify(svc.stats(db)))
