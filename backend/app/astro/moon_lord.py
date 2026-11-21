"""Moon nakshatra-lord day log (docs/13 §5.1b) — descriptive statistics only.

Owner: "new astro screen Moon ,Moon Nakatram ,Moon natchatiram lord ,moon
natchiran lord current pace and market that day value in that moon
natchiram retro also need and power like neesam utcham" — for every
trading day: the Moon's own rashi/nakshatra, the nakshatra's ruling graha
(the Vimshottari "nakshatra lord" — already stored per-day on
`astro_positions.nakshatra_lord`), *that lord's own* placement the same
day (its current rashi, whether it is retrograde, and its dignity —
exalted/debilitated, i.e. "uccha"/"neecha", already computed and stored
per-day on `astro_positions.dignity`), and the day's market move.

Nothing here is recomputed — every value already exists as a stored column
on `astro_positions` from the daily backfill/catch-up (`app/astro/daily.py`);
this module is a self-join (the Moon's own row + its nakshatra lord's row,
same date) plus the same day-log filter/sort/paginate shape
`transit_study.run_transit_daylog` already established.

**House lord added same day** (owner — "in the naksathiram need to know
one column and house lord place one column"): two more fields, `house_lord`
+ `house_lord_rashi` — the ruler of the Moon's own **rashi** (sign), a
different classical concept from the nakshatra lord above (the ruler of its
lunar *mansion*). Built from `vedic.RASHI_LORDS` (already the single source
of truth for the classical sign-lord table) via a third self-join, keyed
off a `CASE moon.rashi_index ...` built from that same tuple so the mapping
is never hand-duplicated. `moon_pada` (already computed, just not
previously surfaced) is unchanged here — it was already a row field, only
the frontend table was missing a column for it.

**One level deeper, added 2026-09-29** (owner — "lord lord's place house
lor like add lord naksathira and naksathira lord place and house"): the
same nakshatra-lord idea applied one more time, but now to the *lord*
graha instead of the Moon — `lord_nakshatra` (the lord's own current
nakshatra; already available for free, `lord` was already joined) and a
**fourth** self-join, `sub_lord` (the ruling graha of *that* nakshatra —
`lord.nakshatra_lord`, the exact same stored column `moon.nakshatra_lord`
already used to find `lord` in the first place, just read off the `lord`
row instead of the `moon` row) + its own `sub_lord_rashi` (place) and
`sub_relation` (its house counted with the *lord's* own rashi as house 1 —
the same `((other − base) % 12) + 1` formula `relation` already uses,
rebased onto the lord instead of the Moon).

**Lagna added 2026-09-29** (owner — "moon naksatra lord add lagna/lagna
releation on green color/Moon relation black color"): `lagna_rashi` — the
day's Lagna (ascendant) rashi at 09:00 IST — is not a graha, so it isn't in
`astro_positions`; joined instead from `astro_days` (already stores it
per-day from the same daily backfill). `lagna_relation` = the nakshatra
lord's house counted with the *Lagna's* own rashi as house 1 — the same
`_house_from_moon` formula a third time, rebased onto the Lagna instead of
the Moon or the lord. Frontend colours it green, the original Moon-based
`relation` black, so the two house counts (same lord, two different
reference points) are never confused at a glance.

Exploratory research: describes what *has* happened in the sample, never a
forecast, never a trading instruction (decision 15).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.astro.study import Bucket, _bucket, _bucket_dict
from app.astro.vedic import GRAHAS, NAKSHATRAS, RASHI_LORDS, RASHIS

#: the non-empty labels `vedic.d1_dignity` can return (Rahu/Ketu carry no
#: dignity in this codebase — `ephemeris.py` stores "" for them, surfaced
#: here as `None`, never as a filterable/sortable label).
DIGNITY_LABELS = frozenset(
    {"exalted", "debilitated", "moolatrikona", "own", "friend", "neutral", "enemy"}
)

# the rashi (sign) lord of the Moon's own rashi — a different, classical
# concept from the nakshatra lord above (owner — "in the naksathiram need
# to know one column and house lord place one column": the nakshatra's
# pada, already computed but not previously surfaced, plus this second
# "house lord" — the ruler of the *sign* the Moon sits in, not the ruler of
# its lunar mansion). Built from `vedic.RASHI_LORDS` (the single source of
# truth for the classical sign-lord table) rather than hand-duplicating it
# in SQL.
_HOUSE_LORD_CASE = (
    "case moon.rashi_index "
    + " ".join(f"when {i} then '{lord}'" for i, lord in enumerate(RASHI_LORDS))
    + " end"
)

_MOON_LORD_SQL = text(
    f"""
    with d1 as (
        select b.ts::date as d, b.open, b.high, b.low, b.close,
               lag(b.close) over (order by b.ts) as prev_close
        from ohlcv_bars b
        join instruments i on i.id = b.instrument_id and i.contract_key = :ck
        where b.timeframe = 'D1'
    ),
    ml as (
        select d1.d, d1.open, d1.high, d1.low, d1.close, d1.prev_close,
               moon.rashi as moon_rashi, moon.rashi_index as moon_rashi_index,
               moon.nakshatra as moon_nakshatra, moon.pada as moon_pada,
               moon.nakshatra_lord as lord,
               lord.rashi as lord_rashi, lord.rashi_index as lord_rashi_index,
               lord.retrograde as lord_retrograde, lord.dignity as lord_dignity,
               lord.nakshatra as lord_nakshatra, lord.nakshatra_lord as sub_lord,
               {_HOUSE_LORD_CASE} as house_lord
        from d1
        join astro_positions moon on moon.as_of_date = d1.d and moon.body = 'MOON'
        join astro_positions lord
            on lord.as_of_date = moon.as_of_date and lord.body = moon.nakshatra_lord
        where d1.prev_close is not null and d1.prev_close > 0
    )
    select ml.*, hlord.rashi as house_lord_rashi,
           sl.rashi as sub_lord_rashi, sl.rashi_index as sub_lord_rashi_index,
           ad.lagna_rashi, ad.lagna_rashi_index
    from ml
    join astro_positions hlord on hlord.as_of_date = ml.d and hlord.body = ml.house_lord
    join astro_positions sl on sl.as_of_date = ml.d and sl.body = ml.sub_lord
    join astro_days ad on ad.as_of_date = ml.d
    order by ml.d
    """
)

_SORT_KEYS = {"d": "d", "ret": "ret", "range": "range", "relation": "relation"}


def _house_from_moon(base_rashi_index: int, other_rashi_index: int) -> int:
    """``other``'s house position counted with ``base``'s own rashi as house 1
    (owner — "add relation moon is 1 moon lor place no in that"): a
    Chandra-Lagna-style house count, same formula `vedic.temporal_relation`
    already uses for its own tatkalika houses (``((other - base) % 12) + 1``).
    1-12; 1 means ``other`` shares ``base``'s own rashi. Generic despite the
    name — reused 2026-09-29 for `sub_relation` (rebased onto the lord's own
    rashi instead of the Moon's) rather than duplicating the one-line formula."""
    return ((other_rashi_index - base_rashi_index) % 12) + 1


@dataclass(slots=True)
class MoonLordDay:
    d: date
    open: float
    ret: float  # % close-to-close
    range: float  # % (high-low)/prior close
    moon_rashi: str
    moon_nakshatra: str
    moon_pada: int
    lord: str
    lord_rashi: str
    lord_retrograde: bool
    lord_dignity: str | None  # None for Rahu/Ketu lords — no classical dignity in this system
    relation: int  # 1-12, the lord's house from the Moon (Moon's own rashi = 1)
    house_lord: str  # ruler of the Moon's own RASHI (sign), not its nakshatra
    house_lord_rashi: str  # that graha's own current placement, same day
    lord_nakshatra: str  # the lord graha's own current nakshatra
    sub_lord: str  # ruler of the lord's own nakshatra (one level deeper)
    sub_lord_rashi: str  # that graha's own current placement, same day
    sub_relation: int  # 1-12, sub_lord's house from the lord's own rashi (lord's rashi = 1)
    lagna_rashi: str  # the day's Lagna (ascendant) rashi at 09:00 IST
    lagna_relation: int  # 1-12, the lord's house from the Lagna's own rashi (Lagna's rashi = 1)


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


def run_moon_lord_daylog(
    session: Session,
    *,
    underlying: str = "NIFTY-INDEX",
    lord: str | None = None,
    moon_rashi: str | None = None,
    moon_nakshatra: str | None = None,
    lord_rashi: str | None = None,
    lord_retrograde: bool | None = None,
    lord_dignity: str | None = None,
    relation: int | None = None,
    start: date | None = None,
    end: date | None = None,
    sort: str = "-ret",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """The Moon-nakshatra-lord day log — every trading day by default (no
    filter required, matching `run_transit_daylog`'s "All days" convention),
    narrowed by any combination of `lord` / `moon_rashi` / `moon_nakshatra`
    / `lord_rashi` / `lord_retrograde` / `lord_dignity` / `relation` (the
    lord's 1-12 house position counted from the Moon's own rashi).

    Raises ``ValueError`` on an unknown filter value, an unknown `sort`
    token, or no overlapping D1 / astro_positions data for `underlying`."""
    if lord is not None:
        lord = lord.upper()
        if lord not in GRAHAS:
            raise ValueError(f"lord must be one of {GRAHAS}")
    if moon_rashi is not None and moon_rashi not in RASHIS:
        raise ValueError(f"moon_rashi must be one of {RASHIS}")
    if moon_nakshatra is not None and moon_nakshatra not in NAKSHATRAS:
        raise ValueError(f"moon_nakshatra must be one of {NAKSHATRAS}")
    if lord_rashi is not None and lord_rashi not in RASHIS:
        raise ValueError(f"lord_rashi must be one of {RASHIS}")
    if lord_dignity is not None and lord_dignity not in DIGNITY_LABELS:
        raise ValueError(f"lord_dignity must be one of {sorted(DIGNITY_LABELS)}")
    if relation is not None and not (1 <= relation <= 12):
        raise ValueError("relation must be between 1 and 12")
    desc = sort.startswith("-")
    token = sort[1:] if desc else sort
    if token not in _SORT_KEYS:
        raise ValueError(f"unknown sort key {sort!r}; allowed: {sorted(_SORT_KEYS)}")
    sort_field = _SORT_KEYS[token]

    raw = session.execute(_MOON_LORD_SQL, {"ck": underlying}).mappings().all()
    if not raw:
        raise ValueError(f"no overlapping {underlying} D1 / astro_positions rows")

    rows: list[MoonLordDay] = []
    for m in raw:
        d = m["d"]
        if (start and d < start) or (end and d > end):
            continue
        pc = float(m["prev_close"])
        rows.append(
            MoonLordDay(
                d=d,
                open=float(m["open"]),
                ret=(float(m["close"]) - pc) / pc * 100.0,
                range=(float(m["high"]) - float(m["low"])) / pc * 100.0,
                moon_rashi=m["moon_rashi"],
                moon_nakshatra=m["moon_nakshatra"],
                moon_pada=int(m["moon_pada"]),
                lord=m["lord"],
                lord_rashi=m["lord_rashi"],
                lord_retrograde=bool(m["lord_retrograde"]),
                lord_dignity=m["lord_dignity"] or None,
                relation=_house_from_moon(int(m["moon_rashi_index"]), int(m["lord_rashi_index"])),
                house_lord=m["house_lord"],
                house_lord_rashi=m["house_lord_rashi"],
                lord_nakshatra=m["lord_nakshatra"],
                sub_lord=m["sub_lord"],
                sub_lord_rashi=m["sub_lord_rashi"],
                sub_relation=_house_from_moon(
                    int(m["lord_rashi_index"]), int(m["sub_lord_rashi_index"])
                ),
                lagna_rashi=m["lagna_rashi"],
                lagna_relation=_house_from_moon(
                    int(m["lagna_rashi_index"]), int(m["lord_rashi_index"])
                ),
            )
        )

    matched = [
        r
        for r in rows
        if (lord is None or r.lord == lord)
        and (moon_rashi is None or r.moon_rashi == moon_rashi)
        and (moon_nakshatra is None or r.moon_nakshatra == moon_nakshatra)
        and (lord_rashi is None or r.lord_rashi == lord_rashi)
        and (lord_retrograde is None or r.lord_retrograde == lord_retrograde)
        and (lord_dignity is None or r.lord_dignity == lord_dignity)
        and (relation is None or r.relation == relation)
    ]
    matched.sort(key=lambda r: getattr(r, sort_field), reverse=desc)

    any_filter = any(
        v is not None
        for v in (
            lord,
            moon_rashi,
            moon_nakshatra,
            lord_rashi,
            lord_retrograde,
            lord_dignity,
            relation,
        )
    )
    if matched:
        summary = _bucket(
            "filtered" if any_filter else "all days",
            [r.ret for r in matched],
            [r.range for r in matched],
        )
        first = min(r.d for r in matched).isoformat()
        last = max(r.d for r in matched).isoformat()
    else:
        summary = _zero_bucket("no matching days")
        first = last = None

    page = matched[offset : offset + limit]
    return {
        "underlying": underlying,
        "first": first,
        "last": last,
        "total": len(matched),
        "limit": limit,
        "offset": offset,
        "sort": sort,
        "filters": {
            k: str(v)
            for k, v in {
                "lord": lord,
                "moon_rashi": moon_rashi,
                "moon_nakshatra": moon_nakshatra,
                "lord_rashi": lord_rashi,
                "lord_retrograde": lord_retrograde,
                "lord_dignity": lord_dignity,
                "relation": relation,
            }.items()
            if v is not None
        },
        "summary": _bucket_dict(summary),
        "items": [
            {
                "d": r.d.isoformat(),
                "open": round(r.open, 2),
                "ret": round(r.ret, 4),
                "range": round(r.range, 4),
                "moon_rashi": r.moon_rashi,
                "moon_nakshatra": r.moon_nakshatra,
                "moon_pada": r.moon_pada,
                "lord": r.lord,
                "lord_rashi": r.lord_rashi,
                "lord_retrograde": r.lord_retrograde,
                "lord_dignity": r.lord_dignity,
                "relation": r.relation,
                "house_lord": r.house_lord,
                "house_lord_rashi": r.house_lord_rashi,
                "lord_nakshatra": r.lord_nakshatra,
                "sub_lord": r.sub_lord,
                "sub_lord_rashi": r.sub_lord_rashi,
                "sub_relation": r.sub_relation,
                "lagna_rashi": r.lagna_rashi,
                "lagna_relation": r.lagna_relation,
            }
            for r in page
        ],
    }
