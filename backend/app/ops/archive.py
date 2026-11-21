"""Archive + prune stale OPTION history — ``ohlcv_bars`` / ``open_interest``
rows for expired, no-longer-``is_tracked`` option contracts.

Owner 2026-09-28 — "Option chain need to move one by one near expiry old
expiry data no need to show if its much more data data need to move
historical data", then explicitly picked "archive to a separate table/DB,
then delete from the live tables" when asked how (see the Option chain
expiry-picker fix in ``app/api/services.py::option_expiries_for_display`` —
that half hid old expiries from the UI; this is the other half, actually
shrinking the live tables). A live check on 2026-09-28 found 874 untracked
option instruments already carrying 3M+ ``ohlcv_bars`` rows and 3M+
``open_interest`` rows, dwarfing the 372 still-tracked ones.

Moves rows (never deletes data outright) for OPTION instruments that are
both ``is_tracked = false`` **and** expired more than
``option_archive_min_days_expired`` days ago (default 7 — a small grace
period so a contract that only just rolled off tracking, e.g. mid-session
per the 2026-09-17 SENSEX fix, isn't archived before anyone could have
wanted one more look at it) into ``ohlcv_bars_archive`` /
``open_interest_archive`` (migration 0008), then deletes the live copies.
Batched by instrument id (``option_archive_batch_instruments`` per
transaction, default 25) so one run never holds one giant lock across
millions of rows. Idempotent: the archive tables share the exact same
identity constraint as their live counterparts and the insert is
``ON CONFLICT DO NOTHING``, so re-running (e.g. after an interrupted run)
never double-archives and safely re-deletes whatever is still live.

Run by hand: ``python -m app.ops.archive`` (``--dry-run`` reports counts
without writing anything, ``--yes`` skips the interactive confirmation).
**Not wired into the worker's scheduler** — this only clears/prevents
re-accumulation of the *existing* backlog on request; making it run
automatically (like ``analytical-db-backup``/``analytical-universe-roll``)
is a separate decision the owner would need to make explicitly, since it
would mean the live tables lose option history at a certain age from then
on as a matter of ongoing behaviour, not a one-off cleanup.

Per the ``never-bare-alembic`` house rule: this module is safe to import and
its functions are safe to call, but a write against the shared
``127.0.0.1:5432`` Postgres instance (any real archive/delete run, and the
``alembic upgrade`` for migration 0008 before it) is the owner's to execute
themselves, same as any other manual command that mutates the live DB.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentType
from app.config import Settings, get_settings
from app.db import models as m

_COUNT_BARS = text("select count(*) from ohlcv_bars where instrument_id in :ids").bindparams(
    bindparam("ids", expanding=True)
)
_COUNT_OI = text("select count(*) from open_interest where instrument_id in :ids").bindparams(
    bindparam("ids", expanding=True)
)

_ARCHIVE_BARS = text(
    """
    insert into ohlcv_bars_archive
        (instrument_id, timeframe, ts, open, high, low, close, volume, provider,
         is_final, ingested_at)
    select instrument_id, timeframe, ts, open, high, low, close, volume, provider,
           is_final, ingested_at
    from ohlcv_bars
    where instrument_id in :ids
    on conflict (instrument_id, timeframe, ts, provider) do nothing
    """
).bindparams(bindparam("ids", expanding=True))
_DELETE_BARS = text("delete from ohlcv_bars where instrument_id in :ids").bindparams(
    bindparam("ids", expanding=True)
)
_ARCHIVE_OI = text(
    """
    insert into open_interest_archive
        (instrument_id, timeframe, ts, oi, provider_oi_change, provider, is_final)
    select instrument_id, timeframe, ts, oi, provider_oi_change, provider, is_final
    from open_interest
    where instrument_id in :ids
    on conflict (instrument_id, timeframe, ts, provider) do nothing
    """
).bindparams(bindparam("ids", expanding=True))
_DELETE_OI = text("delete from open_interest where instrument_id in :ids").bindparams(
    bindparam("ids", expanding=True)
)


def find_archivable_instrument_ids(
    db: Session, *, min_days_expired: int, reference_date: date | None = None
) -> list[int]:
    """OPTION instruments that are untracked and expired more than
    ``min_days_expired`` days before ``reference_date`` (default: today,
    UTC)."""
    ref = reference_date or datetime.now(tz=UTC).date()
    cutoff = ref - timedelta(days=min_days_expired)
    stmt = select(m.Instrument.id).where(
        m.Instrument.instrument_type == InstrumentType.OPTION,
        m.Instrument.is_tracked.is_(False),
        m.Instrument.expiry_date.is_not(None),
        m.Instrument.expiry_date < cutoff,
    )
    return list(db.execute(stmt).scalars())


def archive_option_history(
    db: Session,
    *,
    min_days_expired: int = 7,
    batch_size: int = 25,
    reference_date: date | None = None,
    dry_run: bool = False,
) -> dict:
    """Archive-then-delete the OHLCV/OI history of every eligible instrument
    (see module docstring). Commits once per batch. In ``dry_run`` mode,
    reports what *would* move without writing anything."""
    ids = find_archivable_instrument_ids(
        db, min_days_expired=min_days_expired, reference_date=reference_date
    )
    summary = {
        "instruments_considered": len(ids),
        "instruments_archived": 0,
        "bars_archived": 0,
        "oi_archived": 0,
        "dry_run": dry_run,
    }
    if not ids:
        return summary

    if dry_run:
        summary["bars_archived"] = int(db.execute(_COUNT_BARS, {"ids": ids}).scalar_one())
        summary["oi_archived"] = int(db.execute(_COUNT_OI, {"ids": ids}).scalar_one())
        summary["instruments_archived"] = len(ids)
        return summary

    for i in range(0, len(ids), batch_size):
        chunk = ids[i : i + batch_size]
        db.execute(_ARCHIVE_BARS, {"ids": chunk})
        n_bars = db.execute(_DELETE_BARS, {"ids": chunk}).rowcount
        db.execute(_ARCHIVE_OI, {"ids": chunk})
        n_oi = db.execute(_DELETE_OI, {"ids": chunk}).rowcount
        db.commit()
        summary["bars_archived"] += n_bars
        summary["oi_archived"] += n_oi
        summary["instruments_archived"] += len(chunk)
    return summary


def _count_still_live(db: Session) -> tuple[int, int]:
    """(untracked option instruments, tracked option instruments) — for the
    CLI's before/after report."""
    untracked = db.execute(
        select(func.count())
        .select_from(m.Instrument)
        .where(
            m.Instrument.instrument_type == InstrumentType.OPTION,
            m.Instrument.is_tracked.is_(False),
        )
    ).scalar_one()
    tracked = db.execute(
        select(func.count())
        .select_from(m.Instrument)
        .where(
            m.Instrument.instrument_type == InstrumentType.OPTION, m.Instrument.is_tracked.is_(True)
        )
    ).scalar_one()
    return int(untracked), int(tracked)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="analytical-option-archive")
    parser.add_argument(
        "--min-days-expired",
        type=int,
        default=None,
        help="grace period after an expiry rolls off tracking before its history is "
        "archived (default: option_archive_min_days_expired setting, 7)",
    )
    parser.add_argument("--batch-size", type=int, default=None, help="instruments per transaction")
    parser.add_argument(
        "--dry-run", action="store_true", help="report what would be archived; write nothing"
    )
    parser.add_argument(
        "--yes", action="store_true", help="skip the interactive confirmation prompt"
    )
    args = parser.parse_args(argv)

    settings: Settings = get_settings()
    min_days = (
        args.min_days_expired
        if args.min_days_expired is not None
        else settings.option_archive_min_days_expired
    )
    batch_size = (
        args.batch_size
        if args.batch_size is not None
        else settings.option_archive_batch_instruments
    )

    from app.db.session import session_scope

    with session_scope(settings) as db:
        before_untracked, before_tracked = _count_still_live(db)
        # always preview first — cheap (a couple of COUNT(*) queries), and lets the
        # --yes gate below decide *before* any row is moved or deleted, never after
        preview = archive_option_history(
            db, min_days_expired=min_days, batch_size=batch_size, dry_run=True
        )
        if args.dry_run:
            summary = preview
        elif preview["instruments_considered"] == 0:
            summary = preview  # nothing to do either way
        elif not args.yes:
            sys.stdout.write(
                f"About to archive-then-delete {preview['instruments_considered']} instruments' "
                f"history — {preview['bars_archived']:,} bar rows / "
                f"{preview['oi_archived']:,} OI rows. Nothing has been written. "
                f"Re-run with --yes to actually proceed.\n"
            )
            return 0
        else:
            summary = archive_option_history(
                db, min_days_expired=min_days, batch_size=batch_size, dry_run=False
            )

    sys.stdout.write(
        f"{'[dry-run] ' if args.dry_run else ''}"
        f"instruments considered: {summary['instruments_considered']}, "
        f"archived: {summary['instruments_archived']}, "
        f"bars moved: {summary['bars_archived']:,}, "
        f"OI rows moved: {summary['oi_archived']:,}\n"
        f"option instruments now live — untracked: {before_untracked}, tracked: {before_tracked}\n"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
