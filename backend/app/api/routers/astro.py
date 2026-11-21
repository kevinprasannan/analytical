"""Astro x market cross-check (docs/07 §4.9, docs/13 §5).

``GET /astro/study`` — descriptive statistics of daily index return grouped by
weekday / Moon nakshatra / lagna rashi / tithi / paksha, against an "all days"
baseline.

``GET /astro/days`` — the individual trading days behind those buckets:
filterable (weekday + tithi + nakshatra + …), sortable and paginated, with a
``summary`` bucket for the filtered set so a chosen combination reads as one
market-performance report.

``GET /astro/almanac`` — every ``astro_days`` row (past **or future**) with its
panchang scalars and, where a candle exists, that day's return; the way to reach
days the market hasn't traded yet.

Read-only, computed on request from ``astro_days`` (inner-joined to
``ohlcv_bars`` for study/day-log, left-joined for the almanac). Exploratory
research — no forecast, no execution label.
"""

from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.errors import ApiError, not_found
from app.api.schemas.astro import (
    AlmanacResponse,
    AstroStudyResponse,
    DashaResponse,
    DayDetailResponse,
    DayLogResponse,
    KpLordDayLogResponse,
    KpTimelineResponse,
    MoonDashaResponse,
    MoonLordDayLogResponse,
    MultiTransitStudyResponse,
    PlanetsDayLogResponse,
    TransitDayLogResponse,
    TransitPeriodsResponse,
    TransitStudyResponse,
)
from app.astro.dasha import vimshottari_grid
from app.astro.daylog import (
    day_detail,
    moon_dasha_for_day,
    run_all_planets_daylog,
    run_almanac,
    run_daylog,
)
from app.astro.moon_lord import DIGNITY_LABELS, run_moon_lord_daylog
from app.astro.study import result_to_dict, run_study
from app.astro.transit_study import result_to_dict as transit_result_to_dict
from app.astro.transit_study import (
    run_transit_daylog,
    run_transit_multi_daylog,
    run_transit_periods,
    run_transit_study,
)
from app.astro.vedic import GRAHAS, NAKSHATRAS, RASHIS

router = APIRouter(prefix="/api/v1", tags=["astro"])


@router.get("/astro/study", response_model=AstroStudyResponse)
def astro_study(
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    db: Session = Depends(get_db),
) -> AstroStudyResponse:
    try:
        res = run_study(db, underlying=underlying, start=start, end=end)
    except ValueError as exc:
        raise not_found(f"astro study for {underlying} ({exc})") from exc
    return AstroStudyResponse(**result_to_dict(res))


@router.get("/astro/transit-study", response_model=TransitStudyResponse)
def astro_transit_study(
    body: str = Query(..., description="SUN|MOON|MARS|MERCURY|JUPITER|VENUS|SATURN|RAHU|KETU"),
    rashi: str | None = Query(None, description="one of the 12 rashis, e.g. Meena"),
    nakshatra: str | None = Query(None, description="one of the 27 nakshatras, e.g. Revati"),
    retrograde: bool | None = Query(
        None, description="true = retrograde only, false = direct only"
    ),
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    db: Session = Depends(get_db),
) -> TransitStudyResponse:
    """Bucket every trading day by the chosen graha's rashi/nakshatra/
    retrograde state that day (docs/13 §5, owner: "select Planet saturn and
    select place meenam and Revathi that period market ?"). `selected` ANDs
    whichever of `rashi`/`nakshatra`/`retrograde` is given — e.g.
    `body=SATURN&rashi=Meena&nakshatra=Revati` answers exactly "what did the
    market do on days Saturn sat in Meena *and* Revati at once", alongside
    `by_rashi`/`by_nakshatra`/`by_retrograde` breakdowns and an all-days
    `baseline` for context. `selected_days` (owner 2026-09-20: "the same
    planet transit day wise need ... if i do day wise its should come") is
    the individual matching days behind `selected` — `[]` under the same
    "no filter" / "no match" conditions as `selected`. Descriptive only —
    no forecast."""
    if body.upper() not in GRAHAS:
        raise ApiError(422, "Unprocessable Entity", f"body must be one of {GRAHAS}")
    if rashi is not None and rashi not in RASHIS:
        raise ApiError(422, "Unprocessable Entity", f"rashi must be one of {RASHIS}")
    if nakshatra is not None and nakshatra not in NAKSHATRAS:
        raise ApiError(422, "Unprocessable Entity", f"nakshatra must be one of {NAKSHATRAS}")
    try:
        res = run_transit_study(
            db,
            body=body,
            underlying=underlying,
            rashi=rashi,
            nakshatra=nakshatra,
            retrograde=retrograde,
        )
    except ValueError as exc:
        raise not_found(f"astro transit study for {underlying} ({exc})") from exc
    return TransitStudyResponse(**transit_result_to_dict(res))


@router.get("/astro/transit-study/days", response_model=TransitDayLogResponse)
def astro_transit_days(
    body: str = Query(..., description="SUN|MOON|MARS|MERCURY|JUPITER|VENUS|SATURN|RAHU|KETU"),
    rashi: str | None = Query(None, description="one of the 12 rashis, e.g. Meena"),
    nakshatra: str | None = Query(None, description="one of the 27 nakshatras, e.g. Revati"),
    retrograde: bool | None = Query(
        None, description="true = retrograde only, false = direct only"
    ),
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query("-ret", description="d | ret | range; '-' = desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> TransitDayLogResponse:
    """The individual days behind a Planet-transit read, as a full sortable
    paginated day log (docs/13 §5.1a, owner 2026-09-20: "i m not able to
    seen i need day log like planet transit"). Same rashi/nakshatra/
    retrograde filters as `/astro/transit-study`'s `selected`, but `[]`
    filters return **every** day for the graha (like Day log's own
    "All days"), not gated behind picking a filter first."""
    if body.upper() not in GRAHAS:
        raise ApiError(422, "Unprocessable Entity", f"body must be one of {GRAHAS}")
    if rashi is not None and rashi not in RASHIS:
        raise ApiError(422, "Unprocessable Entity", f"rashi must be one of {RASHIS}")
    if nakshatra is not None and nakshatra not in NAKSHATRAS:
        raise ApiError(422, "Unprocessable Entity", f"nakshatra must be one of {NAKSHATRAS}")
    try:
        res = run_transit_daylog(
            db,
            body=body,
            underlying=underlying,
            rashi=rashi,
            nakshatra=nakshatra,
            retrograde=retrograde,
            start=start,
            end=end,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro transit day log for {underlying} ({exc})") from exc
    return TransitDayLogResponse(**res)


@router.get("/astro/moon-lord/days", response_model=MoonLordDayLogResponse)
def astro_moon_lord_days(
    lord: str | None = Query(None, description="restrict to this nakshatra lord, e.g. Saturn"),
    moon_rashi: str | None = Query(None, description="one of the 12 rashis, e.g. Meena"),
    moon_nakshatra: str | None = Query(None, description="one of the 27 nakshatras, e.g. Revati"),
    lord_rashi: str | None = Query(None, description="the lord's own rashi that day"),
    lord_retrograde: bool | None = Query(
        None, description="true = lord retrograde only, false = direct only"
    ),
    lord_dignity: str | None = Query(
        None, description="exalted|debilitated|moolatrikona|own|friend|neutral|enemy"
    ),
    relation: int | None = Query(
        None,
        ge=1,
        le=12,
        description="the lord's house from the Moon (Moon's own rashi = 1), 1-12",
    ),
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query("-ret", description="d | ret | range | relation; '-' = desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> MoonLordDayLogResponse:
    """Moon-nakshatra-lord day log (docs/13 §5.1b, owner — "Moon, Moon
    Nakshatra, Moon Nakshatra lord, [lord's] current place and market that
    day value ... retro also need and power like neesam utcham"; `relation`
    added same day, owner — "add relation moon is 1 moon lor place no in
    that"): every trading day by default (no filter required), narrowed by
    any combination of the lord's own identity/rashi/retrograde/dignity/
    house-from-Moon or the Moon's own rashi/nakshatra that day."""
    if lord is not None and lord.upper() not in GRAHAS:
        raise ApiError(422, "Unprocessable Entity", f"lord must be one of {GRAHAS}")
    if moon_rashi is not None and moon_rashi not in RASHIS:
        raise ApiError(422, "Unprocessable Entity", f"moon_rashi must be one of {RASHIS}")
    if moon_nakshatra is not None and moon_nakshatra not in NAKSHATRAS:
        raise ApiError(422, "Unprocessable Entity", f"moon_nakshatra must be one of {NAKSHATRAS}")
    if lord_rashi is not None and lord_rashi not in RASHIS:
        raise ApiError(422, "Unprocessable Entity", f"lord_rashi must be one of {RASHIS}")
    if lord_dignity is not None and lord_dignity not in DIGNITY_LABELS:
        raise ApiError(
            422, "Unprocessable Entity", f"lord_dignity must be one of {sorted(DIGNITY_LABELS)}"
        )
    try:
        res = run_moon_lord_daylog(
            db,
            underlying=underlying,
            lord=lord,
            moon_rashi=moon_rashi,
            moon_nakshatra=moon_nakshatra,
            lord_rashi=lord_rashi,
            lord_retrograde=lord_retrograde,
            lord_dignity=lord_dignity,
            relation=relation,
            start=start,
            end=end,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro moon-lord day log for {underlying} ({exc})") from exc
    return MoonLordDayLogResponse(**res)


@router.get("/astro/kp-lords/days", response_model=KpLordDayLogResponse)
def astro_kp_lord_days(
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query("-ret", description="d | ret | range; '-' = desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> KpLordDayLogResponse:
    """KP lord day log (docs/13 §5.6.1, owner — "in kp lord day wise needed
    not need time ? like day log"): one row per trading day — the Lagna's
    and the Moon's KP lord chains (sign → star → sub → sub-sub) at the fixed
    09:00 IST snapshot, no intraday time picker needed since there's exactly
    one reading per day. Every trading day by default (no filter required)."""
    from app.astro.kp_timeline import run_kp_lord_daylog

    try:
        res = run_kp_lord_daylog(
            db,
            underlying=underlying,
            start=start,
            end=end,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro kp-lord day log for {underlying} ({exc})") from exc
    return KpLordDayLogResponse(**res)


@router.get("/astro/transit-study/multi", response_model=MultiTransitStudyResponse)
def astro_transit_multi(
    legs: str = Query(
        ...,
        description=(
            'JSON array of {"body": ..., "rashi"?: ..., "nakshatra"?: ..., "retrograde"?: ...}, '
            'e.g. [{"body":"SATURN","rashi":"Meena"},{"body":"RAHU","rashi":"Kumbha"}]'
        ),
    ),
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query("-ret", description="d | ret | range; '-' = desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> MultiTransitStudyResponse:
    """AND-intersection across **multiple** grahas at once (docs/13 §5.1a,
    owner 2026-09-20: "planet rasi naksathiram retrogate like need to add
    more filter default any anny like .. example saturn meenam rahu kumbam
    like") — e.g. days Saturn sat in Meena *and* Rahu sat in Kumbha at
    once. `legs` is a JSON array, each item `{body, rashi?, nakshatra?,
    retrograde?}` — rashi/nakshatra/retrograde default to "any" when
    omitted (the leg's graha still has to have a resolved position that
    day). Same day-log envelope as `/astro/transit-study/days`, except each
    `items` row carries a `positions` list (one per leg) instead of a
    single rashi/nakshatra/retrograde."""
    try:
        parsed = json.loads(legs)
    except json.JSONDecodeError as exc:
        raise ApiError(422, "Unprocessable Entity", f"legs must be valid JSON: {exc}") from exc
    if not isinstance(parsed, list) or not parsed:
        raise ApiError(422, "Unprocessable Entity", "legs must be a non-empty JSON array")
    norm_legs: list[dict] = []
    for leg in parsed:
        if not isinstance(leg, dict) or "body" not in leg:
            raise ApiError(422, "Unprocessable Entity", "each leg needs a body")
        body = str(leg["body"]).upper()
        if body not in GRAHAS:
            raise ApiError(422, "Unprocessable Entity", f"leg body must be one of {GRAHAS}")
        rashi = leg.get("rashi") or None
        if rashi is not None and rashi not in RASHIS:
            raise ApiError(422, "Unprocessable Entity", f"leg rashi must be one of {RASHIS}")
        nakshatra = leg.get("nakshatra") or None
        if nakshatra is not None and nakshatra not in NAKSHATRAS:
            raise ApiError(
                422, "Unprocessable Entity", f"leg nakshatra must be one of {NAKSHATRAS}"
            )
        retrograde = leg.get("retrograde")
        if retrograde is not None and not isinstance(retrograde, bool):
            raise ApiError(422, "Unprocessable Entity", "leg retrograde must be a boolean")
        norm_legs.append(
            {"body": body, "rashi": rashi, "nakshatra": nakshatra, "retrograde": retrograde}
        )
    try:
        res = run_transit_multi_daylog(
            db,
            legs=norm_legs,
            underlying=underlying,
            start=start,
            end=end,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro multi transit study for {underlying} ({exc})") from exc
    return MultiTransitStudyResponse(**res)


@router.get("/astro/transit-study/periods", response_model=TransitPeriodsResponse)
def astro_transit_periods(
    body: str = Query(..., description="SUN|MOON|MARS|MERCURY|JUPITER|VENUS|SATURN|RAHU|KETU"),
    nakshatra: str | None = Query(None, description="one of the 27 nakshatras, e.g. Revati"),
    rashi: str | None = Query(None, description="one of the 12 rashis, e.g. Meena"),
    pada: int | None = Query(None, ge=1, le=4, description="nakshatra quarter, 1-4"),
    group_by: str = Query(
        "nakshatra",
        pattern=r"^(nakshatra|pada)$",
        description="group contiguous days by nakshatra (default) or by nakshatra+pada",
    ),
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    sort: str = Query(
        "-start",
        description=(
            "start | days | nakshatra | rashi | pada | open | close | open_close | "
            "high_low | open_close_pct | high_low_pct; '-' = desc"
        ),
    ),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> TransitPeriodsResponse:
    """Collapse every trading day into contiguous nakshatra-stay periods
    for one graha (docs/13 §5.1a, owner 2026-09-20: "i need aggregate the
    continuos period like select planet natchatram example planet if
    select natcharam group by day1 to day70 low high needed group by
    natchatram their low and high if retrogate is there add also that
    period low and high needed"; refined same day to "natchatraim Period
    Retro oPEN HIGH LOW CLOSE OPEN-CLOSE", then to add "another filter
    natcharam", then to sort by "open close order by", then again to add
    "open→close and high-low need order by", then again to add "add %
    because 1000 25000 value so many differnce so order by price and %
    also need", then again to add "rasi and padam filter", then again to
    add "padam and rasi also in group by", then again to add "period also
    pada wise"). One row per unbroken run of days in the same nakshatra
    (or, with `group_by=pada`, the same nakshatra *and* pada — a finer
    grouping, since a slow graha can spend several days in one pada before
    advancing; every period's `rashis`/`padas` are then always exactly one
    element, since a pada never straddles a rashi the way a nakshatra
    occasionally does), split into a `direct` and a `retro`
    open/high/low/close aggregate — either `null` when the period never
    held that state. `nakshatra` optionally narrows the list to just that
    one nakshatra's own separate historical stays (still one row per
    stay, not pooled). `rashi`/`pada` narrow to periods that held that
    rashi/pada on **any** of their days — periods are grouped by
    nakshatra, not rashi/pada, so a period's own `rashis`/`padas` lists
    can (rarely) carry more than one value each, e.g. a nakshatra that
    straddles a rashi boundary. `sort=rashi`/`pada` order by the first
    entry of each period's already-sorted `rashis`/`padas` list (natural
    zodiacal order for rashi, ascending for pada); `sort=open_close`/
    `high_low` order by the same derived deltas (`close - open`,
    `high - low`) already shown in the frontend table;
    `open_close_pct`/`high_low_pct` are the same deltas expressed as a %
    of that bucket's own open — useful across this dataset's ~26-year
    span, where NIFTY itself has ranged roughly 1,000 to 25,000, so a
    flat point delta isn't comparable across eras. None of the last four
    are new stored fields. `422` on an unknown
    `body`/`nakshatra`/`rashi`/`sort`/`group_by`; `404` if there's no
    overlapping D1/`astro_positions` data for that graha at all."""
    if body.upper() not in GRAHAS:
        raise ApiError(422, "Unprocessable Entity", f"body must be one of {GRAHAS}")
    if nakshatra is not None and nakshatra not in NAKSHATRAS:
        raise ApiError(422, "Unprocessable Entity", f"nakshatra must be one of {NAKSHATRAS}")
    if rashi is not None and rashi not in RASHIS:
        raise ApiError(422, "Unprocessable Entity", f"rashi must be one of {RASHIS}")
    try:
        res = run_transit_periods(
            db,
            body=body,
            underlying=underlying,
            nakshatra=nakshatra,
            rashi=rashi,
            pada=pada,
            group_by=group_by,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro transit periods for {underlying} ({exc})") from exc
    return TransitPeriodsResponse(**res)


@router.get("/astro/days", response_model=DayLogResponse)
def astro_days(
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query(
        "-ret", description="d | ret | range | gap | close | tithi | pada; '-' = desc"
    ),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    weekday: str | None = Query(None, description="0-4 or a day name (Monday…Friday)"),
    weekday_lord: str | None = Query(None),
    month: int | None = Query(None, ge=1, le=12, description="calendar month, 1-12"),
    day: int | None = Query(
        None, ge=1, le=31, description="day of month — pair with month for e.g. 8 Sep every year"
    ),
    tithi: int | None = Query(None, ge=1, le=30),
    paksha: str | None = Query(None, description="Shukla | Krishna"),
    moon_nakshatra: str | None = Query(None),
    moon_nakshatra_lord: str | None = Query(None),
    moon_rashi: str | None = Query(None),
    moon_pada: int | None = Query(None, ge=1, le=4),
    lagna_rashi: str | None = Query(None),
    lagna_nakshatra: str | None = Query(None),
    sun_rashi: str | None = Query(None),
    db: Session = Depends(get_db),
) -> DayLogResponse:
    wd: str | int | None = weekday
    if weekday is not None and weekday.isdigit():
        wd = int(weekday)
    filters = {
        "weekday": wd,
        "weekday_lord": weekday_lord,
        "month": month,
        "day": day,
        "tithi": tithi,
        "paksha": paksha,
        "moon_nakshatra": moon_nakshatra,
        "moon_nakshatra_lord": moon_nakshatra_lord,
        "moon_rashi": moon_rashi,
        "moon_pada": moon_pada,
        "lagna_rashi": lagna_rashi,
        "lagna_nakshatra": lagna_nakshatra,
        "sun_rashi": sun_rashi,
    }
    try:
        res = run_daylog(
            db,
            underlying=underlying,
            start=start,
            end=end,
            filters=filters,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro day log for {underlying} ({exc})") from exc
    return DayLogResponse(**res)


@router.get("/astro/planets/days", response_model=PlanetsDayLogResponse)
def astro_planets_days(
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    moon_nakshatra: str | None = Query(None, description="filter: the Moon's own nakshatra"),
    moon_naklord_rashi: str | None = Query(
        None, description="filter: the Moon's nakshatra-lord's own current rashi ('place')"
    ),
    sort: str = Query("-d", description="d | ret | range | gap; '-' = desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> PlanetsDayLogResponse:
    """All-planets day log (docs/13 §5.2a, owner — "Lagna (Tula) (Venus)
    (sevai)(Chitra 6.25) ... like this need all planet"): rashi / rashi-lord
    / nakshatra / nakshatra-lord / sign-degree for the Lagna and all 9
    grahas, one row per **astro day** — past or future (owner — "ALL PLANET
    ADD NEXT FUTURE DATE ATLEAST 2 OR 3 DATES WITH OUT ohlc gAP"; a future
    day already computed by the astro catch-up's forward buffer has null
    open/high/low/close/gap_pct/ret_pct/range_pct). No filter returns every
    day.

    Two optional filters added 2026-10-23 (owner — "Moon askathra based and
    their naksatra place based"): `moon_nakshatra` (the Moon's own
    nakshatra) and `moon_naklord_rashi` (that nakshatra's ruling lord's own
    current rashi — the lord's "place"). `422` on an unrecognised value."""
    if moon_nakshatra is not None and moon_nakshatra not in NAKSHATRAS:
        raise ApiError(422, "Unprocessable Entity", f"moon_nakshatra must be one of {NAKSHATRAS}")
    if moon_naklord_rashi is not None and moon_naklord_rashi not in RASHIS:
        raise ApiError(422, "Unprocessable Entity", f"moon_naklord_rashi must be one of {RASHIS}")
    try:
        res = run_all_planets_daylog(
            db,
            underlying=underlying,
            start=start,
            end=end,
            moon_nakshatra=moon_nakshatra,
            moon_naklord_rashi=moon_naklord_rashi,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro all-planets day log for {underlying} ({exc})") from exc
    return PlanetsDayLogResponse(**res)


@router.get("/astro/almanac", response_model=AlmanacResponse)
def astro_almanac(
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    start: date | None = Query(None, description="ISO date, inclusive (default: today IST)"),
    end: date | None = Query(None, description="ISO date, inclusive"),
    sort: str = Query("d", description="d | tithi | pada; '-' prefix = desc"),
    limit: int = Query(60, ge=1, le=500),
    offset: int = Query(0, ge=0),
    weekday: str | None = Query(None, description="0-4 or a day name"),
    weekday_lord: str | None = Query(None),
    month: int | None = Query(None, ge=1, le=12),
    day: int | None = Query(None, ge=1, le=31, description="day of month"),
    tithi: int | None = Query(None, ge=1, le=30),
    paksha: str | None = Query(None, description="Shukla | Krishna"),
    moon_nakshatra: str | None = Query(None),
    moon_rashi: str | None = Query(None),
    lagna_rashi: str | None = Query(None),
    sun_rashi: str | None = Query(None),
    db: Session = Depends(get_db),
) -> AlmanacResponse:
    """Every ``astro_days`` row (past **or future**) with its panchang scalars —
    and, where a D1 candle exists, that day's return. Use it to browse the sky
    for days the market hasn't traded yet; each date opens the day screen."""
    wd: str | int | None = weekday
    if weekday is not None and weekday.isdigit():
        wd = int(weekday)
    filters = {
        "weekday": wd,
        "weekday_lord": weekday_lord,
        "month": month,
        "day": day,
        "tithi": tithi,
        "paksha": paksha,
        "moon_nakshatra": moon_nakshatra,
        "moon_rashi": moon_rashi,
        "lagna_rashi": lagna_rashi,
        "sun_rashi": sun_rashi,
    }
    try:
        res = run_almanac(
            db,
            underlying=underlying,
            start=start,
            end=end,
            filters=filters,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise not_found(f"astro almanac ({exc})") from exc
    return AlmanacResponse(**res)


@router.get("/astro/dasha", response_model=DashaResponse)
def astro_dasha(
    minutes: float | None = Query(
        390.0,
        gt=0,
        le=100_000,
        description="session length (minutes) to scale the 120y cycle onto",
    ),
    start_lord: str = Query(
        "Ketu",
        description="mahadasha anchor: Ketu|Venus|Sun|Moon|Mars|Rahu|Jupiter|Saturn|Mercury",
    ),
) -> DashaResponse:
    """The Vimshottari 9x9 mahadasha x antardasha table (docs/13 §5.6).

    Pure arithmetic — the nine lords in fixed 7·20·6·10·7·18·16·19·17 proportion
    (120 years), every cell shown both in years and, when ``minutes`` is given,
    scaled to ``H:MM:SS`` of that session. No chart lookup, no forecast."""
    try:
        return DashaResponse(**vimshottari_grid(minutes, start_lord=start_lord))
    except ValueError as exc:
        raise ApiError(422, "Unprocessable Entity", str(exc)) from exc


@router.get("/astro/dasha/moon", response_model=MoonDashaResponse)
def astro_dasha_moon(
    d: date,
    minutes: float = Query(
        390.0, gt=0, le=100_000, description="session length; replaces the 120-year cycle"
    ),
    levels: int = Query(2, ge=1, le=3, description="1 mahadasha · 2 +antardasha · 3 +pratyantar"),
    session_open: str = Query(
        "09:15",
        pattern=r"^\d{2}:\d{2}$",
        description="IST wall-clock anchor for t=0 (e.g. 09:00 or 09:15)",
    ),
    underlying: str = Query(
        "NIFTY-INDEX", description="echoed back; astro data is not per-underlying"
    ),
    db: Session = Depends(get_db),
) -> MoonDashaResponse:
    """The **Moon-anchored** dasha timeline for one date (`docs/13` §5.6).

    Standard balance-of-dasha math — the Moon's exact sidereal longitude at
    09:00 IST → nakshatra → lord → un-elapsed fraction → the first mahadasha is
    cut to that balance, full periods follow, wrapping to tile the whole
    session — only with ``minutes`` standing in for 120 years. ``session_open``
    just shifts where t=0 sits on the clock. Not the abstract grid
    (`/astro/dasha`); not a different dasha school."""
    try:
        res = moon_dasha_for_day(
            db,
            d=d,
            underlying=underlying,
            cycle_minutes=minutes,
            levels=levels,
            session_open=session_open,
        )
    except ValueError as exc:
        raise ApiError(422, "Unprocessable Entity", str(exc)) from exc
    if res is None:
        raise not_found(f"astro Moon position for {d.isoformat()}")
    return MoonDashaResponse(**res)


@router.get("/astro/days/{d}", response_model=DayDetailResponse)
def astro_day_detail(
    d: date,
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key"),
    db: Session = Depends(get_db),
) -> DayDetailResponse:
    """One date, everything: D1 OHLC, the H1 (hourly) bars for the session, and
    the full 09:00 IST chart (panchang + sidereal positions + Shadbala)."""
    res = day_detail(db, underlying=underlying, d=d)
    if res is None:
        raise not_found(f"astro day {d.isoformat()} for {underlying}")
    return DayDetailResponse(**res)


@router.get("/astro/days/{d}/kp-timeline", response_model=KpTimelineResponse)
def astro_kp_timeline(
    d: date,
    start: str = Query(
        "09:00",
        pattern=r"^\d{2}:\d{2}$",
        description="session start, IST HH:MM (09:00 or later; owner: 'need opening "
        "time 09:00 & 09:15 enough')",
    ),
    end: str = Query("15:40", pattern=r"^\d{2}:\d{2}$", description="session end, IST HH:MM"),
    level: str = Query(
        "sub", pattern=r"^(sub|sub_sub)$", description="bracket on 'sub' | 'sub_sub'"
    ),
    underlying: str = Query("NIFTY-INDEX", description="instrument contract_key for the M1 bars"),
    db: Session = Depends(get_db),
) -> KpTimelineResponse:
    """KP lord chain **change brackets** for the **Lagna** and the **Moon**,
    ``start`` IST → ``end`` (`docs/13` §5.6.1) — a new row whenever either chain's
    lord changes at ``level`` (sub lord, or every sub-sub turn). Each row carries
    both chains, the Parashari natural relation star↔sub within each and Lagna-sub
    ↔ Moon-sub, the sub-lord **house relation** (1-7 / 1-5-9 / …), and — when M1
    bars exist for ``underlying`` on ``d`` — that bracket's open→close market
    move. Sky computed live from the ephemeris; nothing stored."""
    from datetime import UTC, datetime, time, timedelta

    from sqlalchemy import select

    from analytical_core.enums import Timeframe
    from app.astro.kp_timeline import IST, kp_session_timeline
    from app.config import get_settings
    from app.db import models as m

    s = get_settings()
    day_start = datetime.combine(d, time.min, IST).astimezone(UTC)
    day_end = day_start + timedelta(days=1)
    bars: dict[int, tuple[float, float]] = {}
    for ts, o, c in db.execute(
        select(m.OhlcvBar.ts, m.OhlcvBar.open, m.OhlcvBar.close)
        .join(m.Instrument, m.Instrument.id == m.OhlcvBar.instrument_id)
        .where(
            m.Instrument.contract_key == underlying,
            m.OhlcvBar.timeframe == Timeframe.M1,
            m.OhlcvBar.ts >= day_start,
            m.OhlcvBar.ts < day_end,
        )
    ):
        ist = ts.astimezone(IST)
        bars[ist.hour * 60 + ist.minute] = (float(o), float(c))

    try:
        res = kp_session_timeline(
            _kp_engine(),
            d=d,
            lat=s.astro_latitude,
            lon=s.astro_longitude,
            start=start,
            end=end,
            level=level,
            bars=bars or None,
        )
    except ValueError as exc:
        raise ApiError(422, "Unprocessable Entity", str(exc)) from exc
    return KpTimelineResponse(**res)


_KP_ENGINE: object | None = None


def _kp_engine():
    """One shared ephemeris engine for the KP-timeline endpoint (loading the
    Swiss Ephemeris data is not free; reuse it across requests)."""
    global _KP_ENGINE
    if _KP_ENGINE is None:
        from app.astro.ephemeris import AstroEngine

        _KP_ENGINE = AstroEngine()
    return _KP_ENGINE
