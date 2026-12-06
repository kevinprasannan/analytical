"""Replay paper fills into positions, realised P&L and capital in use (pure).

Average-cost per symbol: a fill adding to a position re-weights the average; a fill
reducing it realises ``(fill − avg) × closed qty × direction`` and leaves the average
alone; a fill crossing through zero closes the old position and opens the remainder at
the fill price. Charges are tracked separately (never folded into the average).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from app.fyers.charges import DEFAULT_MTF_FUNDED_PCT
from app.paper.model import Fill, Position, Product

_HUNDRED = Decimal("100")

#: share of notional blocked as margin, per product (paper approximation, docs/18 §5)
DEFAULT_FUTURE_MARGIN_PCT = Decimal("15")
DEFAULT_INTRADAY_MARGIN_PCT = Decimal("20")  # 5× equity intraday leverage


@dataclass
class _Book:
    product: Product
    net_qty: int = 0
    avg_price: Decimal = Decimal("0")
    opened_at: datetime | None = None
    realized: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class RealizedEvent:
    ts: datetime
    symbol: str
    qty: int  # closed quantity (positive)
    pnl: Decimal  # gross


@dataclass
class LedgerState:
    positions: dict[str, Position] = field(default_factory=dict)  # open only
    realized_pnl: Decimal = Decimal("0")  # gross, all symbols
    charges: Decimal = Decimal("0")
    realized_events: list[RealizedEvent] = field(default_factory=list)
    trades_by_day: dict[date, int] = field(default_factory=dict)  # fills per IST day


def replay(fills: Iterable[Fill], *, day_of=lambda ts: ts.date()) -> LedgerState:
    """Fold fills (any order; sorted by ``ts`` here) into a ``LedgerState``."""
    books: dict[str, _Book] = {}
    st = LedgerState()
    for f in sorted(fills, key=lambda x: x.ts):
        b = books.setdefault(f.symbol, _Book(product=f.product))
        st.charges += f.charges
        d = day_of(f.ts)
        st.trades_by_day[d] = st.trades_by_day.get(d, 0) + 1
        signed = f.qty * f.side.sign
        if b.net_qty == 0 or (b.net_qty > 0) == (signed > 0):
            # open or add
            new_qty = b.net_qty + signed
            b.avg_price = (b.avg_price * abs(b.net_qty) + f.price * f.qty) / abs(new_qty)
            if b.net_qty == 0:
                b.opened_at = f.ts
                b.product = f.product
            b.net_qty = new_qty
            continue
        # reduce / close / flip
        closed = min(abs(signed), abs(b.net_qty))
        direction = 1 if b.net_qty > 0 else -1
        pnl = (f.price - b.avg_price) * closed * direction
        b.realized += pnl
        st.realized_pnl += pnl
        st.realized_events.append(RealizedEvent(f.ts, f.symbol, closed, pnl))
        remainder = abs(signed) - closed
        b.net_qty += signed if remainder == 0 else -b.net_qty
        if b.net_qty == 0 and remainder:
            b.net_qty = remainder * (1 if signed > 0 else -1)
            b.avg_price = f.price
            b.opened_at = f.ts
        elif b.net_qty == 0:
            b.avg_price = Decimal("0")
            b.opened_at = None
    for sym, b in books.items():
        if b.net_qty != 0:
            assert b.opened_at is not None
            st.positions[sym] = Position(
                symbol=sym,
                product=b.product,
                net_qty=b.net_qty,
                avg_price=b.avg_price,
                opened_at=b.opened_at,
                realized_pnl=b.realized,
            )
    return st


def unrealized_pnl(pos: Position, ltp: Decimal) -> Decimal:
    return (ltp - pos.avg_price) * pos.net_qty


def capital_used(
    product: Product,
    qty: int,
    price: Decimal,
    *,
    future_margin_pct: Decimal = DEFAULT_FUTURE_MARGIN_PCT,
    intraday_margin_pct: Decimal = DEFAULT_INTRADAY_MARGIN_PCT,
    mtf_funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> Decimal:
    """Own capital blocked by a position of ``qty`` units at ``price`` (paper approximation:
    option buy = full premium; future = a flat % of notional; equity intraday = 1/leverage;
    MTF = the unfunded share; delivery = full value)."""
    value = price * abs(qty)
    if product is Product.FUTURE:
        return value * future_margin_pct / _HUNDRED
    if product is Product.EQ_INTRADAY:
        return value * intraday_margin_pct / _HUNDRED
    if product is Product.EQ_MTF:
        return value * (_HUNDRED - mtf_funded_pct) / _HUNDRED
    return value


def total_capital_used(
    positions: Mapping[str, Position], ltps: Mapping[str, Decimal] | None = None
) -> Decimal:
    """Capital in use across open positions, marked at ``ltps`` where known else at cost."""
    ltps = ltps or {}
    return sum(
        (
            capital_used(p.product, p.net_qty, ltps.get(p.symbol, p.avg_price))
            for p in positions.values()
        ),
        Decimal("0"),
    )
