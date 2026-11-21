"""Astro x market study response (docs/07 §4.9, docs/13 §5.1). Descriptive
statistics only — no forecast, no execution label."""

from __future__ import annotations

from pydantic import BaseModel, Field


class StudyBucket(BaseModel):
    key: str
    n: int
    mean_ret: float  # % close-to-close, mean over the bucket
    median_ret: float
    std_ret: float  # population std of daily % return
    pct_up: float  # share of up-days, 0-100
    mean_range: float  # % (high-low)/prior close
    total_ret: float  # simple sum of daily % (not compounded)
    best: float
    worst: float


class AstroStudyResponse(BaseModel):
    underlying: str
    first: str  # ISO date
    last: str
    n_days: int
    baseline: StudyBucket
    by_weekday: list[StudyBucket] = Field(default_factory=list)
    by_weekday_lord: list[StudyBucket] = Field(default_factory=list)
    by_moon_nakshatra: list[StudyBucket] = Field(default_factory=list)
    by_moon_nakshatra_lord: list[StudyBucket] = Field(default_factory=list)
    by_lagna_rashi: list[StudyBucket] = Field(default_factory=list)
    by_moon_rashi: list[StudyBucket] = Field(default_factory=list)
    by_tithi: list[StudyBucket] = Field(default_factory=list)
    by_paksha: list[StudyBucket] = Field(default_factory=list)


class TransitDayRow(BaseModel):
    """One individual matching day behind `selected` (owner 2026-09-20:
    "the same planet transit day wise need ... if i do day wise its should
    come") — additive alongside the aggregate `selected` bucket."""

    d: str  # ISO date
    open: float  # that day's session open price
    ret: float  # % close-to-close
    range: float  # % (high-low)/prior close
    rashi: str
    nakshatra: str
    retrograde: bool


class TransitStudyResponse(BaseModel):
    """Planet-transit x market cross-check (docs/13 §5, owner: "select Planet
    saturn and select place meenam and Revathi that period market ?").
    Buckets every trading day by the chosen graha's rashi/nakshatra/
    retrograde state that day (from `astro_positions`); `selected` ANDs
    whichever of `rashi`/`nakshatra`/`retrograde` was asked for — `None`
    when nothing was given, or the combination never occurred in this
    underlying's D1 history."""

    body: str  # SUN | MOON | MARS | MERCURY | JUPITER | VENUS | SATURN | RAHU | KETU
    underlying: str
    first: str  # ISO date
    last: str
    n_days: int
    baseline: StudyBucket
    by_rashi: list[StudyBucket] = Field(default_factory=list)
    by_nakshatra: list[StudyBucket] = Field(default_factory=list)
    by_retrograde: list[StudyBucket] = Field(default_factory=list)
    selected: StudyBucket | None = None
    selected_days: list[TransitDayRow] = Field(default_factory=list)
    selected_rashi: str | None = None
    selected_nakshatra: str | None = None
    selected_retrograde: bool | None = None


class TransitDayLogResponse(BaseModel):
    """The individual days behind a Planet-transit read, as a full sortable
    paginated day log (owner 2026-09-20: "i m not able to seen i need day
    log like planet transit") — same rashi/nakshatra/retrograde filters as
    `TransitStudyResponse.selected`, but `[]` filters return **every** day
    for the graha (like Day log's own "All days"), not gated behind picking
    a filter first."""

    body: str
    underlying: str
    first: str | None = None  # first date in the filtered set
    last: str | None = None
    total: int  # matching days (before pagination)
    limit: int
    offset: int
    sort: str
    filters: dict[str, str] = Field(default_factory=dict)
    summary: StudyBucket  # descriptive stats over the whole filtered set
    items: list[TransitDayRow] = Field(default_factory=list)


class MoonLordDayRow(BaseModel):
    """One trading day's Moon-nakshatra-lord read (owner — "Moon, Moon
    Nakshatra, Moon Nakshatra lord, [lord's] current place and market that
    day value ... retro also need and power like neesam utcham"): the
    Moon's own rashi/nakshatra that day, its nakshatra's ruling graha (the
    Vimshottari lord), *that lord's own* placement the same day, and the
    day's market move."""

    d: str  # ISO date
    open: float  # that day's session open price
    ret: float  # % close-to-close
    range: float  # % (high-low)/prior close
    moon_rashi: str
    moon_nakshatra: str
    moon_pada: int
    lord: str  # the nakshatra's ruling graha
    lord_rashi: str  # that graha's own current placement, same day
    lord_retrograde: bool
    # exalted/debilitated/moolatrikona/own/friend/neutral/enemy; null for Rahu/Ketu
    lord_dignity: str | None = None
    # 1-12: the lord's house counted with the Moon's own rashi as house 1
    # (owner — "add relation moon is 1 moon lor place no in that")
    relation: int
    # the ruler of the Moon's own RASHI (sign) — a different classical concept
    # from `lord` above (ruler of its nakshatra/lunar mansion)
    house_lord: str
    house_lord_rashi: str  # that graha's own current placement, same day
    # one level deeper (owner — "add lord naksathira and naksathira lord
    # place and house"): the lord graha's own nakshatra, and *that*
    # nakshatra's own ruling graha + place + house — the same nakshatra-lord
    # idea applied again, rebased onto the lord instead of the Moon
    lord_nakshatra: str
    sub_lord: str
    sub_lord_rashi: str
    sub_relation: int  # 1-12: sub_lord's house counted with the lord's own rashi as house 1
    # Lagna (owner — "moon naksatra lord add lagna/lagna releation on green
    # color/Moon relation black color"): the day's Lagna rashi (from
    # astro_days, not a graha) + the lord's house counted with the Lagna's
    # own rashi as house 1 — a third reference point alongside Moon (`relation`)
    # and the lord itself (`sub_relation`)
    lagna_rashi: str
    lagna_relation: int


class MoonLordDayLogResponse(BaseModel):
    underlying: str
    first: str | None = None
    last: str | None = None
    total: int
    limit: int
    offset: int
    sort: str
    filters: dict[str, str] = Field(default_factory=dict)
    summary: StudyBucket
    items: list[MoonLordDayRow] = Field(default_factory=list)


class MultiTransitLeg(BaseModel):
    """One graha's filter within a multi-planet transit query — rashi/
    nakshatra/retrograde each default to "any" when omitted."""

    body: str
    rashi: str | None = None
    nakshatra: str | None = None
    retrograde: bool | None = None


class TransitPosition(BaseModel):
    """One leg's *resolved* position on a matching day (as opposed to
    `MultiTransitLeg`, which is the filter that was asked for)."""

    body: str
    rashi: str
    nakshatra: str
    retrograde: bool


class MultiTransitDayRow(BaseModel):
    d: str  # ISO date
    open: float
    ret: float  # % close-to-close
    range: float  # % (high-low)/prior close
    positions: list[TransitPosition] = Field(default_factory=list)


class MultiTransitStudyResponse(BaseModel):
    """AND-intersection across **multiple** grahas at once (owner
    2026-09-20: "planet rasi naksathiram retrogate like need to add more
    filter default any anny like .. example saturn meenam rahu kumbam
    like") — e.g. days Saturn sat in Meena *and* Rahu sat in Kumbha at
    once. Same day-log envelope as `TransitDayLogResponse`, except each
    `items` row carries a `positions` list (one per leg) instead of a
    single rashi/nakshatra/retrograde."""

    underlying: str
    first: str | None = None
    last: str | None = None
    total: int
    limit: int
    offset: int
    sort: str
    legs: list[MultiTransitLeg] = Field(default_factory=list)
    summary: StudyBucket
    items: list[MultiTransitDayRow] = Field(default_factory=list)


class PeriodOhlc(BaseModel):
    """Open/high/low/close aggregated over one subset of days within a
    `TransitPeriod` (its direct days, or its retrograde days). `start`/
    `end` (owner 2026-09-20: "two row there but i need second row date
    period need") are that subset's own first/last matching day — not
    necessarily the same as the parent period's own start/end, since e.g.
    a retrograde loop midway through a stay means the direct days span
    both before *and* after it."""

    start: str  # ISO date
    end: str
    open: float
    high: float
    low: float
    close: float


class TransitPeriod(BaseModel):
    """One contiguous run of days the graha spent in the same nakshatra,
    split into its `direct` and `retro` OHLC (owner 2026-09-20:
    "natchatraim Period Retro oPEN HIGH LOW CLOSE OPEN-CLOSE") — either
    can be `null` when the period never held that state (most periods have
    no retrograde days at all). `rashis`/`padas` (owner 2026-09-20: "add
    rasi and padam filter") are the distinct rashi/pada values seen across
    the period's days — usually one of each, but a nakshatra straddling a
    rashi boundary (or a long enough stay to advance through more than one
    pada) can genuinely show more than one."""

    nakshatra: str
    start: str  # ISO date
    end: str
    days: int
    rashis: list[str] = Field(default_factory=list)
    padas: list[int] = Field(default_factory=list)
    direct: PeriodOhlc | None = None
    retro: PeriodOhlc | None = None


class TransitPeriodsResponse(BaseModel):
    """Nakshatra-stay periods for one graha (owner 2026-09-20: "i need
    aggregate the continuos period like select planet natchatram example
    planet if select natcharam group by day1 to day70 low high needed
    group by natchatram their low and high if retrogate is there add also
    that period low and high needed") — one row per unbroken run of days
    in the same nakshatra, each split into a direct-days and a
    retrograde-days OHLC aggregate."""

    body: str
    underlying: str
    total: int  # period count (before pagination)
    limit: int
    offset: int
    sort: str
    group_by: str = "nakshatra"  # nakshatra | pada (owner 2026-09-21: "period also pada wise")
    items: list[TransitPeriod] = Field(default_factory=list)


class DayLogRow(BaseModel):
    d: str  # ISO date
    month: int  # 1..12
    day: int  # 1..31 (day of month)
    close: float
    prev_close: float
    ret_pct: float  # % close-to-close vs prior day
    range_pct: float  # % (high-low)/prior close, intraday only
    gap_pct: float  # % open vs prior close — the overnight move
    weekday: int  # 0=Mon .. 6=Sun
    day_name: str
    weekday_lord: str
    tithi: int  # 1..30
    paksha: str  # Shukla | Krishna
    moon_nakshatra: str
    moon_nakshatra_lord: str
    moon_rashi: str
    moon_pada: int  # 1..4
    lagna_rashi: str
    lagna_nakshatra: str
    sun_rashi: str
    # Moon-anchored dasha running at session open (390-min basis); null pre-2000
    dasha_lord: str | None = None
    dasha_sub_lord: str | None = None
    dasha_balance_hms: str | None = None


class DayLogResponse(BaseModel):
    underlying: str
    first: str | None = None  # first date in the filtered set
    last: str | None = None
    total: int  # matching days (before pagination)
    limit: int
    offset: int
    sort: str
    filters: dict[str, str] = Field(default_factory=dict)
    summary: StudyBucket  # descriptive stats over the whole filtered set
    items: list[DayLogRow] = Field(default_factory=list)


class PlanetDayPoint(BaseModel):
    """Owner — "Lagna (Tula) (Venus) (sevai)(Chitra 6.25) ... like this need
    all planet": rashi / rashi-lord / nakshatra / nakshatra-lord / degree
    **within the sign** (0-30, not within the nakshatra — confirmed against
    the live DB before building) for one graha or the Lagna."""

    rashi: str
    rashi_lord: str
    degree: float  # 0-30, within the rashi
    nakshatra: str
    nakshatra_lord: str
    # KP (Krishnamurti Paddhati) sub lord of this point's own longitude —
    # one level more decisive than nakshatra_lord (owner — "EACH PLANET SUB
    # LORD NEED TO ADD ON PURPLE COLOR")
    sub_lord: str
    retrograde: bool | None = None  # null for the Lagna (not applicable)
    # whole-sign house (1-12, Bhava) this point occupies counted from the
    # Lagna's own rashi, and again from the Moon's own rashi as house 1 —
    # both trivially 1 for that same point (owner — "lagna based position
    # top row orange and bottom row moon based position")
    house_from_lagna: int
    house_from_moon: int
    # this point's own nakshatra-lord's house (1-12), counted with the
    # Moon's own rashi as house 1 — the same "relation" concept the Moon
    # nakshatra-lord screen already built (docs/13 §5.1b), applied here to
    # every point's own lord — owner: "here its Moon naksatra based another
    # one add moon based also add" (docs/13 §5.2a)
    lord_relation_moon: int
    # true when this point's own rashi is one of today's Tithi Shunya
    # Rashi(s) — owner: "add thithi soonya rasi bold black and planet bold
    # like some color" (docs/13 §5.1c)
    is_shoonya: bool
    # true when this graha classically *rules* one of today's Tithi Shunya
    # Rashi(s), even when it isn't sitting there itself — owner: "shoonya
    # lord note in planet columns (S) or some color bold" (docs/13 §5.2a).
    # Always false for the Lagna, which is never a rashi's ruling lord.
    is_shoonya_lord: bool
    # true when this point's own rashi is the Badhakadhipathi sign reckoned
    # from the Lagna / from the Moon respectively — owner: "in the columns
    # planet also need highlight different color" (docs/13 §5.2a)
    is_badhaka_lagna: bool
    is_badhaka_moon: bool
    # same, reckoned from the Moon's own *current* nakshatra-lord's rashi —
    # the third reference `day_detail`'s own badhaka panel already computes,
    # deliberately deferred here until now — owner: "ADD MOON NATCHATRA LORD
    # BASED BADHAGATHI PATH AND COUNT" (docs/13 §5.2a)
    is_badhaka_naklord: bool
    # fourth reference: the same chain started from the Lagna's own
    # nakshatra instead of the Moon's — owner, walking through a worked
    # example: "moon in purva bhadrapada so naksatra jupiter..jupiter in
    # karka we need to take one lagna and badhagathibathi to take"
    is_badhaka_lagna_naklord: bool


class BadhakaAlert(BaseModel):
    """Baadhagaadhipathi (obstruction house + its lord) reckoned from one
    reference sign — owner: "add bathagathibathi sign & lord alert"
    (docs/13 §5.1c)."""

    reference_sign: str
    badhaka_house: int  # 7 | 9 | 11, by the reference sign's movability
    badhaka_sign: str
    badhaka_lord: str


class ShoonyaRashiLord(BaseModel):
    """One of today's void Tithi Shunya rashis + its classical ruling
    lord — owner: "badaga lord /shoonya lord little symbol" (docs/13
    §5.2a)."""

    rashi: str
    lord: str


class PlanetsDayRow(BaseModel):
    d: str  # ISO date
    # null for a future astro day with no D1 candle yet (owner — "ALL
    # PLANET ADD NEXT FUTURE DATE ATLEAST 2 OR 3 DATES WITH OUT ohlc gAP")
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    gap_pct: float | None = None  # % open vs prior close — the overnight move
    ret_pct: float | None = None  # % close-to-close
    range_pct: float | None = None  # % (high-low)/prior close
    tithi: int  # 1-30
    tithi_name: str  # classical name, e.g. "Chaturdashi"
    paksha: str  # Shukla | Krishna
    # today's void rashi(s) + each one's ruling lord, [] on Purnima/Amavasya
    # — owner: "badaga lord /shoonya lord little symbol" (was a bare
    # list[str] of rashi names until the lord was added)
    shoonya_rashis: list[ShoonyaRashiLord] = Field(default_factory=list)
    # Baadhagaadhipathi reckoned from the Lagna and from the Moon — owner:
    # "add bathagathibathi sign & lord alert / and add badhagathi bathi
    # based moon sign" (docs/13 §5.1c)
    badhaka_lagna: BadhakaAlert
    badhaka_moon: BadhakaAlert
    # third reference: the Moon's own current nakshatra-lord's rashi — owner:
    # "ADD MOON NATCHATRA LORD BASED BADHAGATHI PATH AND COUNT" (docs/13 §5.2a)
    badhaka_naklord: BadhakaAlert
    # fourth reference: same chain, started from the Lagna's own nakshatra
    # — owner, walking through a worked example: "moon in purva bhadrapada
    # so naksatra jupiter..jupiter in karka we need to take one lagna and
    # badhagathibathi to take"
    badhaka_lagna_naklord: BadhakaAlert
    # keyed "lagna","sun","moon","mars","mercury","jupiter","venus","saturn","rahu","ketu"
    planets: dict[str, PlanetDayPoint]


class PlanetsDayLogResponse(BaseModel):
    underlying: str
    first: str | None = None
    last: str | None = None
    total: int
    limit: int
    offset: int
    sort: str
    filters: dict[str, str] = Field(default_factory=dict)
    summary: StudyBucket
    columns: list[str] = Field(default_factory=list)  # planets[] key display order
    items: list[PlanetsDayRow] = Field(default_factory=list)


# -- almanac (the sky for any day, candle or not) --------------------------


class AlmanacRow(BaseModel):
    d: str  # ISO date
    month: int
    day: int  # 1..31 (day of month)
    weekday: int
    day_name: str
    weekday_lord: str
    tithi: int
    paksha: str
    moon_nakshatra: str
    moon_nakshatra_lord: str
    moon_rashi: str
    moon_pada: int
    lagna_rashi: str
    lagna_nakshatra: str
    sun_rashi: str
    sunrise_ts: str | None = None
    sunset_ts: str | None = None
    has_candle: bool
    close: float | None = None
    ret_pct: float | None = None
    range_pct: float | None = None


class AlmanacResponse(BaseModel):
    underlying: str
    first: str | None = None
    last: str | None = None
    total: int
    with_candle: int
    limit: int
    offset: int
    sort: str
    filters: dict[str, str] = Field(default_factory=dict)
    items: list[AlmanacRow] = Field(default_factory=list)


# -- single-day drill-down (docs/13 §5.2) ------------------------------------


class DayD1(BaseModel):
    ts: str | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None
    prev_close: float | None = None
    ret_pct: float | None = None  # % close vs prior close (open-to-close + gap)
    range_pct: float | None = None  # % (high-low) vs prior close — intraday only
    gap_pct: float | None = None  # % open vs prior close — the overnight move


class DayHourBar(BaseModel):
    ts: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None


class DayMarket(BaseModel):
    d1: DayD1 | None = None
    hourly: list[DayHourBar] = Field(default_factory=list)  # H1 bars
    m15: list[DayHourBar] = Field(default_factory=list)  # M15 bars (same session)
    m5: list[DayHourBar] = Field(default_factory=list)  # M5 bars (same session)


class DayChartScalars(BaseModel):
    weekday: int
    day_name: str
    weekday_lord: str
    tithi: int
    paksha: str
    moon_nakshatra: str
    moon_nakshatra_lord: str
    moon_rashi: str
    moon_rashi_index: int
    moon_pada: int
    lagna_longitude: float | None = None  # sidereal ascendant, degrees 0–360
    lagna_rashi: str
    lagna_rashi_index: int
    lagna_nakshatra: str
    lagna_pada: int
    sun_rashi: str
    sun_rashi_index: int
    sunrise_ts: str | None = None
    sunset_ts: str | None = None
    ayanamsha: float | None = None
    chandra_masa: str | None = None  # amanta lunar month (approx — see tithi_shoonya)


class DayPlanet(BaseModel):
    body: str
    longitude: float
    degree: float
    rashi: str
    rashi_index: int
    rashi_lord: str
    nakshatra: str
    nakshatra_index: int
    pada: int
    nakshatra_lord: str
    # KP sub lord of this point's own longitude — the same two fields the
    # All-planets day log's own PlanetDayPoint already has, added here so a
    # single shared PlanetCell can render either (docs/13 §5.2a/§5.3).
    sub_lord: str
    retrograde: bool
    speed_longitude: float | None = None
    dignity: str | None = None
    # whole-sign house counted from each reference point + its trikona group
    house_from_lagna: int | None = None
    house_group_lagna: str | None = None  # Dharma | Artha | Kama | Moksha
    # equal house anchored on the exact lagna degree (Sripati-style)
    house_from_lagna_deg: int | None = None
    house_group_lagna_deg: str | None = None
    # equal house anchored on the exact degree of the Moon's current
    # nakshatra-lord (the reference graha itself changes as the Moon moves
    # nakshatra to nakshatra)
    house_from_naklord_deg: int | None = None
    house_group_naklord_deg: str | None = None
    house_from_moon: int | None = None
    house_group_moon: str | None = None
    house_from_sun: int | None = None
    house_group_sun: str | None = None
    # what shifted since the previous weekday (astro.prev_date)
    prev_rashi: str | None = None
    prev_nakshatra: str | None = None
    prev_pada: int | None = None
    prev_retrograde: bool | None = None
    changed_rashi: bool = False
    changed_nakshatra: bool = False
    changed_pada: bool = False
    changed_retrograde: bool = False
    # same four flags the All-planets day log already shows per point
    # (docs/13 §5.2a) — owner: "need to show this row in the chart below"
    # (the Market — intraday chart's own planet-places lane, not a new
    # table). False for the Lagna on is_shoonya_lord (never a rashi's
    # ruling lord); the other three apply to the Lagna too.
    is_shoonya: bool = False
    is_shoonya_lord: bool = False
    is_badhaka_lagna: bool = False
    is_badhaka_moon: bool = False


class DayHouseGroup(BaseModel):
    group: str  # Dharma (1·5·9) | Artha (2·6·10) | Kama (3·7·11) | Moksha (4·8·12)
    houses: list[int]
    bodies: list[str]  # reference point + grahas whose whole-sign house falls here


class DayHouseFrame(BaseModel):
    frame: str  # lagna | lagna_deg | naklord_deg | moon | sun
    reference: str  # Lagna | Lagna (by degree) | Moon's nakshatra-lord (by degree) | Moon | Sun
    groups: list[DayHouseGroup]


class DayBadhaka(BaseModel):
    frame: str  # lagna | moon | naklord
    reference: str  # Lagna | Moon | Moon's nakshatra-lord (<graha>)
    reference_sign: str
    movability: str  # MOVABLE | FIXED | DUAL  (→ 11th / 9th / 7th is badhaka)
    badhaka_house: int  # 11 | 9 | 7 from the reference
    badhaka_sign: str
    badhaka_lord: str  # the Baadhagaadhipathi
    badhaka_lord_house_from_ref: int | None = None  # where that lord currently sits


class DayShoonyaRashi(BaseModel):
    index: int  # 0–11
    name: str


class DayBodyInShoonya(BaseModel):
    body: str
    rashi: str


class DayTithiShoonya(BaseModel):
    chandra_masa: str | None = None  # amanta lunar month
    chandra_masa_approx: bool = True
    paksha: str
    tithi: int  # 1–30
    tithi_in_paksha: int  # 1–15
    tithi_name: str = ""
    shoonya_tithis: list[int] = Field(default_factory=list)  # void tithis (1–15) this masa
    is_shoonya: bool = False
    # rashi(s) held void for this tithi + which bodies (Lagna / grahas) sit in one today
    shoonya_rashis: list[DayShoonyaRashi] = Field(default_factory=list)
    bodies_in_shoonya: list[DayBodyInShoonya] = Field(default_factory=list)


class DayShadbala(BaseModel):
    graha: str
    sthana_bala: float
    dig_bala: float
    kala_bala: float
    cheshta_bala: float
    naisargika_bala: float
    drik_bala: float
    total_virupa: float
    total_rupa: float
    required_rupa: float
    strength_ratio: float
    rank: int
    ishta_phala: float
    kashta_phala: float
    graha_yuddha: bool


class DayAstro(BaseModel):
    day: DayChartScalars | None = None
    positions: list[DayPlanet] = Field(default_factory=list)
    shadbala: list[DayShadbala] = Field(default_factory=list)
    house_frames: list[DayHouseFrame] = Field(default_factory=list)  # from lagna / Moon / Sun
    prev_date: str | None = None  # previous weekday the `changed_*` flags compare to
    # Moon-anchored dasha timeline, one entry per session-length basis (390, 400)
    moon_dasha: list[MoonDasha] = Field(default_factory=list)
    kp_chains: DayKpChains | None = None  # KP lord chain for the Lagna and the Moon
    badhaka: list[DayBadhaka] = Field(default_factory=list)  # from Lagna / Moon / Moon-nak-lord
    tithi_shoonya: DayTithiShoonya | None = None  # Masa Shunya Tithi check


class DayDetailResponse(BaseModel):
    date: str
    underlying: str
    market: DayMarket
    astro: DayAstro


# -- Vimshottari dasha (docs/13 §5.6) --------------------------------------


class DashaCell(BaseModel):
    lord: str
    abbr: str
    years: float
    years_label: str  # e.g. "1y 2m"
    minutes: float | None = None
    hms: str | None = None  # e.g. "0:03:48"


class DashaRow(BaseModel):
    lord: str
    abbr: str
    years: float
    years_label: str
    minutes: float | None = None
    hms: str | None = None
    antardashas: list[DashaCell] = Field(default_factory=list)  # fixed lord order (grid)
    antardasha_sequence: list[str] = Field(default_factory=list)  # chronological (from the MD lord)


class DashaResponse(BaseModel):
    total_years: int  # 120
    total_minutes: float | None = None
    total_hms: str | None = None
    start_lord: str
    order: list[str]  # mahadasha sequence from start_lord
    abbr: dict[str, str]
    years: dict[str, int]
    rows: list[DashaRow] = Field(default_factory=list)


# -- Moon-anchored dasha (balance-of-dasha compressed onto a session) ------


class MoonDashaPeriod(BaseModel):
    lord: str
    abbr: str
    level: int  # 1 mahadasha · 2 antardasha · 3 pratyantar
    start_min: float  # minutes from session open
    end_min: float
    minutes: float
    hms: str  # e.g. "0:08:08"
    start_clock: str  # "HH:MM" IST, session-open-anchored
    end_clock: str
    years: float  # same ratio, expressed in Vimshottari years
    years_label: str
    partial: bool  # entered or left mid-stream (balance / session edge)
    children: list[MoonDashaPeriod] = Field(default_factory=list)


class KpChain(BaseModel):
    """The KP lord chain for one sidereal longitude — each level cuts the one
    above by the Vimshottari proportions (docs/13 §5.6.1)."""

    sign_lord: str
    sign_lord_abbr: str
    star_lord: str  # = the nakshatra lord (for the Moon, also the running mahadasha)
    star_lord_abbr: str
    sub_lord: str
    sub_lord_abbr: str
    sub_sub_lord: str
    sub_sub_lord_abbr: str


class DayKpChains(BaseModel):
    """KP chains for the day's two reference points."""

    lagna: KpChain | None = None
    moon: KpChain | None = None


class KpTimelinePoint(KpChain):
    longitude: float  # sidereal, this instant
    star_sub_relation: str  # friend | neutral | enemy — sub lord to star lord


class LagnaHouses(BaseModel):
    """Whole-sign house from the Lagna (ascendant = 1) of the Lagna chain's
    sign / star / sub lord grahas — e.g. 11 / 9 / 10."""

    sign: int | None = None
    star: int | None = None
    sub: int | None = None


class KpBracketMarket(BaseModel):
    open: float
    close: float
    change: float  # close − open, over the bracket
    change_pct: float | None = None


class KpTimelineRow(BaseModel):
    start: str  # "HH:MM" IST — first minute of this bracket
    end: str  # "HH:MM" IST — first minute of the next bracket (or the session end)
    lagna: KpTimelinePoint
    moon: KpTimelinePoint
    lagna_houses: LagnaHouses  # sign / star / sub lord's house from the Lagna
    market: KpBracketMarket | None = None  # bracket open→close move, when M1 bars exist


class KpTimelineResponse(BaseModel):
    date: str
    # "HH:MM" IST — session start; added 2026-09-29, owner: "need opening
    # time 09:00 & 09:15 enough" (09:00 or later)
    start: str
    end: str  # "HH:MM" IST — session end
    level: str  # "sub" | "sub_sub" — the lord level brackets are cut on
    rows: list[KpTimelineRow] = Field(default_factory=list)  # KP-chain change brackets


class KpLordDayPoint(KpTimelinePoint):
    """A `KpTimelinePoint` plus a relation for **every** chain lord (owner —
    "add kp lord day log put releation lagna and moon based", widened same
    day — "Lagna Sign star sub syb relation needed ... i need moon based
    all the ... lagna based all the relation"): each of
    `sign_lord`/`star_lord`/`sub_lord`/`sub_sub_lord`'s own current rashi
    counted with this same point's own rashi as house 1 — the
    Moon-nakshatra-lord screen's "relation" concept, applied here to every
    lord in the chain rather than just the sub lord."""

    sign_lord_relation: int
    star_lord_relation: int
    sub_lord_relation: int
    sub_sub_lord_relation: int


class KpLordDayRow(BaseModel):
    """One trading day's KP lord chains (owner — "in kp lord day wise needed
    not need time ? like day log"): the fixed 09:00 IST snapshot, not an
    intraday bracket sweep — one row, not many."""

    d: str  # ISO date
    open: float
    ret: float  # % close-to-close
    range: float  # % (high-low)/prior close
    moon: KpLordDayPoint
    lagna: KpLordDayPoint


class KpLordDayLogResponse(BaseModel):
    underlying: str
    first: str | None = None
    last: str | None = None
    total: int
    limit: int
    offset: int
    sort: str
    filters: dict[str, str] = Field(default_factory=dict)
    summary: StudyBucket
    items: list[KpLordDayRow] = Field(default_factory=list)


class MoonDasha(BaseModel):
    calculation_method: str  # "MOON_BASED"
    subdivision_minutes: float  # 390 | 400 | configured — replaces the 120 years
    cycle_years: int  # 120
    levels: int
    session_open: str  # "09:15"
    moon_longitude: float  # sidereal, degrees
    nakshatra: str
    nakshatra_index: int
    pada: int
    position_in_nakshatra_deg: float  # 0–13.333
    elapsed_fraction: float  # of the nakshatra the Moon has crossed
    remaining_fraction: float
    dasha_lord: str  # the Moon's nakshatra lord — the running mahadasha
    dasha_lord_abbr: str
    balance_minutes: float  # un-elapsed part of the ruling mahadasha
    balance_hms: str
    balance_years: float
    balance_years_label: str
    order: list[str]  # mahadasha sequence from the Moon's lord
    abbr: dict[str, str]
    years: dict[str, int]
    kp_chain: KpChain | None = None  # sign → star → sub → sub-sub for the Moon
    periods: list[MoonDashaPeriod] = Field(default_factory=list)


class MoonDashaResponse(MoonDasha):
    date: str
    underlying: str


MoonDashaPeriod.model_rebuild()
DayAstro.model_rebuild()  # resolves the forward ref to MoonDasha (defined after it)
