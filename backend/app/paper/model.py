"""Paper-trading value types (pure)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum


class Product(StrEnum):
    OPTION = "OPTION"
    FUTURE = "FUTURE"
    EQ_DELIVERY = "EQ_DELIVERY"
    EQ_INTRADAY = "EQ_INTRADAY"
    EQ_MTF = "EQ_MTF"

    @property
    def is_derivative(self) -> bool:
        return self in (Product.OPTION, Product.FUTURE)

    @property
    def is_equity(self) -> bool:
        return not self.is_derivative

    @property
    def is_intraday(self) -> bool:
        """Squared off at the auto square-off time (F&O and equity intraday)."""
        return self in (Product.OPTION, Product.FUTURE, Product.EQ_INTRADAY)


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"

    @property
    def sign(self) -> int:
        return 1 if self is Side.BUY else -1


class CloseReason(StrEnum):
    MANUAL = "MANUAL"
    STOP_LOSS = "STOP_LOSS"
    TARGET = "TARGET"
    SQUARE_OFF = "SQUARE_OFF"
    DAILY_LOSS = "DAILY_LOSS"  # kill switch: the day's loss reached max_daily_loss


@dataclass(frozen=True, slots=True)
class InstrumentInfo:
    """What the rules need to know about the instrument being traded."""

    symbol: str
    product: Product
    lot_size: int = 1
    option_type: str | None = None  # "CE" / "PE"
    strike: Decimal | None = None
    expiry: date | None = None
    #: 1 = nearest listed expiry, 2 = next, … (options / futures)
    expiry_rank: int | None = None
    #: |strike − ATM strike| in strike steps (options)
    strikes_from_atm: int | None = None


@dataclass(frozen=True, slots=True)
class OrderRequest:
    instrument: InstrumentInfo
    side: Side
    qty: int  # units (shares / contracts × lot size), always > 0
    price: Decimal  # expected fill price (LTP ± slippage, or the user's limit)
    stop_loss: Decimal | None = None
    target: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ChargeBreakdown:
    brokerage: Decimal
    stt: Decimal
    exchange: Decimal
    sebi: Decimal
    stamp_duty: Decimal
    ipft: Decimal
    gst: Decimal
    dp: Decimal = Decimal("0")

    @property
    def total(self) -> Decimal:
        return (
            self.brokerage
            + self.stt
            + self.exchange
            + self.sebi
            + self.stamp_duty
            + self.ipft
            + self.gst
            + self.dp
        )


@dataclass(frozen=True, slots=True)
class Fill:
    ts: datetime
    symbol: str
    product: Product
    side: Side
    qty: int
    price: Decimal
    charges: Decimal
    close_reason: CloseReason | None = None


@dataclass(frozen=True, slots=True)
class Position:
    symbol: str
    product: Product
    net_qty: int  # + long, − short
    avg_price: Decimal
    opened_at: datetime
    realized_pnl: Decimal  # gross, this symbol, since the account started
    stop_loss: Decimal | None = None
    target: Decimal | None = None

    @property
    def is_long(self) -> bool:
        return self.net_qty > 0
