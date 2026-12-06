"""Catch up ``market_profile_sessions`` for past trading days the cycle never profiled.

The cycle builds only *today's* session (docs/05 §10), so any day the worker was not
running — or whose M5 bars were filled later by a backfill — has no profile, and the
Market Profile / Key levels / Daily digest screens show a gap. This walks each active
tracked INDEX / FUTURE over ``[start, end]`` (IST trading dates) and builds the missing
sessions oldest-first, so each day's event layer sees the previous day as its prior.

Writes ``market_profile_sessions`` only — never ``analysis_results`` / ``current_*``.

    python -m app.analysis.mp_backfill --days 14 --dry-run
    python -m app.analysis.mp_backfill --start 2026-11-26 --end 2026-12-04
    python -m app.analysis.mp_backfill --days 14 --rebuild   # also recompute existing days
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentType, Timeframe
from analytical_core.market_profile import MarketProfileConfig
from app.analysis.mp_sessions import build_and_store_session
from app.config import get_settings
from app.db import models as m
from app.db.repositories.market_profile import SaMarketProfileRepository
from app.ingestion.session import nse_session_window

IST = ZoneInfo("Asia/Kolkata")


@dataclass(slots=True)
class InstrumentCatchUp:
    contract_key: str
    built: list[date] = field(default_factory=list)
    skipped: dict[date, str] = field(default_factory=dict)


def _dates(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def catch_up(
    db: Session,
    *,
    start: date,
    end: date,
    rebuild: bool = False,
    dry_run: bool = False,
    contract_keys: list[str] | None = None,
    now: datetime | None = None,
    cfg: MarketProfileConfig | None = None,
    provider: str | None = None,
) -> list[InstrumentCatchUp]:
    if start > end:
        raise ValueError(f"start {start} is after end {end}")
    now = now or datetime.now(tz=UTC)
    provider = provider or get_settings().active_provider
    if cfg is None:
        from app.settings_store import load_app_settings

        cfg = MarketProfileConfig.from_app_settings(load_app_settings(db))
    repo = SaMarketProfileRepository(db)

    q = select(m.Instrument).where(
        m.Instrument.is_active,
        m.Instrument.is_tracked,
        m.Instrument.instrument_type.in_([InstrumentType.INDEX, InstrumentType.FUTURE]),
    )
    if contract_keys:
        q = q.where(m.Instrument.contract_key.in_(contract_keys))
    report: list[InstrumentCatchUp] = []
    for inst in db.execute(q.order_by(m.Instrument.contract_key)).scalars():
        rep = InstrumentCatchUp(inst.contract_key)
        report.append(rep)
        for sdate in _dates(start, end):
            if not rebuild and repo.get_cache(inst.id, sdate, "TPO") is not None:
                continue
            w = nse_session_window(sdate)
            if w.close_utc > now:
                rep.skipped[sdate] = "session not finished"
                continue
            bars = (
                db.execute(
                    select(m.OhlcvBar)
                    .where(
                        m.OhlcvBar.instrument_id == inst.id,
                        m.OhlcvBar.timeframe == Timeframe.M5,
                        m.OhlcvBar.provider == provider,
                        m.OhlcvBar.ts >= w.open_utc,
                        m.OhlcvBar.ts <= w.close_utc,
                    )
                    .order_by(m.OhlcvBar.ts)
                )
                .scalars()
                .all()
            )
            if len(bars) < cfg.min_periods_for_result:
                rep.skipped[sdate] = f"{len(bars)} M5 bars"
                continue
            if dry_run:
                rep.built.append(sdate)
                continue
            build = build_and_store_session(
                repo,
                instrument_id=inst.id,
                contract_key=inst.contract_key,
                instrument_type=inst.instrument_type,
                has_volume=inst.has_volume,
                session_date=sdate,
                window=w,
                bars=bars,
                cfg=cfg,
                now=now,
            )
            if build.ok:
                db.flush()  # the next day's prior-session lookup must see this one
                rep.built.append(sdate)
            else:
                rep.skipped[sdate] = build.out.reason or "insufficient"
    if not dry_run:
        db.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m app.analysis.mp_backfill",
        description="Build missing Market Profile sessions for past trading days.",
    )
    ap.add_argument("--start", type=date.fromisoformat, help="first IST date (YYYY-MM-DD)")
    ap.add_argument("--end", type=date.fromisoformat, help="last IST date (default: today)")
    ap.add_argument("--days", type=int, default=14, help="lookback when --start is omitted")
    ap.add_argument("--instrument", action="append", dest="keys", help="contract_key (repeat)")
    ap.add_argument("--rebuild", action="store_true", help="recompute days that already exist")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args(argv)

    from app.db.session import get_sessionmaker

    end = args.end or datetime.now(tz=IST).date()
    start = args.start or end - timedelta(days=args.days)
    with get_sessionmaker(get_settings())() as db:
        report = catch_up(
            db,
            start=start,
            end=end,
            rebuild=args.rebuild,
            dry_run=args.dry_run,
            contract_keys=args.keys,
        )
    verb = "would build" if args.dry_run else "built"
    total = 0
    for r in report:
        total += len(r.built)
        days = " ".join(f"{d:%m-%d}" for d in r.built) or "-"
        print(f"{r.contract_key}: {verb} {len(r.built)} [{days}]")
        for d, why in r.skipped.items():
            print(f"    {d} skipped: {why}")
    print(f"{verb} {total} session(s), {start} → {end}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
