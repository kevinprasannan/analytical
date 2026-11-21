"""DB read layer for the Fyers charges/MTF screens (docs/17) — loads rows
synced by ``app.fyers.sync`` and hands them to the pure aggregation in
``app.fyers.charges``. Mirrors ``app/gold/daily.py``'s split: this module
touches the DB, ``charges.py`` stays pure."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import models as m
from app.fyers.charges import (
    DEFAULT_MTF_FUNDED_PCT,
    GST_RATE_PCT,
    ChargeComponents,
    DailyCharge,
    LedgerEntry,
    RealizedPnl,
    Trade,
    aggregate_by_month,
    aggregate_by_symbol,
    aggregate_pnl_by_day,
    aggregate_pnl_by_symbol,
    build_mtf_funding_ledger,
    build_mtf_ladder,
    build_order_pnl_ladder,
    build_payoff_ladder,
    component_mix,
    current_holding_since,
    derive_charge_rate_model,
    estimate_position_breakeven,
    group_fills_by_order,
    interest_accrual_ladder,
    merge_same_date,
    mtf_interest_total,
    parse_manual_pair,
    parse_manual_trade_leg,
    parse_open_position,
    split_lump_charge,
    symbol_charge_components,
)
from app.fyers.client import FyersReportsClient

# owner 2026-10-24 — "need a filter equity and FNO"; matches Fyers' own
# request-side segment_type codes used by app/fyers/sync.py.
SEGMENT_CODES = {"equity": 1, "fno": 2}


def _load_daily_charges(
    session: Session, start: date, end: date, *, segment_type: int | None = None
) -> list[DailyCharge]:
    stmt = select(m.FyersCharge).where(m.FyersCharge.trade_date.between(start, end))
    if segment_type is not None:
        stmt = stmt.where(m.FyersCharge.segment_type == segment_type)
    rows = session.scalars(stmt.order_by(m.FyersCharge.trade_date)).all()
    return [
        DailyCharge(
            trade_date=r.trade_date,
            segment_type=r.segment_type,
            brokerage=r.brokerage,
            transaction_charges=r.transaction_charges,
            gst=r.gst,
            ipft=r.ipft,
            sebi_toc=r.sebi_toc,
            stamp_duty=r.stamp_duty,
            stt=r.stt,
            total=r.total,
            turnover=r.turnover,
        )
        for r in rows
    ]


def _load_ledger_entries(session: Session, start: date, end: date) -> list[LedgerEntry]:
    rows = session.scalars(
        select(m.FyersLedgerEntry)
        .where(m.FyersLedgerEntry.entry_date.between(start, end))
        .order_by(m.FyersLedgerEntry.entry_date)
    ).all()
    return [
        LedgerEntry(
            entry_date=r.entry_date,
            transaction_type=r.transaction_type,
            description=r.description,
            credit_amount=r.credit_amount,
            debit_amount=r.debit_amount,
            running_balance=r.running_balance,
            is_mtf=r.is_mtf,
            is_mtf_interest=r.is_mtf_interest,
        )
        for r in rows
    ]


def _load_trades(
    session: Session, start: date, end: date, *, segment_type: int | None = None
) -> list[Trade]:
    stmt = select(m.FyersTrade).where(m.FyersTrade.traded_at.between(start, end))
    if segment_type is not None:
        stmt = stmt.where(m.FyersTrade.segment_type == segment_type)
    rows = session.scalars(stmt.order_by(m.FyersTrade.traded_at)).all()
    return [
        Trade(
            trade_number=r.trade_number,
            order_number=r.order_number,
            symbol=r.symbol,
            side=r.side,
            product_type=r.product_type,
            traded_qty=r.traded_qty,
            trade_price=r.trade_price,
            trade_value=r.trade_value,
            traded_at=r.traded_at,
            segment_type=r.segment_type,
        )
        for r in rows
    ]


def charges_report(
    session: Session,
    *,
    start: date,
    end: date,
    group_by: str = "day",
    segment: str | None = None,
) -> dict:
    segment_type = SEGMENT_CODES.get(segment) if segment else None
    daily = _load_daily_charges(session, start, end, segment_type=segment_type)
    if group_by == "month":
        items = [
            {
                "key": c.month,
                "brokerage": float(c.brokerage),
                "transaction_charges": float(c.transaction_charges),
                "gst": float(c.gst),
                "ipft": float(c.ipft),
                "sebi_toc": float(c.sebi_toc),
                "stamp_duty": float(c.stamp_duty),
                "stt": float(c.stt),
                "total": float(c.total),
                "turnover": float(c.turnover),
                "days": c.days,
            }
            for c in aggregate_by_month(daily)
        ]
    else:
        # merge same-date rows first — an unfiltered ("all") read can carry
        # two rows per date (one per segment); without this, two rows would
        # share the identical "key", breaking any consumer keyed off date
        # (e.g. the frontend table's React row key).
        items = [
            {
                "key": c.trade_date.isoformat(),
                "brokerage": float(c.brokerage),
                "transaction_charges": float(c.transaction_charges),
                "gst": float(c.gst),
                "ipft": float(c.ipft),
                "sebi_toc": float(c.sebi_toc),
                "stamp_duty": float(c.stamp_duty),
                "stt": float(c.stt),
                "total": float(c.total),
                "turnover": float(c.turnover),
                "days": 1,
            }
            for c in merge_same_date(daily)
        ]
    total = sum((c.total for c in daily), Decimal("0"))
    turnover = sum((c.turnover for c in daily), Decimal("0"))
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "group_by": group_by,
        "segment": segment or "all",
        "items": items,
        "total_charges": float(total),
        "total_turnover": float(turnover),
        "n": len(daily),
    }


def mtf_interest_report(session: Session, *, start: date, end: date) -> dict:
    entries = _load_ledger_entries(session, start, end)
    mtf_entries = [e for e in entries if e.is_mtf]
    interest_entries = [e for e in entries if e.is_mtf_interest]
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "total_interest": float(mtf_interest_total(entries)),
        "n_mtf_entries": len(mtf_entries),
        "n_interest_entries": len(interest_entries),
        "entries": [
            {
                "entry_date": e.entry_date.isoformat(),
                "transaction_type": e.transaction_type,
                "description": e.description,
                "credit_amount": float(e.credit_amount),
                "debit_amount": float(e.debit_amount),
                "running_balance": float(e.running_balance),
                "is_mtf_interest": e.is_mtf_interest,
            }
            for e in mtf_entries
        ],
    }


def mtf_funding_ledger_report(
    session: Session,
    *,
    start: date,
    end: date,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> dict:
    """Owner, pasting a real day-by-day "Funding added / (reversed) /
    Estimated cumulative funding / Daily interest / Cumulative interest"
    table: built from Fyers' own already-posted MTF funding/reversal
    ledger rows (account-wide — the ledger carries no per-symbol field),
    not the per-order FIFO interest reconstruction used elsewhere in this
    module. **Updated 2026-10-27**, once the owner pasted Fyers' own
    real slab-rate article: no more flat user-entered rate — each day's
    rate comes from ``mtf_slab_rate`` (the real published table), applied
    to ``borrowed_amount`` (the raw ledger balance scaled by
    ``funded_pct``, see ``DEFAULT_MTF_FUNDED_PCT``). ``real_posted_
    interest_total`` (Fyers' own already-charged figure, from the exact
    same ``mtf_interest_total`` the existing MTF interest panel already
    uses) is included alongside purely for context — even with both real
    inputs applied, the two still won't match exactly (see
    ``mtf_slab_rate``'s own docstring for the disclosed residual gap)."""
    entries = _load_ledger_entries(session, start, end)
    rows = build_mtf_funding_ledger(entries, start=start, end=end, funded_pct=funded_pct)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "funded_pct": float(funded_pct),
        "real_posted_interest_total": float(mtf_interest_total(entries)),
        "items": [
            {
                "entry_date": r.entry_date.isoformat(),
                "funding_delta": float(r.funding_delta),
                "cumulative_funding": float(r.cumulative_funding),
                "borrowed_amount": float(r.borrowed_amount),
                "slab_rate_pct": float(r.slab_rate_pct),
                "daily_interest": float(r.daily_interest),
                "cumulative_interest": float(r.cumulative_interest),
            }
            for r in rows
        ],
    }


def charges_by_symbol_report(
    session: Session, *, start: date, end: date, segment: str | None = None
) -> dict:
    segment_type = SEGMENT_CODES.get(segment) if segment else None
    daily = _load_daily_charges(session, start, end, segment_type=segment_type)
    trades = _load_trades(session, start, end, segment_type=segment_type)
    items = aggregate_by_symbol(daily, trades)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "segment": segment or "all",
        "estimated": True,
        "items": [
            {
                "symbol": s.symbol,
                "trade_count": s.trade_count,
                "turnover": float(s.turnover),
                "total_charges": float(s.total_charges),
            }
            for s in items
        ],
    }


def trade_log_report(
    session: Session,
    *,
    start: date,
    end: date,
    symbol: str | None = None,
    segment: str | None = None,
) -> dict:
    """Owner — "I WANT EACH BUY NEED TO SHOW SELL ALSO NEED TO SHOW ...
    ITS MATCH WITH THAT": the buy/sell **order** log, chronological, so a
    buy and its later sell(s) for the same symbol can be read side by
    side. This is **not** Fyers' own FIFO lot-matching (they don't expose
    that detail per trade) — just every order in order; the reader
    judges which buy a given sell most likely closed. One row per order,
    not per exchange fill — owner — "I EXECUTED ONE BUT ITS SPILITTED 7":
    confirmed live that a single order can be matched in several partial
    fills sharing one order number; ``group_fills_by_order`` collapses
    those back into the one order the owner actually placed, with a
    quantity-weighted average fill price and a ``fill_count`` disclosing
    how many fills it took."""
    segment_type = SEGMENT_CODES.get(segment) if segment else None
    trades = _load_trades(session, start, end, segment_type=segment_type)
    if symbol:
        trades = [t for t in trades if t.symbol == symbol]
    orders = group_fills_by_order(trades)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "segment": segment or "all",
        "symbol": symbol,
        "items": [
            {
                "traded_at": o.traded_at.isoformat(),
                "symbol": o.symbol,
                "side": "BUY" if o.side == 1 else "SELL",
                "product_type": o.product_type,
                "qty": o.qty,
                "price": float(o.avg_price),
                "value": float(o.value),
                "fill_count": o.fill_count,
            }
            for o in orders
        ],
        "n": len(orders),
    }


def _load_realized_pnl(
    session: Session, start: date, end: date, *, segment_type: int | None = None
) -> list[RealizedPnl]:
    stmt = select(m.FyersRealizedPnl).where(m.FyersRealizedPnl.close_date.between(start, end))
    if segment_type is not None:
        stmt = stmt.where(m.FyersRealizedPnl.segment_type == segment_type)
    rows = session.scalars(stmt.order_by(m.FyersRealizedPnl.close_date)).all()
    return [
        RealizedPnl(
            close_date=r.close_date,
            symbol=r.symbol,
            segment_type=r.segment_type,
            segment_name=r.segment_name,
            exchange_name=r.exchange_name,
            buy_qty=r.buy_qty,
            buy_rate=r.buy_rate,
            sell_qty=r.sell_qty,
            sell_rate=r.sell_rate,
            realized_pnl=r.realized_pnl,
        )
        for r in rows
    ]


def pnl_report(
    session: Session,
    *,
    start: date,
    end: date,
    group_by: str = "day",
    segment: str | None = None,
) -> dict:
    """Owner — "add P/L and daya wise and stock wise": realised P&L,
    grouped either by close date or by symbol (``group_by``). Reads
    Fyers' own already-computed ``realized_pnl`` per closed position —
    not re-derived from raw trades, since getting buy/sell cost-matching
    right ourselves would risk a wrong number."""
    segment_type = SEGMENT_CODES.get(segment) if segment else None
    rows = _load_realized_pnl(session, start, end, segment_type=segment_type)
    if group_by == "symbol":
        items = [
            {"key": p.symbol, "realized_pnl": float(p.realized_pnl), "n_closures": p.n_closures}
            for p in aggregate_pnl_by_symbol(rows)
        ]
    else:
        items = [
            {
                "key": p.close_date.isoformat(),
                "realized_pnl": float(p.realized_pnl),
                "n_closures": p.n_closures,
            }
            for p in aggregate_pnl_by_day(rows)
        ]
    total = sum((p.realized_pnl for p in rows), Decimal("0"))
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "group_by": group_by,
        "segment": segment or "all",
        "items": items,
        "total_realized_pnl": float(total),
        "n_closures": len(rows),
    }


_FULL_HISTORY_START = date(2000, 1, 1)


def _observed_charge_rate(session: Session) -> Decimal:
    """This account's own overall (total_charges / total_turnover) across
    everything synced so far — used as the per-rupee charge estimate for
    a hypothetical future exit, and as a stand-in for a position's own
    entry charges when the exact day-level figure can't be attributed to
    one trade (same limitation ``aggregate_by_symbol`` already works
    around). Falls back to 0 if nothing's synced yet or turnover is 0.

    The turnover denominator is summed from ``FyersTrade.trade_value``
    (restricted to the days that actually have a synced charge row), not
    from ``FyersCharge.turnover`` — live-confirmed 2026-10-30 that the
    Charges Report's own ``turnover`` field is unreliable on this account
    (reports a flat 0 on several real trading days), which silently
    inflated this rate ~2-3x. Same fix as ``charges.derive_charge_rate_model``'s
    own ``total_turnover``."""
    charge_dates = set(session.scalars(select(m.FyersCharge.trade_date)).all())
    if not charge_dates:
        return Decimal("0")
    total = session.scalar(
        select(func.sum(m.FyersCharge.total)).where(m.FyersCharge.trade_date.in_(charge_dates))
    )
    turnover = session.scalar(
        select(func.sum(m.FyersTrade.trade_value)).where(m.FyersTrade.traded_at.in_(charge_dates))
    )
    if not total or not turnover:
        return Decimal("0")
    return Decimal(total) / Decimal(turnover)


def open_positions_report(
    session: Session,
    client: FyersReportsClient,
    *,
    interest_rate_pct: Decimal = Decimal("16.49"),
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> dict:
    """Owner — "P&L need equity wise ... need to show exact break even to
    get profit after mtf and charges because i m using mtf so every day
    count changes p/l and broker fee". **Live** — fetches the current
    open positions fresh from Fyers on every call, nothing persisted
    (same "quote-on-read" treatment as this app's Index Constituents live
    quotes). The breakeven figure is an explicit **estimate** for the MTF
    interest/charges components (see ``estimate_position_breakeven``'s
    own docstring on exactly why) — qty/buyAvg/ltp/unrealized_pnl are
    exact, read straight from Fyers. ``funded_pct`` (owner 2026-10-27,
    confirming Fyers' real split — "actual value 70% 30% my own amount")
    scales the interest basis to the actual borrowed amount, not the
    full trade value — see ``DEFAULT_MTF_FUNDED_PCT``."""
    raw_positions = [p for p in client.positions() if int(p.get("qty", 0)) != 0]
    positions = [parse_open_position(p) for p in raw_positions]
    charge_rate = _observed_charge_rate(session)
    today = datetime.now(tz=UTC).date()
    # owner — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS
    # CALCULATED ?": loaded once and reused per position — each position's
    # days_held comes from its own MTF ladder's *current* holding streak,
    # not the single earliest-ever buy (see build_mtf_ladder's docstring).
    all_trades = _load_trades(session, _FULL_HISTORY_START, today)

    items = []
    for pos in positions:
        held_since = current_holding_since(build_mtf_ladder(all_trades, pos.symbol))
        days_held = (today - held_since).days if held_since else None
        be = estimate_position_breakeven(
            pos,
            days_held=days_held,
            interest_rate_pct=interest_rate_pct,
            charge_rate=charge_rate,
            funded_pct=funded_pct,
        )
        items.append(
            {
                "symbol": be.symbol,
                "qty": be.qty,
                "buy_avg": float(be.buy_avg),
                "ltp": float(be.ltp),
                "unrealized_pnl": float(be.unrealized_pnl),
                "days_held": be.days_held,
                "estimated_interest": float(be.estimated_interest),
                "estimated_entry_charges": float(be.estimated_entry_charges),
                "estimated_exit_charges": float(be.estimated_exit_charges),
                "breakeven_price": float(be.breakeven_price),
                "pct_move_to_breakeven": float(be.pct_move_to_breakeven),
            }
        )
    return {
        "interest_rate_pct": float(interest_rate_pct),
        "funded_pct": float(funded_pct),
        "observed_charge_rate_pct": float(charge_rate * 100),
        "items": items,
        "n_positions": len(items),
    }


def closed_positions_report(
    session: Session,
    client: FyersReportsClient,
    *,
    interest_rate_pct: Decimal = Decimal("16.49"),
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> dict:
    """Owner — "Open positions — breakeven after MTF & charges / add closed
    also": the live Open Positions panel only ever shows what Fyers'
    Positions API currently reports as open — once a symbol fully closes
    it drops off that list and its own charges/interest/outcome become
    unreachable from that screen. "Closed" here means: every symbol with
    *any* synced trade history that is **not** in Fyers' own live open-
    positions list right now — the live call, not our own net-qty
    reconstruction, is the source of truth for open/closed, since our
    own synced trade history can lag a real closing fill by up to a day
    (confirmed live, same limitation `order_pnl_ladder_report`'s own
    `manual_trades` escape hatch exists for) — relying on our own FIFO
    net-qty would silently miss a symbol that's genuinely closed on
    Fyers' side but whose last closing trade hasn't synced yet.

    For each closed symbol: `realized_pnl`/`n_closures` come from Fyers'
    own already-computed Realised P&L Report (authoritative, not
    re-derived); `total_charges`/`total_interest` are our own per-order
    FIFO reallocation (`build_order_pnl_ladder`, same estimate basis used
    throughout this module) summed across every order; `net_pnl` =
    `realized_pnl - total_charges - total_interest`, the actual bottom
    line after every real/estimated cost — the closed-position analogue
    of the open-position breakeven figure, since a closed position has
    an outcome instead of a target. `pending_sync=True` flags a symbol
    whose own FIFO reconstruction still shows a nonzero open quantity —
    this has two real causes, not one: a closing trade that hasn't
    synced yet (the gap above), *or* an option that expired worthless/
    was exercised without ever generating an explicit closing SELL
    trade row at all (expiry settlement isn't a trade this module can
    see) — common for the expired `SENSEX26O...`/`NIFTY26O...` option
    symbols in this list. Either way, `total_charges`/`total_interest`
    are a lower bound, not final, disclosed rather than silently
    presented as complete."""
    today = datetime.now(tz=UTC).date()
    open_symbols = {p["symbol"] for p in client.positions() if int(p.get("qty", 0)) != 0}
    all_charges = _load_daily_charges(session, _FULL_HISTORY_START, today)
    all_trades = _load_trades(session, _FULL_HISTORY_START, today)
    charge_rate = _observed_charge_rate(session)
    realized_rows = _load_realized_pnl(session, _FULL_HISTORY_START, today)
    realized_by_symbol = {p.symbol: p for p in aggregate_pnl_by_symbol(realized_rows)}

    trades_by_symbol: dict[str, list[Trade]] = {}
    for t in all_trades:
        trades_by_symbol.setdefault(t.symbol, []).append(t)
    closed_symbols = sorted(set(trades_by_symbol) - open_symbols)

    items = []
    for sym in closed_symbols:
        sym_trades = trades_by_symbol[sym]
        rows, _ = build_order_pnl_ladder(
            all_charges,
            all_trades,
            sym,
            ltp=sym_trades[-1].trade_price,
            interest_rate_pct=interest_rate_pct,
            charge_rate=charge_rate,
            today=today,
            funded_pct=funded_pct,
        )
        if not rows:
            continue
        total_charges = sum((r.charges for r in rows), Decimal("0"))
        # owner, pasting their own hand-built reconstruction — "whats the
        # issue": summing `r.interest` here double-counted every closed
        # chunk (shown on both its buy and sell row by design). Sum
        # `interest_unique_to_this_row` instead — see that field's own
        # docstring on `OrderPnlRow`.
        total_interest = sum((r.interest_unique_to_this_row for r in rows), Decimal("0"))
        pending_sync = sum((r.open_qty for r in rows), 0) != 0
        p = realized_by_symbol.get(sym)
        realized_pnl = p.realized_pnl if p else Decimal("0")
        n_closures = p.n_closures if p else 0
        net_pnl = realized_pnl - total_charges - total_interest
        items.append(
            {
                "symbol": sym,
                "realized_pnl": float(realized_pnl),
                "n_closures": n_closures,
                "total_charges": float(total_charges),
                "total_interest": float(total_interest),
                "net_pnl": float(net_pnl),
                "first_traded_at": sym_trades[0].traded_at.isoformat(),
                "last_traded_at": sym_trades[-1].traded_at.isoformat(),
                "n_orders": len({t.order_number for t in sym_trades}),
                "pending_sync": pending_sync,
            }
        )
    items.sort(key=lambda i: i["last_traded_at"], reverse=True)
    return {
        "interest_rate_pct": float(interest_rate_pct),
        "funded_pct": float(funded_pct),
        "items": items,
        "n_positions": len(items),
    }


def _components_dict(c: ChargeComponents) -> dict:
    return {
        "brokerage": float(c.brokerage),
        "transaction_charges": float(c.transaction_charges),
        "gst": float(c.gst),
        "ipft": float(c.ipft),
        "sebi_toc": float(c.sebi_toc),
        "stamp_duty": float(c.stamp_duty),
        "stt": float(c.stt),
        "total": float(c.total),
    }


def position_detail_report(
    session: Session,
    client: FyersReportsClient,
    *,
    symbol: str,
    interest_rate_pct: Decimal = Decimal("16.49"),
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> dict | None:
    """Owner — "pAY OFF GRAph AND EXECUTION CHARGES AND INTEREST BREAKUP
    NEEDED": the per-position drill-down behind the Open Positions click
    detail. Disambiguated via ``AskUserQuestion`` into a payoff **table**
    ladder (decision 11 bars charts outside one narrow astro exception),
    real charge **components** (not one lump sum — entry side reallocates
    real, already-posted charges by trade-value share same as
    ``aggregate_by_symbol``; exit side approximates a split via the
    account's own overall component mix, since no real Charges Report row
    can exist yet for a trade that hasn't happened), and a day-by-day
    **interest accrual ladder** (not one lump sum). Returns ``None`` when
    the symbol isn't currently an open position (caller maps to a 404)."""
    raw_positions = [
        p for p in client.positions() if p.get("symbol") == symbol and int(p.get("qty", 0)) != 0
    ]
    if not raw_positions:
        return None
    position = parse_open_position(raw_positions[0])

    today = datetime.now(tz=UTC).date()
    all_charges = _load_daily_charges(session, _FULL_HISTORY_START, today)
    all_trades = _load_trades(session, _FULL_HISTORY_START, today)
    charge_rate = _observed_charge_rate(session)

    # owner — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS
    # CALCULATED ?" / "I WANT TO TELL BUYING AND SELLING mtf LADDER": the
    # ladder is both the days-held basis (replacing the old single
    # earliest-ever-buy approximation) and returned on the response so the
    # owner can see exactly how it was built, trade by trade.
    mtf_ladder = build_mtf_ladder(all_trades, symbol)
    held_since = current_holding_since(mtf_ladder)
    days_held = (today - held_since).days if held_since else None

    be = estimate_position_breakeven(
        position,
        days_held=days_held,
        interest_rate_pct=interest_rate_pct,
        charge_rate=charge_rate,
        funded_pct=funded_pct,
    )
    entry_components = symbol_charge_components(all_charges, all_trades, symbol)
    exit_components = split_lump_charge(component_mix(all_charges), be.estimated_exit_charges)
    interest_ladder = (
        interest_accrual_ladder(
            position.buy_val,
            days_held=days_held,
            interest_rate_pct=interest_rate_pct,
            funded_pct=funded_pct,
            qty=position.qty,
            entry_charges=be.estimated_entry_charges,
            exit_charges=be.estimated_exit_charges,
        )
        if days_held is not None
        else []
    )
    payoff_ladder = build_payoff_ladder(
        position,
        days_held=days_held,
        interest_rate_pct=interest_rate_pct,
        charge_rate=charge_rate,
        funded_pct=funded_pct,
    )

    return {
        "symbol": be.symbol,
        "qty": be.qty,
        "buy_avg": float(be.buy_avg),
        "buy_val": float(position.buy_val),
        "ltp": float(be.ltp),
        "unrealized_pnl": float(be.unrealized_pnl),
        "days_held": be.days_held,
        "interest_rate_pct": float(interest_rate_pct),
        "funded_pct": float(funded_pct),
        "breakeven_price": float(be.breakeven_price),
        "pct_move_to_breakeven": float(be.pct_move_to_breakeven),
        "entry_charges": _components_dict(entry_components),
        "exit_charges": _components_dict(exit_components),
        "interest_total": float(be.estimated_interest),
        "interest_ladder": [
            {
                "day": r.day,
                "interest_for_day": float(r.interest_for_day),
                "cumulative_interest": float(r.cumulative_interest),
                "breakeven_price": float(r.breakeven_price),
            }
            for r in interest_ladder
        ],
        "payoff_ladder": [
            {
                "price": float(r.price),
                "exit_value": float(r.exit_value),
                "exit_charges": float(r.exit_charges),
                "gross_pnl": float(r.gross_pnl),
                "net_payoff": float(r.net_payoff),
                "is_current": r.is_current,
                "is_breakeven": r.is_breakeven,
            }
            for r in payoff_ladder
        ],
        "mtf_ladder": [
            {
                "traded_at": r.traded_at.isoformat(),
                "side": r.side,
                "qty": r.qty,
                "price": float(r.price),
                "value": float(r.value),
                "fill_count": r.fill_count,
                "running_qty": r.running_qty,
                "running_avg_cost": float(r.running_avg_cost),
                "running_value": float(r.running_value),
                "held_since": r.held_since.isoformat() if r.held_since else None,
            }
            for r in mtf_ladder
        ],
    }


def order_pnl_ladder_report(
    session: Session,
    client: FyersReportsClient,
    *,
    symbol: str,
    interest_rate_pct: Decimal = Decimal("16.49"),
    manual_trades: list[dict] | None = None,
    manual_pairs: list[dict] | None = None,
    funded_pct: Decimal = DEFAULT_MTF_FUNDED_PCT,
) -> dict | None:
    """Owner — pasted a mock table asking for Buy/Sell charges, MTF
    charges, MTF interest, realised P/L and unrealised P/L, each
    attributed to its own **order**. Resolved via ``AskUserQuestion`` to
    a new dedicated view, this order's own real reallocated charges (not
    a flat guess), and FIFO lot-matching against this symbol's own order
    history (our own reconstruction — Fyers does not expose per-lot FIFO
    detail).

    Works for a currently-open symbol (live LTP from Fyers' Positions
    call) *or* a fully-closed one (owner — "WHEN CLICK EQUITY IT NEED TO
    ELABORATE LIKE OPEN POSITION": extending the Closed positions panel's
    own click-through to this same breakdown) — a closed symbol has no
    live Positions row, so its own last synced trade price stands in for
    LTP instead, the same fallback ``closed_positions_report`` already
    uses for the identical reason (a fully-closed symbol's ``open_qty``
    is 0 everywhere in the FIFO walk, so this LTP never actually prices
    an open lot — it only labels the table's header). Returns ``None``
    only when the symbol has no synced trades at all (caller maps to a
    404).

    ``manual_trades`` — owner — "Today sold tata stell not reflecting"
    then, confirmed live, Fyers' own Trade History report lags real
    fills by up to a day. Each dict (``{traded_at, side, qty, price}``)
    is parsed into a synthetic ``Trade`` (``parse_manual_trade_leg``) and
    merged in *only for this one read* — nothing is persisted, so a
    manual leg has to be re-entered on every request until the real sync
    catches up and the owner stops supplying it.

    ``manual_pairs`` — owner, pasting the ladder's own output — "i want
    to pair this 71.07-72.02 to match": each dict (``{buy_order_number,
    sell_order_number, qty?}``) overrides the default oldest-lot-first
    FIFO match for one sell order. See ``build_order_pnl_ladder``'s own
    docstring for exactly how it's applied. Also not persisted — supplied
    fresh on every request.

    ``funded_pct`` (owner 2026-10-27, "actual value 70% 30% my own
    amount") — scales the interest basis to the actual amount Fyers
    lent you, not the full trade value; see ``DEFAULT_MTF_FUNDED_PCT``."""
    raw_positions = [
        p for p in client.positions() if p.get("symbol") == symbol and int(p.get("qty", 0)) != 0
    ]

    today = datetime.now(tz=UTC).date()
    all_charges = _load_daily_charges(session, _FULL_HISTORY_START, today)
    all_trades = _load_trades(session, _FULL_HISTORY_START, today)
    charge_rate = _observed_charge_rate(session)

    if raw_positions:
        ltp = parse_open_position(raw_positions[0]).ltp
    else:
        sym_trades = [t for t in all_trades if t.symbol == symbol]
        if not sym_trades:
            return None
        # closed symbol: no live Positions row, so no live LTP — fall back
        # to this symbol's own last synced trade price (see docstring).
        ltp = sym_trades[-1].trade_price

    manual_leg_trades = [
        parse_manual_trade_leg(leg, symbol=symbol, segment_type=1, index=i)
        for i, leg in enumerate(manual_trades or [])
    ]

    parsed_manual_pairs = [parse_manual_pair(p) for p in manual_pairs or []]

    rows, applied_pairs = build_order_pnl_ladder(
        all_charges,
        all_trades + manual_leg_trades,
        symbol,
        ltp=ltp,
        interest_rate_pct=interest_rate_pct,
        charge_rate=charge_rate,
        today=today,
        manual_pairs=parsed_manual_pairs,
        funded_pct=funded_pct,
    )
    return {
        "symbol": symbol,
        "ltp": float(ltp),
        "interest_rate_pct": float(interest_rate_pct),
        "funded_pct": float(funded_pct),
        "observed_charge_rate_pct": float(charge_rate * 100),
        "applied_manual_pairs": [
            {
                "buy_order_number": a.buy_order_number,
                "sell_order_number": a.sell_order_number,
                "qty_requested": a.qty_requested,
                "qty_matched": a.qty_matched,
            }
            for a in applied_pairs
        ],
        "items": [
            {
                "order_number": r.order_number,
                "traded_at": r.traded_at.isoformat(),
                "side": r.side,
                "product_type": r.product_type,
                "qty": r.qty,
                "price": float(r.price),
                "value": float(r.value),
                "fill_count": r.fill_count,
                "charges": float(r.charges),
                "exit_charges_estimate": float(r.exit_charges_estimate),
                "interest": float(r.interest),
                "interest_unique_to_this_row": float(r.interest_unique_to_this_row),
                "realized_pnl": float(r.realized_pnl),
                "unrealized_pnl": float(r.unrealized_pnl),
                "open_qty": r.open_qty,
                "per_day_interest": float(r.per_day_interest),
                "is_manual": r.is_manual,
                "manual_pair_applied": r.manual_pair_applied,
                "interest_ladder": [
                    {
                        "day_date": lr.day_date.isoformat(),
                        "open_qty": lr.open_qty,
                        "borrowed_amount": float(lr.borrowed_amount),
                        "daily_interest": float(lr.daily_interest),
                        "cumulative_interest": float(lr.cumulative_interest),
                    }
                    for lr in r.interest_ladder
                ],
            }
            for r in rows
        ],
    }


# owner — "no need to set one stock its common Buy Sell Partly if i sell
# 100 quantity 1 rupee means 20 20 Chages Dp charges 14 and STT will be
# dybnamic like i need a break up": **not** scoped to a symbol (brokerage/
# tax structure is the same for every equity symbol in a segment — the
# whole point of deriving this per-segment, not per-stock); returns the
# rate model only, no qty/price/ladder — every estimate (ladder, buy/sell
# breakdown, split-vs-single compare) is computed **client-side** from
# this one model via ``estimateFyersOrderCharge`` (``queries.ts``), which
# mirrors ``charges.estimate_order_charge`` exactly, since every dynamic
# component is linear in trade value and needs no round trip per figure.
def charge_rate_model_report(session: Session, *, segment_type: int) -> dict:
    today = datetime.now(tz=UTC).date()
    all_charges = _load_daily_charges(
        session, _FULL_HISTORY_START, today, segment_type=segment_type
    )
    all_trades = _load_trades(session, _FULL_HISTORY_START, today, segment_type=segment_type)
    all_ledger = _load_ledger_entries(session, _FULL_HISTORY_START, today)
    model = derive_charge_rate_model(all_charges, all_trades, all_ledger)

    return {
        "segment_type": segment_type,
        "per_order_fee": float(model.per_order_fee),
        "transaction_charges_rate_pct": float(model.transaction_charges_rate_pct),
        "stt_rate_pct": float(model.stt_rate_pct),
        "stamp_duty_rate_pct": float(model.stamp_duty_rate_pct),
        "sebi_toc_rate_pct": float(model.sebi_toc_rate_pct),
        "ipft_rate_pct": float(model.ipft_rate_pct),
        "dynamic_rate_pct": float(model.dynamic_rate_pct),
        "gst_rate_pct": float(GST_RATE_PCT),
        "dp_observed": {
            "count": model.dp_observed.count,
            "min": float(model.dp_observed.min),
            "max": float(model.dp_observed.max),
            "mean": float(model.dp_observed.mean),
        },
        "sample_orders": model.sample_orders,
        "sample_turnover": float(model.sample_turnover),
    }
