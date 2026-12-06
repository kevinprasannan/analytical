"""Load / remove the IRDAI life new-business master data.

    python -m app.insurance.loader load [--csv data/insurance/irdai_life_fyp.csv]   # idempotent
    python -m app.insurance.loader remove                                           # empty table

Upserts every CSV row on ``(as_of, entity, category)``; months present in the CSV are replaced
(rows for that month no longer in the CSV are deleted), months absent from the CSV are left alone.
Writes only ``irdai_life_new_business``. Run from ``backend/`` against the database you mean to
change (``ANALYTICAL_DATABASE_URL``).
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import models as m
from app.db.session import get_sessionmaker

BATCH = 1000
NUMERIC_FIELDS = (
    "fyp_month",
    "fyp_ytd",
    "fyp_ytd_share_pct",
    "policies_month",
    "policies_ytd",
    "lives_month",
    "lives_ytd",
    "sum_assured_month",
    "sum_assured_ytd",
)


def read_csv(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rec: dict[str, object] = {
                "as_of": date.fromisoformat(r["as_of"]),
                "entity": r["entity"].strip(),
                "entity_kind": r["entity_kind"].strip(),
                "category": r["category"].strip(),
                "source_file": (r.get("source_file") or "").strip() or None,
            }
            for f in NUMERIC_FIELDS:
                v = (r.get(f) or "").strip()
                rec[f] = Decimal(v) if v else None
            rows.append(rec)
    # the identity is unique per file; keep the last on an accidental duplicate
    dedup = {(r["as_of"], r["entity"], r["category"]): r for r in rows}
    return list(dedup.values())


def load(session: Session, csv_path: Path) -> dict[str, int]:
    rows = read_csv(csv_path)
    t = m.IrdaiLifeNewBusiness
    for i in range(0, len(rows), BATCH):
        stmt = pg_insert(t).values(rows[i : i + BATCH])
        stmt = stmt.on_conflict_do_update(
            constraint="irdai_life_nb_identity",
            set_={
                c: getattr(stmt.excluded, c)
                for c in (*NUMERIC_FIELDS, "entity_kind", "source_file")
            }
            | {"loaded_at": func.now()},
        )
        session.execute(stmt)
    # replace semantics per month present in the CSV
    keep = {(r["as_of"], r["entity"], r["category"]) for r in rows}
    months = sorted({r["as_of"] for r in rows})
    stored = session.execute(select(t.as_of, t.entity, t.category).where(t.as_of.in_(months))).all()
    stale = [tuple(s) for s in stored if tuple(s) not in keep]
    for i in range(0, len(stale), BATCH):
        session.execute(
            delete(t).where(tuple_(t.as_of, t.entity, t.category).in_(stale[i : i + BATCH]))
        )
    session.commit()
    return {"rows": len(rows), "months": len(months), "stale_removed": len(stale)}


def remove(session: Session) -> int:
    n = session.execute(delete(m.IrdaiLifeNewBusiness)).rowcount or 0
    session.commit()
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m app.insurance.loader", description=__doc__.split("\n")[0]
    )
    ap.add_argument("cmd", choices=["load", "remove"])
    ap.add_argument("--csv", default="data/insurance/irdai_life_fyp.csv")
    args = ap.parse_args(argv)
    with get_sessionmaker(get_settings())() as session:
        if args.cmd == "load":
            path = Path(args.csv)
            if not path.exists():
                print(f"{path} not found — run scripts/fetch_irdai_life.py first", file=sys.stderr)
                return 1
            res = load(session, path)
            print(
                f"  {res['rows']} rows upserted across {res['months']} months "
                f"({res['stale_removed']} stale rows removed)"
            )
        else:
            print(f"  {remove(session)} rows deleted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
