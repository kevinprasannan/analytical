"""Pull Fyers reports for a date range and upsert into the three tables
(docs/17). Idempotent — re-running a range just re-upserts the same rows
(``ON CONFLICT`` on each table's identity constraint, the same idiom
``app/gold/loader.py`` uses for its bar upserts). Manual, CLI-triggered only
— the worker never touches this (same isolation as the Gold loader).

Trades and charges are pulled **per segment** (equity / FNO) rather than
with the combined ``segment_type=0`` — owner 2026-10-24, "need a filter
equity and FNO". Confirmed live that Fyers' Charges Report merges both
segments into one row per day under ``segment_type=0`` (no way to split
it back apart afterwards), and that the Trade History response's own
``segment`` field uses a different code scheme from the request-side
``segment_type`` (so it can't be decoded after the fact either) — hence
two explicit calls per report instead of one."""

from __future__ import annotations

from datetime import date as _date

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db import models as m
from app.fyers import charges
from app.fyers.client import FyersReportsClient

BATCH = 500
# 1 equity, 2 equity-derivatives ("FNO") — the two segments the owner
# actually trades; 3/4/5 (mutual funds / currency / commodity) are not
# fetched since this account has no activity there (confirmed live).
_SEGMENT_TYPES = (1, 2)


def sync_range(
    session: Session, client: FyersReportsClient, *, start: str, end: str
) -> dict[str, int]:
    """``start``/``end`` are ``YYYY-MM-DD`` strings (Fyers' own date format).
    Returns the row count upserted per table."""
    counts = {"trades": 0, "charges": 0, "ledger_entries": 0, "realized_pnl": 0}

    trades = [
        charges.parse_trade(r, segment_type=seg)
        for seg in _SEGMENT_TYPES
        for r in client.trade_history(from_date=start, to_date=end, segment_type=seg)
    ]
    for i in range(0, len(trades), BATCH):
        rows = [
            {
                "trade_number": t.trade_number,
                "order_number": t.order_number,
                "symbol": t.symbol,
                "side": t.side,
                "product_type": t.product_type,
                "traded_qty": t.traded_qty,
                "trade_price": t.trade_price,
                "trade_value": t.trade_value,
                "traded_at": t.traded_at,
                "segment_type": t.segment_type,
            }
            for t in trades[i : i + BATCH]
        ]
        if not rows:
            continue
        stmt = pg_insert(m.FyersTrade).values(rows)
        stmt = stmt.on_conflict_do_update(
            constraint="fyers_trades_identity",
            set_={c: getattr(stmt.excluded, c) for c in rows[0] if c != "trade_number"},
        )
        session.execute(stmt)
    counts["trades"] = len(trades)

    # Realised P&L (owner — "add P/L and daya wise and stock wise"): the
    # report's own response has no date field, so it's called once per
    # (day, segment) rather than once for the whole range, treating the
    # queried day as the close date. Only days with an actual trade in
    # *this* sync's own just-fetched `trades` are queried — a day with
    # zero executions cannot have a closed position, so this avoids one
    # API call per calendar day across the whole range.
    trade_days_by_segment: dict[int, set[_date]] = {}
    for t in trades:
        trade_days_by_segment.setdefault(t.segment_type, set()).add(t.traded_at)
    pnl_rows = []
    for seg, days in trade_days_by_segment.items():
        for d in sorted(days):
            iso = d.isoformat()
            raw_pnl = client.realised_pnl(from_date=iso, to_date=iso, segment_type=seg)
            pnl_rows.extend(
                charges.parse_realized_pnl(r, close_date=d, segment_type=seg) for r in raw_pnl
            )
    for i in range(0, len(pnl_rows), BATCH):
        rows = [
            {
                "close_date": p.close_date,
                "symbol": p.symbol,
                "segment_type": p.segment_type,
                "segment_name": p.segment_name,
                "exchange_name": p.exchange_name,
                "buy_qty": p.buy_qty,
                "buy_rate": p.buy_rate,
                "sell_qty": p.sell_qty,
                "sell_rate": p.sell_rate,
                "realized_pnl": p.realized_pnl,
            }
            for p in pnl_rows[i : i + BATCH]
        ]
        if not rows:
            continue
        stmt = pg_insert(m.FyersRealizedPnl).values(rows)
        pnl_key_cols = ("close_date", "symbol", "segment_type")
        stmt = stmt.on_conflict_do_update(
            constraint="fyers_realized_pnl_identity",
            set_={c: getattr(stmt.excluded, c) for c in rows[0] if c not in pnl_key_cols},
        )
        session.execute(stmt)
    counts["realized_pnl"] = len(pnl_rows)

    daily_charges = [
        charges.parse_daily_charge(r, segment_type=seg)
        for seg in _SEGMENT_TYPES
        for r in client.charges_report(from_date=start, to_date=end, segment_type=seg)
    ]
    for i in range(0, len(daily_charges), BATCH):
        rows = [
            {
                "trade_date": c.trade_date,
                "segment_type": c.segment_type,
                "brokerage": c.brokerage,
                "transaction_charges": c.transaction_charges,
                "gst": c.gst,
                "ipft": c.ipft,
                "sebi_toc": c.sebi_toc,
                "stamp_duty": c.stamp_duty,
                "stt": c.stt,
                "total": c.total,
                "turnover": c.turnover,
            }
            for c in daily_charges[i : i + BATCH]
        ]
        if not rows:
            continue
        stmt = pg_insert(m.FyersCharge).values(rows)
        charge_key_cols = ("trade_date", "segment_type")
        stmt = stmt.on_conflict_do_update(
            constraint="fyers_charges_identity",
            set_={c: getattr(stmt.excluded, c) for c in rows[0] if c not in charge_key_cols},
        )
        session.execute(stmt)
    counts["charges"] = len(daily_charges)
    # cleanup: a pre-2026-10-24 sync stored combined segment_type=0 rows for
    # this range (before the equity/FNO split existed) — stale now that the
    # per-segment rows above cover the same days, so they're removed rather
    # than left to sit unused and confuse a future reader of this table.
    session.execute(
        delete(m.FyersCharge).where(
            m.FyersCharge.trade_date.between(_date.fromisoformat(start), _date.fromisoformat(end)),
            m.FyersCharge.segment_type == 0,
        )
    )

    raw_ledger = client.ledger_report(from_date=start, to_date=end)
    ledger_entries = [charges.parse_ledger_entry(r) for r in raw_ledger]
    for i in range(0, len(ledger_entries), BATCH):
        rows = [
            {
                "entry_date": e.entry_date,
                "transaction_type": e.transaction_type,
                "description": e.description,
                "credit_amount": e.credit_amount,
                "debit_amount": e.debit_amount,
                "running_balance": e.running_balance,
                "is_mtf": e.is_mtf,
                "is_mtf_interest": e.is_mtf_interest,
            }
            for e in ledger_entries[i : i + BATCH]
        ]
        if not rows:
            continue
        stmt = pg_insert(m.FyersLedgerEntry).values(rows)
        # the full row content is the identity key (see FyersLedgerEntry's
        # own docstring — (entry_date, running_balance) alone collided on
        # real data); only the derived flags are left to update on conflict.
        ledger_key_cols = (
            "entry_date",
            "transaction_type",
            "description",
            "credit_amount",
            "debit_amount",
            "running_balance",
        )
        stmt = stmt.on_conflict_do_update(
            constraint="fyers_ledger_identity",
            set_={c: getattr(stmt.excluded, c) for c in rows[0] if c not in ledger_key_cols},
        )
        session.execute(stmt)
    counts["ledger_entries"] = len(ledger_entries)

    session.commit()
    return counts
