"""Paper-trading service: orders, closes, auto-close and read views (DB layer, docs/18).

Simulated only — **nothing here talks to a broker's order API**. Prices come from the
active market-data provider's LTP (``app.paper.market.live_prices``), injected as
``price_fn`` so tests can supply their own.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db import models as m
from app.paper.autoclose import decide_exits
from app.paper.charges import (
    exchange_of,
    fill_charges,
    fill_charges_same_day,
    mtf_interest_between,
)
from app.paper.ledger import (
    LedgerState,
    capital_used,
    replay,
    total_capital_used,
    unrealized_pnl,
)
from app.paper.market import (
    PaperInstrumentError,
    PriceFn,
    ResolvedInstrument,
    latest_close,
    live_prices,
    resolve,
)
from app.paper.model import CloseReason, Fill, OrderRequest, Position, Product, Side
from app.paper.rules import (
    AccountSnapshot,
    RuleConfig,
    RuleViolation,
    check_order,
    open_risk,
)

IST = ZoneInfo("Asia/Kolkata")
TICK = Decimal("0.05")
_HUNDRED = Decimal("100")
SESSION_OPEN, SESSION_CLOSE = time(9, 15), time(15, 30)

__all__ = ["PaperInstrumentError", "PaperOrderResult"]


def _ist_day(ts: datetime) -> date:
    return ts.astimezone(IST).date()


def _to_tick(x: Decimal) -> Decimal:
    return ((x / TICK).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * TICK).quantize(
        Decimal("0.01")
    )


# ------------------------------------------------------------------ account
def get_account(db: Session) -> m.PaperAccount:
    acct = db.execute(select(m.PaperAccount).order_by(m.PaperAccount.id).limit(1)).scalar()
    if acct is None:
        cfg = RuleConfig()
        acct = m.PaperAccount(starting_capital=cfg.starting_capital, rules=cfg.to_dict())
        db.add(acct)
        db.flush()
    return acct


def rule_config(acct: m.PaperAccount) -> RuleConfig:
    cfg = RuleConfig.from_dict(acct.rules)
    # starting capital lives on the account row (single source)
    return RuleConfig.from_dict({**cfg.to_dict(), "starting_capital": acct.starting_capital})


def update_rules(db: Session, changes: dict) -> RuleConfig:
    acct = get_account(db)
    merged = {**rule_config(acct).to_dict(), **{k: v for k, v in changes.items() if v is not None}}
    cfg = RuleConfig.from_dict(merged)  # validates types
    acct.rules = cfg.to_dict()
    acct.starting_capital = cfg.starting_capital
    db.commit()
    return cfg


# ------------------------------------------------------------------ state
def _fills(db: Session, account_id: int) -> list[Fill]:
    rows = db.execute(
        select(m.PaperFill).where(m.PaperFill.account_id == account_id).order_by(m.PaperFill.ts)
    ).scalars()
    return [
        Fill(
            ts=r.ts,
            symbol=r.symbol,
            product=Product(r.product),
            side=Side(r.side),
            qty=r.qty,
            price=r.price,
            charges=r.charges,
            close_reason=CloseReason(r.close_reason) if r.close_reason else None,
        )
        for r in rows
    ]


def _levels(db: Session, account_id: int) -> dict[str, m.PaperPositionLevel]:
    rows = db.execute(
        select(m.PaperPositionLevel).where(m.PaperPositionLevel.account_id == account_id)
    ).scalars()
    return {r.symbol: r for r in rows}


def _state(db: Session, account_id: int) -> LedgerState:
    st = replay(_fills(db, account_id), day_of=_ist_day)
    lv = _levels(db, account_id)
    for sym, p in list(st.positions.items()):
        lvl = lv.get(sym)
        if lvl is not None:
            st.positions[sym] = Position(
                **{**_pos_kw(p), "stop_loss": lvl.stop_loss, "target": lvl.target}
            )
    return st


def _pos_kw(p: Position) -> dict:
    return {
        "symbol": p.symbol,
        "product": p.product,
        "net_qty": p.net_qty,
        "avg_price": p.avg_price,
        "opened_at": p.opened_at,
        "realized_pnl": p.realized_pnl,
        "stop_loss": p.stop_loss,
        "target": p.target,
    }


def _provider_symbols(db: Session, account_id: int, symbols: set[str]) -> dict[str, str]:
    """symbol -> provider symbol, from the most recent filled order for that symbol."""
    out: dict[str, str] = {}
    if not symbols:
        return out
    rows = db.execute(
        select(m.PaperOrder.symbol, m.PaperOrder.provider_symbol)
        .where(
            m.PaperOrder.account_id == account_id,
            m.PaperOrder.symbol.in_(symbols),
            m.PaperOrder.provider_symbol.is_not(None),
        )
        .order_by(m.PaperOrder.id)
    ).all()
    for sym, ps in rows:
        out[sym] = ps
    return out


def _marks(
    db: Session, account_id: int, positions: dict[str, Position], price_fn: PriceFn
) -> dict[str, Decimal]:
    """symbol -> latest price for open positions (live; M1 close fallback for F&O)."""
    psyms = _provider_symbols(db, account_id, set(positions))
    try:
        live = price_fn(list(psyms.values()))
    except Exception:  # noqa: BLE001 - a dead provider must not break the read
        live = {}
    out: dict[str, Decimal] = {}
    for sym, ps in psyms.items():
        if ps in live:
            out[sym] = live[ps]
    for sym, p in positions.items():
        if sym not in out and p.product.is_derivative:
            inst_id = db.execute(
                select(m.Instrument.id).where(m.Instrument.contract_key == sym)
            ).scalar()
            if inst_id is not None:
                c = latest_close(db, inst_id)
                if c is not None:
                    out[sym] = c
    return out


def _mtf_accrued(p: Position, today: date) -> Decimal:
    if p.product is not Product.EQ_MTF or p.net_qty <= 0:
        return Decimal("0")
    return mtf_interest_between(p.avg_price * p.net_qty, _ist_day(p.opened_at), today)


def _day_pnl(st: LedgerState, marks: dict[str, Decimal], today: date, fills: list[Fill]) -> Decimal:
    realized_today = sum(
        (e.pnl for e in st.realized_events if _ist_day(e.ts) == today), Decimal("0")
    )
    unreal = sum(
        (unrealized_pnl(p, marks[s]) for s, p in st.positions.items() if s in marks),
        Decimal("0"),
    )
    charges_today = sum((f.charges for f in fills if _ist_day(f.ts) == today), Decimal("0"))
    return realized_today + unreal - charges_today


def _entries_today(db: Session, account_id: int, today: date) -> int:
    rows = db.execute(
        select(m.PaperOrder.created_at).where(
            m.PaperOrder.account_id == account_id,
            m.PaperOrder.status == "FILLED",
            m.PaperOrder.is_entry.is_(True),
        )
    ).scalars()
    return sum(1 for ts in rows if _ist_day(ts) == today)


# ------------------------------------------------------------------ orders
class PaperOrderResult:
    def __init__(self, order: m.PaperOrder, violations: list[RuleViolation]):
        self.order = order
        self.violations = violations

    @property
    def accepted(self) -> bool:
        return self.order.status == "FILLED"


def _fill_price(side: Side, ltp: Decimal, slippage_pct: Decimal) -> Decimal:
    f = Decimal("1") + (slippage_pct / _HUNDRED) * side.sign
    return _to_tick(ltp * f)


def _same_day_squared(
    fills, symbol: str, side: Side, qty: int, today: date
) -> tuple[int, Decimal | None, list[tuple[int, Decimal]]]:
    """How much of a new ``qty`` order squares off a same-day opposite trade in ``symbol``
    (charged intraday, as Fyers does), the average price of today's opposite fills, and —
    when this order is the one that squares *all* of them off — those fills ``(qty, price)``
    (their brokerage is then re-charged at the intraday rule)."""
    buys = sells = 0
    opp_qty, opp_val = 0, Decimal("0")
    opp: list[tuple[int, Decimal]] = []
    for f in fills:
        if f.symbol != symbol or _ist_day(f.ts) != today:
            continue
        if f.side is Side.BUY:
            buys += f.qty
        else:
            sells += f.qty
        if f.side is not side:
            opp_qty += f.qty
            opp_val += f.price * f.qty
            opp.append((f.qty, f.price))
    before = min(buys, sells)
    after = min(buys + (qty if side is Side.BUY else 0), sells + (qty if side is Side.SELL else 0))
    completes = opp_qty > 0 and before < opp_qty <= after
    return after - before, (opp_val / opp_qty if opp_qty else None), (opp if completes else [])


def place_order(
    db: Session,
    *,
    symbol: str,
    product: Product,
    side: Side,
    qty: int,
    limit_price: Decimal | None = None,
    stop_loss: Decimal | None = None,
    target: Decimal | None = None,
    now: datetime | None = None,
    price_fn: PriceFn = live_prices,
    source: str = "MANUAL",
    close_reason: CloseReason | None = None,
    note: str | None = None,
) -> PaperOrderResult:
    """Validate against the account's rules and either fill (``FILLED``) or record the
    rejection (``REJECTED`` + violations). Raises ``PaperInstrumentError`` for an unknown
    symbol. Never contacts a broker."""
    now = now or datetime.now(UTC)
    today = _ist_day(now)
    acct = get_account(db)
    cfg = rule_config(acct)
    res: ResolvedInstrument = resolve(db, symbol, product, today=today, price_fn=price_fn)
    sym = res.info.symbol

    st = _state(db, acct.id)
    fills = _fills(db, acct.id)
    marks = _marks(db, acct.id, st.positions, price_fn)

    ltp: Decimal | None = None
    if res.provider_symbol:
        try:
            ltp = price_fn([res.provider_symbol]).get(res.provider_symbol)
        except Exception:  # noqa: BLE001
            ltp = None
    if ltp is None and res.instrument_id is not None:
        ltp = latest_close(db, res.instrument_id)

    violations: list[RuleViolation] = []
    fill: Decimal | None = None
    if ltp is None:
        violations.append(RuleViolation("no_price", f"no live price for {sym}"))
    else:
        fill = _fill_price(side, ltp, cfg.slippage_pct)
        if limit_price is not None:
            if (side is Side.BUY and limit_price < ltp) or (
                side is Side.SELL and limit_price > ltp
            ):
                violations.append(
                    RuleViolation(
                        "limit_not_marketable",
                        f"limit {limit_price} is not marketable at LTP {ltp} — "
                        "pending orders are not supported (v1)",
                    )
                )
            else:
                fill = min(fill, limit_price) if side is Side.BUY else max(fill, limit_price)

    pos = st.positions.get(sym)
    is_entry = not (
        pos is not None and (pos.net_qty > 0) != (side is Side.BUY) and qty <= abs(pos.net_qty)
    )
    if fill is not None and source == "MANUAL":
        snap = AccountSnapshot(
            open_positions=st.positions,
            day_pnl=_day_pnl(st, marks, today, fills),
            trades_today=_entries_today(db, acct.id, today),
            capital_in_use=total_capital_used(st.positions, marks),
            open_risk=open_risk(st.positions, marks),
        )
        violations += check_order(
            OrderRequest(res.info, side, qty, fill, stop_loss, target), snap, cfg, now
        )

    order = m.PaperOrder(
        account_id=acct.id,
        created_at=now,
        symbol=sym,
        product=product.value,
        side=side.value,
        qty=qty,
        limit_price=limit_price,
        ltp=ltp,
        fill_price=None if violations else fill,
        stop_loss=stop_loss,
        target=target,
        status="REJECTED" if violations else "FILLED",
        is_entry=is_entry,
        source=source,
        violations=[asdict(v) for v in violations] or None,
        instrument_id=res.instrument_id,
        provider_symbol=res.provider_symbol,
        note=note,
    )
    db.add(order)
    db.flush()
    if violations:
        db.commit()
        return PaperOrderResult(order, violations)

    assert fill is not None
    if product in (Product.EQ_DELIVERY, Product.EQ_MTF):
        iq, opp_px, done_opp = _same_day_squared(fills, sym, side, qty, today)
        cb = fill_charges_same_day(
            product,
            side,
            qty,
            fill,
            intraday_qty=iq,
            opposite_price=opp_px,
            completed_opposite=done_opp,
        )
    else:
        cb = fill_charges(product, side, qty, fill, exchange=exchange_of(sym))
    breakdown = {k: str(v) for k, v in asdict(cb).items()}
    total = cb.total
    if product is Product.EQ_MTF and side is Side.SELL and pos is not None and pos.net_qty > 0:
        closed = min(qty, pos.net_qty)
        interest = mtf_interest_between(pos.avg_price * closed, _ist_day(pos.opened_at), today)
        breakdown["mtf_interest"] = str(interest)
        total += interest
    db.add(
        m.PaperFill(
            account_id=acct.id,
            order_id=order.id,
            ts=now,
            symbol=sym,
            product=product.value,
            side=side.value,
            qty=qty,
            price=fill,
            charges=total,
            charge_breakdown=breakdown,
            close_reason=close_reason.value if close_reason else None,
        )
    )
    db.flush()

    # stop / target bookkeeping
    after = _state(db, acct.id).positions.get(sym)
    if after is None:
        db.execute(
            delete(m.PaperPositionLevel).where(
                m.PaperPositionLevel.account_id == acct.id, m.PaperPositionLevel.symbol == sym
            )
        )
    elif is_entry and (stop_loss is not None or target is not None):
        _upsert_levels(db, acct.id, sym, stop_loss, target)
    db.commit()
    return PaperOrderResult(order, [])


def _upsert_levels(
    db: Session, account_id: int, symbol: str, stop: Decimal | None, target: Decimal | None
) -> None:
    ins = pg_insert(m.PaperPositionLevel).values(
        account_id=account_id, symbol=symbol, stop_loss=stop, target=target
    )
    db.execute(
        ins.on_conflict_do_update(
            constraint="paper_position_levels_identity",
            set_={"stop_loss": stop, "target": target, "updated_at": datetime.now(UTC)},
        )
    )


def set_levels(
    db: Session, symbol: str, stop: Decimal | None, target: Decimal | None
) -> Position | None:
    """Change stop / target on an open position (``None`` clears). ``None`` if not open."""
    acct = get_account(db)
    st = _state(db, acct.id)
    p = st.positions.get(symbol)
    if p is None:
        return None
    for name, lvl in (("stop_loss", stop), ("target", target)):
        if lvl is not None and lvl <= 0:
            raise ValueError(f"{name} must be positive")
    _upsert_levels(db, acct.id, symbol, stop, target)
    db.commit()
    return _state(db, acct.id).positions.get(symbol)


def close_position(
    db: Session,
    symbol: str,
    *,
    now: datetime | None = None,
    price_fn: PriceFn = live_prices,
    reason: CloseReason = CloseReason.MANUAL,
) -> PaperOrderResult | None:
    acct = get_account(db)
    p = _state(db, acct.id).positions.get(symbol)
    if p is None:
        return None
    return place_order(
        db,
        symbol=symbol,
        product=p.product,
        side=Side.SELL if p.net_qty > 0 else Side.BUY,
        qty=abs(p.net_qty),
        now=now,
        price_fn=price_fn,
        source="MANUAL" if reason is CloseReason.MANUAL else reason.value,
        close_reason=reason,
    )


def in_session(now: datetime) -> bool:
    local = now.astimezone(IST)
    return local.weekday() < 5 and SESSION_OPEN <= local.time() <= SESSION_CLOSE


def run_autoclose(
    db: Session, *, now: datetime | None = None, price_fn: PriceFn = live_prices
) -> list[PaperOrderResult]:
    """Close every open position whose stop / target / square-off has triggered. Only ever
    exits; outside the session it does nothing."""
    now = now or datetime.now(UTC)
    if not in_session(now):
        return []
    acct = get_account(db)
    cfg = rule_config(acct)
    st = _state(db, acct.id)
    if not st.positions:
        return []
    marks = _marks(db, acct.id, st.positions, price_fn)
    out: list[PaperOrderResult] = []
    today = _ist_day(now)
    exits = {d.symbol: d for d in decide_exits(st.positions, marks, now, cfg.square_off)}
    if (
        cfg.daily_loss_autoclose
        and _day_pnl(st, marks, today, _fills(db, acct.id)) <= -cfg.max_daily_loss
    ):
        # kill switch: the day's loss reached the limit — close everything that has a price
        # (a position whose own stop / target / square-off also fired keeps that reason)
        for sym, p in st.positions.items():
            if sym not in marks:
                continue
            reason = exits[sym].reason if sym in exits else CloseReason.DAILY_LOSS
            out.append(
                place_order(
                    db,
                    symbol=sym,
                    product=p.product,
                    side=Side.SELL if p.net_qty > 0 else Side.BUY,
                    qty=abs(p.net_qty),
                    now=now,
                    price_fn=price_fn,
                    source=reason.value,
                    close_reason=reason,
                )
            )
        return out
    for d in exits.values():
        out.append(
            place_order(
                db,
                symbol=d.symbol,
                product=st.positions[d.symbol].product,
                side=d.side,
                qty=d.qty,
                now=now,
                price_fn=price_fn,
                source=d.reason.value,
                close_reason=d.reason,
            )
        )
    return out


# ------------------------------------------------------------------ read views
def account_summary(
    db: Session, *, now: datetime | None = None, price_fn: PriceFn = live_prices
) -> dict:
    now = now or datetime.now(UTC)
    today = _ist_day(now)
    acct = get_account(db)
    cfg = rule_config(acct)
    st = _state(db, acct.id)
    fills = _fills(db, acct.id)
    marks = _marks(db, acct.id, st.positions, price_fn)
    unreal = sum(
        (unrealized_pnl(p, marks[s]) for s, p in st.positions.items() if s in marks),
        Decimal("0"),
    )
    mtf = sum((_mtf_accrued(p, today) for p in st.positions.values()), Decimal("0"))
    day = _day_pnl(st, marks, today, fills)
    used = total_capital_used(st.positions, marks)
    net = st.realized_pnl + unreal - st.charges - mtf
    return {
        "starting_capital": cfg.starting_capital,
        "equity": cfg.starting_capital + net,
        "realized_pnl": st.realized_pnl,
        "unrealized_pnl": unreal,
        "charges": st.charges,
        "mtf_interest_accrued": mtf,
        "net_pnl": net,
        "day_pnl": day,
        "capital_in_use": used,
        "capital_in_use_pct": (
            (used / cfg.starting_capital * _HUNDRED) if cfg.starting_capital else Decimal("0")
        ),
        "open_positions": len(st.positions),
        "entries_today": _entries_today(db, acct.id, today),
        "daily_loss_left": cfg.max_daily_loss + min(day, Decimal("0")),
        "entries_blocked": day <= -cfg.max_daily_loss,
        "in_session": in_session(now),
        "rules": cfg.to_dict(),
    }


def positions_view(
    db: Session, *, now: datetime | None = None, price_fn: PriceFn = live_prices
) -> list[dict]:
    now = now or datetime.now(UTC)
    today = _ist_day(now)
    acct = get_account(db)
    st = _state(db, acct.id)
    marks = _marks(db, acct.id, st.positions, price_fn)
    out = []
    for s, p in sorted(st.positions.items(), key=lambda kv: kv[1].opened_at):
        ltp = marks.get(s)
        out.append(
            {
                "symbol": s,
                "product": p.product.value,
                "net_qty": p.net_qty,
                "avg_price": p.avg_price,
                "ltp": ltp,
                "unrealized_pnl": unrealized_pnl(p, ltp) if ltp is not None else None,
                "stop_loss": p.stop_loss,
                "target": p.target,
                "opened_at": p.opened_at,
                "capital_used": capital_used(p.product, p.net_qty, ltp or p.avg_price),
                "mtf_interest_accrued": _mtf_accrued(p, today),
            }
        )
    return out


def orders_view(db: Session, *, status: str | None = None, limit: int = 200) -> list[m.PaperOrder]:
    acct = get_account(db)
    q = select(m.PaperOrder).where(m.PaperOrder.account_id == acct.id)
    if status:
        q = q.where(m.PaperOrder.status == status)
    return list(db.execute(q.order_by(m.PaperOrder.id.desc()).limit(limit)).scalars())


def fills_view(db: Session, *, limit: int = 500) -> list[dict]:
    """Fills newest first, each closing fill carrying the gross P&L it realised."""
    acct = get_account(db)
    rows = list(
        db.execute(
            select(m.PaperFill).where(m.PaperFill.account_id == acct.id).order_by(m.PaperFill.ts)
        ).scalars()
    )
    st = replay(_fills(db, acct.id), day_of=_ist_day)
    by_key = {}
    for e in st.realized_events:
        by_key[(e.ts, e.symbol)] = by_key.get((e.ts, e.symbol), Decimal("0")) + e.pnl
    out = [
        {
            "id": r.id,
            "order_id": r.order_id,
            "ts": r.ts,
            "symbol": r.symbol,
            "product": r.product,
            "side": r.side,
            "qty": r.qty,
            "price": r.price,
            "charges": r.charges,
            "charge_breakdown": r.charge_breakdown,
            "close_reason": r.close_reason,
            "realized_pnl": by_key.get((r.ts, r.symbol)),
        }
        for r in rows
    ]
    return list(reversed(out))[:limit]


def stats(db: Session) -> dict:
    """Closed-trade stats from realising fills (gross P&L per closing fill)."""
    acct = get_account(db)
    fills = _fills(db, acct.id)
    st = replay(fills, day_of=_ist_day)
    pnls = [e.pnl for e in st.realized_events]
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x < 0]
    # equity curve after charges, in fill order
    charge_at = {}
    for f in fills:
        charge_at[f.ts] = charge_at.get(f.ts, Decimal("0")) + f.charges
    events = sorted(
        [(e.ts, e.pnl) for e in st.realized_events] + [(t, -c) for t, c in charge_at.items()]
    )
    peak = cur = mdd = Decimal("0")
    for _ts, x in events:
        cur += x
        peak = max(peak, cur)
        mdd = min(mdd, cur - peak)
    n = len(pnls)
    return {
        "closed_trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": (Decimal(len(wins)) / n * _HUNDRED) if n else None,
        "avg_win": (sum(wins) / len(wins)) if wins else None,
        "avg_loss": (sum(losses) / len(losses)) if losses else None,
        "gross_realized": sum(pnls, Decimal("0")),
        "charges": st.charges,
        "net_realized": sum(pnls, Decimal("0")) - st.charges,
        "max_drawdown": mdd,
    }
