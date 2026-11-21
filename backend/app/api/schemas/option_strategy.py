"""OI-based option-strategy suggestions (docs/07 §4.13, docs/05 §11.5).

Owner-authorised 2026-09-03 — a bounded revision of decision 15 / hard rule 7:
this resource (and only this one) returns option structures with per-leg
``BUY`` / ``SELL`` actions and quantity ratios. Every payload carries
``disclaimer`` — illustrative analytical output derived from open interest,
**not** investment advice, **not** a recommendation, **not** an order.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class StrategyLeg(BaseModel):
    action: str  # BUY | SELL
    lots: int  # relative quantity (the ratio)
    option_type: str  # CE | PE
    strike: float
    role: str  # short_body | long_wing | long_leg | short_leg
    ltp: float | None = None
    oi: int | None = None
    oi_change: int | None = None
    expiry: str | None = None  # ISO date; None => the book's near expiry (calendars)


class StrategySuggestion(BaseModel):
    name: str
    family: str  # CONDOR_FLY | STRANGLE_STRADDLE | VERTICAL | RATIO | CALENDAR
    view: str
    direction_bias: str  # NEUTRAL | BULLISH | BEARISH
    risk: str  # DEFINED | UNDEFINED
    net: str  # CREDIT | DEBIT | UNKNOWN
    legs: list[StrategyLeg] = Field(default_factory=list)
    est_net_premium: float | None = None  # + credit / − debit, index points, 1× set
    breakevens: list[float] = Field(default_factory=list)
    lower_breakeven: float | None = None
    upper_breakeven: float | None = None
    spot_inside_breakevens: bool | None = None
    max_profit: float | None = None
    max_loss: float | None = None
    reward_risk: float | None = None  # max_profit / |max_loss|
    pop: float | None = None  # probability of profit at expiry (lognormal, ATM IV)
    pop_basis: str = "NONE"  # LOGNORMAL_IV | LOGNORMAL_NEAR_RANGE | NONE
    edge_score: float | None = None  # pop × reward_risk — ranking key
    high_pop: bool = False
    rationale: str
    caveats: list[str] = Field(default_factory=list)


class MarketView(BaseModel):
    # RANGEBOUND | LEAN_BULLISH | LEAN_BEARISH | TREND_BULLISH | TREND_BEARISH | VOL_EXPANSION
    label: str
    confidence: float  # 0..1
    evidence: list[str] = Field(default_factory=list)
    spot: float
    atm_strike: float
    step: float
    support_wall: float | None = None
    resistance_wall: float | None = None
    max_pain: float | None = None
    pcr_oi: float | None = None
    net_ce_oi_change: int
    net_pe_oi_change: int
    crowded_side: str
    days_to_expiry: int


class OptionStrategyResponse(BaseModel):
    underlying_symbol: str
    spot: float
    expiry: str  # ISO date
    days_to_expiry: int
    view: MarketView
    suggestions: list[StrategySuggestion] = Field(default_factory=list)
    atm_iv: float | None = None  # the vol the lognormal PoP used
    far_expiry: str | None = None  # second expiry loaded for calendars, if any
    ranked_by: str = "OI_VIEW"  # EDGE (pop × reward_risk) | OI_VIEW
    disclaimer: str
    algo_version: str


# -- manual strategy builder: payoff with booked legs + per-trade charges ------
# (docs/07 §4.13, docs/05 §11.7) — owner-authorised 2026-09-21, an extension of
# the same bounded exception. Every payload carries `disclaimer`.


class BuilderLegIn(BaseModel):
    """One ledger row: an opening trade, plus a closing trade when `exit_price`
    is set (a *booked* leg). `entry_price` defaults to the leg's live LTP for an
    open leg; it is required once the leg is booked."""

    option_type: Literal["CE", "PE"]
    strike: float = Field(gt=0)
    side: Literal["BUY", "SELL"]
    lots: int = Field(ge=1, le=10_000)
    entry_price: float | None = Field(None, ge=0)
    exit_price: float | None = Field(None, ge=0)
    # False for the lots left open after a partial exit (no second opening trade)
    opening_charge: bool = True

    @model_validator(mode="after")
    def _booked_needs_entry(self) -> BuilderLegIn:
        if self.exit_price is not None and self.entry_price is None:
            raise ValueError("entry_price is required when exit_price is set")
        return self


class PayoffRequest(BaseModel):
    expiry: date | None = None  # the expiry the OPEN legs sit on (default: near)
    legs: list[BuilderLegIn] = Field(min_length=1, max_length=60)
    charge_per_trade: float = Field(50.0, ge=0, le=100_000)
    lot_size: int | None = Field(None, gt=0)  # default: the underlying's contract lot size
    pad_steps: int = Field(6, ge=1, le=60)  # ladder rows beyond the outermost strike / spot


class PayoffLeg(BaseModel):
    index: int
    option_type: str
    strike: float
    side: str
    lots: int
    qty: int
    status: str  # OPEN | BOOKED
    entry_price: float
    exit_price: float | None = None
    ltp_now: float | None = None
    premium: float  # rupees at entry: + credit / − debit
    realized_pnl: float | None = None
    unrealized_pnl: float | None = None
    charges: float


class PayoffLadderRow(BaseModel):
    spot: float
    pnl: float  # net at expiry, after every charge paid
    pnl_gross: float
    pct_from_spot: float | None = None
    tags: list[str] = Field(default_factory=list)  # spot | strike | breakeven


class PayoffResponse(BaseModel):
    underlying_symbol: str
    spot: float
    expiry: str  # ISO date the open legs were priced against
    days_to_expiry: int
    atm_iv: float | None = None
    lot_size: int
    charge_per_trade: float
    legs: list[PayoffLeg] = Field(default_factory=list)
    open_legs: int
    booked_legs: int
    open_trades: int
    close_trades: int
    charges_paid: float
    realized_pnl: float
    unrealized_pnl: float | None = None
    net_now: float | None = None
    exit_charges_if_closed_now: float
    net_if_closed_now: float | None = None
    net_premium_open: float
    breakevens: list[float] = Field(default_factory=list)
    max_profit: float | None = None
    max_loss: float | None = None
    unbounded_profit: bool = False
    unbounded_loss: bool = False
    pop: float | None = None
    pop_basis: str = "NONE"
    ladder: list[PayoffLadderRow] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    disclaimer: str
    builder_version: str
    algo_version: str
