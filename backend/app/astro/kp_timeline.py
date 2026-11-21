"""KP-lord change brackets across one trading session (docs/13 §5.6.1).

For a date, sample the sky minute by minute from a start time (default
09:00 IST, owner 2026-09-29: "need opening time 09:00 & 09:15 enough" —
09:00 or later only) to an end time (default 15:40) and, whenever the
**KP lord chain** (sign → star → sub → sub-sub) of the **Lagna** *or* the
**Moon** changes at the chosen level, close the current bracket and open a
new one. The Lagna moves ~1°/4min so its sub / sub-sub lord turn over many
times through the session; the Moon barely moves.

Each bracket carries: the Parashari natural relation star↔sub within each
chain; `lagna_houses` — the whole-sign house **from the Lagna** (ascendant =
house 1) of the Lagna chain's sign / star / sub lord grahas, e.g. `11-9-10`;
and, when M1 bars are supplied, that bracket's **open→close** market move.

**Day-wise log added 2026-09-29** (owner — "in kp lord day wise needed not
need time ? like day log"): `run_kp_lord_daylog` is a companion to the
minute-by-minute session view above, for when a single fixed-time read per
day across the whole history is wanted instead — no start/end/level picker
needed, since there's exactly one row per day. Reads the same 09:00 IST
longitude every other day-level astro view already reads (Moon's from
`astro_positions`, Lagna's from `astro_days.lagna_longitude` — *not*
resampled from the ephemeris) and runs the same pure `dasha.kp_chain()`
this module already uses, just once per day rather than once per minute.
Same day-log filter/sort/paginate shape every other day log in this app
uses (`{underlying, first, last, total, limit, offset, sort, filters,
summary, items}`, no filter = every day).

**Relation added same day** (owner — "add kp lord day log put releation
lagna and moon based"): each of the day log's `moon`/`lagna` points gains
a `relation` — that same chain's own **sub lord**'s house (1-12) counted
with the chain's own reference point's rashi as house 1 (the Moon's own
rashi for the `moon` point, the Lagna's own rashi for the `lagna` point) —
the same `((other-base)%12)+1` "relation" concept the Moon nakshatra-lord
screen already established, applied here to each of *this* screen's own
two reference points self-referentially rather than to one shared lord
(there is no single shared lord here — the Moon chain and the Lagna chain
each derive their own sub lord from their own longitude). Needs each
sub lord graha's own current rashi, which — unlike the Moon's/Lagna's own
rashi, both already columns on the day's row — has to be looked up
per-date since the sub lord can be any of the nine grahas; done with one
extra `astro_positions`-grouped CTE producing a `body -> rashi_index` map
per date, still pure stored-data reads, no new ephemeris sampling.

**Widened to all four chain lords same day** (owner — "Lagna Sign star sub
syb relation needed here its showing Sign and sub lord only the relation i
need moon based all the for moon sign like lagna based all the relation"):
a single `relation` covering only the sub lord wasn't the whole ask — the
owner wants the same house-count read for **every** lord in the chain
(sign lord, star lord, sub lord, sub-sub lord), not just the sub lord.
`relation` is replaced by four fields — `sign_lord_relation`,
`star_lord_relation`, `sub_lord_relation`, `sub_sub_lord_relation` — each
that lord graha's own current rashi counted with the point's own
reference rashi as house 1 (Moon's own rashi for `moon`, Lagna's own for
`lagna`). None of these are trivially `1`: a lord graha isn't pinned to
the sign it classically rules, it's wherever it actually sits that day,
so e.g. the sign lord of a point in Vrishabha (Venus) can itself be
sitting in any of the 12 rashis depending on the date. Reuses the exact
same per-date `rashi_map` the single-relation version already built —
just looked up four times per point instead of once.

Descriptive research — no forecast, no execution label.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.astro import vedic
from app.astro.dasha import kp_chain
from app.astro.ephemeris import AstroEngine
from app.astro.study import Bucket, _bucket, _bucket_dict

IST = timezone(timedelta(hours=5, minutes=30))
_START_MIN = 9 * 60  # 09:00 IST

_KP_LORD_DAYLOG_SQL = text(
    """
    with d1 as (
        select b.ts::date as d, b.open, b.high, b.low, b.close,
               lag(b.close) over (order by b.ts) as prev_close
        from ohlcv_bars b
        join instruments i on i.id = b.instrument_id and i.contract_key = :ck
        where b.timeframe = 'D1'
    ),
    positions_by_day as (
        -- every graha's own rashi that date, for the `relation` sub-lord
        -- lookup (the sub lord can be any of the nine grahas, so it can't
        -- be resolved with a single fixed join the way moon/lagna can)
        select as_of_date as d, jsonb_object_agg(body, rashi_index) as rashi_map
        from astro_positions
        group by as_of_date
    )
    select d1.d, d1.open, d1.high, d1.low, d1.close, d1.prev_close,
           moon.longitude as moon_longitude, moon.rashi_index as moon_rashi_index,
           ad.lagna_longitude, ad.lagna_rashi_index,
           pbd.rashi_map
    from d1
    join astro_positions moon on moon.as_of_date = d1.d and moon.body = 'MOON'
    join astro_days ad on ad.as_of_date = d1.d
    join positions_by_day pbd on pbd.d = d1.d
    where d1.prev_close is not null and d1.prev_close > 0
    order by d1.d
    """
)
_DAYLOG_SORT_KEYS = {"d": "d", "ret": "ret", "range": "range"}


def _parse_clock(hm: str, *, label: str) -> int:
    """ "HH:MM" -> minutes since midnight. Raises ``ValueError`` on a bad
    format or an out-of-range hour/minute (never on the session-window
    bounds themselves — the caller checks those, since "valid clock time"
    and "valid *session* time" are different questions)."""
    try:
        h, m = (int(x) for x in hm.split(":"))
    except ValueError:
        raise ValueError(f"{label} must be 'HH:MM', got {hm!r}") from None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"{label} must be a valid clock time, got {hm!r}")
    return h * 60 + m


def _clock(mins: int) -> str:
    return f"{mins // 60:02d}:{mins % 60:02d}"


def _point(lon: float) -> dict:
    c = kp_chain(lon)
    return {
        "longitude": round(lon % 360.0, 4),
        **c,
        "star_sub_relation": vedic.natural_relation(c["star_lord"], c["sub_lord"]),
    }


def _house_from(base_rashi_index: int, other_rashi_index: int) -> int:
    """``other``'s house counted with ``base``'s own rashi as house 1 (1-12) —
    the same house-count formula `moon_lord._house_from_moon` already uses,
    rebased here onto each KP chain's own reference point."""
    return ((other_rashi_index - base_rashi_index) % 12) + 1


_LORD_KEYS = ("sign_lord", "star_lord", "sub_lord", "sub_sub_lord")


def _lord_relations(point: dict, base_rashi_index: int, rashi_map: dict[str, int]) -> dict:
    """For every lord in a KP chain (sign/star/sub/sub-sub), that lord
    graha's own current rashi counted with ``base_rashi_index`` as house 1
    (owner — "Lagna Sign star sub syb relation needed ... i need moon based
    all the ... lagna based all the relation"): not just the sub lord."""
    return {
        f"{key}_relation": _house_from(base_rashi_index, rashi_map[point[key].upper()])
        for key in _LORD_KEYS
    }


def _chain_key(p: dict, *, deep: bool) -> tuple:
    k = (p["sign_lord"], p["star_lord"], p["sub_lord"])
    return (*k, p["sub_sub_lord"]) if deep else k


def _house_from_lagna(lagna_lon: float, lord: str, rashi_of: dict[str, int]) -> int | None:
    """Whole-sign house of ``lord``'s graha counted from the Lagna sign
    (ascendant = house 1). ``None`` if the graha's rashi is unknown."""
    r = rashi_of.get(lord.upper())
    if r is None:
        return None
    lr = int(lagna_lon % 360.0 // 30.0)
    return ((r - lr) % 12) + 1


def _bracket_market(
    bars: dict[int, tuple[float, float]] | None, start_min: int, end_min: int
) -> dict | None:
    """Open of the first M1 bar ≥ ``start_min`` → close of the last M1 bar
    ``< end_min``; the change between them. ``None`` when no bars land in the
    bracket (or none were supplied)."""
    if not bars:
        return None
    inside = sorted(m for m in bars if start_min <= m < end_min)
    if not inside:
        return None
    o = bars[inside[0]][0]
    c = bars[inside[-1]][1]
    chg = c - o
    return {
        "open": round(o, 2),
        "close": round(c, 2),
        "change": round(chg, 2),
        "change_pct": round(chg / o * 100.0, 3) if o else None,
    }


def kp_session_timeline(
    engine: AstroEngine,
    *,
    d: date,
    lat: float,
    lon: float,
    start: str = "09:00",
    end: str = "15:40",
    level: str = "sub",
    bars: dict[int, tuple[float, float]] | None = None,
) -> dict:
    """Lagna + Moon KP-chain **change brackets** for ``d``, ``start`` IST → ``end``.

    ``start`` (added 2026-09-29, owner — "need opening time 09:00 & 09:15
    enough" — the same two-option convention `MoonDashaPanel`'s own
    session-open picker already uses) defaults to 09:00, the app's usual
    session-chart reference; must be 09:00 or later (the daily 09:00 IST
    snapshot this module's graha-rashi lookup relies on has no meaning
    before that) and strictly before ``end``.

    One row per stretch during which neither chain's lord changes at ``level``
    (``"sub"`` — the KP-decisive sub lord, the default; or ``"sub_sub"`` — every
    sub-sub-lord turn). Each row: ``start`` / ``end`` (IST ``HH:MM``), both
    chains at the bracket's start, each chain's star↔sub naisargika relation,
    ``lagna_houses`` (the whole-sign house from the Lagna of the sign / star /
    sub lord grahas of the Lagna's chain), and — when ``bars``
    (``{minute_of_day: (open, close)}`` M1) is given — the bracket's ``market``
    open→close move.
    """
    if level not in ("sub", "sub_sub"):
        raise ValueError(f"level must be 'sub' or 'sub_sub', got {level!r}")
    deep = level == "sub_sub"
    start_min = _parse_clock(start, label="start")
    if start_min < _START_MIN:
        raise ValueError(f"start must be 09:00 or later, got {start!r}")
    end_min = _parse_clock(end, label="end")
    if end_min <= start_min:
        raise ValueError(f"end must be after start ({start!r}), got {end!r}")
    midnight = datetime.combine(d, datetime.min.time(), IST)

    # graha rashis for the day (they barely move intraday — one 09:00 snapshot)
    rashi_of = {
        p.graha: p.rashi_index for p in engine.positions(midnight + timedelta(minutes=_START_MIN))
    }

    raw: list[dict] = []
    cur: dict | None = None
    prev_key: tuple | None = None

    for mins in range(start_min, end_min + 1):
        dt = midnight + timedelta(minutes=mins)
        lagna = _point(engine.ascendant(dt, lat, lon))
        moon = _point(engine.position(dt, "MOON").longitude)
        key = (_chain_key(lagna, deep=deep), _chain_key(moon, deep=deep))
        if key != prev_key:
            if cur is not None:
                cur["_end_min"] = mins
                raw.append(cur)
            cur = {
                "_start_min": mins,
                "_end_min": end_min,
                "lagna": lagna,
                "moon": moon,
                # whole-sign house from the Lagna of the sign / star / sub lord
                # grahas of the Lagna's chain (docs/13 §5.6.1)
                "lagna_houses": {
                    "sign": _house_from_lagna(lagna["longitude"], lagna["sign_lord"], rashi_of),
                    "star": _house_from_lagna(lagna["longitude"], lagna["star_lord"], rashi_of),
                    "sub": _house_from_lagna(lagna["longitude"], lagna["sub_lord"], rashi_of),
                },
            }
            prev_key = key
    if cur is not None:
        cur["_end_min"] = end_min
        raw.append(cur)

    rows = []
    for r in raw:
        s, e = r.pop("_start_min"), r.pop("_end_min")
        rows.append(
            {
                "start": _clock(s),
                "end": _clock(e),
                **r,
                "market": _bracket_market(bars, s, e),
            }
        )

    return {
        "date": d.isoformat(),
        "start": _clock(start_min),
        "end": _clock(end_min),
        "level": level,
        "rows": rows,
    }


def run_kp_lord_daylog(
    session: Session,
    *,
    underlying: str = "NIFTY-INDEX",
    start: date | None = None,
    end: date | None = None,
    sort: str = "-ret",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """KP lord chain (sign → star → sub → sub-sub), one row per trading day,
    for both the **Lagna** and the **Moon** at the fixed 09:00 IST snapshot —
    every trading day by default (no filter required, the "All days"
    convention every other day log in this app already uses).

    Raises ``ValueError`` on an unknown `sort` token or no overlapping
    D1 / astro_positions / astro_days data for `underlying`."""
    desc = sort.startswith("-")
    token = sort[1:] if desc else sort
    if token not in _DAYLOG_SORT_KEYS:
        raise ValueError(f"unknown sort key {sort!r}; allowed: {sorted(_DAYLOG_SORT_KEYS)}")

    raw = session.execute(_KP_LORD_DAYLOG_SQL, {"ck": underlying}).mappings().all()
    if not raw:
        raise ValueError(f"no overlapping {underlying} D1 / astro_positions / astro_days rows")

    rows = []
    for m in raw:
        d = m["d"]
        if (start and d < start) or (end and d > end):
            continue
        pc = float(m["prev_close"])
        moon_pt = _point(float(m["moon_longitude"]))
        lagna_pt = _point(float(m["lagna_longitude"]))
        # `astro_positions.body` is uppercase ("VENUS"); `kp_chain()`'s lord
        # names are title-case ("Venus") — normalise the lookup key.
        rashi_map: dict[str, int] = {k.upper(): int(v) for k, v in m["rashi_map"].items()}
        moon_pt.update(_lord_relations(moon_pt, int(m["moon_rashi_index"]), rashi_map))
        lagna_pt.update(_lord_relations(lagna_pt, int(m["lagna_rashi_index"]), rashi_map))
        rows.append(
            {
                "d": d,
                "open": round(float(m["open"]), 2),
                "ret": round((float(m["close"]) - pc) / pc * 100.0, 4),
                "range": round((float(m["high"]) - float(m["low"])) / pc * 100.0, 4),
                "moon": moon_pt,
                "lagna": lagna_pt,
            }
        )
    rows.sort(key=lambda r: r[_DAYLOG_SORT_KEYS[token]], reverse=desc)

    if rows:
        summary = _bucket("all days", [r["ret"] for r in rows], [r["range"] for r in rows])
        first = min(r["d"] for r in rows).isoformat()
        last = max(r["d"] for r in rows).isoformat()
    else:
        # `_bucket` divides by `len(rets)` and calls `statistics.fmean([])`,
        # both of which raise on an empty sample — a zero `Bucket` instead
        # (same convention `moon_lord._zero_bucket` already established)
        summary = Bucket(
            key="no matching days",
            n=0,
            mean_ret=0.0,
            median_ret=0.0,
            std_ret=0.0,
            pct_up=0.0,
            mean_range=0.0,
            total_ret=0.0,
            best=0.0,
            worst=0.0,
        )
        first = last = None

    page = rows[offset : offset + limit]
    return {
        "underlying": underlying,
        "first": first,
        "last": last,
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "sort": sort,
        "filters": {},  # no filters yet beyond start/end (not reported, matching daily_digest etc.)
        "summary": _bucket_dict(summary),
        "items": [
            {
                "d": r["d"].isoformat(),
                "open": r["open"],
                "ret": r["ret"],
                "range": r["range"],
                "moon": r["moon"],
                "lagna": r["lagna"],
            }
            for r in page
        ],
    }
