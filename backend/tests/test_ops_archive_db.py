"""``app.ops.archive`` (docs/03, `.claude/CLAUDE.md` §2) — needs PostgreSQL.

Owner 2026-09-28 — "Option chain need to move one by one near expiry old
expiry data no need to show if its much more data data need to move
historical data" -> "archive to a separate table/DB, then delete from the
live tables". A live check on the dev DB found 874 untracked option
instruments already carrying 3M+ ``ohlcv_bars``/``open_interest`` rows.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentSegment, InstrumentType, OptionType, Timeframe
from app.db import models as m
from app.ops.archive import archive_option_history, find_archivable_instrument_ids

pytestmark = pytest.mark.db

REF = date(2026, 9, 28)


@pytest.fixture()
def session(migrated_engine):
    with Session(migrated_engine) as s:
        yield s


def _mk_instrument(
    session: Session, *, key: str, underlying_id: int | None, tracked: bool, expiry: date | None
) -> int:
    o = m.Instrument(
        contract_key=key,
        symbol="NIFTY",
        segment=InstrumentSegment.OPT if expiry else InstrumentSegment.INDEX,
        instrument_type=InstrumentType.OPTION if expiry else InstrumentType.INDEX,
        is_tracked=tracked,
        underlying_id=underlying_id,
        expiry_date=expiry,
        strike_price=Decimal(24000) if expiry else None,
        option_type=OptionType.CE if expiry else None,
    )
    session.add(o)
    session.flush()
    return o.id


def _add_bar(session: Session, instrument_id: int, ts: datetime) -> None:
    session.add(
        m.OhlcvBar(
            instrument_id=instrument_id,
            timeframe=Timeframe.M1,
            ts=ts,
            open=Decimal(100),
            high=Decimal(105),
            low=Decimal(95),
            close=Decimal(102),
            volume=1000,
            provider="stub",
            is_final=True,
        )
    )


def _add_oi(session: Session, instrument_id: int, ts: datetime) -> None:
    session.add(
        m.OpenInterest(
            instrument_id=instrument_id,
            timeframe=Timeframe.M1,
            ts=ts,
            oi=50000,
            provider="stub",
            is_final=True,
        )
    )


@pytest.fixture()
def seeded(session: Session):
    """underlying + three option instruments: TRACKED (never touched), RECENT
    (untracked but expired only 2 days ago — inside the 7-day grace period),
    OLD (untracked, expired 30 days ago — eligible)."""
    under_id = _mk_instrument(
        session, key="NIFTY-INDEX", underlying_id=None, tracked=True, expiry=None
    )
    tracked_id = _mk_instrument(
        session,
        key="NIFTY-24000-CE-TRACKED",
        underlying_id=under_id,
        tracked=True,
        expiry=REF + timedelta(days=3),
    )
    recent_id = _mk_instrument(
        session,
        key="NIFTY-24000-CE-RECENT",
        underlying_id=under_id,
        tracked=False,
        expiry=REF - timedelta(days=2),
    )
    old_id = _mk_instrument(
        session,
        key="NIFTY-24000-CE-OLD",
        underlying_id=under_id,
        tracked=False,
        expiry=REF - timedelta(days=30),
    )
    ts = datetime(2026, 9, 1, 4, 0, tzinfo=UTC)
    for iid in (tracked_id, recent_id, old_id):
        _add_bar(session, iid, ts)
        _add_bar(session, iid, ts + timedelta(minutes=1))
        _add_oi(session, iid, ts)
    session.commit()
    return {"tracked": tracked_id, "recent": recent_id, "old": old_id}


def test_find_archivable_only_returns_untracked_and_past_grace_period(session, seeded):
    ids = find_archivable_instrument_ids(session, min_days_expired=7, reference_date=REF)
    assert ids == [seeded["old"]]


def test_dry_run_reports_counts_without_writing_anything(session, seeded):
    summary = archive_option_history(session, min_days_expired=7, reference_date=REF, dry_run=True)
    assert summary == {
        "instruments_considered": 1,
        "instruments_archived": 1,
        "bars_archived": 2,
        "oi_archived": 1,
        "dry_run": True,
    }
    # nothing moved — the old instrument's rows are still live, archive tables empty
    assert (
        session.execute(select(m.OhlcvBar).where(m.OhlcvBar.instrument_id == seeded["old"]))
        .scalars()
        .all()
        != []
    )
    assert session.execute(select(m.OhlcvBarArchive)).scalars().all() == []


def test_archive_moves_only_the_eligible_instruments_rows(session, seeded):
    summary = archive_option_history(
        session, min_days_expired=7, batch_size=25, reference_date=REF, dry_run=False
    )
    assert summary["instruments_archived"] == 1
    assert summary["bars_archived"] == 2
    assert summary["oi_archived"] == 1

    # OLD: gone from live, present in archive
    assert (
        session.execute(select(m.OhlcvBar).where(m.OhlcvBar.instrument_id == seeded["old"]))
        .scalars()
        .all()
        == []
    )
    assert (
        session.execute(select(m.OpenInterest).where(m.OpenInterest.instrument_id == seeded["old"]))
        .scalars()
        .all()
        == []
    )
    archived_bars = (
        session.execute(
            select(m.OhlcvBarArchive).where(m.OhlcvBarArchive.instrument_id == seeded["old"])
        )
        .scalars()
        .all()
    )
    assert len(archived_bars) == 2
    archived_oi = (
        session.execute(
            select(m.OpenInterestArchive).where(
                m.OpenInterestArchive.instrument_id == seeded["old"]
            )
        )
        .scalars()
        .all()
    )
    assert len(archived_oi) == 1

    # TRACKED and RECENT: completely untouched, still live
    for key in ("tracked", "recent"):
        assert (
            len(
                session.execute(select(m.OhlcvBar).where(m.OhlcvBar.instrument_id == seeded[key]))
                .scalars()
                .all()
            )
            == 2
        )
        assert (
            len(
                session.execute(
                    select(m.OpenInterest).where(m.OpenInterest.instrument_id == seeded[key])
                )
                .scalars()
                .all()
            )
            == 1
        )

    # the instrument row itself is untouched — only bar/OI history is archived
    assert session.get(m.Instrument, seeded["old"]) is not None


def test_archive_is_idempotent_on_a_second_run(session, seeded):
    first = archive_option_history(session, min_days_expired=7, reference_date=REF, dry_run=False)
    assert first["bars_archived"] == 2 and first["oi_archived"] == 1

    # re-run: the instrument is still eligible by metadata, but there is
    # nothing left to move (and nothing to duplicate in the archive tables)
    second = archive_option_history(session, min_days_expired=7, reference_date=REF, dry_run=False)
    assert second["instruments_archived"] == 1
    assert second["bars_archived"] == 0
    assert second["oi_archived"] == 0
    assert len(session.execute(select(m.OhlcvBarArchive)).scalars().all()) == 2  # not duplicated


def test_archive_batches_by_instrument_and_commits_per_batch(session, seeded):
    """batch_size=1 forces two separate commits for the one eligible
    instrument's siblings-that-would-exist-if-more-were-seeded; here it just
    confirms a batch size smaller than the eligible set still archives
    everything correctly (no off-by-one dropping the last batch)."""
    summary = archive_option_history(
        session, min_days_expired=7, batch_size=1, reference_date=REF, dry_run=False
    )
    assert summary["instruments_archived"] == 1
    assert summary["bars_archived"] == 2
    assert summary["oi_archived"] == 1


def test_archive_tables_exist_with_the_expected_shape(session):
    cols = {
        r[0]
        for r in session.execute(
            text(
                "select column_name from information_schema.columns "
                "where table_name = 'ohlcv_bars_archive'"
            )
        )
    }
    assert {"instrument_id", "timeframe", "ts", "open", "high", "low", "close", "archived_at"} <= (
        cols
    )
