"""``app.analysis.mp_sessions`` — the session builder shared by the cycle and the
Market Profile catch-up command (no DB; in-memory repository)."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from analytical_core.enums import InstrumentType
from analytical_core.market_profile import MarketProfileConfig
from app.analysis.mp_backfill import _dates
from app.analysis.mp_sessions import build_and_store_session, effective_hash
from app.db.repositories.market_profile import MemoryMarketProfileRepository
from app.ingestion.session import nse_session_window
from app.providers.base import OHLCVBar

NOW = datetime(2026, 12, 6, 6, 0, tzinfo=UTC)


def _session_bars(d: date, base: float, n: int = 75) -> list[OHLCVBar]:
    w = nse_session_window(d)
    out = []
    for i in range(n):
        mid = base + 40 * math.sin(i / 9)
        out.append(
            OHLCVBar(
                ts=w.open_utc + timedelta(minutes=5 * i),
                open=Decimal(str(round(mid - 2, 2))),
                high=Decimal(str(round(mid + 6, 2))),
                low=Decimal(str(round(mid - 6, 2))),
                close=Decimal(str(round(mid + 2, 2))),
                volume=1000 + i,
                is_final=True,
                source="test",
            )
        )
    return out


def _build(repo, d: date, base: float, n: int = 75):
    return build_and_store_session(
        repo,
        instrument_id=7,
        contract_key="NIFTY-FUT-2026-12",
        instrument_type=InstrumentType.FUTURE,
        has_volume=True,
        session_date=d,
        window=nse_session_window(d),
        bars=_session_bars(d, base, n),
        cfg=MarketProfileConfig(),
        now=NOW,
    )


def test_builds_tpo_and_volume_rows_with_provenance():
    repo = MemoryMarketProfileRepository()
    b = _build(repo, date(2026, 12, 3), 26000)
    assert b.ok and set(b.profile_types) == {"TPO", "VOLUME"}
    tpo = repo._store[(7, date(2026, 12, 3), "TPO")]
    assert tpo.is_session_complete and tpo.poc is not None
    assert tpo.params_hash == effective_hash(MarketProfileConfig())
    assert tpo.events is not None and repo._store[(7, date(2026, 12, 3), "VOLUME")].events is None
    assert tpo.source_max_ts == b.source_max_ts


def test_oldest_first_gives_each_day_the_previous_day_as_prior():
    repo = MemoryMarketProfileRepository()
    _build(repo, date(2026, 12, 3), 26000)
    _build(repo, date(2026, 12, 4), 26100)
    prior = repo.get_prior_session(7, date(2026, 12, 4), "TPO")
    assert prior.session_date == date(2026, 12, 3)


def test_too_few_bars_writes_nothing():
    repo = MemoryMarketProfileRepository()
    b = _build(repo, date(2026, 12, 3), 26000, n=1)
    assert not b.ok and repo._store == {}


def test_catch_up_dates_skip_weekends():
    got = list(_dates(date(2026, 12, 4), date(2026, 12, 8)))
    assert got == [date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 8)]
