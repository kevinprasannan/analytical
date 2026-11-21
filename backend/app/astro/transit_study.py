"""Planet-transit x market cross-check (docs/13 §5) — descriptive statistics only.

Owner: "new screen need to add in astro want to analze Planet select then
place rasi select or natchatiram select based tat period day by market
change need if select Planet saturn and select place meenam and Revathi
that period market ?"

Generalises `study.py`'s existing "bucket every NIFTY trading day by the
Moon's rashi/nakshatra that day" approach to **any** graha: for every day,
looks up the chosen graha's rashi/nakshatra in `astro_positions` and buckets
that day's close-to-close return accordingly. `selected` is the one number
the owner's example actually asks for — the days Saturn was in *both* Meena
(rashi) and Revati (nakshatra) at once — alongside the full by-rashi /
by-nakshatra breakdowns for context and an all-days baseline.

Exploratory research: describes what *has* happened in the sample, never a
forecast, never a trading instruction.

``run_transit_daylog`` (owner 2026-09-20: "i need day log like planet
transit") is the individual-days counterpart — a full sortable, paginated
day log over the same rashi/nakshatra/retrograde filters, usable standalone
(no filter required, unlike ``selected``).

``run_transit_multi_daylog`` (owner 2026-09-20: "planet rasi naksathiram
retrogate like need to add more filter default any anny like .. example
saturn meenam rahu kumbam like") generalises the single-graha day log to
**N** grahas at once, each its own independent rashi/nakshatra/retrograde
filter (each defaulting to "any") — e.g. days Saturn sat in Meena *and*,
on that same day, Rahu sat in Kumbha.

``run_transit_periods`` (owner 2026-09-20: "i need aggregate the continuos
period like select planet natchatram example planet if select natcharam
group by day1 to day70 low high needed group by natchatram their low and
high if retrogate is there add also that period low and high needed";
refined same day to "natchatraim Period Retro oPEN HIGH LOW CLOSE
OPEN-CLOSE") collapses the per-day rows into **contiguous nakshatra-stay
periods**, each split into a ``direct`` and a ``retro`` open/high/low/
close aggregate — one row per unbroken run of days the graha spent in the
same nakshatra, with separate OHLC for its direct days vs. its retrograde
days. ``group_by="pada"`` (owner 2026-09-21: "period also pada wise")
groups at the finer pada level instead — one row per unbroken run of days
in the same nakshatra *and* pada.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.astro.study import Bucket, _bucket, _bucket_dict, _group
from app.astro.vedic import GRAHAS, NAKSHATRAS, RASHIS

_TRANSIT_SQL = text(
    """
    with d1 as (
        select b.ts::date as d, b.open, b.high, b.low, b.close,
               lag(b.close) over (order by b.ts) as prev_close
        from ohlcv_bars b
        join instruments i on i.id = b.instrument_id and i.contract_key = :ck
        where b.timeframe = 'D1'
    )
    select d1.d, d1.open, d1.high, d1.low, d1.close, d1.prev_close,
           ap.rashi, ap.nakshatra, ap.pada, ap.retrograde
    from d1
    join astro_positions ap on ap.as_of_date = d1.d and ap.body = :body
    where d1.prev_close is not null and d1.prev_close > 0
    order by d1.d
    """
)

_RETROGRADE_ORDER = ["Retrograde", "Direct"]


@dataclass(slots=True)
class TransitDay:
    """One individual matching day behind `selected` (owner 2026-09-20:
    "the same planet transit day wise need ... if i do day wise its should
    come") — additive only, alongside the existing aggregate `selected`
    bucket, not a replacement for it."""

    d: date
    open: float
    ret: float
    range: float
    rashi: str
    nakshatra: str
    retrograde: bool


def _transit_day_dict(t: TransitDay) -> dict:
    return {
        "d": t.d.isoformat(),
        "open": round(t.open, 2),
        "ret": round(t.ret, 4),
        "range": round(t.range, 4),
        "rashi": t.rashi,
        "nakshatra": t.nakshatra,
        "retrograde": t.retrograde,
    }


@dataclass(slots=True)
class TransitStudyResult:
    body: str
    underlying: str
    first: date
    last: date
    n_days: int
    baseline: Bucket
    by_rashi: list[Bucket]
    by_nakshatra: list[Bucket]
    by_retrograde: list[Bucket]
    selected: Bucket | None  # None when no filter was asked for, or 0 matches
    selected_days: list[TransitDay]  # [] when no filter given; else one row per matching day
    selected_rashi: str | None
    selected_nakshatra: str | None
    selected_retrograde: bool | None


def result_to_dict(r: TransitStudyResult) -> dict:
    return {
        "body": r.body,
        "underlying": r.underlying,
        "first": r.first.isoformat(),
        "last": r.last.isoformat(),
        "n_days": r.n_days,
        "baseline": _bucket_dict(r.baseline),
        "by_rashi": [_bucket_dict(b) for b in r.by_rashi],
        "by_nakshatra": [_bucket_dict(b) for b in r.by_nakshatra],
        "by_retrograde": [_bucket_dict(b) for b in r.by_retrograde],
        "selected": _bucket_dict(r.selected) if r.selected is not None else None,
        "selected_days": [_transit_day_dict(t) for t in r.selected_days],
        "selected_rashi": r.selected_rashi,
        "selected_nakshatra": r.selected_nakshatra,
        "selected_retrograde": r.selected_retrograde,
    }


def run_transit_study(
    session: Session,
    *,
    body: str,
    underlying: str = "NIFTY-INDEX",
    rashi: str | None = None,
    nakshatra: str | None = None,
    retrograde: bool | None = None,
) -> TransitStudyResult:
    """Bucket every ``underlying`` D1 trading day by ``body``'s rashi/nakshatra
    that day (from ``astro_positions``, the 09:00 IST sidereal snapshot).
    ``selected`` is the AND of whichever of ``rashi``/``nakshatra``/
    ``retrograde`` is given — e.g. ``body="SATURN", rashi="Meena",
    nakshatra="Revati"`` answers exactly "what did the market do on days
    Saturn was in Meena *and* Revati at once", not two separate reads;
    adding ``retrograde=True`` narrows that further to days it was also
    apparently moving backward (vakri). ``None`` when no filter is given, or
    when the combination never occurred in this underlying's D1 history.
    ``selected_days`` is the individual matching days behind ``selected``
    (empty list under the same "no filter" / "no match" conditions).

    Raises ``ValueError`` if ``body`` isn't a known graha or there is no
    overlapping D1 / astro_positions data at all."""
    body = body.upper()
    if body not in GRAHAS:
        raise ValueError(f"body must be one of {GRAHAS}")

    raw = session.execute(_TRANSIT_SQL, {"ck": underlying, "body": body}).mappings().all()
    rows: list[dict] = []
    for m in raw:
        pc = float(m["prev_close"])
        rows.append(
            {
                "d": m["d"],
                "open": float(m["open"]),
                "ret": (float(m["close"]) - pc) / pc * 100.0,
                "range": (float(m["high"]) - float(m["low"])) / pc * 100.0,
                "rashi": m["rashi"],
                "nakshatra": m["nakshatra"],
                "retrograde": bool(m["retrograde"]),
            }
        )
    if not rows:
        raise ValueError(f"no overlapping {underlying} D1 / astro_positions rows for {body}")

    all_ret = [r["ret"] for r in rows]
    all_rng = [r["range"] for r in rows]

    selected_rows = [
        r
        for r in rows
        if (rashi is None or r["rashi"] == rashi)
        and (nakshatra is None or r["nakshatra"] == nakshatra)
        and (retrograde is None or r["retrograde"] == retrograde)
    ]
    any_filter = rashi is not None or nakshatra is not None or retrograde is not None
    selected = None
    if any_filter and selected_rows:
        selected = _bucket(
            "Selected", [r["ret"] for r in selected_rows], [r["range"] for r in selected_rows]
        )
    selected_days = (
        [
            TransitDay(
                d=r["d"],
                open=r["open"],
                ret=r["ret"],
                range=r["range"],
                rashi=r["rashi"],
                nakshatra=r["nakshatra"],
                retrograde=r["retrograde"],
            )
            for r in selected_rows
        ]
        if any_filter
        else []
    )

    return TransitStudyResult(
        body=body,
        underlying=underlying,
        first=rows[0]["d"],
        last=rows[-1]["d"],
        n_days=len(rows),
        baseline=_bucket("All days", all_ret, all_rng),
        by_rashi=_group(rows, lambda r: r["rashi"], list(RASHIS)),
        by_nakshatra=_group(rows, lambda r: r["nakshatra"], list(NAKSHATRAS)),
        by_retrograde=_group(
            rows, lambda r: "Retrograde" if r["retrograde"] else "Direct", _RETROGRADE_ORDER
        ),
        selected=selected,
        selected_days=selected_days,
        selected_rashi=rashi,
        selected_nakshatra=nakshatra,
        selected_retrograde=retrograde,
    )


_DAYLOG_SORT_KEYS = {"d": "d", "ret": "ret", "range": "range"}


def _zero_bucket(key: str) -> Bucket:
    return Bucket(
        key=key,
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


def run_transit_daylog(
    session: Session,
    *,
    body: str,
    underlying: str = "NIFTY-INDEX",
    rashi: str | None = None,
    nakshatra: str | None = None,
    retrograde: bool | None = None,
    start: date | None = None,
    end: date | None = None,
    sort: str = "-ret",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """The individual days behind a Planet-transit read, as a full sortable
    paginated day log (owner 2026-09-20: "i m not able to seen i need day
    log like planet transit") — mirrors `daylog.run_daylog`'s filter/sort/
    paginate shape, keyed on this graha's rashi/nakshatra/retrograde instead
    of the Moon/weekday/tithi set `run_daylog` uses. Unlike
    `run_transit_study`'s own `selected` (which requires at least one
    filter to produce anything), this returns **every** day for the graha
    when no filter is given at all — the same "All days" default `Day log`
    itself uses — so it works as a standalone browse, not just a drill-down
    from a chosen rasi/nakshatra/motion.

    Raises ``ValueError`` if ``body`` isn't a known graha, ``sort`` isn't a
    known token, or there is no overlapping D1 / astro_positions data."""
    body = body.upper()
    if body not in GRAHAS:
        raise ValueError(f"body must be one of {GRAHAS}")
    desc = sort.startswith("-")
    token = sort[1:] if desc else sort
    if token not in _DAYLOG_SORT_KEYS:
        raise ValueError(f"unknown sort key {sort!r}; allowed: {sorted(_DAYLOG_SORT_KEYS)}")
    sort_field = _DAYLOG_SORT_KEYS[token]

    raw = session.execute(_TRANSIT_SQL, {"ck": underlying, "body": body}).mappings().all()
    if not raw:
        raise ValueError(f"no overlapping {underlying} D1 / astro_positions rows for {body}")

    rows: list[dict] = []
    for m in raw:
        d = m["d"]
        if (start and d < start) or (end and d > end):
            continue
        pc = float(m["prev_close"])
        rows.append(
            {
                "d": d,
                "open": float(m["open"]),
                "ret": (float(m["close"]) - pc) / pc * 100.0,
                "range": (float(m["high"]) - float(m["low"])) / pc * 100.0,
                "rashi": m["rashi"],
                "nakshatra": m["nakshatra"],
                "retrograde": bool(m["retrograde"]),
            }
        )

    matched = [
        r
        for r in rows
        if (rashi is None or r["rashi"] == rashi)
        and (nakshatra is None or r["nakshatra"] == nakshatra)
        and (retrograde is None or r["retrograde"] == retrograde)
    ]
    matched.sort(key=lambda r: r[sort_field], reverse=desc)

    any_filter = rashi is not None or nakshatra is not None or retrograde is not None
    if matched:
        summary = _bucket(
            "filtered" if any_filter else "all days",
            [r["ret"] for r in matched],
            [r["range"] for r in matched],
        )
        first = min(r["d"] for r in matched).isoformat()
        last = max(r["d"] for r in matched).isoformat()
    else:
        summary = _zero_bucket("no matching days")
        first = last = None

    page = matched[offset : offset + limit]
    return {
        "body": body,
        "underlying": underlying,
        "first": first,
        "last": last,
        "total": len(matched),
        "limit": limit,
        "offset": offset,
        "sort": sort,
        "filters": {
            k: str(v)
            for k, v in {"rashi": rashi, "nakshatra": nakshatra, "retrograde": retrograde}.items()
            if v is not None
        },
        "summary": _bucket_dict(summary),
        "items": [
            {
                "d": r["d"].isoformat(),
                "open": round(r["open"], 2),
                "ret": round(r["ret"], 4),
                "range": round(r["range"], 4),
                "rashi": r["rashi"],
                "nakshatra": r["nakshatra"],
                "retrograde": r["retrograde"],
            }
            for r in page
        ],
    }


_MULTI_TRANSIT_SQL = text(
    """
    with d1 as (
        select b.ts::date as d, b.open, b.high, b.low, b.close,
               lag(b.close) over (order by b.ts) as prev_close
        from ohlcv_bars b
        join instruments i on i.id = b.instrument_id and i.contract_key = :ck
        where b.timeframe = 'D1'
    )
    select d1.d, d1.open, d1.high, d1.low, d1.close, d1.prev_close,
           ap.body, ap.rashi, ap.nakshatra, ap.retrograde
    from d1
    join astro_positions ap on ap.as_of_date = d1.d and ap.body in :bodies
    where d1.prev_close is not null and d1.prev_close > 0
    order by d1.d
    """
).bindparams(bindparam("bodies", expanding=True))


def run_transit_multi_daylog(
    session: Session,
    *,
    legs: list[dict],
    underlying: str = "NIFTY-INDEX",
    start: date | None = None,
    end: date | None = None,
    sort: str = "-ret",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """AND-intersection across **multiple** grahas at once (owner
    2026-09-20: "planet rasi naksathiram retrogate like need to add more
    filter default any anny like .. example saturn meenam rahu kumbam
    like") — each ``leg`` is ``{"body": ..., "rashi": None, "nakshatra":
    None, "retrograde": None}``; a day qualifies only when **every** leg's
    non-``None`` fields match that graha's actual position that day (a
    ``None``/omitted field on a leg means "any" for that axis, not
    "unconstrained leg" — the leg's graha still has to have a resolved
    position that day). Returns the same envelope shape as
    ``run_transit_daylog`` — ``{underlying, first, last, total, limit,
    offset, sort, legs, summary, items}`` — except ``items`` carries a
    ``positions`` list (one entry per leg, in the order given) instead of a
    single rashi/nakshatra/retrograde, since more than one graha is now in
    play per row.

    Raises ``ValueError`` if ``legs`` is empty, any leg's ``body`` isn't a
    known graha, ``sort`` isn't a known token, or there is no overlapping
    D1 / astro_positions data for the requested grahas."""
    if not legs:
        raise ValueError("at least one leg is required")
    norm_legs: list[dict] = []
    for leg in legs:
        body = str(leg.get("body", "")).upper()
        if body not in GRAHAS:
            raise ValueError(f"leg body must be one of {GRAHAS}, got {leg.get('body')!r}")
        norm_legs.append(
            {
                "body": body,
                "rashi": leg.get("rashi") or None,
                "nakshatra": leg.get("nakshatra") or None,
                "retrograde": leg.get("retrograde"),
            }
        )
    bodies = sorted({leg["body"] for leg in norm_legs})

    desc = sort.startswith("-")
    token = sort[1:] if desc else sort
    if token not in _DAYLOG_SORT_KEYS:
        raise ValueError(f"unknown sort key {sort!r}; allowed: {sorted(_DAYLOG_SORT_KEYS)}")
    sort_field = _DAYLOG_SORT_KEYS[token]

    raw = session.execute(_MULTI_TRANSIT_SQL, {"ck": underlying, "bodies": bodies}).mappings().all()
    if not raw:
        raise ValueError(f"no overlapping {underlying} D1 / astro_positions rows for {bodies}")

    by_date: dict[date, dict] = {}
    for m in raw:
        d = m["d"]
        if (start and d < start) or (end and d > end):
            continue
        entry = by_date.setdefault(
            d,
            {
                "open": float(m["open"]),
                "close": float(m["close"]),
                "prev_close": float(m["prev_close"]),
                "high": float(m["high"]),
                "low": float(m["low"]),
                "positions": {},
            },
        )
        entry["positions"][m["body"]] = {
            "rashi": m["rashi"],
            "nakshatra": m["nakshatra"],
            "retrograde": bool(m["retrograde"]),
        }

    rows: list[dict] = []
    for d, e in by_date.items():
        if not all(b in e["positions"] for b in bodies):
            continue  # a requested graha has no resolved position this day
        ok = True
        for leg in norm_legs:
            p = e["positions"][leg["body"]]
            if leg["rashi"] is not None and p["rashi"] != leg["rashi"]:
                ok = False
                break
            if leg["nakshatra"] is not None and p["nakshatra"] != leg["nakshatra"]:
                ok = False
                break
            if leg["retrograde"] is not None and p["retrograde"] != leg["retrograde"]:
                ok = False
                break
        if not ok:
            continue
        pc = e["prev_close"]
        rows.append(
            {
                "d": d,
                "open": e["open"],
                "ret": (e["close"] - pc) / pc * 100.0,
                "range": (e["high"] - e["low"]) / pc * 100.0,
                "positions": [
                    {"body": leg["body"], **e["positions"][leg["body"]]} for leg in norm_legs
                ],
            }
        )
    rows.sort(key=lambda r: r[sort_field], reverse=desc)

    if rows:
        summary = _bucket("filtered", [r["ret"] for r in rows], [r["range"] for r in rows])
        first = min(r["d"] for r in rows).isoformat()
        last = max(r["d"] for r in rows).isoformat()
    else:
        summary = _zero_bucket("no matching days")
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
        "legs": norm_legs,
        "summary": _bucket_dict(summary),
        "items": [
            {
                "d": r["d"].isoformat(),
                "open": round(r["open"], 2),
                "ret": round(r["ret"], 4),
                "range": round(r["range"], 4),
                "positions": r["positions"],
            }
            for r in page
        ],
    }


@dataclass(slots=True)
class PeriodOhlc:
    """Open/high/low/close aggregated over one subset of days within a
    `TransitPeriod` — either the direct days or the retrograde days.
    ``open`` is the chronologically first matching day's open, ``close``
    the chronologically last matching day's close; ``high``/``low`` are
    the max/min across every matching day. ``start``/``end`` (owner
    2026-09-20: "two row there but i need second row date period need")
    are that same first/last matching day's own date — the direct days
    and the retro days within one nakshatra period don't necessarily share
    the period's own start/end (e.g. a retrograde loop midway through a
    stay means the direct days span both before *and* after it), so each
    bucket carries its own date range rather than relying on the parent
    period's."""

    start: date
    end: date
    open: float
    high: float
    low: float
    close: float


def _period_ohlc_dict(o: PeriodOhlc) -> dict:
    return {
        "start": o.start.isoformat(),
        "end": o.end.isoformat(),
        "open": round(o.open, 2),
        "high": round(o.high, 2),
        "low": round(o.low, 2),
        "close": round(o.close, 2),
    }


def _ohlc_agg(days: list[dict]) -> PeriodOhlc | None:
    if not days:
        return None
    return PeriodOhlc(
        start=days[0]["d"],
        end=days[-1]["d"],
        open=days[0]["open"],
        high=max(r["high"] for r in days),
        low=min(r["low"] for r in days),
        close=days[-1]["close"],
    )


@dataclass(slots=True)
class TransitPeriod:
    """One contiguous run of days a graha spent in the same nakshatra,
    split into its ``direct`` and ``retro`` day subsets (owner 2026-09-20:
    "natchatraim Period Retro oPEN HIGH LOW CLOSE OPEN-CLOSE" — one row of
    OHLC per retrograde state within the period, not a single pooled
    figure) — either can be ``None`` when the period never held that
    state (most periods have no retrograde days at all). ``rashis``/
    ``padas`` (owner 2026-09-20: "add rasi and padam filter") are the
    distinct rashi/pada values actually seen across the period's days —
    usually one of each, but a nakshatra that straddles a rashi boundary
    (e.g. Krittika: pada 1 in Mesha, pada 2-4 in Vrishabha) or that the
    graha spends long enough in to advance through more than one pada can
    genuinely show more than one."""

    nakshatra: str
    start: date
    end: date
    days: int
    rashis: list[str]
    padas: list[int]
    direct: PeriodOhlc | None
    retro: PeriodOhlc | None


def _transit_period_dict(p: TransitPeriod) -> dict:
    return {
        "nakshatra": p.nakshatra,
        "start": p.start.isoformat(),
        "end": p.end.isoformat(),
        "days": p.days,
        "rashis": p.rashis,
        "padas": p.padas,
        "direct": _period_ohlc_dict(p.direct) if p.direct else None,
        "retro": _period_ohlc_dict(p.retro) if p.retro else None,
    }


_PERIOD_SORT_KEYS = {
    "start": "start",
    "days": "days",
    "nakshatra": "nakshatra",
    "rashi": "rashi",
    "pada": "pada",
    "open": "open",
    "close": "close",
    "open_close": "open_close",
    "high_low": "high_low",
    "open_close_pct": "open_close_pct",
    "high_low_pct": "high_low_pct",
}
_NAK_ORDER = {name: i for i, name in enumerate(NAKSHATRAS)}
_RASHI_ORDER = {name: i for i, name in enumerate(RASHIS)}


def _period_sort_key(p: TransitPeriod, field: str):
    # owner (2026-09-20): "natchatram order by" — sort by the natural
    # zodiacal nakshatra order (Ashwini..Revati), not alphabetically, so
    # it reads the same way as every other by-nakshatra table in this app.
    if field == "nakshatra":
        return _NAK_ORDER.get(p.nakshatra, len(_NAK_ORDER))
    # owner (2026-09-20): "padam and rasi also in group by" — a period can
    # hold more than one rashi/pada (a nakshatra straddling a rashi
    # boundary), so sort on the first value of each already-sorted list
    # (natural zodiacal order for rashis, ascending for padas) rather than
    # inventing a second tie-break convention.
    if field == "rashi":
        first = p.rashis[0] if p.rashis else None
        return _RASHI_ORDER.get(first, len(_RASHI_ORDER))
    if field == "pada":
        return p.padas[0] if p.padas else 0
    # owner (2026-09-20): "open close order by" / "open→close and high-low
    # need order by" / "add % because 1000 25000 value so many differnce
    # so order by price and % also need" — NIFTY itself has ranged from
    # roughly 1,000 to 25,000+ across this dataset, so a flat point delta
    # from a period in 2000 is not comparable to one from 2025; the *_pct
    # variants normalise by that bucket's own open so periods from very
    # different eras can be ranked against each other meaningfully. A
    # period can carry both a direct and a retro OHLC row; sort on
    # whichever bucket is present, preferring direct (the more common
    # state) when both exist. None of these are new stored fields — the
    # frontend already renders the point deltas, and the percentages are
    # the same arithmetic against the bucket's own open.
    if field in (
        "open",
        "close",
        "open_close",
        "high_low",
        "open_close_pct",
        "high_low_pct",
    ):
        bucket = p.direct or p.retro
        if bucket is None:
            return 0.0
        if field == "open_close":
            return bucket.close - bucket.open
        if field == "high_low":
            return bucket.high - bucket.low
        if field == "open_close_pct":
            return (bucket.close - bucket.open) / bucket.open * 100.0 if bucket.open else 0.0
        if field == "high_low_pct":
            return (bucket.high - bucket.low) / bucket.open * 100.0 if bucket.open else 0.0
        return getattr(bucket, field)
    return getattr(p, field)


def run_transit_periods(
    session: Session,
    *,
    body: str,
    underlying: str = "NIFTY-INDEX",
    nakshatra: str | None = None,
    rashi: str | None = None,
    pada: int | None = None,
    group_by: str = "nakshatra",
    sort: str = "-start",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Collapse every trading day into **contiguous nakshatra-stay
    periods** for ``body`` (owner 2026-09-20: "i need aggregate the
    continuos period like select planet natchatram example planet if
    select natcharam group by day1 to day70 low high needed group by
    natchatram their low and high if retrogate is there add also that
    period low and high needed"; same day, refined to "natchatraim Period
    Retro oPEN HIGH LOW CLOSE OPEN-CLOSE", then again to sort by
    "natchatram order by", then again to add "another filter natcharam",
    then again to add "open close order by", then again to add
    "open→close and high-low need order by", then again to add "add %
    because 1000 25000 value so many differnce so order by price and %
    also need", then again to add "rasi and padam filter", then again to
    add "padam and rasi also in group by", then again to add "period also
    pada wise") — unlike `run_transit_daylog`'s per-day rows, this collapses
    every run of consecutive days the graha spent in the *same* nakshatra
    (or, with ``group_by="pada"``, the same nakshatra *and* pada — a finer
    grouping, since each nakshatra has 4 padas) into one period, then
    splits that period's days into two OHLC aggregates:
    ``direct`` (every non-retrograde day in the period) and ``retro``
    (every retrograde day in the period) — each an open/high/low/close
    over its own subset of days (open = that subset's chronologically
    first day's open, close = its last day's close, high/low = the
    max/min across every matching day). Either can be ``None`` when the
    period never held that state — most periods are entirely direct.

    ``group_by`` (owner 2026-09-21: "period also pada wise") is
    ``"nakshatra"`` (default, unchanged behaviour) or ``"pada"`` — with
    ``"pada"``, a period breaks not only on a nakshatra change but also on
    a pada change *within* the same nakshatra, so a graha slow enough to
    spend several days in one pada before advancing to the next produces
    one row per pada-stay rather than one row for the whole nakshatra
    stay. Since a pada never straddles a rashi boundary the way a
    nakshatra occasionally does, every period's own ``rashis``/``padas``
    lists are always exactly one element long under this mode.

    ``nakshatra``, when given, narrows the output to periods whose
    nakshatra matches exactly — the grouping itself is always computed
    across *every* nakshatra first (a period never merges across a
    nakshatra it didn't actually sit in), the filter only trims the final
    list, so a filtered read still shows each separate historical stay as
    its own row rather than pooling them into one.

    ``rashi``/``pada`` (owner 2026-09-20: "add rasi and padam filter")
    narrow the list to periods that held that rashi / pada on **any** of
    their days — periods are grouped by nakshatra, not rashi/pada, so a
    period's own ``rashis``/``padas`` lists can (rarely) hold more than
    one value each, e.g. a nakshatra that straddles a rashi boundary.

    ``sort`` also accepts ``rashi``/``pada`` — ordered by the first entry
    of each period's already-sorted ``rashis``/``padas`` list (natural
    zodiacal order for rashi, ascending for pada), the same "sort by a
    representative value from a possibly-multi-valued list" approach as
    the OHLC bucket tie-breaks below — plus ``open``/``close``/
    ``open_close``/``high_low``/``open_close_pct``/``high_low_pct`` — the
    ``*_pct`` variants normalise by that bucket's own open, since NIFTY
    itself has ranged from roughly 1,000 to 25,000+ across this dataset
    and a flat point delta from a 2000-era period isn't comparable to one
    from 2025. Since a period can carry both a ``direct`` and a ``retro``
    OHLC row, all six OHLC-derived tokens sort on whichever bucket is
    present, preferring ``direct`` when a period has both.

    A fast-moving graha (Moon, Sun, Mercury, Venus, Mars) spends only about
    a day per nakshatra, so its period list is close in size to the day
    log itself — this is genuine transit behaviour, not a bug. A slow
    outer graha (Jupiter, Saturn, Rahu, Ketu) produces the "day1 to day70"
    style long stays the owner's own example describes.

    Raises ``ValueError`` if ``body`` isn't a known graha, ``sort`` isn't a
    known token, ``group_by`` isn't ``"nakshatra"``/``"pada"``, or there is
    no overlapping D1 / astro_positions data."""
    body = body.upper()
    if body not in GRAHAS:
        raise ValueError(f"body must be one of {GRAHAS}")
    if group_by not in ("nakshatra", "pada"):
        raise ValueError(f"group_by must be 'nakshatra' or 'pada', got {group_by!r}")
    desc = sort.startswith("-")
    token = sort[1:] if desc else sort
    if token not in _PERIOD_SORT_KEYS:
        raise ValueError(f"unknown sort key {sort!r}; allowed: {sorted(_PERIOD_SORT_KEYS)}")
    sort_field = _PERIOD_SORT_KEYS[token]

    raw = session.execute(_TRANSIT_SQL, {"ck": underlying, "body": body}).mappings().all()
    if not raw:
        raise ValueError(f"no overlapping {underlying} D1 / astro_positions rows for {body}")

    rows = [
        {
            "d": m["d"],
            "open": float(m["open"]),
            "high": float(m["high"]),
            "low": float(m["low"]),
            "close": float(m["close"]),
            "nakshatra": m["nakshatra"],
            "rashi": m["rashi"],
            "pada": int(m["pada"]),
            "retrograde": bool(m["retrograde"]),
        }
        for m in raw
    ]

    rashi_order = {name: i for i, name in enumerate(RASHIS)}

    periods: list[TransitPeriod] = []
    start_idx = 0
    n = len(rows)
    while start_idx < n:
        end_idx = start_idx
        nak = rows[start_idx]["nakshatra"]
        pd = rows[start_idx]["pada"]
        if group_by == "pada":
            while end_idx < n and rows[end_idx]["nakshatra"] == nak and rows[end_idx]["pada"] == pd:
                end_idx += 1
        else:
            while end_idx < n and rows[end_idx]["nakshatra"] == nak:
                end_idx += 1
        block = rows[start_idx:end_idx]

        direct_days = [r for r in block if not r["retrograde"]]
        retro_days = [r for r in block if r["retrograde"]]

        periods.append(
            TransitPeriod(
                nakshatra=nak,
                start=block[0]["d"],
                end=block[-1]["d"],
                days=len(block),
                rashis=sorted({r["rashi"] for r in block}, key=lambda x: rashi_order.get(x, 999)),
                padas=sorted({r["pada"] for r in block}),
                direct=_ohlc_agg(direct_days),
                retro=_ohlc_agg(retro_days),
            )
        )
        start_idx = end_idx

    if nakshatra is not None:
        periods = [p for p in periods if p.nakshatra == nakshatra]
    if rashi is not None:
        periods = [p for p in periods if rashi in p.rashis]
    if pada is not None:
        periods = [p for p in periods if pada in p.padas]

    periods.sort(key=lambda p: _period_sort_key(p, sort_field), reverse=desc)

    page = periods[offset : offset + limit]
    return {
        "body": body,
        "underlying": underlying,
        "total": len(periods),
        "limit": limit,
        "offset": offset,
        "sort": sort,
        "group_by": group_by,
        "items": [_transit_period_dict(p) for p in page],
    }
