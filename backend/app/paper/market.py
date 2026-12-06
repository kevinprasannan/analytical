"""Resolve a paper symbol to instrument info + a live price (DB / provider IO).

Symbols: options / futures use the tracked instrument's ``contract_key`` (e.g.
``NIFTY-OPT-2026-12-09-25800-CE``, ``NIFTY-FUT-2026-12``); stocks use the NSE trading symbol
(``IRCTC``), resolved to an Upstox ``NSE_EQ|<ISIN>`` key from the local instrument master.
Prices come from the active provider's LTP; for options / futures the latest stored M1 close
is the fallback when the live call fails.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentType, Timeframe
from app.config import get_settings
from app.db import models as m
from app.paper.model import InstrumentInfo, Product

PriceFn = Callable[[Sequence[str]], Mapping[str, Decimal]]


class PaperInstrumentError(ValueError):
    """Unknown / unsupported symbol for the requested product."""


@dataclass(frozen=True, slots=True)
class ResolvedInstrument:
    info: InstrumentInfo
    provider_symbol: str | None
    instrument_id: int | None = None
    underlying_provider_symbol: str | None = None


# ------------------------------------------------------------------ equity master
_EQ_CACHE: dict[str, tuple[float, dict[str, str]]] = {}


def _equity_keys() -> dict[str, str]:
    """trading_symbol -> NSE_EQ instrument key, from the local Upstox NSE master."""
    path = Path(get_settings().upstox_master_dir) / "NSE.json.gz"
    if not path.exists():
        return {}
    mt = path.stat().st_mtime
    hit = _EQ_CACHE.get(str(path))
    if hit and hit[0] == mt:
        return hit[1]
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        rows = json.load(fh)
    keys = {
        str(r["trading_symbol"]).upper(): str(r["instrument_key"])
        for r in rows
        if r.get("segment") == "NSE_EQ" and r.get("instrument_type") == "EQ"
    }
    _EQ_CACHE[str(path)] = (mt, keys)
    return keys


# ------------------------------------------------------------------ resolution
def _provider_symbol(db: Session, instrument_id: int) -> str | None:
    from app.api.services import provider_map_for

    active = get_settings().active_provider
    maps = [x for x in provider_map_for(db, instrument_id) if x.provider == active and x.is_active]
    return maps[0].provider_symbol if maps else None


def _expiry_rank(db: Session, inst: m.Instrument, today: date) -> int | None:
    if inst.expiry_date is None or inst.underlying_id is None:
        return None
    expiries = sorted(
        set(
            db.execute(
                select(m.Instrument.expiry_date).where(
                    m.Instrument.underlying_id == inst.underlying_id,
                    m.Instrument.instrument_type == inst.instrument_type,
                    m.Instrument.is_tracked.is_(True),
                    m.Instrument.expiry_date >= today,
                )
            ).scalars()
        )
    )
    return expiries.index(inst.expiry_date) + 1 if inst.expiry_date in expiries else None


def _strike_step(db: Session, inst: m.Instrument) -> Decimal | None:
    strikes = sorted(
        set(
            db.execute(
                select(m.Instrument.strike_price).where(
                    m.Instrument.underlying_id == inst.underlying_id,
                    m.Instrument.instrument_type == InstrumentType.OPTION,
                    m.Instrument.expiry_date == inst.expiry_date,
                    m.Instrument.strike_price.is_not(None),
                )
            ).scalars()
        )
    )
    diffs = [b - a for a, b in zip(strikes, strikes[1:], strict=False) if b > a]
    return min(diffs) if diffs else None


def resolve(
    db: Session,
    symbol: str,
    product: Product,
    *,
    today: date,
    price_fn: PriceFn | None = None,
) -> ResolvedInstrument:
    """Instrument info for the rules. For an option, ``strikes_from_atm`` uses the underlying's
    live price (``price_fn``) when given, else its latest stored M1 close."""
    if product.is_equity:
        sym = symbol.strip().upper()
        key = _equity_keys().get(sym)
        if key is None:
            raise PaperInstrumentError(f"unknown NSE stock symbol {sym!r}")
        return ResolvedInstrument(InstrumentInfo(sym, product), key)

    inst = db.execute(
        select(m.Instrument).where(m.Instrument.contract_key == symbol.strip())
    ).scalar_one_or_none()
    want = InstrumentType.OPTION if product is Product.OPTION else InstrumentType.FUTURE
    if inst is None or inst.instrument_type is not want:
        raise PaperInstrumentError(f"{symbol!r} is not a known {want.value} contract")
    if inst.expiry_date is not None and inst.expiry_date < today:
        raise PaperInstrumentError(f"{symbol} expired on {inst.expiry_date}")
    psym = _provider_symbol(db, inst.id)
    rank = _expiry_rank(db, inst, today)
    strikes_from_atm: int | None = None
    und_psym: str | None = None
    if want is InstrumentType.OPTION and inst.underlying_id is not None:
        und_psym = _provider_symbol(db, inst.underlying_id)
        spot = None
        if price_fn is not None and und_psym:
            spot = price_fn([und_psym]).get(und_psym)
        if spot is None:
            spot = latest_close(db, inst.underlying_id)
        step = _strike_step(db, inst)
        if spot is not None and step and inst.strike_price is not None:
            atm = (spot / step).quantize(Decimal("1")) * step
            strikes_from_atm = int(abs(inst.strike_price - atm) / step)
    info = InstrumentInfo(
        symbol=inst.contract_key,
        product=product,
        lot_size=inst.lot_size or 1,
        option_type=inst.option_type.value if inst.option_type else None,
        strike=inst.strike_price,
        expiry=inst.expiry_date,
        expiry_rank=rank,
        strikes_from_atm=strikes_from_atm,
    )
    return ResolvedInstrument(info, psym, inst.id, und_psym)


# ------------------------------------------------------------------ prices
def latest_close(db: Session, instrument_id: int) -> Decimal | None:
    return db.execute(
        select(m.OhlcvBar.close)
        .where(m.OhlcvBar.instrument_id == instrument_id, m.OhlcvBar.timeframe == Timeframe.M1)
        .order_by(m.OhlcvBar.ts.desc())
        .limit(1)
    ).scalar_one_or_none()


def live_prices(provider_symbols: Sequence[str]) -> dict[str, Decimal]:
    """LTP from the active provider; ``{}`` for anything it does not return."""
    syms = sorted({s for s in provider_symbols if s})
    if not syms:
        return {}
    from app.providers.factory import build_live_provider

    provider, close = build_live_provider(get_settings())
    try:
        return {k: q.last_price for k, q in provider.fetch_ltp(syms).items()}
    finally:
        close()
