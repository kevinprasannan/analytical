"""Paper-trading API shapes (docs/18). Simulated only — no broker orders."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProductLit = Literal["OPTION", "FUTURE", "EQ_DELIVERY", "EQ_INTRADAY", "EQ_MTF"]
SideLit = Literal["BUY", "SELL"]

DISCLAIMER = (
    "Paper trading — simulated fills at the live price ± slippage. No order is sent to any "
    "broker. Not investment advice."
)


class PaperOrderIn(BaseModel):
    symbol: str = Field(..., description="contract_key for options/futures, NSE symbol for stocks")
    product: ProductLit
    side: SideLit
    qty: int = Field(..., gt=0, description="units — for F&O a multiple of the lot size")
    limit_price: float | None = Field(None, gt=0)
    stop_loss: float | None = Field(None, gt=0)
    target: float | None = Field(None, gt=0)
    note: str | None = None


class PaperViolation(BaseModel):
    rule: str
    message: str


class PaperOrderOut(BaseModel):
    id: int
    created_at: datetime
    symbol: str
    product: str
    side: str
    qty: int
    limit_price: float | None
    ltp: float | None
    fill_price: float | None
    stop_loss: float | None
    target: float | None
    status: str
    is_entry: bool
    source: str
    violations: list[PaperViolation] = Field(default_factory=list)
    note: str | None


class PaperOrderResponse(BaseModel):
    accepted: bool
    order: PaperOrderOut
    disclaimer: str = DISCLAIMER


class PaperPositionOut(BaseModel):
    symbol: str
    product: str
    net_qty: int
    avg_price: float
    ltp: float | None
    unrealized_pnl: float | None
    stop_loss: float | None
    target: float | None
    opened_at: datetime
    capital_used: float
    mtf_interest_accrued: float


class PaperLevelsIn(BaseModel):
    stop_loss: float | None = Field(None, gt=0)
    target: float | None = Field(None, gt=0)


class PaperFillOut(BaseModel):
    id: int
    order_id: int
    ts: datetime
    symbol: str
    product: str
    side: str
    qty: int
    price: float
    charges: float
    charge_breakdown: dict[str, str]
    close_reason: str | None
    realized_pnl: float | None


class PaperAccountOut(BaseModel):
    starting_capital: float
    equity: float
    realized_pnl: float
    unrealized_pnl: float
    charges: float
    mtf_interest_accrued: float
    net_pnl: float
    day_pnl: float
    capital_in_use: float
    capital_in_use_pct: float
    open_positions: int
    entries_today: int
    daily_loss_left: float
    entries_blocked: bool
    in_session: bool
    rules: dict[str, str | int | bool]
    disclaimer: str = DISCLAIMER


class PaperRulesIn(BaseModel):
    """Any subset of ``app.paper.rules.RuleConfig`` fields; omitted = unchanged."""

    starting_capital: float | None = Field(None, gt=0)
    max_daily_loss: float | None = Field(None, gt=0)
    count_open_risk: bool | None = None
    daily_loss_autoclose: bool | None = None
    max_risk_per_trade: float | None = Field(None, gt=0)
    require_stop_loss: bool | None = None
    max_open_positions: int | None = Field(None, ge=1)
    max_capital_used_pct: float | None = Field(None, gt=0, le=100)
    entry_start: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    entry_end: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    square_off: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    max_trades_per_day: int | None = Field(None, ge=1)
    option_max_expiry_rank: int | None = Field(None, ge=1)
    option_max_strikes_from_atm: int | None = Field(None, ge=0)
    option_allow_short: bool | None = None
    future_max_lots: int | None = Field(None, ge=1)
    equity_max_value_per_stock: float | None = Field(None, gt=0)
    allow_mtf: bool | None = None
    slippage_pct: float | None = Field(None, ge=0, le=5)


class PaperStatsOut(BaseModel):
    closed_trades: int
    wins: int
    losses: int
    win_rate_pct: float | None
    avg_win: float | None
    avg_loss: float | None
    gross_realized: float
    charges: float
    net_realized: float
    max_drawdown: float
