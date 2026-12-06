"""Auto-close decisions for open paper positions (pure).

Only the user's own exit rules fire here — never an entry. Per position, at the price
just observed: stop-loss hit, target hit, or (intraday products) the square-off time
reached. The fill price is that observed price (a simulation: a real stop can slip
further). If stop and target would both trigger on one price, the stop wins.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.paper.model import CloseReason, Position, Side

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True, slots=True)
class ExitDecision:
    symbol: str
    side: Side
    qty: int
    price: Decimal
    reason: CloseReason


def decide_exits(
    positions: Mapping[str, Position],
    ltps: Mapping[str, Decimal],
    now: datetime,
    square_off: time,
) -> list[ExitDecision]:
    out: list[ExitDecision] = []
    local = now.astimezone(IST)
    after_square_off = local.weekday() < 5 and local.time() >= square_off
    for sym, p in positions.items():
        ltp = ltps.get(sym)
        if ltp is None or p.net_qty == 0:
            continue
        long_ = p.net_qty > 0
        reason: CloseReason | None = None
        if p.stop_loss is not None and (
            (long_ and ltp <= p.stop_loss) or (not long_ and ltp >= p.stop_loss)
        ):
            reason = CloseReason.STOP_LOSS
        elif p.target is not None and (
            (long_ and ltp >= p.target) or (not long_ and ltp <= p.target)
        ):
            reason = CloseReason.TARGET
        elif after_square_off and p.product.is_intraday:
            reason = CloseReason.SQUARE_OFF
        if reason is not None:
            out.append(
                ExitDecision(
                    symbol=sym,
                    side=Side.SELL if long_ else Side.BUY,
                    qty=abs(p.net_qty),
                    price=ltp,
                    reason=reason,
                )
            )
    return out
