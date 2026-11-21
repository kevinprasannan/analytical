"""Load / remove the gold reference series (docs/DEVELOPMENT.md, docs/07 §4.28).

    python -m app.gold.loader load [--csv-dir data/gold]     # idempotent upsert
    python -m app.gold.loader remove                         # delete these instruments + their bars

Additive and reversible: **no schema change** — the series are ``INDEX``-type instruments with
``is_tracked = false`` and ``is_active = false`` (so the worker, ``--all-active`` backfills and the
board never touch them) and one D1 bar per date under a single ``provider`` each. Writes only the
five ``contract_key`` values in :data:`app.gold.series.SERIES`. Run it against the database you mean
to change (``ANALYTICAL_DATABASE_URL``), from ``backend/``.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from analytical_core.enums import InstrumentSegment, InstrumentType, Timeframe
from app.config import get_settings
from app.db import models as m
from app.db.session import get_sessionmaker
from app.gold.series import IST, SERIES, GoldSeries, read_series

BATCH = 2000


def _upsert_instrument(session: Session, spec: GoldSeries) -> int:
    inst = session.scalar(select(m.Instrument).where(m.Instrument.contract_key == spec.key))
    if inst is None:
        inst = m.Instrument(
            contract_key=spec.key,
            symbol=spec.symbol,
            display_name=spec.label,
            exchange=spec.exchange,
            segment=InstrumentSegment.INDEX,
            instrument_type=InstrumentType.INDEX,
            currency=spec.currency,
            is_active=False,
            is_tracked=False,
            has_volume=spec.has_volume,
            has_intraday_oi=False,
        )
        session.add(inst)
        session.flush()
    else:  # keep it a reference series even if someone toggled it in the manager
        inst.display_name, inst.currency, inst.exchange = spec.label, spec.currency, spec.exchange
        inst.has_volume = spec.has_volume
    return inst.id


def load(session: Session, csv_dir: Path, *, before: date | None = None) -> dict[str, int]:
    """Upsert every series. Days on/after ``before`` (default: today, IST) are skipped — a value
    still forming must not be stored as final. Returns rows written per contract_key."""
    before = before or datetime.now(IST).date()
    written: dict[str, int] = {}
    for spec in SERIES:
        bars = [b for b in read_series(csv_dir, spec) if b.d < before]
        iid = _upsert_instrument(session, spec)
        for i in range(0, len(bars), BATCH):
            rows = [
                {
                    "instrument_id": iid,
                    "timeframe": Timeframe.D1,
                    "ts": b.ts,
                    "open": Decimal(repr(b.open)),
                    "high": Decimal(repr(b.high)),
                    "low": Decimal(repr(b.low)),
                    "close": Decimal(repr(b.close)),
                    "volume": b.volume,
                    "provider": spec.provider,
                    "is_final": True,
                }
                for b in bars[i : i + BATCH]
            ]
            stmt = pg_insert(m.OhlcvBar).values(rows)
            stmt = stmt.on_conflict_do_update(
                constraint="bar_identity",
                set_={
                    c: getattr(stmt.excluded, c)
                    for c in ("open", "high", "low", "close", "volume", "is_final")
                },
            )
            session.execute(stmt)
        # replace semantics: a print removed from the CSV (a cleaned bad value, a dropped weekend
        # row) must not linger in the DB
        keep = {b.ts for b in bars}
        stored = session.scalars(
            select(m.OhlcvBar.ts).where(
                m.OhlcvBar.instrument_id == iid, m.OhlcvBar.timeframe == Timeframe.D1
            )
        ).all()
        stale = [t for t in stored if t not in keep]
        for i in range(0, len(stale), BATCH):
            session.execute(
                delete(m.OhlcvBar).where(
                    m.OhlcvBar.instrument_id == iid,
                    m.OhlcvBar.timeframe == Timeframe.D1,
                    m.OhlcvBar.ts.in_(stale[i : i + BATCH]),
                )
            )
        written[spec.key] = len(bars)
    session.commit()
    return written


def remove(session: Session) -> dict[str, int]:
    """Delete the gold instruments and their bars — nothing else."""
    removed: dict[str, int] = {}
    for spec in SERIES:
        iid = session.scalar(select(m.Instrument.id).where(m.Instrument.contract_key == spec.key))
        if iid is None:
            continue
        res = session.execute(delete(m.OhlcvBar).where(m.OhlcvBar.instrument_id == iid))
        session.execute(delete(m.Instrument).where(m.Instrument.id == iid))
        removed[spec.key] = res.rowcount or 0
    session.commit()
    return removed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m app.gold.loader", description=__doc__.split("\n")[0]
    )
    ap.add_argument("cmd", choices=["load", "remove"])
    ap.add_argument(
        "--csv-dir", default="data/gold", help="folder written by scripts/fetch_gold.py"
    )
    args = ap.parse_args(argv)
    with get_sessionmaker(get_settings())() as session:
        if args.cmd == "load":
            for k, n in load(session, Path(args.csv_dir)).items():
                print(f"  {k:16s} {n:6d} daily bars upserted")
        else:
            for k, n in remove(session).items():
                print(f"  {k:16s} {n:6d} bars deleted, instrument removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
