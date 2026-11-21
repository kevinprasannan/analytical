"""``GET /fyers/*`` — the owner's own Fyers charges + MTF interest (docs/17).

Reads rows synced by ``analytical-fyers sync`` (manual CLI), the worker's own
periodic ``fyers_daily_sync`` timer job, or the post-login sync triggered
right here / from ``app.fyers.cli`` the moment a fresh token is stored. An
empty result means nothing has been synced yet for that range — that's a
200, not an error, same convention as the Gold screen. Descriptive only; no
order placement, no P&L, no signals.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.errors import ApiError
from app.api.schemas.fyers import (
    FyersAuthExchangeRequest,
    FyersAuthExchangeResponse,
    FyersAuthLoginUrlResponse,
    FyersChargeRateModelResponse,
    FyersChargesBySymbolResponse,
    FyersChargesResponse,
    FyersClosedPositionsResponse,
    FyersMtfFundingLedgerResponse,
    FyersMtfInterestResponse,
    FyersOrderPnlLadderRequest,
    FyersOrderPnlLadderResponse,
    FyersPnlResponse,
    FyersPositionDetailResponse,
    FyersPositionsResponse,
    FyersTradeLogResponse,
)
from app.config import get_settings
from app.fyers import oauth, token_store
from app.fyers.auth import FyersAuthProvider
from app.fyers.client import FyersReportsClient
from app.fyers.reports import (
    SEGMENT_CODES,
    charge_rate_model_report,
    charges_by_symbol_report,
    charges_report,
    closed_positions_report,
    mtf_funding_ledger_report,
    mtf_interest_report,
    open_positions_report,
    order_pnl_ladder_report,
    pnl_report,
    position_detail_report,
    trade_log_report,
)

router = APIRouter(prefix="/api/v1", tags=["fyers"])
_SEGMENTS = ("all",) + tuple(SEGMENT_CODES)


def _default_range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or date.today()
    start = start or (end - timedelta(days=30))
    return start, end


def _validate_segment(segment: str) -> str | None:
    if segment not in _SEGMENTS:
        raise ApiError(422, "Unprocessable Entity", f"segment must be one of {_SEGMENTS}")
    return None if segment == "all" else segment


_FUNDED_PCT_DESCRIPTION = (
    "% of trade value Fyers actually funds (lends) — owner-confirmed ~72.5% average "
    "of two real examples, not an exact per-position figure"
)


@router.get("/fyers/charges", response_model=FyersChargesResponse)
def fyers_charges(
    start: date | None = Query(None, description="ISO date, inclusive (default: 30 days back)"),
    end: date | None = Query(None, description="ISO date, inclusive (default: today)"),
    group_by: str = Query("day", description="day | month"),
    segment: str = Query("all", description="all | equity | fno"),
    db: Session = Depends(get_db),
) -> FyersChargesResponse:
    if group_by not in ("day", "month"):
        raise ApiError(422, "Unprocessable Entity", "group_by must be one of ('day', 'month')")
    seg = _validate_segment(segment)
    s, e = _default_range(start, end)
    return FyersChargesResponse(
        **charges_report(db, start=s, end=e, group_by=group_by, segment=seg)
    )


@router.get("/fyers/mtf-interest", response_model=FyersMtfInterestResponse)
def fyers_mtf_interest(
    start: date | None = Query(None, description="ISO date, inclusive (default: 30 days back)"),
    end: date | None = Query(None, description="ISO date, inclusive (default: today)"),
    db: Session = Depends(get_db),
) -> FyersMtfInterestResponse:
    s, e = _default_range(start, end)
    return FyersMtfInterestResponse(**mtf_interest_report(db, start=s, end=e))


@router.get("/fyers/mtf-funding-ledger", response_model=FyersMtfFundingLedgerResponse)
def fyers_mtf_funding_ledger(
    start: date | None = Query(None, description="ISO date, inclusive (default: 30 days back)"),
    end: date | None = Query(None, description="ISO date, inclusive (default: today)"),
    funded_pct: float = Query(72.5, ge=0, le=100, description=_FUNDED_PCT_DESCRIPTION),
    db: Session = Depends(get_db),
) -> FyersMtfFundingLedgerResponse:
    """Owner, pasting a real day-by-day "Funding added / (reversed) /
    Estimated cumulative funding / Daily interest / Cumulative interest"
    table: built from Fyers' own already-posted MTF funding/reversal
    ledger rows (docs/17) — account-wide, since the ledger has no
    per-symbol field — not the per-order FIFO reconstruction used
    elsewhere on this screen. **Updated 2026-10-27** once the owner
    pasted Fyers' own real MTF interest slab-rate article: no more flat
    rate input — each day's rate now comes from Fyers' own published
    slab table, applied to the real ledger balance scaled by
    ``funded_pct``."""
    s, e = _default_range(start, end)
    return FyersMtfFundingLedgerResponse(
        **mtf_funding_ledger_report(db, start=s, end=e, funded_pct=Decimal(str(funded_pct)))
    )


@router.get("/fyers/charges/by-symbol", response_model=FyersChargesBySymbolResponse)
def fyers_charges_by_symbol(
    start: date | None = Query(None, description="ISO date, inclusive (default: 30 days back)"),
    end: date | None = Query(None, description="ISO date, inclusive (default: today)"),
    segment: str = Query("all", description="all | equity | fno"),
    db: Session = Depends(get_db),
) -> FyersChargesBySymbolResponse:
    seg = _validate_segment(segment)
    s, e = _default_range(start, end)
    return FyersChargesBySymbolResponse(**charges_by_symbol_report(db, start=s, end=e, segment=seg))


@router.get("/fyers/charges/rate-model", response_model=FyersChargeRateModelResponse)
def fyers_charge_rate_model(
    segment: str = Query("equity", description="equity | fno"),
    db: Session = Depends(get_db),
) -> FyersChargeRateModelResponse:
    """Owner — "no need to set one stock its common Buy Sell Partly if i
    sell 100 quantity 1 rupee means 20 20 Chages Dp charges 14 and STT
    will be dybnamic like i need a break up": this account's own observed
    charge rate, broken into every real named component (brokerage per
    order, DP charges observed range, STT/transaction/GST/stamp duty/SEBI
    each their own %-of-value rate) — **not** scoped to a symbol, since
    the fee structure is the same for every equity symbol in a segment.
    No qty/price/ladder here — every estimate (ladder, buy/sell
    breakdown, split-vs-single compare) is computed client-side from this
    one model, since every dynamic component is linear in trade value."""
    if segment not in SEGMENT_CODES:
        raise ApiError(
            422, "Unprocessable Entity", f"segment must be one of {tuple(SEGMENT_CODES)}"
        )
    data = charge_rate_model_report(db, segment_type=SEGMENT_CODES[segment])
    return FyersChargeRateModelResponse(**data)


@router.get("/fyers/pnl", response_model=FyersPnlResponse)
def fyers_pnl(
    start: date | None = Query(None, description="ISO date, inclusive (default: 30 days back)"),
    end: date | None = Query(None, description="ISO date, inclusive (default: today)"),
    group_by: str = Query("day", description="day | symbol"),
    segment: str = Query("all", description="all | equity | fno"),
    db: Session = Depends(get_db),
) -> FyersPnlResponse:
    """Owner — "add P/L and daya wise and stock wise" (docs/17 — a
    deliberate reversal of this module's original "Charges and MTF
    charges only" scope). Reads Fyers' own already-computed realised P&L,
    not re-derived from raw trades."""
    if group_by not in ("day", "symbol"):
        raise ApiError(422, "Unprocessable Entity", "group_by must be one of ('day', 'symbol')")
    seg = _validate_segment(segment)
    s, e = _default_range(start, end)
    return FyersPnlResponse(**pnl_report(db, start=s, end=e, group_by=group_by, segment=seg))


@router.get("/fyers/auth/login-url", response_model=FyersAuthLoginUrlResponse)
def fyers_auth_login_url() -> FyersAuthLoginUrlResponse:
    """Owner — "can u display link fyers url instead of error mssage":
    every Fyers panel's error display can offer this link directly
    instead of just printing the raw "token is EXPIRED" message. Built
    from ``client_id``/``redirect_uri``/``base_url`` only — all public,
    the same values already visible in the URL itself; the app secret
    never leaves the backend. ``503`` when the app isn't configured."""
    settings = get_settings()
    client_id = settings.fyers_client_id.get_secret_value() if settings.fyers_client_id else None
    if not client_id:
        raise ApiError(503, "Service Unavailable", "ANALYTICAL_FYERS_CLIENT_ID is not configured")
    url = oauth.authorize_url(
        client_id=client_id,
        redirect_uri=settings.fyers_redirect_uri,
        base_url=settings.fyers_base_url,
    )
    return FyersAuthLoginUrlResponse(url=url)


@router.post("/fyers/auth/exchange", response_model=FyersAuthExchangeResponse)
def fyers_auth_exchange(
    body: FyersAuthExchangeRequest, background_tasks: BackgroundTasks
) -> FyersAuthExchangeResponse:
    """Owner, after three real consecutive "invalid auth code" rejections
    on a manual copy-paste login (docs/17): Fyers' one-time auth code is
    almost certainly single-use within a window far shorter than a human
    needs to copy a URL out of a browser and paste it into chat. The
    frontend's `/dashboard` route — the registered OAuth redirect target —
    calls this the instant it sees ``?auth_code=`` in its own URL on
    mount, exchanging it server-side in well under a second with no human
    round-trip at all. Mirrors ``app.fyers.cli._login``'s own exchange +
    save exactly. ``503`` when the app isn't configured; ``502`` when
    Fyers itself rejects the code (still possible if two tabs/requests
    race for the same one-time code).

    Owner — "order sync need to done every day after token create": once
    the token is stored, ``app.worker.scheduler.run_fyers_sync`` is queued
    as a ``BackgroundTasks`` job (same precedent as ``POST /runs`` in
    ``app.api.routers.runs``) so that day's orders/charges/MTF interest
    sync immediately rather than waiting for the standing timer job's own
    ``fyers_sync_interval_seconds`` tick — fired after the response is
    sent, so a slow/failing Fyers report pull never delays this login
    confirmation; it is already defensive (never raises)."""
    settings = get_settings()
    client_id = settings.fyers_client_id.get_secret_value() if settings.fyers_client_id else None
    app_secret = settings.fyers_app_secret.get_secret_value() if settings.fyers_app_secret else None
    if not client_id or not app_secret:
        raise ApiError(
            503,
            "Service Unavailable",
            "ANALYTICAL_FYERS_CLIENT_ID / ANALYTICAL_FYERS_APP_SECRET are not configured",
        )
    code = oauth.code_from_redirect(body.auth_code)
    if not code:
        raise ApiError(422, "Unprocessable Entity", "no authorization code found in auth_code")
    try:
        token = oauth.exchange_code(
            auth_code=code,
            client_id=client_id,
            app_secret=app_secret,
            base_url=settings.fyers_base_url,
        )
    except oauth.FyersOAuthError as exc:
        raise ApiError(502, "Bad Gateway", str(exc)) from exc
    stored = token_store.save(settings.fyers_token_file, token)
    from app.worker.scheduler import run_fyers_sync

    background_tasks.add_task(run_fyers_sync, settings)
    auth = FyersAuthProvider(settings)
    expires = auth.expires_at()
    return FyersAuthExchangeResponse(
        issued_at=stored.issued_at.isoformat(),
        expires_at=expires.isoformat() if expires else None,
        auth_state=auth.auth_state().value,
    )


def _build_client() -> FyersReportsClient:
    settings = get_settings()
    client_id = settings.fyers_client_id.get_secret_value() if settings.fyers_client_id else None
    if not client_id:
        raise ApiError(503, "Service Unavailable", "ANALYTICAL_FYERS_CLIENT_ID is not configured")
    auth = FyersAuthProvider(settings)
    return FyersReportsClient(client_id=client_id, token_provider=auth.access_token)


@router.get("/fyers/positions", response_model=FyersPositionsResponse)
def fyers_positions(
    interest_rate_pct: float = Query(
        16.49, ge=0, le=100, description="MTF annual interest rate — your own slab/Prime rate"
    ),
    funded_pct: float = Query(72.5, ge=0, le=100, description=_FUNDED_PCT_DESCRIPTION),
    db: Session = Depends(get_db),
) -> FyersPositionsResponse:
    """Owner — "P&L need equity wise ... need to show exact break even to
    get profit after mtf and charges ... every day count changes p/l and
    broker fee" (docs/17). **Live** — fetches current open positions
    fresh from Fyers on every call (never persisted). qty/buy_avg/ltp/
    unrealized_pnl are exact; the breakeven figure is an explicit
    estimate — Fyers exposes neither the exact borrowed amount per MTF
    position nor real-time unposted interest. ``funded_pct`` (owner
    2026-10-27, pasting Fyers' own "interest on the amount borrowed, not
    the total trade value" rule) scales the interest basis to the real
    borrowed amount instead of the full trade value."""
    client = _build_client()
    return FyersPositionsResponse(
        **open_positions_report(
            db,
            client,
            interest_rate_pct=Decimal(str(interest_rate_pct)),
            funded_pct=Decimal(str(funded_pct)),
        )
    )


@router.get("/fyers/positions/closed", response_model=FyersClosedPositionsResponse)
def fyers_closed_positions(
    interest_rate_pct: float = Query(
        16.49, ge=0, le=100, description="MTF annual interest rate — your own slab/Prime rate"
    ),
    funded_pct: float = Query(72.5, ge=0, le=100, description=_FUNDED_PCT_DESCRIPTION),
    db: Session = Depends(get_db),
) -> FyersClosedPositionsResponse:
    """Owner — "Open positions — breakeven after MTF & charges / add
    closed also" (docs/17). Every symbol with synced trade history that
    Fyers' live Positions call no longer reports as open — realised P&L
    exact (Fyers' own report), charges/interest an estimate (same basis
    as the Order P/L ladder), ``net_pnl`` the actual bottom line."""
    client = _build_client()
    return FyersClosedPositionsResponse(
        **closed_positions_report(
            db,
            client,
            interest_rate_pct=Decimal(str(interest_rate_pct)),
            funded_pct=Decimal(str(funded_pct)),
        )
    )


@router.get("/fyers/trades", response_model=FyersTradeLogResponse)
def fyers_trades(
    start: date | None = Query(None, description="ISO date, inclusive (default: 30 days back)"),
    end: date | None = Query(None, description="ISO date, inclusive (default: today)"),
    symbol: str | None = Query(None, description="exact Fyers symbol, e.g. NSE:TATASTEEL-EQ"),
    segment: str = Query("all", description="all | equity | fno"),
    db: Session = Depends(get_db),
) -> FyersTradeLogResponse:
    """Owner — "I WANT EACH BUY NEED TO SHOW SELL ALSO ... ITS MATCH WITH
    THAT" (docs/17): the raw trade log, chronological — not Fyers' own
    FIFO lot-matching (not exposed), just every trade in order."""
    seg = _validate_segment(segment)
    s, e = _default_range(start, end)
    return FyersTradeLogResponse(**trade_log_report(db, start=s, end=e, symbol=symbol, segment=seg))


@router.get("/fyers/positions/detail", response_model=FyersPositionDetailResponse)
def fyers_position_detail(
    symbol: str = Query(..., description="exact Fyers symbol, e.g. NSE:TATASTEEL-EQ"),
    interest_rate_pct: float = Query(
        16.49, ge=0, le=100, description="MTF annual interest rate — your own slab/Prime rate"
    ),
    funded_pct: float = Query(72.5, ge=0, le=100, description=_FUNDED_PCT_DESCRIPTION),
    db: Session = Depends(get_db),
) -> FyersPositionDetailResponse:
    """Owner — "pAY OFF GRAph AND EXECUTION CHARGES AND INTEREST BREAKUP
    NEEDED" (docs/17): the click-through detail behind one open position —
    a payoff table ladder (decision 11 bars charts), real charge
    components (entry side reallocated from real synced charges; exit
    side an approximate split of a hypothetical future charge via the
    account's own component mix), and a day-by-day MTF interest accrual
    ladder. `404` when the symbol isn't currently an open position."""
    client = _build_client()
    detail = position_detail_report(
        db,
        client,
        symbol=symbol,
        interest_rate_pct=Decimal(str(interest_rate_pct)),
        funded_pct=Decimal(str(funded_pct)),
    )
    if detail is None:
        raise ApiError(404, "Not Found", f"{symbol} is not currently an open position")
    return FyersPositionDetailResponse(**detail)


@router.post("/fyers/positions/order-pnl", response_model=FyersOrderPnlLadderResponse)
def fyers_order_pnl_ladder(
    body: FyersOrderPnlLadderRequest,
    db: Session = Depends(get_db),
) -> FyersOrderPnlLadderResponse:
    """Owner — pasted a mock table asking for Buy/Sell charges, MTF
    charges, MTF interest, realised P/L and unrealised P/L, each
    attributed to its own order (docs/17). A new dedicated view — FIFO
    lot-matching against this symbol's own order history, our own
    reconstruction since Fyers does not expose per-lot FIFO detail.
    A POST (not GET) only because ``manual_trades`` — owner — "Today
    sold tata stell not reflecting" then "yes then only average will
    work out" — is a body: Fyers' own Trade History report lags real
    fills by up to a day (confirmed live), so the owner can supply a
    trade it hasn't posted yet to keep FIFO matching/averages correct in
    the meantime; nothing is persisted, stateless like the Strategy
    Builder's own payoff endpoint. ``manual_pairs`` — owner, pasting the
    ladder's own real output — "i want to pair this 71.07-72.02 to
    match": overrides the default oldest-lot-first FIFO match for one or
    more sell orders, pinning each to a specific buy order's lot instead.
    Also stateless, re-supplied on every request. ``funded_pct`` (owner
    2026-10-27, "actual value 70% 30% my own amount") scales the
    interest basis to the real borrowed amount, not the full trade
    value. `404` when the symbol isn't currently an open position."""
    if not 0 <= body.interest_rate_pct <= 100:
        raise ApiError(422, "Unprocessable Entity", "interest_rate_pct must be between 0 and 100")
    if not 0 <= body.funded_pct <= 100:
        raise ApiError(422, "Unprocessable Entity", "funded_pct must be between 0 and 100")
    client = _build_client()
    detail = order_pnl_ladder_report(
        db,
        client,
        symbol=body.symbol,
        interest_rate_pct=Decimal(str(body.interest_rate_pct)),
        funded_pct=Decimal(str(body.funded_pct)),
        manual_trades=[leg.model_dump() for leg in body.manual_trades],
        manual_pairs=[pair.model_dump() for pair in body.manual_pairs],
    )
    if detail is None:
        raise ApiError(404, "Not Found", f"{body.symbol} is not currently an open position")
    return FyersOrderPnlLadderResponse(**detail)
