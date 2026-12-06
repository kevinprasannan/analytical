"""Pre-trade rule checks for paper orders (pure).

``check_order`` returns every rule an order breaks (empty list = accepted). An order that
only **reduces or closes** an existing position is never blocked by entry rules — the
user can always get out. Defaults are the owner-confirmed starting rules (2026-12-06,
``docs/18`` §3); every value is editable.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.paper.ledger import capital_used
from app.paper.model import OrderRequest, Position, Product, Side

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True, slots=True)
class RuleConfig:
    starting_capital: Decimal = Decimal("100000")
    max_daily_loss: Decimal = Decimal("2000")
    #: count risk already open (to each stop) against ``max_daily_loss`` before a new entry
    count_open_risk: bool = True
    #: kill switch — close every open position once the day's P&L hits −``max_daily_loss``
    daily_loss_autoclose: bool = True
    max_risk_per_trade: Decimal = Decimal("1000")
    require_stop_loss: bool = True
    max_open_positions: int = 3
    max_capital_used_pct: Decimal = Decimal("50")
    entry_start: time = time(9, 20)
    entry_end: time = time(15, 0)
    square_off: time = time(15, 15)
    max_trades_per_day: int = 5
    option_max_expiry_rank: int = 2
    option_max_strikes_from_atm: int = 10
    option_allow_short: bool = False
    future_max_lots: int = 1
    equity_max_value_per_stock: Decimal = Decimal("50000")
    allow_mtf: bool = True
    #: simulated slippage vs LTP: buys fill at LTP·(1+s%), sells at LTP·(1−s%)
    slippage_pct: Decimal = Decimal("0.05")

    def to_dict(self) -> dict[str, str | int | bool]:
        out: dict[str, str | int | bool] = {}
        for k, v in asdict(self).items():
            out[k] = (
                v.strftime("%H:%M")
                if isinstance(v, time)
                else (str(v) if isinstance(v, Decimal) else v)
            )
        return out

    @classmethod
    def from_dict(cls, d: dict | None) -> RuleConfig:
        """Build from a stored dict; unknown keys ignored, missing keys default."""
        if not d:
            return cls()
        kw: dict = {}
        for f in fields(cls):
            if f.name not in d or d[f.name] is None:
                continue
            v = d[f.name]
            default = getattr(cls(), f.name)
            if isinstance(default, bool):
                kw[f.name] = bool(v)
            elif isinstance(default, int):
                kw[f.name] = int(v)
            elif isinstance(default, Decimal):
                kw[f.name] = Decimal(str(v))
            elif isinstance(default, time):
                kw[f.name] = v if isinstance(v, time) else time.fromisoformat(str(v))
        return cls(**kw)


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    """What the rules need about the account at the moment of the order."""

    open_positions: dict[str, Position]
    day_pnl: Decimal  # today's realised + unrealised, net of today's charges
    trades_today: int
    capital_in_use: Decimal
    #: loss if every open position went from its current price to its stop (no stop: its
    #: whole current value)
    open_risk: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class RuleViolation:
    rule: str
    message: str


def _is_reducing(order: OrderRequest, pos: Position | None) -> bool:
    if pos is None or pos.net_qty == 0:
        return False
    opposite = (pos.net_qty > 0) != (order.side is Side.BUY)
    return opposite and order.qty <= abs(pos.net_qty)


def check_order(
    order: OrderRequest,
    acct: AccountSnapshot,
    cfg: RuleConfig,
    now: datetime,
) -> list[RuleViolation]:
    v: list[RuleViolation] = []
    inst = order.instrument
    if order.qty <= 0:
        return [RuleViolation("qty", "quantity must be positive")]
    if order.price <= 0:
        return [RuleViolation("price", "price must be positive")]
    if inst.lot_size > 1 and order.qty % inst.lot_size:
        v.append(RuleViolation("lot_size", f"quantity must be a multiple of {inst.lot_size}"))

    pos = acct.open_positions.get(inst.symbol)
    if pos is not None and pos.product is not inst.product:
        v.append(RuleViolation("product", f"{inst.symbol} is already open as {pos.product.value}"))
    if _is_reducing(order, pos):
        return v  # exits are never blocked by entry rules

    local = now.astimezone(IST)
    if local.weekday() >= 5:
        v.append(RuleViolation("entry_window", "market closed (weekend)"))
    elif not (cfg.entry_start <= local.time() <= cfg.entry_end):
        v.append(
            RuleViolation(
                "entry_window",
                f"entries allowed {cfg.entry_start:%H:%M}–{cfg.entry_end:%H:%M} IST only",
            )
        )
    if acct.day_pnl <= -cfg.max_daily_loss:
        v.append(
            RuleViolation(
                "max_daily_loss",
                f"day loss {acct.day_pnl} reached the ₹{cfg.max_daily_loss} limit — "
                "no new entries today",
            )
        )
    if acct.trades_today >= cfg.max_trades_per_day:
        v.append(RuleViolation("max_trades_per_day", f"{cfg.max_trades_per_day} trades/day max"))
    if pos is None and len(acct.open_positions) >= cfg.max_open_positions:
        v.append(
            RuleViolation("max_open_positions", f"{cfg.max_open_positions} open positions max")
        )

    # stop-loss + risk per trade
    sl = order.stop_loss
    if sl is None:
        if cfg.require_stop_loss:
            v.append(RuleViolation("stop_loss_required", "a stop-loss is required on entries"))
    else:
        wrong_side = (order.side is Side.BUY and sl >= order.price) or (
            order.side is Side.SELL and sl <= order.price
        )
        if wrong_side:
            v.append(RuleViolation("stop_loss_side", "stop-loss is on the wrong side of entry"))
        else:
            risk = abs(order.price - sl) * order.qty
            if risk > cfg.max_risk_per_trade:
                v.append(
                    RuleViolation(
                        "max_risk_per_trade",
                        f"risk ₹{risk:.2f} > ₹{cfg.max_risk_per_trade} per trade",
                    )
                )
            worst = acct.day_pnl - acct.open_risk - risk
            if cfg.count_open_risk and worst < -cfg.max_daily_loss:
                v.append(
                    RuleViolation(
                        "daily_loss_open_risk",
                        f"if every stop is hit the day ends at ₹{worst:.2f} "
                        f"(day P&L ₹{acct.day_pnl:.2f}, open risk ₹{acct.open_risk:.2f}, "
                        f"this trade ₹{risk:.2f}) — beyond the ₹{cfg.max_daily_loss} daily limit",
                    )
                )
    if order.target is not None:
        if (order.side is Side.BUY and order.target <= order.price) or (
            order.side is Side.SELL and order.target >= order.price
        ):
            v.append(RuleViolation("target_side", "target is on the wrong side of entry"))

    # capital in use after this order
    add = capital_used(inst.product, order.qty, order.price)
    limit = cfg.starting_capital * cfg.max_capital_used_pct / Decimal("100")
    if acct.capital_in_use + add > limit:
        v.append(
            RuleViolation(
                "max_capital_used",
                f"capital in use would be ₹{acct.capital_in_use + add:.2f} "
                f"> {cfg.max_capital_used_pct}% (₹{limit:.2f})",
            )
        )

    # product-specific
    if inst.product is Product.OPTION:
        if order.side is Side.SELL and not cfg.option_allow_short:
            v.append(RuleViolation("option_no_short", "option selling (naked short) not allowed"))
        if inst.expiry_rank is None or inst.expiry_rank > cfg.option_max_expiry_rank:
            v.append(
                RuleViolation(
                    "option_expiry",
                    f"only the nearest {cfg.option_max_expiry_rank} expiries allowed",
                )
            )
        if inst.strikes_from_atm is None or inst.strikes_from_atm > cfg.option_max_strikes_from_atm:
            v.append(
                RuleViolation(
                    "option_strike",
                    f"strike must be within ±{cfg.option_max_strikes_from_atm} strikes of ATM",
                )
            )
    elif inst.product is Product.FUTURE:
        held = abs(pos.net_qty) if pos else 0
        if (held + order.qty) > cfg.future_max_lots * max(inst.lot_size, 1):
            v.append(RuleViolation("future_max_lots", f"{cfg.future_max_lots} lot(s) max"))
    else:
        if inst.product is Product.EQ_MTF and not cfg.allow_mtf:
            v.append(RuleViolation("mtf_disabled", "MTF not allowed"))
        if order.side is Side.SELL and inst.product is not Product.EQ_INTRADAY:
            v.append(RuleViolation("equity_no_short", "short selling only as intraday"))
        held_value = (abs(pos.net_qty) * pos.avg_price) if pos else Decimal("0")
        if held_value + order.qty * order.price > cfg.equity_max_value_per_stock:
            v.append(
                RuleViolation(
                    "equity_max_value",
                    f"₹{cfg.equity_max_value_per_stock} max per stock",
                )
            )
    return v


def open_risk(positions: dict[str, Position], marks: dict[str, Decimal]) -> Decimal:
    """Loss if every open position moved from its current price to its stop-loss. A
    position with no stop (or no price) counts its whole current value — the cautious read."""
    total = Decimal("0")
    for sym, p in positions.items():
        mk = marks.get(sym, p.avg_price)
        if p.stop_loss is None:
            total += abs(p.net_qty) * mk
        elif p.net_qty > 0:
            total += max(mk - p.stop_loss, Decimal("0")) * p.net_qty
        else:
            total += max(p.stop_loss - mk, Decimal("0")) * -p.net_qty
    return total


def trading_day(ts: datetime) -> date:
    return ts.astimezone(IST).date()
