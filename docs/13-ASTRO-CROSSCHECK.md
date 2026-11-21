# 13 — Astro Cross-Check (sidereal positions + Shadbala)

**Status:** built 2026-08-30 (owner-authorised). Optional side module. Does **not**
touch `analytical_core`, the deterministic engine, scoring, or the run model.

**Purpose.** Produce a reproducible, local, offline dataset of Vedic (sidereal,
Lahiri) planetary state — one snapshot per weekday — so planetary position and
strength can be joined to market data by calendar date for an *astro × market*
study. This is exploratory research tooling, not part of V1 decision-support
output.

---

## 1. Scope

| | |
|---|---|
| Bodies | Sun, Moon, Mars, Mercury, Jupiter, Venus, Saturn, **Rahu** (mean node), **Ketu** (Rahu + 180°) |
| Zodiac | **Sidereal**, **Lahiri** ayanamsha (`swe.SIDM_LAHIRI` — Indian Calendar Reform Committee / Chitrapaksha) |
| Frame | **Geocentric**, apparent ecliptic longitude of date |
| Instant | **09:00 IST** (`astro_hour_ist`), every **Mon–Fri** (Sat/Sun excluded; NSE trading holidays are *not* excluded) |
| Range | **2000-01-01 → today** (`astro_start_date`); Swiss Ephemeris covers 1800–2399 from the bundled files |
| Location | **19.076090 N, 72.877426 E** (Mumbai) — `astro_latitude` / `astro_longitude` |
| Strength | Classical **Parashari Shadbala** (six balas) for the seven planets; Rahu/Ketu carry no Shadbala |

Location does **not** affect geocentric planetary longitudes; it is used for the
ascendant, sunrise/sunset and the place-dependent Kāla balas, and is stored for
provenance.

## 2. Positions — method

- Engine: **Swiss Ephemeris** via `pysweph` (`import swisseph`), the maintained
  fork of `pyswisseph` — same API, ships a Python 3.13 wheel. **AGPL-3.0**
  (acceptable for internal, non-distributed use; revisit if Analytical is ever
  shipped or hosted for third parties).
- Data files `sepl_18.se1` + `semo_18.se1` (1800–2399 CE) are **bundled** under
  `backend/app/astro/ephe/` → calculation is fully offline and deterministic. No
  Moshier fallback.
- `swe.calc_ut(jd, body, FLG_SWIEPH | FLG_SIDEREAL | FLG_SPEED)`.
- Rahu = `MEAN_NODE`. Ketu = Rahu longitude + 180°, latitude negated. Mean node
  is always retrograde.
- Retrograde = longitudinal speed < 0 (always true for Rahu/Ketu).
- **Rashi** = ⌊lon / 30°⌋. **Degree** = lon mod 30°. **Nakshatra** = ⌊lon / 13°20′⌋.
  **Pada** = ⌊(lon mod 13°20′) / 3°20′⌋ + 1. **Nakshatra lord** = Vimshottari order.
- **Dignity** (D1): exalted / debilitated (within 1° of the deep point),
  moolatrikona, own, else friend / neutral / enemy by natural relationship to the
  sign lord.

## 3. Vargas

`app/astro/vedic.py` computes the classical Parashari divisional sign for the
Saptavarga set — **D1, D2 (Hora), D3 (Drekkana), D7 (Saptamsha), D9 (Navamsha),
D12 (Dwadashamsha), D30 (Trimshamsha)** — used by Shadbala's Saptavargaja
component.

## 4. Shadbala — method and documented choices

Classical six-fold strength (BPHS / B.V. Raman *Graha and Bhava Balas*), in
**virupas** (60 virupa = 1 rupa):

| Bala | Components |
|---|---|
| **Sthāna** | Uccha, Saptavargaja, Oja-Yugma (rasi + navamsha), Kendradi, Drekkana |
| **Dig** | distance of the planet from its powerless bhava cusp / 3 |
| **Kāla** | Nathonnatha, Paksha, Tribhaga, Varsha (15) / Masa (30) / Vara (45) / Hora (60) lords, Ayana, Yuddha |
| **Cheshta** | seeghra-kendra / 3 for Mars–Saturn; Sun ← its Ayana bala; Moon ← its Paksha bala |
| **Naisargika** | fixed ladder 60 · n/7 (Sun 60 … Saturn 8.57) |
| **Drik** | (Σ benefic graha-drishti − Σ malefic graha-drishti) / 4 |

`total_virupa` = Σ of the six; `total_rupa` = /60; `strength_ratio` =
`total_rupa` / required (Sun 5, Moon 6, Mars 5, Mercury 7, Jupiter 6.5, Venus 5.5,
Saturn 5). `ishta_phala` = √(uccha · cheshta); `kashta_phala` = √((60−uccha)·(60−cheshta)).
`rank` 1–7 by `total_virupa` (1 = strongest).

**Documented method choices / simplifications:**

1. Saptavargaja uses the **compound** (natural + temporal) relationship; the
   temporal part is taken from D1 sign positions.
2. Houses for Kendradi and graha-drishti counting are **whole-sign** from the
   lagna rasi. Dig Bala uses **equal-house** cusps from the exact ascendant.
3. Nathonnatha uses **local mean solar time** (equation-of-time omitted;
   ≤ ~1.3 virupa effect).
4. Drik Bala uses the **discrete** Parashari graha-drishti fractions
   (¼, ½, ¾, full) with the planet-specific full aspects (Mars 4/8, Jupiter 5/9,
   Saturn 3/10, all 7th), **not** the continuous Sphuta-drishti curve.
5. Benefic Paksha Bala is **doubled** (per BPHS). Mercury is treated as benefic.
6. **Graha-yuddha** (planetary war, sub-1° conjunction) is **flagged only**
   (`graha_yuddha`); no bala correction is applied — the classical formula is not
   standardised and it bites rarely at a 09:00 snapshot.

These choices are deterministic and reproducible but **will differ in detail from
Jagannatha Hora / Parashara's Light**, which themselves disagree on Tribhaga,
Ayana/Paksha doubling and the drishti curve. Treat the totals as a *consistent
internal strength index*, not as canonical BPHS values.

## 5. Storage & generation

Three side tables, no FK into the market schema, joined to market data by
`as_of_date`:

- **`astro_positions`** (migration `0002`) — one row per `(as_of_date, body)`:
  longitude, latitude, speed, retrograde, rashi (+index), degree, nakshatra
  (+index), pada, nakshatra_lord, dignity, ayanamsha, source. `as_of_ts` = the
  03:30 UTC instant.
- **`astro_shadbala`** (migration `0002`) — one row per `(as_of_date, graha)`:
  the six balas, total virupa/rupa, required, ratio, rank, ishta/kashta,
  `graha_yuddha`, and a `components` JSONB with the full flat virupa breakdown.
- **`astro_days`** (migration `0003`) — one row per date (denormalised scalars
  for the study): `day_name` / `weekday_lord`, **lagna** (ascendant) longitude +
  rashi/nakshatra/pada, Moon rashi/nakshatra/pada/lord, Sun rashi, **tithi** +
  **paksha**, sunrise/sunset, ayanamsha.

Generation (`app/astro/backfill.py`, CLI `analytical-astro`):

```
analytical-astro build                       # 2000-01-01 -> today, weekdays; positions + Shadbala + days
analytical-astro build --start 2023-08-30 --no-shadbala
analytical-astro build --days-only           # (re)build astro_days only
analytical-astro build --resume              # continue after the last stored date
analytical-astro show 2024-01-01             # positions + Shadbala for one date
analytical-astro study --json study.json     # astro x NIFTY-daily descriptive stats
```

Idempotent per key — re-running refreshes. Full 2000→2026 run ≈ 6,955 weekdays
→ ~62.6k position rows + ~48.7k Shadbala rows + ~7.0k day rows, a few minutes,
fully offline.

### 5.4 Daily catch-up (worker)

`analytical-worker serve` keeps the dataset current on its own so the "today"
row is always present without a manual `build`. `app/astro/daily.run_catch_up`
fills every missing weekday from `max(astro_positions.as_of_date)` to today
(IST); `app/worker/scheduler` runs it **once on start** and then on a slow timer
(`astro_catchup_interval_seconds`, default 6 h). It is a separate APScheduler job
(`analytical-astro-catchup`) — offline, deterministic, idempotent, and fully
isolated from the deterministic engine cycle; a failure is logged and never
touches a run. Disable with `astro_daily_catchup=false` (then manage the dataset
only via the CLI). This supersedes the "manual scheduled `--resume`" note in §7.

**Forward buffer added 2026-09-25** (owner — "astro data till oct 1 only i
need everny need to run next one day"): the dataset's original backfill had
been built once through a fixed future ceiling (2026-10-01) so the Almanac's
short forward-looking view (`GET /astro/almanac`) had a few upcoming days to
show; `run_catch_up` itself only ever built *up to* today, never past it, so
as real "today" advanced toward that fixed ceiling the Almanac's lookahead
window was shrinking and would have hit zero once today passed it, with
nothing to refill it — the catch-up job's own design never re-extended the
forward edge. Fixed by having the **live scheduled path** (no explicit
`today=` override) build through `today_ist() + astro_forward_buffer_days`
(new setting, default 7 calendar days) instead of exactly `today_ist()` —
each day that passes, the next catch-up tick adds exactly one more day to
the far end, keeping a constant rolling buffer rather than a fixed one-time
ceiling. An explicit `today=` override (`analytical-astro build`, tests)
is used exactly as given, with no buffer added — this is a live-schedule-only
behaviour. Ephemeris/Panchang positions are a deterministic astronomical
computation with no dependency on anything unobserved, so pre-computing a
few days ahead is not the kind of fabrication hard rule 11 forbids (that
rule is about market bars, a genuinely unknown future value). Tests: 2 new
DB-marked cases in `tests/test_astro_backfill_db.py` (22 total, was 20) —
the live (unmocked `today_ist`) path builds through `today + buffer_days`,
not just `today`; an explicit `today=` override stays exact regardless of
the buffer setting. Backend 760 pass unchanged (DB-marked); ruff/black
clean. Live-verified: restarted the worker process (astro-catchup runs
inside it, no `--reload`), confirmed via its own log
(`astro catch-up: building end=2026-10-02 start=2026-10-02` →
`done dates=1 ... range=2026-10-02..2026-10-02`) and via a direct
`GET /astro/almanac` call — `last` moved from `2026-10-01` to `2026-10-02`,
`total` 5→6, exactly one day added as designed; a repeat call/tick within
the same real day is correctly a no-op (`start > end`), so it won't spam
rebuilds — it only ever advances the far edge once per real calendar day.

### 5.1 The astro × market study (`app/astro/study.py`)

`run_study(session, underlying="NIFTY-INDEX", start=None, end=None)` inner-joins
NIFTY D1 candles to `astro_days` and reports, per bucket, **descriptive
statistics of the same-day close-to-close return** (%): count, mean, median,
population std, % up-days, mean intraday range, cumulative (simple sum), best,
worst. Buckets: weekday, weekday lord, Moon nakshatra, Moon nakshatra lord,
lagna rashi, Moon rashi, tithi, paksha — each against an "all days" baseline.

**This is exploratory description, not prediction.** It reports what the sample
did; it makes no forecast and emits no trading instruction (decision 15). With
~6.6k days and 27 nakshatra / 12 rashi buckets (~250 / ~550 days each), bucket
means are noisy — differences of a few basis points are not significant. Treat
it as a data-exploration surface, not a signal.

### 5.1a Planet-transit study (`app/astro/transit_study.py`, owner-authorised
2026-09-19 — "new screen need to add in astro want to analze Planet select
then place rasi select or natchatiram select based tat period day by market
change need if select Planet saturn and select place meenam and Revathi that
period market ?")

`run_transit_study(session, *, body, underlying="NIFTY-INDEX", rashi=None,
nakshatra=None, retrograde=None)` generalises §5.1's "bucket every day by
the Moon's rashi/nakshatra" to **any** of the nine grahas: for every
trading day it looks up that graha's rashi/nakshatra/retrograde state in
`astro_positions` (the 09:00 IST sidereal snapshot §2/§4) and buckets the
day's close-to-close return accordingly — `by_rashi` (12 buckets),
`by_nakshatra` (27 buckets), `by_retrograde` (2 buckets, "Retrograde" /
"Direct"), and an all-days `baseline`, each a `study.Bucket` (same
shape/fields as §5.1).

**`selected`** answers the owner's literal example directly: with
`body=SATURN&rashi=Meena&nakshatra=Revati`, it is the bucket over days
matching **both** conditions at once (an AND, not two separate reads) —
`None` when no filter is given, or when that graha never actually sat in
the given combination during this underlying's D1 history (a real possible
answer for a slow-moving outer planet against a ~26-year sample, not an
error). **Extended 2026-09-19** (owner — "add another one filtration or
check box is retrograde or not"): a third, independent `retrograde: bool`
filter ANDs into the same `selected` bucket exactly like `rashi`/
`nakshatra` — e.g. `retrograde=true` on top of the Meena/Revati example
narrows Saturn's 87 matching days to the 39 where it was also apparently
moving backward (vakri) that day. Reuses `study.py`'s private `_bucket`/
`_group`/`Bucket` helpers directly rather than duplicating them, and
`vedic.py`'s `GRAHAS`/`RASHIS`/`NAKSHATRAS` for validation and natural
ordering.

Same exploratory-only framing as §5.1: describes what the sample did,
forecasts nothing, emits no trading instruction. Exposed as `GET
/astro/transit-study` (`docs/07` §4.9); frontend: a **"Planet transit"** tab
on the Astro page (planet / rasi / nakshatra / motion selectors, reusing
the same `BucketTable`/`MeanBar` components as the Patterns tab).

**Day-wise view added 2026-09-20** (owner — "the same planet transit day
wise need dont touch this one if i do day wise its should come"): purely
additive first pass — the existing aggregate response (`baseline`/
`by_rashi`/`by_nakshatra`/`by_retrograde`/`selected`) untouched, plus a new
`selected_days: list[TransitDay]` carrying the individual days behind
`selected` (`d`/`ret`/`range`/`rashi`/`nakshatra`/`retrograde`, `[]` under
the same "no filter"/"no match" conditions as `selected`).

**Promoted to a full day log same day** (owner — "i m not able to seen i
need day log like planet transit": the first pass only surfaced days once
a filter narrowed `selected` to something, so picking no filter — the most
common starting point — showed nothing to toggle to). New
`run_transit_daylog(session, *, body, underlying="NIFTY-INDEX", rashi=None,
nakshatra=None, retrograde=None, start=None, end=None, sort="-ret",
limit=50, offset=0)` mirrors `daylog.run_daylog`'s own filter/sort/
paginate/summary shape exactly, but keyed on this graha's rashi/
nakshatra/retrograde instead of the Moon/weekday/tithi set — critically,
**no filter returns every day** for the graha (the same "All days" default
`run_daylog` itself uses), not gated behind picking a rasi/nakshatra/
motion first. Exposed as `GET /astro/transit-study/days` (`docs/07` §4.9).
Frontend: the earlier small embedded toggle was replaced with a top-level
**aggregate / day log** switch, always visible regardless of whether a
filter is picked; "day log" renders a new `TransitDayLog` component — a
from/to date range, a summary panel ("All days" or "This combination"),
and a sortable (date / chg % / range %, clickable headers), paginated
(25/50/100/200, prev/next) table, each date linking to `/astro/day/{d}` —
the same UX as §5.2's Day log tab, just scoped to any graha's own
rasi/nakshatra/motion instead of the Moon's.

**Open-price column added same day** (owner — "add one column market price
that day open"): `TransitDayRow` gained `open: float` (that day's D1 session
open) — `_TRANSIT_SQL` now also selects `d1.open`, threaded through both
`run_transit_study` (`selected_days`) and `run_transit_daylog` (`items`), so
every consumer of `TransitDayRow` carries it, not just the day log table.
`TransitDayLog`'s table gains an **Open** column between motion and
chg %.

**Multi-planet AND filter added same day** (owner — "planet rasi
naksathiram retrogate like need to add more filter default any anny like
.. example saturn meenam rahu kumbam like"): generalises the whole feature
from **one** graha to **N**, each its own independent rashi/nakshatra/
retrograde filter (each defaulting to "any"). New
`run_transit_multi_daylog(session, *, legs, underlying="NIFTY-INDEX",
start=None, end=None, sort="-ret", limit=50, offset=0)` — `legs` is
`[{"body": ..., "rashi": None, "nakshatra": None, "retrograde": None}, …]`;
a day qualifies only when **every** leg's non-`None` fields match that
graha's actual position that day (a `None` field means "any" for that
axis, not "drop the leg" — the leg's graha still has to resolve a position
that day). New `_MULTI_TRANSIT_SQL` joins `astro_positions` once per
distinct requested body (`ap.body in :bodies`, SQLAlchemy expanding
bindparam) and pivots the rows in Python into a per-date
`{body: {rashi, nakshatra, retrograde}}` map before applying the AND.
Exposed as `GET /astro/transit-study/multi?legs=<json>&…` (`docs/07`
§4.9) — `legs` is a JSON array in the query string (no existing endpoint
in this app needed a list-of-objects filter before, so this is the first
one; every other query param here stays a flat scalar). Response mirrors
the single-graha day log's envelope, except each `items` row carries a
`positions: [{body, rashi, nakshatra, retrograde}, …]` list (one per leg,
in the order given) instead of a single rashi/nakshatra/retrograde, since
more than one graha is now in play per row. Frontend: a third
**multi-planet** mode on the Planet transit tab's mode switch — a dynamic
list of leg rows (planet + rasi + nakshatra + motion selectors, "+ add
planet" / "remove", starting with Saturn + Rahu as a nudge toward the
owner's own example), the same from/to date range + sortable/paginated
table pattern as the single-graha day log, but with one table column per
leg (header = that leg's planet name, cell = "rasi · nakshatra (D/R)").
Live-verified on real NIFTY, the owner's literal example: Saturn → Meena,
Rahu → Kumbha narrows from 6,612 (both "any") to exactly **333** historical
days since 2025-05-19; adding a third unconstrained leg (Jupiter, "any")
left the count at 333 unchanged while still resolving and displaying
Jupiter's actual position each day — confirming an unconstrained leg only
adds a display column, never narrows the result.

**Nakshatra-stay periods added same day** (owner — "planet transit day log
one small change need i need aggregate the continuos period like select
planet natchatram example planet if select natcharam group by day1 to
day70 low high needed group by natchatram their low and high if retrogate
is there add also that period low and high needed"): a different shape
from the day log — instead of one row per day, one row per **contiguous
run of days** the graha spent in the *same* nakshatra (the "day1 to
day70" the owner described). New `run_transit_periods(session, *, body,
underlying="NIFTY-INDEX", sort="-start", limit=50, offset=0)` walks the
same `_TRANSIT_SQL` rows in date order and splits them into blocks
wherever the nakshatra changes. No rashi/nakshatra/retrograde filter
params — the whole point is grouping across *every* nakshatra
automatically, not narrowing to one. Exposed as `GET
/astro/transit-study/periods?body=&sort=&limit=&offset=&underlying=`
(`docs/07` §4.9; sort tokens `start`/`days`, later extended to
`nakshatra`).

**Refined to a direct/retro OHLC split same day** (owner — "natchatraim
Period Retro oPEN HIGH LOW CLOSE OPEN-CLOSE", pasting an explicit table
header with a `yes`/`NO` sub-row under `Retro`): each period's days are
now split into exactly two buckets by retrograde flag — `direct` (every
non-retrograde day) and `retro` (every retrograde day), each an
open/high/low/close aggregate: `open` is the chronologically first
matching day's open, `close` the last matching day's close, `high`/`low`
the max/min across every matching day in that bucket. Either can be
`null` when the period never held that state (most periods are entirely
direct). This replaces the earlier `low`/`high`-only period fields and
the nested `retro_periods` list (which modeled *each* retrograde loop as
its own contiguous sub-range) with the simpler two-bucket view the owner's
table asked for — a real design narrowing, not an addition alongside the
old shape. Frontend: a fourth **periods** mode on the Planet transit
tab's mode switch — only the planet selector applies here (the shared
rasi/nakshatra/motion selectors are hidden, with a note explaining why).
A bespoke `<table>` (not the generic `DataTable`, which has no `rowSpan`
support) renders nakshatra/period/days merged with `rowSpan` across 1-2
rows per period — a **Yes** row (retro OHLC) above a **No** row (direct
OHLC), each with its own Open/High/Low/Close plus a computed
**Open→Close** delta (`close − open`, signed and colour-coded) — matching
the owner's pasted column order exactly. Live-verified on real NIFTY:
Saturn resolves to 50 real historical periods since 2000, the longest a
genuine 269-day run (2019-12-27 → 2021-01-22, Uttara Ashadha) whose Yes
row (open 9,348.75 → close 14,371.90, Open→Close +2,199.00) and No row
genuinely differ, confirming the split is real and not a duplicate of the
same figures; the rowSpan merge renders correctly at every period
regardless of whether it has one or two sub-rows.

**Nakshatra sort added same day** (owner — "natchatram order by"): `sort`
gained a third token, `nakshatra` — ordered by the natural zodiacal
sequence (Ashwini..Revati, via `vedic.NAKSHATRAS`'s own index), not
alphabetically, so it reads consistent with every other by-nakshatra
table in this app (§5.1's `by_nakshatra`, the Patterns tab's own
breakdown). Frontend: the nakshatra column header became clickable
(sortable) like the existing period/days headers. Live-verified on real
NIFTY: sorting Saturn's periods by `nakshatra` returns Bharani, Krittika,
Rohini, Mrigashira, Ardra, … Revati in exact zodiacal order, with the
same nakshatra's multiple historical occurrences (e.g. three separate
Purva Bhadrapada stays across different years) grouped adjacently.

**Nakshatra filter + panel reorder same day** (owner — "Pick a planet NEED
TO BE TOP AND ANOTHER FILTER NATCHARAM"): two fixes. (1) The shared
"Pick a planet…" filter panel was rendering *after* the mode-specific
content (`TransitPeriods`/`MultiPlanetTransit`) in JSX order for the
periods/multi modes, unlike aggregate/day-log where it already came
first — moved it to render first unconditionally (still hidden for
`multi`, which has its own picker). (2) `run_transit_periods` gained an
optional `nakshatra` filter — the grouping is still always computed
across *every* nakshatra first (a period never merges across one it
didn't actually sit in), the filter only trims the final list to that one
nakshatra's own separate historical stays, still one row per stay, never
pooled into one. Exposed as `nakshatra=` on `GET
/astro/transit-study/periods` (`docs/07` §4.9; `422` on an unrecognised
value). Frontend: the periods-mode panel now shows planet + nakshatra
selectors (rasi/motion still hidden, since periods still groups across
every nakshatra by default) — reusing the same shared `nakshatra` state
already used by aggregate/day-log. Live-verified on real NIFTY: filtering
Saturn's periods to `nakshatra=Purva Bhadrapada` narrows 50 periods to
exactly 3, each a genuinely separate multi-month stay (2025-10-06,
2024-12-30, 2024-04-08) rather than one merged row.

**High-Low column, open/close sort, and motion relabel same day** (owner —
"hIGH-LOW COLUMN ADD,OPEN CLOSE ORDER BY ,NOW NATCHATRAM SHOWING BUT I NEED
NATCHARAM NORMAL RETRO NORMAL LIKE NEED"): three changes. (1) A **High-Low**
column (`high − low`, purely client-side, no backend change) added between
Low and Close in `TransitPeriods`' table. (2) `sort` gained `open`/`close`
tokens — since a period can carry both a `direct` and a `retro` OHLC row,
sorting falls back to whichever bucket is present, preferring `direct`
when a period has both (`_period_sort_key` in `transit_study.py`); the
Open and Close column headers became clickable like the existing
nakshatra/period/days ones. (3) The Retro column's "Yes"/"No" values were
relabeled **Retrograde**/**Direct** (column header renamed `retro` →
`motion`) — reading "natcharam normal retro normal" as the owner's own
paraphrase for what this app already calls "Retrograde"/"Direct"
everywhere else (`TransitDayLog`'s motion column, `MultiPlanetTransit`'s
position cells), the Yes/No wording on this one table was the actual
inconsistency, not a deliberate choice. Tests: 1 new (22 total in the
file, was 21) — verifies ascending `open` and descending `close` produce
correctly ordered results against the Moon (a fast mover, so enough
distinct periods exist to meaningfully check an order). Live-verified on
real NIFTY: sorting Saturn's periods `-close` correctly places the
highest-closing periods first (Purva Bhadrapada 2025-10-06 at 25,232.50
first); the High-Low column reads correctly against the existing
High/Low columns (e.g. 24,774.30 − 23,116.10 = 1,658.20).

**Per-bucket date range added same day** (owner — "two row there but i
need second row date period need" — the Direct row's Period cell was
blank, rowSpan-merged with the Retrograde row's above it, showing only
the *whole period's* start→end). `PeriodOhlc` gained `start`/`end` — the
chronologically first/last day within that specific bucket (direct or
retro), not the parent period's — since the two subsets genuinely don't
share a date range whenever a retrograde loop sits in the middle of a
stay: the direct days span both *before and after* the loop, so the
direct bucket's own range can be wider than, and overlap with, the retro
bucket's narrower one. `_ohlc_agg` computes it from the same
chronologically-ordered day list it already builds open/close from
(`days[0]["d"]`/`days[-1]["d"]`). Frontend: the Period column stopped
being `rowSpan`-merged (Nakshatra and Days still are, since those two
genuinely are period-level facts) and now shows each row's own
`ohlc.start → ohlc.end`. Live-verified on real NIFTY, the ideal worked
example for this exact scenario: Saturn's Krittika stay (2000-05-12 →
2001-05-21, 258 days) shows Retrograde `2000-09-13 → 2001-01-24` and
Direct `2000-05-12 → 2001-05-21` — the direct row's own range spans the
**entire** period (correctly reflecting that direct days bracket the
retrograde loop on both sides), genuinely different from the retro row's
narrower range, no longer blank.

**Open→Close / High-Low sort added same day** (owner — "open→close and
high-low need order by"): `sort` gained `open_close`/`high_low` tokens —
the same derived deltas the frontend already renders (`close - open`,
`high - low`), not new stored fields. Since a period can carry both a
`direct` and a `retro` row, these resolve on whichever bucket is present,
preferring `direct` when both exist — the same tie-break rule the
`open`/`close` sort tokens already established earlier the same day, now
reused rather than inventing a different one. Tests: 1 new (23 total in
the file, was 22) — ascending `open_close` and descending `high_low`
against the Moon. Frontend: the High-Low and Open→Close column headers
became clickable, same `onSort`/`arrow` pattern as every other sortable
column here. Live-verified on real NIFTY: ascending `high_low` correctly
surfaces the narrowest-range periods first (94.35, 182.05, 296.20,
308.14…); descending `open_close` correctly surfaces the biggest
close-over-open gains first (+2,826.80, +2,704.10, +2,306.10, +2,199.00,
+877.75…).

**High-Low % / Open→Close % added same day** (owner — "add % because 1000
25000 value so many differnce so order by price and % also need"): NIFTY
itself has ranged roughly 1,000 to 25,000+ across this ~26-year dataset,
so a flat point delta from a 2000-era period genuinely isn't comparable
to one from 2025 — a real methodological gap, not a cosmetic one. New
`sort` tokens `open_close_pct`/`high_low_pct` — the same `open_close`/
`high_low` deltas expressed as a % of that bucket's own open, resolved
via the identical `direct`-preferred tie-break rule as every other
OHLC-derived sort token added earlier the same day. Not new stored
fields — pure arithmetic on `open`/`high`/`low`/`close`, already fully
present. Tests: 1 new (24 total in the file, was 23) — ascending
`open_close_pct` and descending `high_low_pct` against the Moon.
Frontend: two new columns, **High-Low %** and **Open→Close %**, right
after their absolute counterparts, both sortable, computed client-side
per row (`(range / open) * 100`, `(delta / open) * 100` — each row uses
*its own* open, not the period's, matching how the absolute columns
already work per row). Live-verified on real NIFTY, the exact scenario
the owner named: sorting descending by `high_low_pct` surfaces **Ardra
(2003-06-09, open 1,046.0)** at 83.98% first — genuinely the largest
proportional range in Saturn's history — ahead of nominally huge
point-range periods like Uttara Ashadha (2019, open 12,172.90, 59.5%)
that a plain point-based sort had ranked first; confirms the percentage
view surfaces a different, more meaningful ranking than the absolute one
across eras of very different index levels.

**Rasi / pada filter added same day** (owner — "Pick a planet and/or a
nakshatra add rasi and padam filter"): periods are grouped by nakshatra,
not rashi/pada, so `rashi`/`pada` narrow the list to periods that held
that rashi/pada on **any** of their days rather than redefining what a
period is. `_TRANSIT_SQL` (shared with `run_transit_study`/
`run_transit_daylog`) gained `ap.pada`; `TransitPeriod` gained `rashis`/
`padas` — the *distinct* rashi/pada values actually seen across the
period's days, since a nakshatra can straddle a rashi boundary (e.g.
Krittika: pada 1 in Mesha, padas 2-4 in Vrishabha) and a long enough stay
can advance through more than one pada. Tests: 2 new (25 total in the
file, was 24) — confirms every period has non-empty `rashis`/`padas`,
that the rashi/pada filters narrow correctly against the unfiltered set
(and combine as an AND), and that a nonexistent rashi yields zero matches
(enum validation stays a router-level 422, not a pure-function concern,
consistent with `nakshatra`/`rashi` elsewhere in this module). Frontend:
the shared "Pick a planet…" panel gained a **pada** selector (1-4) for
periods mode, and the existing **rasi** selector — previously hidden for
periods, shown only for aggregate/day log — is now shown for periods too;
the periods table gained a **Rasi / Pada** column (rowSpan-merged like
Nakshatra/Days, since it's period-level) listing the distinct values
comma-joined. Live-verified on real NIFTY: Krittika resolves to
`rashis: ["Mesha", "Vrishabha"]` — the exact real Vedic pada-boundary
split, not assumed — and filtering Saturn's periods to `rashi=Vrishabha`
narrows 50 periods to exactly 3 (Mrigashira, Rohini, Krittika), matching
a direct API check made before touching the browser; adding `pada=1` on
top left the same 3 periods (each a 250+ day stay that cycled through
every pada), correctly not over-narrowing.

**Rasi / pada sort added same day** (owner — "Padam and rasi als o in
group by"): new `sort` tokens `rashi`/`pada`, alongside the existing
`rashi`/`pada` *filter* params. Since `rashis`/`padas` are per-period
lists (already naturally ordered — rashis by zodiacal order, padas
ascending), the sort key is each period's **first** list element — the
same "pick a representative value from a possibly multi-valued source"
convention already used for the `direct`/`retro` OHLC tie-break earlier
the same day, reused rather than inventing a third rule. `rashi` sorts
by zodiacal order (`Mesha`→`Meena`, matching `RASHIS`), not
alphabetically. Tests: 1 new (26 total in the file, was 25) — confirms
ascending `rashi` and descending `pada` both order correctly against the
unfiltered set. Frontend: the periods table's **Rasi / Pada** header
became two independently-clickable sort triggers ("rasi" / "pada"),
sharing one column; caught and fixed a real event-bubbling bug during
build — an early version put the "rasi" `onClick` on the parent `<th>`
with the "pada" `<span>` nested inside it, so a click on "pada" fired
both handlers and silently re-sorted by rashi instead; fixed by moving
both handlers onto independent child `<span>`s with no handler on the
`<th>` itself. Live-verified on real NIFTY: descending `rashi` correctly
surfaces Meena-rashi periods first (Meena is last in zodiacal order —
Uttara Bhadrapada, Purva Bhadrapada, Revati); descending `pada`
correctly surfaces pada-4 periods first regardless of differing rashi
(Vrischika pada 4, Kumbha pada 4 both appearing at the top), confirming
the pada sort is independent of rashi and the event-bubbling fix holds.

**Pada-wise grouping added same day** (owner — "period also pada wise"):
periods have so far always been grouped by contiguous *nakshatra* stay
only, with a period's own `rashis`/`padas` sometimes holding more than one
value (a nakshatra can straddle a rashi boundary, or a long stay can
advance through several padas). New `group_by` param — `"nakshatra"`
(default, unchanged) or `"pada"` — changes the grouping boundary itself: a
period now also breaks when the pada changes within the same nakshatra,
so a slow graha's long nakshatra stay splits into one row per pada instead
of one row for the whole stay. Since a pada never straddles a rashi
boundary, every period's `rashis`/`padas` are always exactly one element
long under `group_by=pada`. Tests: 2 new (28 total in the file, was 26) —
confirms pada-wise grouping produces at least as many periods as
nakshatra-wise, the total day count is unchanged either way (same days,
just partitioned finer), every pada-wise period carries exactly one rashi
and one pada, no two adjacent pada-wise periods share both the same
nakshatra and the same pada, and an unknown `group_by` value is rejected.
Frontend: a `group by` `nakshatra`/`pada` toggle in the periods panel,
switching both the query and the panel's description text. Live-verified
on real NIFTY: Saturn's periods went from 50 (nakshatra-wise) to **205**
(pada-wise) with the same total day count (6,612) either way; e.g. the
real 87-day Revati stay (nakshatra-wise, `padas: [1, 2]`) split into
separate pada-1 and pada-2 rows under pada-wise grouping, each now
showing exactly one pada. Zero console errors on either screenshot.

**Gold and USD/INR as underlyings** (owner 2026-09-21 — "front ui and astro also need mainly need to astro planet transit
also"): every astro study reads daily bars by `underlying` (a `contract_key`), so the gold reference series
(`GOLD-USD-INDEX`, `GOLD-INR-INDEX`, `USDINR-INDEX`, `GOLDBEES-INDEX`, `MCXGOLD-INDEX`; `docs/07` §4.28) work with **no
change to the study code** — only data + the frontend dropdown. Coverage is the overlap with `astro_positions` (weekdays from
2000-01-03): Gold USD from 2000 (6,750 days), Gold ₹ parity and USD/INR from 2003, Gold BeES from 2007, MCX only ~1 year, so read the
small-sample warning literally on MCX. **Caveats specific to these series:** the single-price ones (LBMA fix, FX close, derived
parity) are stored `O=H=L=C`, so range % is 0 and "gap" equals the whole day's move; the astro 09:00 IST sky is read against a
London PM fix / an FX close that are not simultaneous with it; and the parity series omits Indian duty/GST (use Gold BeES or MCX for
the domestic price). Live check on real data: Saturn in Meena on Gold USD → 372 of 6,750 days, mean +0.11% vs +0.05% baseline,
54.0% up days — descriptive texture, not a signal.

**Fix 2026-09-22** (owner — "Study gold against the planets gold not display the values"): the **periods** mode's `TransitPeriods` component never received the shared `underlying` prop at all — `useAstroTransitPeriods` silently defaulted to `NIFTY-INDEX` regardless of what was selected in the dropdown, so switching to periods mode on any non-NIFTY series (gold included) showed NIFTY's own price levels under the selected series' label. This bug predates gold entirely — periods mode never had a second underlying to test against before, so it went unnoticed until gold's very different price range (~$4,300 vs ~23,000) made the mismatch obvious. The other three modes (aggregate, day log, multi-planet) already threaded `underlying` correctly. Fixed by adding `underlying` to `TransitPeriods`'s props and passing it at the call site, plus into the pagination-reset effect. Live-verified: periods on `GOLD-USD-INDEX` now shows real LBMA levels (e.g. 4,075.00 / 4,663.70 / 4,348.15, matching the loaded CSV exactly) instead of NIFTY's ~23,000s; `vite build` and 26/27 vitest clean (unchanged pre-existing dashboard.test.tsx failure).

### 5.1b Moon nakshatra-lord day log (`app/astro/moon_lord.py`, owner-authorised
2026-09-25 — "new astro screen Moon ,Moon Nakatram ,Moon natchatiram lord
,moon natchiran lord current pace and market that day value in that moon
natchiram retro also need and power like neesam utcham")

A new day log, one row per trading day, joining `astro_positions` to
*itself*: the Moon's own row that day (rashi, nakshatra) plus the row for
the graha that rules the Moon's nakshatra — the Vimshottari "nakshatra
lord", already stored per-day on `astro_positions.nakshatra_lord`. Nothing
here is recomputed: the lord's own current rashi ("current place"),
whether it is retrograde, and its classical dignity ("power" — the owner's
own words for *uccha*/exaltation vs *neecha*/debilitation) are all already
persisted per-day on `astro_positions.dignity` from the daily
backfill/catch-up (§5.4) — this module is purely a two-row self-join plus
the day-log filter/sort/paginate shape §5.1a's `run_transit_daylog`
already established (`d`/`ret`/`range`, sort tokens, `[]` filters = every
day, same "All days" default).

`run_moon_lord_daylog(session, *, underlying="NIFTY-INDEX", lord=None,
moon_rashi=None, moon_nakshatra=None, lord_rashi=None,
lord_retrograde=None, lord_dignity=None, start=None, end=None, sort="-ret",
limit=50, offset=0)` — every filter defaults to "any" (no filter needed to
see every day, matching the "All days" lesson from §5.1a's own day-log
promotion). `lord_dignity` accepts the 7 non-empty labels
`vedic.d1_dignity` returns (`exalted`/`debilitated`/`moolatrikona`/`own`/
`friend`/`neutral`/`enemy`); Rahu/Ketu carry no classical dignity in this
system (`ephemeris.py` stores `""` for them), surfaced as `null`, never a
filterable label. New `GET /astro/moon-lord/days` (`docs/07` §4.9),
registered in the same `astro.py` router. A read view — no factor score,
no version guard, enums module-local. Descriptive — no forecast, no
BUY/SELL, no entry/target/stop (decision 15).

Tests: new `tests/test_astro_moon_lord_db.py` (8, DB-marked) — no-filter
returns every day; the resolved `lord`/`lord_rashi`/`lord_retrograde`/
`lord_dignity` for a sample of real days cross-checked against an
independently hand-written raw SQL self-join (not just structurally
present — the *right* lord's own row); a `lord=` filter is a strict subset
of the unfiltered set on the exact same days; sort + a 1-row-page-matches-
the-full-list's-own-first-row pagination check; bad lord/dignity/sort and
no-data all raise. Backend **760 pass** unchanged (DB-marked, +8 skipped);
ruff/black clean. Frontend: a new **"Moon nakshatra lord"** tab on the
Astro page's segmented control (`AstroStudy.tsx`, alongside
Patterns/Planet transit/Day log/Almanac/Dasha) — `lord` / `power`
(dignity) / `motion` (retrograde) selectors + an optional date range, a
sortable paginated table (Date · Moon · Moon nakshatra · Lord · Lord's
place · Motion · Power · Open · Chg % · Range %), a summary panel, the
same pattern as §5.1a's own `TransitDayLog`. The "power" chip is
colour-coded (exalted emerald, debilitated rose, own/moolatrikona sky,
friend teal, enemy amber, neutral slate, an em-dash for Rahu/Ketu). Live-
verified on real NIFTY: default view resolves every day since 2000
(e.g. `2009-05-18` → Moon in Kumbha/Shatabhisha, lord Rahu, retrograde,
no dignity, +17.74% that day — the biggest single-day NIFTY gain in the
sample); `lord_dignity=exalted` narrows to exactly 16 rare days across 26
years (matching a direct API call made before touching the browser);
`lord=Saturn` + `motion=Retrograde` narrows to 50 days, table correctly
re-sorted; zero console errors across all three screenshots.

**`relation` column added same day** (owner — "add relation moon is 1 moon
lor place no in that"): a Chandra-Lagna-style house count — the nakshatra
lord's house position (1-12) counted with the Moon's own rashi as house
1, using the exact same `((other − planet) % 12) + 1` formula
`vedic.temporal_relation` already applies for its own tatkalika houses,
so `relation == 1` means the lord shares the Moon's own rashi that day.
`_MOON_LORD_SQL` gained `moon.rashi_index`/`lord.rashi_index` (already
stored columns, just not previously selected); new `_house_from_moon()`
computes it, no new ephemeris math. New `relation` filter (1-12) and sort
token on `run_moon_lord_daylog`/`GET /astro/moon-lord/days` (`docs/07`
§4.9), alongside the existing lord/rashi/nakshatra/retrograde/dignity
filters. Tests: 4 new (12 total, was 8) — cross-checked against an
independently hand-written raw SQL self-join (not the module's own
formula); a purely definitional check that `relation=1` rows always have
`moon_rashi == lord_rashi` (a sanity check independent of the arithmetic
itself); sort-by-relation; out-of-range (`0`, `13`) rejected. Backend
**760 pass** unchanged (DB-marked, +4 skipped); ruff/black clean.
Frontend: a new **relation** selector (1-12) in the filter panel and a
sortable **Relation** column in the table, right after "Lord's place".
Live-verified on real NIFTY: `relation=1` narrows 6,616 days to exactly
1,244, every visible row showing the lord's place identical to the Moon's
own rashi (e.g. `2008-01-25` → Moon and Ketu both in Simha); default
unfiltered view shows real relation values (e.g. `2009-05-18` → Moon in
Kumbha, Rahu in Makara → relation 12); zero console errors.

**Pada + house lord columns added 2026-09-28** (owner — "in the naksathiram
need to know one column and house lord place one column"): two additions,
one exposing an existing field and one genuinely new. `moon_pada` (1-4,
the quarter of the nakshatra) was already computed and returned by the API
(from `astro_positions.pada`) but had no table column — the frontend gap
is fixed with a plain **pada** column right after "Moon nakshatra". The
"house lord" is a distinct classical concept from `lord`: the ruler of the
Moon's own **rashi** (sign) that day, not the ruler of its **nakshatra**
(lunar mansion) — e.g. Moon in Kumbha (Aquarius) has house lord Saturn,
Kumbha's classical ruler, which need not be (and usually isn't) the same
graha as the nakshatra lord. `_MOON_LORD_SQL` gained a third self-join: a
`CASE moon.rashi_index ... end` built directly from `vedic.RASHI_LORDS`
(already the single source of truth for the classical sign-lord table, so
the mapping is never hand-duplicated) resolves the house lord's body name,
then joins `astro_positions` again for that graha's own placement the same
day. New `house_lord`/`house_lord_rashi` fields on `MoonLordDay` / the API
row / `GET /astro/moon-lord/days` (`docs/07` §4.9) — read-only additions,
no new filter/sort params (not asked for). Tests: 1 new (13 total, was
12) — cross-checks `house_lord`/`house_lord_rashi` against an
independently hand-written raw SQL `CASE` + self-join (not the module's
own expression). Backend **760 pass** unchanged (DB-marked, +1 skipped);
ruff/black clean. Frontend: new **pada** column and a new **house lord**
column (e.g. "Saturn → Simha") in the day-log table; the filter panel's
footnote explains the lord/house-lord distinction. Live-verified on real
NIFTY via a direct API call before touching the browser (`2009-05-18` →
moon_rashi Kumbha → house_lord SATURN → Simha; `2020-04-07` → moon_rashi
Kanya → house_lord MERCURY → Kumbha; `2004-05-18` → moon_rashi Mesha →
house_lord MARS → Mithuna — each matching `vedic.RASHI_LORDS` by hand),
then confirmed the same values render in the two new columns; zero
console errors.

**One level deeper added 2026-09-29** (owner — "lord lord's place house
lor like add lord naksathira and naksathira lord place and house"): the
same nakshatra-lord idea applied again, but rebased onto the *lord* graha
instead of the Moon. `lord_nakshatra` — the lord's own current nakshatra —
needed no new join at all, since `lord` was already joined; it was just
never selected. A fourth self-join, `sub_lord`, reads `lord.nakshatra_lord`
(the exact same stored column that found `lord` itself off
`moon.nakshatra_lord`, just off the `lord` row instead of the `moon` row)
to get the ruling graha of the lord's own nakshatra, plus its own
`sub_lord_rashi` (place) and `sub_relation` (its house counted with the
*lord's* rashi as house 1, via the exact `_house_from_moon` formula
already used for `relation` — generalised to take a `base`/`other` pair
rather than being Moon-specific, since the math was always generic). New
`lord_nakshatra`/`sub_lord`/`sub_lord_rashi`/`sub_relation` fields on
`MoonLordDay` / the API row / `GET /astro/moon-lord/days` (`docs/07`
§4.9) — again read-only, no new filter/sort params. Tests: 2 new (15
total, was 13) — a raw independently-written triple self-join cross-check
(not the module's own SQL), and a definitional `sub_relation == 1 ⟹
sub_lord_rashi == lord_rashi` check *without* asserting such a row must
occur in the small fixture window (`lord`/`sub_lord` can both be slow
movers, unlike the fast-moving Moon that made the analogous `relation`
test's "must occur" assumption safe). Backend **759 pass** unchanged
(DB-marked, +2 skipped); ruff/black clean. `tsc -p`/`vite build`/`vitest`
clean (39/40, same pre-existing baseline). Frontend: three new columns —
**lord's nakshatra**, **nakshatra's lord** (e.g. "Sun → Vrishabha"), **sub
relation** — placed right after "relation"; the filter panel's footnote
extended to explain the one-level-deeper concept. Live-verified on real
NIFTY via a direct API call, hand-checked against `vedic.NAKSHATRA_LORDS`
before touching the browser (`2009-05-18`: lord RAHU, lord's nakshatra
Uttara Ashadha (index 20, `20 % 9 = 2` → SUN) → sub_lord SUN ✓;
`2004-05-18`: lord VENUS, lord's nakshatra Mrigashira (index 4, `4 % 9 =
4` → MARS) → sub_lord MARS, and since `sub_lord_rashi` (Mithuna) exactly
equals `lord_rashi` (Mithuna), `sub_relation` correctly resolved to `1` —
the one case both hand-computable and directly checkable end to end),
then confirmed the same values render in the three new columns; zero
console errors.

**Lagna added same day** (owner — "moon naksatra lord add lagna/lagna
releation on green color/Moon relation black color"): a third reference
point, alongside the Moon (`relation`) and the lord itself
(`sub_relation`) — `lagna_rashi` (the day's ascendant rashi at 09:00 IST)
and `lagna_relation` (the lord's house counted with the Lagna's own rashi
as house 1, the same `_house_from_moon` formula a third time). The Lagna
isn't a graha, so it isn't in `astro_positions` — joined instead from
`astro_days` (already stores `lagna_rashi`/`lagna_rashi_index` per day
from the same daily backfill), a genuinely different table from every
other join this module has used so far. New `lagna_rashi`/
`lagna_relation` fields, no new filter/sort params (not asked for).
Tests: 2 new (17 total, was 15) — a raw join to `astro_days` (not the
module's own query) cross-checking both fields, and a definitional
`lagna_relation == 1 ⟹ lord_rashi == lagna_rashi` check. Backend **762
pass** unchanged (DB-marked, +2 skipped); ruff/black clean. `tsc -p`/`vite
build`/`vitest` clean (39/40, same baseline). Frontend: a new **Lagna**
column (next to Moon) and a new **Relation (Lagna)** column, coloured
green — the original **Relation (Moon)** column explicitly coloured black
alongside it, so the two house counts (same lord, two different reference
points) read apart at a glance rather than blending into the same grey
default text. Live-verified on real NIFTY, hand-checked before touching
the browser (`2004-05-18`: lagna_rashi Mithuna (index 2), lord_rashi
Mithuna (index 2) → `((2-2)%12)+1 = 1`, matching the live `lagna_relation:
1`; `2009-05-18`: lagna_rashi Mithuna (2), lord_rashi Makara (9) →
`((9-2)%12)+1 = 8`, matching `lagna_relation: 8`), then confirmed the same
values render in the new columns with the correct colours; zero console
errors.

### 5.2 The day log (`app/astro/daylog.py`)

`run_daylog(session, underlying="NIFTY-INDEX", start=None, end=None,
filters=None, sort="-ret", limit=50, offset=0)` returns the **individual days**
behind the buckets, not the aggregate. Same `astro_days ⋈ ohlcv_bars` join; one
row per trading day carrying the date, that day's `ret_pct` (close-to-close),
`range_pct` (high-low vs prior close, intraday only), `gap_pct` (open vs prior
close — the overnight move, added 2026-09-05 to sort/spot big gap-up and
gap-down days against the day's astro conditions), and its 09:00 IST chart
scalars (weekday + lord, tithi + paksha, Moon nakshatra + lord + rashi + pada,
lagna rashi, Sun rashi).

- **Filters** (exact, case-insensitive, all optional): `weekday` (int 0–4 or a
  day name), `weekday_lord`, `month` (1–12, the calendar month), `day` (1–31,
  day of month — pair with `month` for "8 September, every year", ~20 rows over
  the 2000→now dataset), `tithi` (1–30), `paksha`, `moon_nakshatra`,
  `moon_nakshatra_lord`, `moon_rashi`, `moon_pada` (1–4), `lagna_rashi`,
  `sun_rashi`. Passing several together (e.g. August + Wednesday + Rohini, or
  `month=9&day=8`) is how a specific combination is turned into a
  market-performance report. Same `day` filter on `/astro/almanac`.
- **`summary`** — one `study.Bucket` computed over the **entire filtered set**
  (before pagination): `n, mean_ret, median_ret, std_ret, pct_up, mean_range,
  best, worst`. When no day matches, `summary` is zeroed (`n=0`) and `first` /
  `last` are `null` — an empty combination is a valid answer, not an error.
- **`sort`** — `d` / `ret` / `range` / `gap` / `close` / `tithi` / `pada`, `-`
  prefix for descending; default `-ret` (biggest up-days first). `-gap` /
  `gap` surfaces the biggest gap-up / gap-down days first — the way to line up
  a big overnight move against that day's nakshatra, tithi, weekday, etc.
  Applied in Python over the filtered rows, then `offset` / `limit` slice the
  page.

Exposed as `GET /astro/days` (docs/07 §4.9); the frontend Astro page has a
"Day log" view with a filter bar, the `summary` strip, and a paged sortable
table, plus click-through from every Patterns bucket.

### 5.2a All-planets day log (`daylog.run_all_planets_daylog`, owner-authorised
2026-10-01)

One row per trading day (past or future, per the astro forward buffer, `docs/13`
§5.4), carrying rashi / rashi-lord / nakshatra / nakshatra-lord / sign-degree /
KP sub lord / house-from-Lagna / house-from-Moon for the Lagna and all 9
grahas, plus the day's tithi/paksha and, since 2026-10-03, whether each point
sits in today's Tithi Shunya Rashi (`is_shoonya`, row-level `shoonya_rashis`).
Full detail in `docs/07` §4.9 and `docs/08`'s "All planets" paragraph (this
subsection exists so those two cross-references resolve to something).

**Shoonya rashi(s) always shown + two Badhakadhipathi alerts, added
2026-10-12** (owner — "need to add all planets in below tidi need to add
shoonya sign both here its show if planet available only / and add
bathagathibathi sign & lord alert / and add badhagathi bathi based moon
sign"). Two changes:

1. `shoonya_rashis` was already row-level (both void rashis when a tithi has
   two), but the frontend only ever surfaced it indirectly, via each planet's
   own `is_shoonya` flag — visible only on a day some graha happened to be
   sitting there. Frontend-only fix: the void rashi name(s) now render
   unconditionally under the tithi line, no backend change needed.
2. A genuinely new field: **Baadhagaadhipathi** (the badhaka/obstruction
   house + its lord), reckoned from two reference signs — the **Lagna**
   (the default/primary reference the owner named first) and the **Moon**
   (named explicitly) — reusing `vedic.badhaka_from()` exactly as
   `day_detail`'s own "Badhaka & Tithi Shoonyam" panel (`docs/13` §5.3)
   already does for its three references (Lagna/Moon/Moon's nakshatra-lord);
   only the first two were asked for here. New `_badhaka_alert()` helper
   returns a plain `{reference_sign, badhaka_house, badhaka_sign,
   badhaka_lord}` (no `badhaka_lord_house_from_ref` — that panel's extra
   field wasn't requested for this screen). New row fields `badhaka_lagna`/
   `badhaka_moon` (`BadhakaAlert` schema). Frontend: both rendered as
   amber "alert" lines under the date (`Badhaka (Lagna): <sign> → <lord>`,
   `Badhaka (Moon): <sign> → <lord>`), alongside the now-unconditional
   shoonya line. Hand-verified against the classical rule on real data
   (Lagna in Makara → 11th-house badhaka in Vrischika → lord Mars; Moon in
   Vrischika → 9th-house badhaka in Karka → lord Moon). `tests/
   test_astro_daylog_db.py::test_all_planets_daylog_matches_a_raw_join`
   extended in place with a cross-check against `vedic.badhaka_from()` fed
   the raw reference rashi directly — no new test, a strengthening of
   existing coverage. Backend 769 non-DB pass unchanged; ruff/black clean.

**Per-planet badhaka highlighting added same day** (owner — "IN THE COLIMNS
PLANET ALSO NEED HIGH LIGHT DIFFERNT COLOR"). The two row-level badhaka
alerts above name a sign, but didn't flag *which planet* (if any) actually
sits there — the same gap `is_shoonya` already closed for the Tithi Shunya
Rashi concept. `_badhaka_alert()` now returns `(alert_dict, badhaka_sign_index)`
instead of just the dict, so the already-computed badhaka sign can be reused
to flag matching points with no second ephemeris lookup. `_graha_point`/
`_lagna_point` gained `is_badhaka_lagna`/`is_badhaka_moon` (true when that
point's own rashi equals the Lagna-based / Moon-based badhaka sign
respectively — independent flags, since the two references usually land on
different signs but can in principle overlap). New `PlanetDayPoint` fields
of the same names. Live-verified on real data: 2000-01-03's Lagna-based
badhaka sign (Vrischika) correctly flagged *both* Moon and Venus (two
planets genuinely sharing one rashi that day), while the Moon-based badhaka
sign (Karka) independently flagged Rahu — proving the two flags discriminate
correctly rather than only ever lighting up one hard-coded body. Tests:
`test_all_planets_daylog_shape_and_columns` strengthened in place with a
definitional check (`is_badhaka_lagna == (rashi == row's own
badhaka_lagna.badhaka_sign)`) for every point on every row — no new test
count. Backend 769 non-DB pass unchanged; ruff/black clean. Frontend: two
new tags beside the existing rose "`<planet>` shoonya" one — indigo
"`<planet>` badhaka (L)" and cyan "`<planet>` badhaka (M)" — deliberately
different colours from each other and from the shoonya tag, so all three
alert kinds stay visually distinct in a cell that can carry more than one
at once.

**Tags compacted same day** (owner — "(L),(M) ENOUGH AND COLOR BOLD IN THE
PLANET"): dropped the separate "`<planet>` badhaka (L/M)" block lines for a
compact bold `(L)`/`(M)` suffix right beside the rashi word itself — same
indigo/cyan colours, just inline rather than a whole extra line per flag.
The rose shoonya tag (which names the planet, not just a letter) is
unchanged.

**Date-cell alert labels shortened same day** (owner, pasting a before/
after example): `Shoonya:` → `(S):`, `Badhaka (Lagna):` → `Badhaka (L):`,
`Badhaka (Moon):` → `Badhaka (M):` — matching the abbreviated style the
per-planet `(L)`/`(M)` tags just adopted. No data change, label-only.
`Badhaka` itself then abbreviated to `(B)` same day (owner: "Badhaka ->
(B)"): `Badhaka (L):`/`Badhaka (M):` → `(B) L:`/`(B) M:`.

**Shoonya rashi's own lord added same day** (owner — "badaga lord
/shoonya lord little symbol"): `shoonya_rashis` on `PlanetsDayRow` was a
bare `list[str]` of rashi names — changed to `list[ShoonyaRashiLord]`
(`{rashi, lord}`, a clean break rather than a parallel array or a
migration path this soon after shipping, consistent with how this
project has handled small same-day schema reshapes before), each rashi's
classical ruling lord from `vedic.RASHI_LORDS`. Rendered with the same
`→` ("little symbol") the two badhaka lines already use:
`(S): Tula → Venus, Makara → Saturn`. Tests:
`test_all_planets_daylog_tithi_shoonya_matches_the_pure_table` extended
in place — cross-checks the full `{rashi, lord}` list against
`vedic.RASHIS`/`vedic.RASHI_LORDS` fed the raw tithi-void rashi indices
directly, no new test count. Backend 769 non-DB pass unchanged; ruff/
black clean. Hand-verified on real data: Tula→Venus, Makara→Saturn,
Vrischika→Mars, Simha→Sun — all match classical rulership.

**Shoonya tags renamed (SP)/(SS) same day** (owner — "Shoonya planet
(SP)and Shoonya sign(SS)"): the per-planet "`<planet>` shoonya" block
line was compacted the same way the badhaka per-planet tags already
were, dropped for an inline bold rose `(SP)` suffix right beside the
rashi (and the `(L)`/`(M)` badhaka suffixes). The row-level `(S):` alert
label on the date cell renamed `(SS):` to disambiguate from the new
per-planet `(SP)` tag now sitting right next to it visually.

**`(SS)` pairs stacked one per line same day** (owner, pasting a
comma-joined four-rashi example — "/one by one below"): each
`rashi → lord` pair under `(SS):` now renders on its own line rather
than comma-joined on one long line — the same "stack one by one" move
already applied to the O/H/L/C column earlier in this screen's history.

**Default sort changed to date descending same day** (owner — "default
order by need date desc"): `run_all_planets_daylog`'s own default
(when no `sort` is given) was `-ret` (biggest up-day first), the same
convention most other day logs in this app default to — changed to
`-d` (most recent date first) for this screen specifically, matching
the owner's explicit ask; no other day log's default was touched.
Updated in three places that each carry their own default: the router's
`Query("-ret", ...)`, `run_all_planets_daylog`'s own `sort: str = "-ret"`
parameter default, and the frontend's `useState("-ret")`. Tests:
`test_all_planets_daylog_sort_and_date_range` extended in place —
confirms the no-`sort`-given call matches an explicit `sort="-d"` call
row-for-row, not just a reordering guess. Live-verified via a direct
`curl` with no `sort` param before touching the browser:
`sort` echoed `"-d"`, dates `2026-10-19, 2026-10-16, 2026-10-15, ...`.

**Shoonya lord flag added same day** (owner — "shoonya lord note in
planet columns (S) or some color bold"): a *different* concept from
`is_shoonya` — flags the graha that classically **rules** one of today's
void rashi(s), even when it isn't physically sitting there itself (its
own rulership is extended into a blunted sign). New `is_shoonya_lord`
per point, computed as a set-membership check against each graha's own
`body` name, no new ephemeris lookup — always `False` for the Lagna
(never a rashi's ruling lord). **Caught and fixed a real casing bug
before this was done**: the first cut compared `body.lower()` against
`vedic.RASHI_LORDS[ri]` un-upper-cased, but `RASHI_LORDS` stores its
values **upper-case** ("VENUS") on direct inspection, not lower-case as
an earlier `.title()` call elsewhere had suggested (`.title()`
normalises either casing to the same result, which is why that
assumption went unchecked) — the comparison silently always failed,
*and* the test written for it had the identical mismatch baked into its
own `expected_lords` set, so it passed for the wrong reason (`False ==
False`) until checked against real live data, where every planet showed
`is_shoonya_lord: false` regardless of day. Fixed by explicitly
upper-casing both sides of the comparison (the same bug class and fix
pattern as the KP-lord-relation casing bug, §5.1b) and rewriting the
test's own `expected_lords` the same way. Frontend: a new fuchsia bold
`(SL)` suffix beside `(SP)`/`(L)`/`(M)` — a distinct two-letter code and
colour from `(SP)`, since it's a genuinely different reading, and
deliberately not the bare `(S)` the owner floated as an alternative
(which would have collided with `(SS)`/`(SP)` already in use on this
screen). Live-verified post-fix on real data: 2000-01-03's shoonya
rashis are Tula (lord Venus) / Makara (lord Saturn) — Venus and Saturn
now correctly flagged `is_shoonya_lord: true` while each sitting
elsewhere that day (Vrischika, Mesha respectively) — proving the flag
tracks rulership, not occupancy, exactly as intended.

**Same four flags brought onto the Day-detail screen's intraday chart,
2026-10-13** (owner, pasting an All-planets row for a future date — "these
value Market — intraday below need to show this row in the chart below").
Asked via `AskUserQuestion` which of two readings was meant — a new table
under the chart, or enriching the chart's existing planet-places lane with
the same highlighting — since this touches a different screen
(`daylog.day_detail` / `AstroDay.tsx`, not `run_all_planets_daylog`) with
real design tradeoffs either way; owner picked the lane enrichment. Added
`is_shoonya`/`is_shoonya_lord`/`is_badhaka_lagna`/`is_badhaka_moon` to
`day_detail`'s own `positions` entries (new `DayPlanet` fields) — computed
by reusing data this function already builds for its own sibling
`badhaka`/`tithi_shoonya` fields (the `badhaka` list's own `lagna`/`moon`
frame signs, and the already-resolved void-rashi indices/lords), not a
second ephemeris pass. `SessionDashaPlot`'s bottom planet-places lane
(decision 11's one chart exception) gained small coloured dots stacked on
each flagged planet's own vertical tick line — rose (sits in a void
rashi), fuchsia (rules one), indigo (Lagna-based badhaka sign), cyan
(Moon-based) — reusing the exact same four colours the All-planets tab's
`(SP)`/`(SL)`/`(L)`/`(M)` tags already use, deliberately as dots on the
existing tick line rather than more text (the lane is already tight on
horizontal room for 10 bodies). Tests: `test_day_detail_has_market_and_astro`
extended in place — cross-checks every position's four flags against the
same response's own sibling `badhaka`/`tithi_shoonya` fields (not a second
raw query, since both are built from the same read), no new test count.
Backend 769 non-DB pass unchanged; ruff/black clean. `tsc -p`/`vite build`
clean — confirmed via `git stash` that the file's existing TS2532/TS18048
errors (array-indexing / string-split patterns unrelated to this change)
are present at the same count in the committed baseline, none inside the
new code. Live-verified on real data (2000-01-03, BANKNIFTY) via a direct
curl before touching the frontend: Venus and Saturn (lords of that day's
void rashis Tula/Makara) correctly flagged `is_shoonya_lord` while sitting
elsewhere (Vrischika, Mesha), Moon and Rahu correctly flagged
`is_badhaka_lagna`/`is_badhaka_moon` matching the `badhaka` list's own
Vrischika/Karka signs, Lagna and Ketu correctly flagged `is_shoonya` for
sitting in Makara — all six flags independently hand-checked against the
response's own sibling fields.

**Same four flags brought to the existing "Planets — sidereal positions"
table too, same day** (owner — "Market — daily candle below need to show
all planet position on the particular day but not showing previous
command also same"). Asked via `AskUserQuestion` to resolve the ask
precisely: the Day-detail screen already has a "Planets" panel listing
all 10 positions further down the page (not literally under "Market —
daily candle"), and it wasn't yet showing the SP/SL/L/M flags the chart
lane had just gained — owner confirmed "add flags to the existing Planets
panel," not a new/duplicated/relocated one. No backend change (the four
flags were already on each position from the prior turn's work) — the
`planetCols` table's existing "state" column, which already holds
retro/dignity/changed-retrograde badges, gained the same four small
coloured pills — `(SP)`/`(SL)`/`(L)`/`(M)` in rose/fuchsia/indigo/cyan —
plus a one-line legend above the table explaining them, matching the
chart's own legend text. Pure frontend, no schema change. `tsc -p`/`vite
build` clean — same 10 pre-existing `AstroDay.tsx` errors, unchanged
count.

**All-planets row added to the Day-detail screen, same day** (owner —
"Market — intraday below need to add that all planet particular date row
here"). A genuine new display this time, not another flag-only pass: the
exact All-planets day log row — Lagna + 9 grahas, each cell L-H / rashi
(+ SP/SL/L/M) / rashi-lord · nakshatra-lord · nakshatra degree° / Sub lord
/ M-H — rendered directly below the "Market — intraday" chart for the
screen's own date. `day_detail`'s `positions` were missing the two fields
that row needs and `is_shoonya`/etc. didn't already cover: `rashi_lord`
(from `vedic.RASHI_LORDS`) and `sub_lord` (from `kp_chain()`, already
imported in this module) — both one-liners added to every position dict,
Lagna included. Rather than writing a second, divergent rendering of the
same per-point cell on this screen, extracted the existing inline cell
JSX out of `AllPlanetsDayLog` (`AstroStudy.tsx`) into a shared
`frontend/src/features/astro/PlanetCell.tsx` (`PlanetCellData`/
`pointRest`/`PlanetCell`) — the same precedent as the earlier
`KpLordsPanel` extraction. **Caught and fixed a real type mismatch
during the extraction**: the All-planets day log's `PlanetDayPoint.house_
from_lagna`/`_moon` are always non-null there, but `day_detail`'s own
`DayPlanet` types them nullable (`number | null` — a real possibility on
that screen, same reason the existing "Planets" table's `houseOf()`
helper already renders a dash for `null`) — widened `PlanetCellData`'s
two house fields to `number | null` and made `PlanetCell` render a dash
rather than assuming non-null, instead of narrowing day_detail's own type
to match a false assumption. New `AstroDay.tsx` panel, "All planets —
this day", a horizontally-scrollable row of 10 `PlanetCell`s (one per
`d.astro.positions` entry, already in Lagna-then-Sun→Ketu order) with the
same four-colour legend as the chart above it, placed directly after
"Market — intraday" and before "Panchang" — exactly where the owner
pointed. Tests: `test_day_detail_has_market_and_astro` extended in place
— cross-checks every position's `rashi_lord`/`sub_lord` against
`vedic.RASHI_LORDS`/`kp_chain()` directly, no new test count. Backend 769
non-DB pass unchanged; ruff/black clean. `tsc -p`/`vite build` clean —
confirmed via a direct count that `AstroDay.tsx` still has exactly its 10
pre-existing errors and `AstroStudy.tsx` its 1 (plus caught and removed a
genuinely new `PlanetDayPoint`-now-unused-import error the refactor left
behind, before it could ship); `PlanetCell.tsx` itself has zero errors.
Live-verified on real data (2026-10-12, BANKNIFTY): every position's
`rashi_lord` matched classical rulership by hand (Tula→Venus,
Kanya→Mercury, Karka→Moon, Meena→Jupiter, Kumbha→Saturn, Simha→Sun);
confirmed the new panel's title string and the built bundle's hash match
the running `vite preview` before calling it done.

**Moved inside the chart panel, same day** (owner — "good before the
time one div ahead move up" — confirmed via `AskUserQuestion` to mean:
move the row inside the "Market — intraday" panel, right after the chart
and before the hourly-bars table, not as its own separate panel after
the whole intraday section). The row's own `<div className="mb-3">`
wrapper moved from a standalone `Panel` sitting after "Market —
intraday" closes, to directly inside that same panel's `bars.length > 0`
branch, between the `SessionDashaPlot` block and the `MD / AD / PD`
caption — so it now shares the chart's own gating (only shows when
intraday bars exist for the date) rather than always showing
independently. Pure frontend reposition, no new logic. `tsc -p`/`vite
build` clean — same 10/1 pre-existing baseline counts; confirmed the
moved content's own string landed in the bundle and the preview serves
that exact build.

**Row wraps instead of scrolling, same day** (owner — "remove scroll
wrap it row"): the all-planets row's container swapped
`overflow-x-auto` (a horizontal-scroll strip) for `flex-wrap`, so all 10
cells are visible without scrolling, wrapping onto additional lines at
narrower widths. Pure CSS change.

**Previous / Next date navigation added same day** (owner — "in that
screen next previous in link button to move dates"): a plain calendar
±1 day `Link` either side of the date heading — every astro day, not
only trading days, matching how this screen already works for any date
regardless of whether a D1 candle exists. New `shiftDate(iso, days)`
helper (local-time `Date` math, same parsing convention `longDate`
already uses in this file, not UTC) builds the target ISO date; the
`underlying` query param carries over unchanged. Hand-verified the date
math across year boundaries and a leap day (2026-01-01 −1 → 2025-12-31,
2026-12-31 +1 → 2027-01-01, 2024-02-29 +1 → 2024-03-01) before touching
the browser. Pure frontend, no backend change. `tsc -p`/`vite build`
clean — same 10 pre-existing baseline errors; confirmed the new link
labels landed in the bundle and the preview serves that exact build.

**All-planets row made price-independent, same day** (owner — "price
there or not need to show planet details"): the earlier "move inside
the chart panel" turn nested the row inside `bars.length > 0`'s true
branch only, so it silently disappeared on any date with no intraday
bars (e.g. anything before the 2022 M1 floor) even though astro
positions exist for every date regardless of market data. Extracted the
row into its own small `AllPlanetsThisDay({ positions })` component (a
plain null-returning function, not a precomputed JSX variable — needed
to dodge a TS possibly-undefined complaint on `d` at the point a
variable would have been declared) and render it in **both** branches
of the ternary: right after the chart when bars exist (unchanged
placement), and right after the "no bars stored" message when they
don't. Pure frontend reposition/refactor, no backend change — the
underlying data was always there, just not rendered on this path.
Live-verified the exact gap being fixed: 2000-01-03 (BANKNIFTY) has 0
hourly bars and `market.d1: null` but a full 10-position
`astro.positions` — confirmed via a direct curl before touching the
browser. `tsc -p`/`vite build` clean — same 10 pre-existing
`AstroDay.tsx` errors (same codes, shifted lines from the new
component), zero new ones; confirmed the component's own string in the
bundle and the preview serves that exact build.

**`lord_relation_moon` added 2026-10-17** (owner, pasting an All-planets
row and asking for "another one" — "here its Moon naksatra based another
one add moon based also add"; disambiguated via `AskUserQuestion` into
three candidate readings, owner picked "each lord's house counted from
Moon's rashi"). A new value per point on the All-planets day log only (not
day_detail, which wasn't the screen asked about this time): that point's
own nakshatra-lord's house (1-12), counted with the Moon's own rashi as
house 1 — the exact same "relation" concept the Moon nakshatra-lord screen
built back on 2026-09-25 (docs/13 §5.1b), just applied here to *every*
point's own lord instead of only the Moon's. New `_lord_relation_moon()`
helper in `daylog.py` looks the lord graha's own current rashi up in the
already-built `positions` map (the same per-date pivot the badhaka/shoonya
work already threads through this function) rather than a second query —
upper-cased explicitly on both sides of the dict lookup, the same bug class
as the earlier KP-lord-relation and shoonya-lord casing bugs, caught by
pattern-matching those past fixes rather than by a live-data surprise this
time. New `PlanetDayPoint.lord_relation_moon: int` field. The shared
`PlanetCell` (`frontend/src/features/astro/PlanetCell.tsx`) gained it as an
**optional** field — day_detail's own `DayPlanet` positions don't carry it
yet, so the cell only renders a new black "Relation (Moon): `<n>`" line
when the value is present, rather than forcing a day_detail backend change
that wasn't asked for this turn. Tests:
`test_all_planets_daylog_shape_and_columns` gained a range check (1-12) for
every point on every row; `test_all_planets_daylog_matches_a_raw_join`
gained a definitional cross-check for Sun specifically against two further
independently-written raw lookups (the lord's own rashi that day, the
Moon's own rashi) — no new test count, both extended in place. Backend 769
non-DB pass unchanged; ruff/black clean. `tsc -p`/`vite build` clean — same
10/1 pre-existing baseline counts, `PlanetCell.tsx` itself zero. Live-
verified on real data (2000-01-03, BANKNIFTY) via a direct curl before
touching the frontend, hand-checking every one of the 10 points against
the classical formula — including the self-referential case of Mars
ruling its own nakshatra that day (`((10-7)%12)+1 = 4`, matching the live
`lord_relation_moon: 4` exactly) and the Lagna's own lookup through the
shared `positions` map (`((7-7)%12)+1 = 1`, matching `lord_relation_moon:
1`) — all ten matched by hand before the frontend was touched.

### 5.3 The single-day drill-down (`daylog.day_detail`)

`day_detail(session, underlying="NIFTY-INDEX", d=<date>)` gathers one date onto
one screen:

- **market.d1** — that date's D1 bar (`open/high/low/close/volume`, `prev_close`,
  `ret_pct`, `range_pct`), or `null` on a non-trading date.
- **market.hourly** / **market.m15** / **market.m5** — the session's `H1`,
  `M15` and `M5` bars (`ts` bar-open, OHLC, volume), ordered; all aggregated
  from M1, empty before the Jan 2022 M1 floor or for a pre-aggregation gap. The
  day screen's intraday panel switches between them with a **1 hour / 15 min /
  5 min** dropdown. **Extended 2026-09-15 (owner):** the bar table gained
  **`MD` / `AD` / `PD`** columns — the mahadasha / antardasha / pratyantar
  dasha lord running at each bar's own clock time (the frontend looks it up
  client-side from the same `astro.moon_dasha` period tree the session-dasha
  plot draws, by minutes-from-open; no new API field). `frontend/.../astro/AstroDay.tsx`
  `dashaAt()`.
- **astro.day** — the `astro_days` scalars (panchang: weekday + lord, tithi +
  paksha, Moon rashi/nakshatra/pada/lord, lagna rashi/nakshatra/pada, Sun rashi,
  sunrise/sunset, ayanamsha).
- **astro.positions** — the **Lagna** (ascendant) as a synthetic first row
  (`body: "Lagna"`, derived from `astro_days.lagna_longitude` — `retrograde
  false`, `speed_longitude null`) then the nine `astro_positions` rows ordered
  Sun→Ketu (longitude, degree-in-sign, rashi, nakshatra + pada + lord,
  retrograde, speed, dignity). Each also carries the **whole-sign** house it
  holds from **three reference points** — `house_from_lagna` / `house_from_moon`
  / `house_from_sun`, `((rashi_index − reference_rashi_index) mod 12) + 1` — and
  the matching **purushartha trikona** for each: `house_group_lagna` /
  `house_group_moon` / `house_group_sun` ∈ `Dharma` (1·5·9), `Artha` (2·6·10),
  `Kama` (3·7·11), `Moksha` (4·8·12); the group index is just `(house − 1) mod
  4`. The lagna is the classical frame; Moon = Chandra lagna, Sun = Surya lagna.
  Plus `house_from_lagna_deg` / `house_group_lagna_deg` — the **equal house
  anchored on the exact ascendant degree** (Sripati-style):
  `floor(((longitude − day.lagna_longitude) mod 360) / 30) + 1`, so house 1 runs
  from the lagna point for 30°, and a graha a few degrees *before* the lagna
  degree sits in the 12th even when it shares the lagna's sign.
  Plus `house_from_naklord_deg` / `house_group_naklord_deg` (owner-authorised
  2026-09-05) — the same equal-house math anchored on the **exact degree of
  the Moon's current nakshatra-lord** instead of the ascendant: whichever
  graha rules the nakshatra the Moon occupies that day (e.g. Ashlesha/Ayilyam
  → Mercury, Ardra → Rahu, Moola → Ketu — `vedic.NAKSHATRA_LORDS`), looked up
  by name among that day's `astro_positions`; `null` if that lord's own
  longitude isn't resolvable. The reference graha itself changes day to day
  as the Moon moves nakshatra to nakshatra — it is not a fixed point like the
  lagna.
  Each graha also carries a **day-over-day diff** against `astro.prev_date` (the
  previous weekday): `changed_rashi` / `changed_nakshatra` / `changed_pada` /
  `changed_retrograde` (bool) plus the `prev_*` values — so the day screen can
  highlight what shifted since yesterday (a sign / house change, a new
  nakshatra or pada, a retrograde station). All `false` / `null` for the first
  stored row.
- **astro.house_frames** — one entry per frame (`lagna`, `lagna_deg`,
  `naklord_deg`, `moon`, `sun`) `{frame, reference, groups}` where `groups` is
  the four trikonas rolled up `{group, houses, bodies}`. `bodies` lists every
  graha whose house (whole-sign for `lagna`/`moon`/`sun`, degree-based for
  `lagna_deg`/`naklord_deg`) from that reference lands in the trikona; the
  `lagna*` frames also inject a synthetic `"Lagna"` in house 1 (`Dharma`).
  `naklord_deg`'s `reference` is the fixed label `"Moon's nakshatra-lord (by
  degree)"` — the day scalar `moon_nakshatra_lord` names which graha it
  actually is that day; the frame is omitted entirely if that lord's longitude
  isn't resolvable. A compact "where does everything sit relative to the
  lagna / Moon / Sun / Moon's nakshatra-lord" view.
- **astro.shadbala** — the seven `astro_shadbala` rows, ordered by `rank` (the
  six balas in virupas, `total_rupa`, `required_rupa`, `strength_ratio`,
  `ishta`/`kashta`).
- **astro.kp_chains** (added 2026-09-06) — `{ lagna, moon }`, each the
  `dasha.kp_chain` (§5.6.1) `sign → star → sub → sub-sub` for that point's
  longitude (or `null` if the longitude is missing). The Moon's chain also
  rides each `astro.moon_dasha[i].kp_chain`; this pairs it with the Lagna's.
  Frontend: a "KP lords — Lagna & Moon" panel below the Panchang.
- **astro.badhaka** (added 2026-09-08) — the **Baadhagaadhipathi**: one entry
  per reference (`lagna`, `moon`, `naklord` = the Moon's current
  nakshatra-lord), `{frame, reference, reference_sign, movability
  (MOVABLE/FIXED/DUAL), badhaka_house (11/9/7), badhaka_sign, badhaka_lord,
  badhaka_lord_house_from_ref}`. Rule: movable reference sign → 11th house is
  badhaka, fixed → 9th, dual → 7th; the lord of that house's sign is the
  Baadhagaadhipathi. `naklord` collapses onto the Moon frame on days the Moon
  is in one of its own nakshatras. Pure `vedic.badhaka_from`.
- **astro.tithi_shoonya** (added 2026-09-08, extended 2026-09-09) —
  `{chandra_masa, chandra_masa_approx (always true), paksha, tithi (1–30),
  tithi_in_paksha (1–15), tithi_name, shoonya_tithis, is_shoonya,
  shoonya_rashis: [{index, name}], bodies_in_shoonya: [{body, rashi}]}`. Two
  distinct classical checks:
  - **Tithi Shoonya Rashi** — `TITHI_SHOONYA_RASHIS_BY_TITHI` maps each
    tithi-in-paksha (1–15, both pakshas) to the sign(s) held *void* for it
    (owner-supplied table 2026-09-09: Pratipada/Dwadashi → Tula, Makara;
    Chaturdashi → Mithuna, Kanya, Dhanu, Meena; …). `shoonya_rashis` is today's
    set; **`bodies_in_shoonya`** is which of the Lagna / grahas actually sit in
    one today (from `positions`) — the actionable read (that body is blunted).
    Overridable. Tritiya/Trayodashi default to Scorpio+Leo (varies by text).
  - **Masa Shunya Tithi** — `is_shoonya` / `shoonya_tithis` from
    `SHOONYA_TITHIS_BY_MASA` (the Muhurta-shloka list, one/two tithis per amanta
    masa). `chandra_masa` is the **amanta** month, named after the sidereal sign
    the Sun held at the new moon that began it, back-estimated from the current
    Sun–Moon elongation (`vedic.days_since_new_moon`) — a month boundary within
    ~a day of a sankranti can be off, adhika months not split (`chandra_masa_approx`).
    `day.chandra_masa` mirrors it. Needs one cached Swiss-Ephemeris Sun position.
  Pure `vedic.{tithi_shoonya_rashis,is_shoonya_tithi,tithi_name}`. Frontend: the
  "Badhaka & Tithi Shoonyam" panel below the Panchang lists the shoonya rashis,
  the bodies caught in one (rose), and the masa-void-tithi verdict. Descriptive
  — not a forecast.

Returns `None` (→ `404`) only when the date has neither a D1 bar nor an
`astro_days` row. Exposed as `GET /astro/days/{d}` (docs/07 §4.9); the frontend
route `/astro/day/:date` renders it as stacked panels, reached by clicking any
date in the Day log **or the Almanac**. For a **future / untraded** date the
market panels are empty and the panchang / positions / Shadbala panels render
normally — the sky is deterministic, so the drill-down works for any date the
dataset covers (`analytical-astro build --end <future>` extends it; §5).

### 5.5 The almanac (`daylog.run_almanac`)

`run_almanac(session, underlying, start=None, end=None, filters, sort, limit,
offset)` lists **every `astro_days` row** — `astro_days` **left**-joined to D1,
so days the market has not traded (future dates, holidays) are included. `start`
defaults to today (IST) so the natural view is "the sky for the days ahead".
Each item carries the panchang scalars plus `has_candle` and, when true,
`close` / `ret_pct` / `range_pct`. Same text filters as the day log (weekday,
month, tithi, paksha, Moon nakshatra / rashi, lagna, Sun rashi); `sort` ∈ `d`
(default) / `tithi` / `pada`. Exposed as `GET /astro/almanac` (docs/07 §4.9);
the frontend **Almanac** tab renders it as a paged table whose dates open the
drill-down.

### 5.6 Vimshottari dasha grid (`app/astro/dasha.py`)

Pure arithmetic, no DB, no ephemeris — a small deterministic helper, separate
from the study/day-log/almanac reads. The nine lords rule in the fixed
Vimshottari proportion **Ketu 7 · Venus 20 · Sun 6 · Moon 10 · Mars 7 ·
Rahu 18 · Jupiter 16 · Saturn 19 · Mercury 17 = 120 years**. An antardasha
(sub-period) of lord *b* inside the mahadasha of lord *a* lasts
`years[a] · years[b] / 120`.

`vimshottari_grid(total_minutes=390.0, *, start_lord="Ketu") -> dict` returns
the full 9×9 mahadasha × antardasha table. `total_minutes` linearly scales the
120-year cycle onto a session window (the NSE cash session is ≈ 390 min), so
every cell is reported **both** as years (`years`, `years_label` e.g.
`"1y 2m"`) and, when `total_minutes` is given, as `H:MM:SS` of that session
(`minutes`, `hms`). `total_minutes=None` ⇒ years only. `start_lord` rotates the
mahadasha sequence (pass the Moon's nakshatra lord to anchor a real chart);
unknown lord ⇒ `ValueError`. Antardasha **columns** are always the fixed lord
order for grid alignment with a printed panchang; `row.antardasha_sequence`
gives the chronological order within a period (which begins with the period
lord).

Exposed as `GET /astro/dasha?minutes=&start_lord=` (docs/07 §4.9); the frontend
**Dasha** tab renders the grid with a session-length input and a start-lord
selector, each cell showing the scaled time over its year value.

#### 5.6.1 Moon-anchored dasha (`moon_dasha`, `moon_dasha_head`)

The grid above uses an *arbitrary* start lord. The Moon-anchored variant is the
**standard balance-of-dasha calculation** driven off a real day's sky:

```
Moon sidereal longitude (09:00 IST, from astro_positions)
  → nakshatra  = floor(lon / 13°20')                     (27, Ashwini→Ketu)
  → lord       = VIM_ORDER[nakshatra % 9]                 (the running mahadasha)
  → elapsed_fraction = (lon mod 13°20') / 13°20'          (exact, not the pada)
  → md_full    = cycle_minutes · years[lord] / 120
  → balance    = md_full · (1 − elapsed_fraction)         (un-elapsed part)
```

`cycle_minutes` **replaces the 120 years** — 390 or 400, passed explicitly,
never silently defaulted; this is the only non-standard element and it is a
linear rescale, not a different rule. `moon_dasha(moon_longitude, *,
cycle_minutes=390.0, levels=2, session_open="09:15")` returns the headline
scalars plus a `periods` tree that **tiles `[0, cycle_minutes)`**: the first
mahadasha is the `balance` (so `partial=true`), full mahadashas follow in
`VIM_ORDER`, wrapping past the ninth back into the Moon's lord for the leftover
(the elapsed part — it fell before the session opened). `levels` 1/2/3 =
mahadasha / +antardasha / +pratyantar; each level subdivides its parent by the
same `years[x]/120` ratio, and the *first* sub-period of the balance mahadasha
also starts mid-sequence (nested balance — again off the exact Moon position,
not the pada). Every node carries `minutes`/`hms`, `years`/`years_label`, and a
`start_clock`/`end_clock` (`"HH:MM"` IST) anchored on `session_open` — a pure
label shift (`"09:00"` vs `"09:15"` etc.), it does **not** change the sky (always
the 09:00 IST snapshot) or any duration. `moon_dasha_head` is the cheap path —
just the mahadasha + antardasha lords and balances running at session open, for
the day-log column.

The response also carries `kp_chain` (added 2026-09-05) — the **KP lord chain**
for the Moon's exact longitude: `sign_lord → star_lord → sub_lord →
sub_sub_lord` (each with an `_abbr`). `dasha.kp_chain(longitude)` is pure: sign
lord from `RASHI_LORDS`, star lord = the nakshatra lord (= the running
mahadasha), then `_sub_of` walks `VIM_ORDER` from the parent lord cutting the
span into the nine `years[x]/120` proportions — once inside the nakshatra for
the sub, once inside the sub for the sub-sub. Standard KP subdivision, no new
constant.

**Session KP timeline** (`app/astro/kp_timeline.py`, added 2026-09-06).
`kp_session_timeline(engine, *, d, lat, lon, start="09:00", end="15:40",
level="sub")` samples
the sky **minute by minute, `start` IST → `end`**, computing `kp_chain` for the
**Lagna** (`engine.ascendant`, ~1°/4min so its sub / sub-sub lord turn over
through the session) and the **Moon** (`engine.position`, near-static), and
emits one **change bracket** (`start`/`end` `HH:MM`) per stretch during which
neither chain's lord changes at `level` — `"sub"` (the KP-decisive sub lord,
default; ~60 brackets/session) or `"sub_sub"` (every sub-sub turn; ~350). Each
row carries both chains at the bracket start, `star_sub_relation` per chain
(the Parashari natural relation of the sub lord to the star lord —
`vedic.natural_relation`, `friend`/`neutral`/`enemy`; Rahu/Ketu neutral with
all), and `lagna_houses` — the **whole-sign house from the Lagna** (ascendant =
house 1) of the Lagna chain's `sign` / `star` / `sub` lord grahas, e.g.
`11-9-10` (graha rashis off one 09:00 snapshot; the Lagna rashi is the
bracket-start instant, so these numbers step when the Lagna crosses a sign
~2-3× a session). When the endpoint also
loads that date's **M1 bars** for `underlying` (`NIFTY-INDEX` by default), each
bracket gets a `market` — the index's **open→close** move over the bracket
(`open`, `close`, `change`, `change_pct`), `null` where no bar falls in the
window. Sky computed live from the ephemeris, **nothing stored**. `GET
/astro/days/{d}/kp-timeline?start=HH:MM&end=HH:MM&level=&underlying=` (`422`
on `start < 09:00`, `end ≤ start`, a bad time, or a bad `level`). Frontend:
the "KP lords — Lagna & Moon" panel — a scrollable bracket table with a
`09:00/09:15 → 15:30/15:40` dropdown pair, a `sub-lord / sub-sub` toggle,
per-level 〃 de-duplication, a `houses (sign·star·sub)` column, `mkt O→C` +
`price`, and a collapsible session-H1-bars table.

**`start` added 2026-09-29** (owner — "need opening time 09:00 & 09:15
enough"): a session-start parameter, mirroring `MoonDashaPanel`'s own
`09:00`/`09:15` session-open convention exactly — the same two options,
nothing more, since that's what was asked for. Default unchanged (`09:00`);
must be `09:00` or later (the module's one 09:00-snapshot graha-rashi
lookup has no meaning before that) and strictly before `end`.
`_parse_hm` (session-window-aware parsing baked in) split into a plain
`_parse_clock` (format-only) + explicit floor/ordering checks in
`kp_session_timeline` itself, since "valid clock time" and "valid *session*
time" became two different questions once `start` was no longer fixed.
Response gained `start` (echoed back, same convention as `end`). Tests: 3
new in `tests/test_astro_kp_timeline.py` (10 total, was 7, all pure —
real `AstroEngine()` ephemeris, no DB) — `start < 09:00` rejected, `end <=
start` rejected, `start="09:15"` genuinely shifts the first bracket vs the
default and never produces more brackets than the wider default window
(also fixed a pre-existing `E731` lambda-assignment lint in this file
while touching it). Backend **762 pass** (was 759, +3, all non-DB); ruff/
black clean. `tsc -p`/`vite build`/`vitest` clean (39/40, same baseline).
Frontend: the panel's single `09:00 →` label became a second real
`<select>` (`KP_START_OPTS`), passed through to `useAstroKpTimeline`'s new
`start` param (default `"09:00"`, included in the query key). Live-verified
on real NIFTY 2026-09-25: default view's first bracket `09:00-09:04`;
switching the new selector to `09:15` reflowed the whole table to start at
`09:15-09:16` (a genuinely different first bracket, not a relabelled one)
while the end selector and every other control stayed untouched; `start=
08:45` and `start=end` both confirmed `422` live via curl before touching
the browser; zero console errors on both screenshots.

**Surfaced as its own Astro-page tab 2026-09-29** (owner — "another tab need
to in that like KP astrology lord start sub lord with lagna and naksathiram
based two this" — read as: a KP lord/star/sub-lord tab on the main Astro
page, for the two chains this endpoint already computes — Lagna and the
Moon/nakshatra). No backend change at all — `kp_session_timeline` /
`GET /astro/days/{d}/kp-timeline` already did exactly this; the gap was
that the panel only ever rendered inside one specific day's drill-down
(`/astro/day/:date`), never reachable directly from `/astro`. Extracted
`KpLordsPanel` out of `AstroDay.tsx` into its own module,
`frontend/src/features/astro/KpLordsPanel.tsx` (no logic change — a pure
relocation, both call sites verified byte-identical in behaviour), and
added a seventh **"KP lords"** tab to `AstroStudy.tsx`'s segmented control:
a date picker (`KpLordsTab`, defaulting to today IST) wrapping the same
panel with `hourly={[]}` (the collapsible session-H1-bars section is
day-detail-specific and simply doesn't render when the array is empty, no
special-casing needed). `tsc -p`/`vite build`/`vitest` clean (39/40, same
pre-existing baseline; confirmed via `git stash` that `AstroDay.tsx`'s own
10 pre-existing tsc errors are unchanged in count after the extraction).
Live-verified: the new tab renders the full bracket table for today with
real Lagna/Moon chains and market O→C figures, and the original
day-detail panel (`/astro/day/2026-09-25`) still renders identically after
the extraction; zero console errors on either screenshot.

**Day-wise mode added same day** (owner — "in kp lord day wise needed not
need time ? like day log"): the intraday bracket view above needs a date
plus start/end/level to sample the sky minute by minute; the owner instead
wanted the plain "every day, one row, no time picker" shape every other
day log in this app already has. New `run_kp_lord_daylog` (same file) —
**no ephemeris resampling at all**: reads the Moon's 09:00 IST longitude
already stored on `astro_positions` and the Lagna's already stored on
`astro_days.lagna_longitude` (the exact snapshot every other day-level
astro view reads), and runs the module's own pure `dasha.kp_chain()`
against each, once per day rather than once per minute. Same
`{underlying, first, last, total, limit, offset, sort, filters, summary,
items}` envelope every other day log in this app uses (`sort` ∈
`d`/`ret`/`range`; no filter = every day). New `GET
/astro/kp-lords/days?underlying=&start=&end=&sort=&limit=&offset=`
(`KpLordDayRow`/`KpLordDayLogResponse` schemas, reusing the existing
`KpTimelinePoint` shape for each day's `moon`/`lagna` chain — no new chain
schema needed). Tests: new `tests/test_astro_kp_lord_daylog_db.py` (6,
DB-marked) — no-filter returns every day; chains cross-checked against a
raw join to `astro_positions`/`astro_days` fed through the module's own
`kp_chain()` (not the module's SQL); sort + a 1-row-page-matches-the-
full-list's-own-first-row pagination check; a date-range filter narrows
correctly; bad sort and no-data both raise. Backend **762 pass** unchanged
(DB-marked, +6 skipped); ruff/black clean. `tsc -p`/`vite build`/`vitest`
clean (39/40, same baseline). Frontend: a **session / day log** mode
switch on the "KP lords" tab — "session" is the existing bracket view;
"day log" swaps in a new `KpLordDayLog` component (closely mirroring
`TransitDayLog`'s own from/to-date + sortable + paginated `DataTable`
structure, since the owner's own framing was explicitly "like day log")
with **Moon** and **Lagna** columns each rendering the four-lord chain as
one abbreviated string, e.g. `Sa·Ra·Bu·Bu`. Live-verified on real NIFTY:
day-log mode with no filter shows all 6,619 days, default-sorted by chg%
descending, top row `2009-05-18` reading `Sa·Ra·Bu·Bu` (Moon) /
`Bu·Ra·Ke·Sa` (Lagna) — hand-matching a direct API call made before
touching the browser; zero console errors.

Exposed as `GET /astro/dasha/moon?d=&minutes=&levels=&session_open=` (docs/07
§4.9, `404` when no `astro_positions` Moon row for the date, `422` on a bad
`session_open`). The day drill-down (§5.3) embeds a default view under
`astro.moon_dasha` (one entry per basis, 390 and 400, `levels=3`, `09:15`);
the day log (§5.2) carries `dasha_lord` / `dasha_sub_lord` / `dasha_balance_hms`
(390-min basis, at open). Frontend: a "Dasha — Moon-anchored" panel on the day
screen with an **open-time picker (`09:00` / `09:15`) and a session-length
picker (`390` / `400`)** that refetch the endpoint, plus the MD/AD/PD depth
toggle, per-row expand/collapse triangles, and a **"show until" dropdown
(`15:30` / `15:40` / full, default `15:40`)** that hides periods starting at or
after the chosen wall-clock time (view-only, no refetch); and a `dasha @open`
column in the Day-log table. Below the period table it renders the `kp_chain`
as a `sign → star → sub → sub-sub` strip. The panel also shows, for each
period's lord, its **house from the lagna** in both conventions — by exact
degree (equal 30° houses on the ascendant point) and whole-sign — read straight
off that graha's `house_from_lagna_deg` / `house_from_lagna` in the same
response (§5.3), no extra computation.

**Session price path (`SessionDashaPlot`, frontend).** The one chart in V1
(decision 11 narrowed, owner 2026-09-03; line, not candles, extended same day):
a deliberately rough hand-drawn inline SVG — no charting library — on the astro
day screen's intraday panel. It draws the session's **open-price line** (of the
`H1`, `M15` or `M5` bars, whichever the panel's timeframe dropdown selects) on a
`session-minutes-from-09:15` x-axis, with the `level ≥ 1` mahadasha periods as
bands behind it and repeated in a lane below — each mahadasha tagged
**`H<by-degree>/<whole-sign>`**, that lord's house from the lagna on the day
(e.g. a Moon mahadasha on 2026-09-02 reads `Ch H7/8`), plus an **approximate %
move** over the period's clock window (first bar open → last bar close within
it) — then thin antardasha (AD) and pratyantar (PD) lanes. A bottom **planet-places lane** shows the
09:00 IST sky as a 0–360° zodiac strip (12 rashi cells) with each graha — and
the Lagna — plotted at its sidereal longitude, retrograde in red, labels
staggered on collision; the **running mahadasha lord** is picked out in amber
with a dashed link to the Lagna tick labelled with its house from the lagna
(by degree / whole-sign). It is a single daily snapshot, not a session series.
Uses the 390-minute basis. Approximate by intent — H1 is hourly, ~6–7 points
span the session; it exists to read price *against* the dasha and the day's
graha placement, not for precision.

## 6. Cross-check procedure

Before using these numbers in any analysis:

1. **Positions** — spot-check ~10 scattered dates against JPL Horizons
   (subtract the stored `ayanamsha` to compare to tropical) or any Lahiri
   ephemeris. Sub-arcminute agreement is expected.
2. **Shadbala** — reproduce the same date/time/place in **Jagannatha Hora**
   desktop and compare the six balas and the total. Small component differences
   are expected (see §4); a large divergence is a bug.

## 7. Not in scope (yet)

- Bhava Bala, Ashtakavarga, Yogas.
- Dasha beyond pratyantar (§5.6.1 goes mahadasha → antardasha → pratyantar);
  calendar-date dasha (real years/months, not the session rescale); dasha
  wired into scoring.
- Any wiring into scoring. The astro×market join is done ad hoc against the two
  tables (read API: §5.1–5.3).

*(The "append today's snapshot" gap is now closed — see §5.4, the worker daily
catch-up.)*
