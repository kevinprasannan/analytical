"""Build + persist one session's ``market_profile_sessions`` rows (docs/05 §10, docs/14).

Shared by the cycle (:meth:`AnalysisService._run_market_profile`, today's session) and the
catch-up command (:mod:`app.analysis.mp_backfill`, past sessions the cycle never saw —
the worker only profiles *today*, so a day it missed would otherwise stay empty forever).
Writes session rows only; ``analysis_results`` / ``current_*`` stay the cycle's business.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from analytical_core.enums import InstrumentType, Timeframe
from analytical_core.market_profile import (
    MarketProfileConfig,
    PriorProfile,
    event_result_to_dict,
    market_profile,
    run_event_engine,
)
from analytical_core.market_profile.events import MP_EVENTS_VERSION
from analytical_core.params import params_hash
from analytical_core.series import OHLCVSeries
from analytical_core.versioning import ALGO_VERSION
from app.db.repositories.protocols import MarketProfileSessionWrite
from app.ingestion.session import SessionWindow


def effective_hash(cfg: MarketProfileConfig) -> str:
    """Event-layer version folded in so an ``MP_EVENTS_VERSION`` bump forces recompute."""
    return params_hash({"mp": cfg.hashable(), "mp_events_v": MP_EVENTS_VERSION})


def ohlcv_series(bars: Sequence[Any], timeframe: Timeframe) -> OHLCVSeries:
    return OHLCVSeries(
        timeframe=timeframe,
        ts=tuple(b.ts.astimezone(UTC) for b in bars),
        open=tuple(float(b.open) for b in bars),
        high=tuple(float(b.high) for b in bars),
        low=tuple(float(b.low) for b in bars),
        close=tuple(float(b.close) for b in bars),
        volume=tuple(int(b.volume) for b in bars),
        is_final=tuple(bool(b.is_final) for b in bars),
        expected_grid_len=len(bars),
    )


@dataclass(slots=True)
class SessionBuild:
    out: Any  # analytical_core.market_profile output (``status``, ``profiles``, ``params``)
    source_max_ts: datetime
    profile_types: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.out.status == "OK"


def build_and_store_session(
    repo,
    *,
    instrument_id: int,
    contract_key: str,
    instrument_type: InstrumentType,
    has_volume: bool,
    session_date: date,
    window: SessionWindow,
    bars: Sequence[Any],
    cfg: MarketProfileConfig,
    now: datetime,
) -> SessionBuild:
    """Profile ``bars`` (M5, inside ``window``) and upsert one row per profile type.

    Nothing is written when the profile is not ``OK``. ``bars`` must be non-empty.
    """
    eff_hash = effective_hash(cfg)
    series = ohlcv_series(bars, Timeframe.M5)
    common = dict(
        config=cfg,
        session_open=window.open_utc,
        session_close=window.close_utc,
        session_date=session_date,
        instrument_type=instrument_type,
        has_volume=has_volume,
        price_ref=float(bars[0].open),
        underlying_symbol=contract_key.split("-")[0],
        now=now,
    )
    out = market_profile(series, **common)
    build = SessionBuild(out=out, source_max_ts=max(b.ts for b in bars).astimezone(UTC))
    if out.status != "OK":
        return build

    # -- event layer (docs/14) — never breaks the caller --------------------------
    pr = repo.get_prior_session(instrument_id, session_date, "TPO")
    prior = (
        PriorProfile(
            session_date=str(pr.session_date),
            poc=pr.poc,
            vah=pr.vah,
            val=pr.val,
            high=pr.session_high,
            low=pr.session_low,
            close=pr.close,
        )
        if pr is not None
        else PriorProfile(str(session_date), None, None, None, None, None, None)
    )
    try:
        events_blob: dict | None = event_result_to_dict(
            run_event_engine(series, prior=prior, atr=None, **common)
        )
    except Exception as exc:  # noqa: BLE001 - isolate the event layer
        events_blob = {
            "version": MP_EVENTS_VERSION,
            "status": "ERROR",
            "reason": str(exc)[:200],
            "events": [],
            "tensions": [],
            "day_type": None,
            "facts": None,
        }

    for ptype, p in out.profiles.items():
        repo.upsert_session(
            MarketProfileSessionWrite(
                instrument_id=instrument_id,
                session_date=session_date,
                profile_type=ptype,
                bin_size=p.bin_size,
                poc=p.poc,
                vah=p.vah,
                val=p.val,
                ib_high=p.ib_high,
                ib_low=p.ib_low,
                session_high=p.session_high,
                session_low=p.session_low,
                profile_shape=p.profile_shape,
                is_session_complete=p.is_session_complete,
                close=p.close,
                bins={"bins": p.bins},
                events=events_blob if ptype == "TPO" else None,
                mp_events_version=MP_EVENTS_VERSION if ptype == "TPO" else None,
                source_max_ts=build.source_max_ts,
                algo_version=ALGO_VERSION,
                params_hash=eff_hash,
            )
        )
        build.profile_types.append(ptype)
    return build
