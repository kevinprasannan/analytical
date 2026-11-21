"""Day-wise gold table across the loaded reference series (docs/07 §4.28).

One row per date on which *any* series has a value: USD/oz (LBMA), USD/INR, INR/10 g (parity),
Gold BeES and MCX gold, each with its own day-over-day % change against **its own previous
observation** (so a USD holiday doesn't blank the INR change). Read-only; computed on request.
"""

from __future__ import annotations

import time
from datetime import date

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.gold.series import SERIES

# response column <- contract_key
COLUMNS = {
    "usd": "GOLD-USD-INDEX",
    "usdinr": "USDINR-INDEX",
    "inr": "GOLD-INR-INDEX",
    "goldbees": "GOLDBEES-INDEX",
    "mcx": "MCXGOLD-INDEX",
}
SORT_KEYS = {"d"} | set(COLUMNS) | {f"{c}_chg" for c in COLUMNS}

_SQL = text(
    """
    select b.ts::date as d, i.contract_key as k, b.close as c
    from ohlcv_bars b
    join instruments i on i.id = b.instrument_id
    where b.timeframe = 'D1' and i.contract_key in :keys
    order by b.ts
    """
).bindparams(bindparam("keys", expanding=True))


# The series only change when the loader runs, so the API may reuse one read for a short while
# (paging / sorting would otherwise re-read ~30k rows per click). Opt-in: tests pass ttl=0.
_CACHE: dict = {"until": 0.0, "obs": None}


def _observations(session: Session, ttl: float) -> dict[str, dict[date, float]]:
    now = time.monotonic()
    if ttl > 0 and _CACHE["obs"] is not None and now < _CACHE["until"]:
        return _CACHE["obs"]
    by_col = {v: k for k, v in COLUMNS.items()}
    obs: dict[str, dict[date, float]] = {c: {} for c in COLUMNS}
    for m_ in session.execute(_SQL, {"keys": list(COLUMNS.values())}).mappings():
        obs[by_col[m_["k"]]][m_["d"]] = float(m_["c"])
    if ttl > 0:
        _CACHE["obs"], _CACHE["until"] = obs, now + ttl
    return obs


def pivot(observations: dict[str, dict[date, float]]) -> list[dict]:
    """``{column: {date: close}}`` -> rows oldest-first with ``<col>`` and ``<col>_chg`` (%)."""
    dates = sorted({d for series in observations.values() for d in series})
    prev: dict[str, float] = {}
    rows: list[dict] = []
    for d in dates:
        row: dict = {"d": d.isoformat()}
        for col in COLUMNS:
            v = observations.get(col, {}).get(d)
            row[col] = v
            row[f"{col}_chg"] = (
                round((v / prev[col] - 1.0) * 100.0, 3) if v is not None and col in prev else None
            )
            if v is not None:
                prev[col] = v
        rows.append(row)
    return rows


def series_meta(observations: dict[str, dict[date, float]]) -> list[dict]:
    by_col = {v: k for k, v in COLUMNS.items()}
    out = []
    for s in SERIES:
        obs = observations.get(by_col[s.key], {})
        ds = sorted(obs)
        out.append(
            {
                "column": by_col[s.key],
                "key": s.key,
                "label": s.label,
                "currency": s.currency,
                "n": len(ds),
                "first": ds[0].isoformat() if ds else None,
                "last": ds[-1].isoformat() if ds else None,
            }
        )
    return out


def gold_daily(
    session: Session,
    *,
    start: date | None = None,
    end: date | None = None,
    sort: str = "-d",
    limit: int = 50,
    offset: int = 0,
    cache_ttl: float = 0.0,
) -> dict:
    desc = sort.startswith("-")
    token = sort[1:] if desc else sort
    if token not in SORT_KEYS:
        raise ValueError(f"unknown sort key {sort!r}; allowed: {sorted(SORT_KEYS)}")

    obs = _observations(session, cache_ttl)
    rows = pivot(obs)
    lo, hi = (start.isoformat() if start else None), (end.isoformat() if end else None)
    rows = [r for r in rows if (lo is None or r["d"] >= lo) and (hi is None or r["d"] <= hi)]
    # None sorts last in either direction
    have = [r for r in rows if r[token] is not None]
    missing = [r for r in rows if r[token] is None]
    have.sort(key=lambda r: r[token], reverse=desc)
    ordered = have + missing
    return {
        "first": rows[0]["d"] if rows else None,
        "last": rows[-1]["d"] if rows else None,
        "total": len(ordered),
        "limit": limit,
        "offset": offset,
        "sort": sort,
        "series": series_meta(obs),
        "items": ordered[offset : offset + limit],
    }
