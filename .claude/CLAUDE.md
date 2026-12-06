# CLAUDE.md — Working Agreement for the "Analytical" Repo

Guidance for future Claude Code sessions and human contributors. Read it first.
Keep it current.

---

## 1. What this project is

**Analytical** is a web-based **analytical decision-support system** for NSE
(Indian) index and derivatives markets. It ingests market data on an intraday
schedule, runs a deterministic analysis engine, normalises each analysis into a
factor score, and combines those into a composite score with a confidence value
and a deterministic explainable hint. Results are exposed through a REST API and
a table-based React UI.

**V1 has no charts** — one narrow exception (owner, 2026-09-03): a single rough
inline SVG on the astro day screen (see decision 11 / §3b). Everything else is
numeric and tabular.

**The scoring engine is not an execution system.** It never emits BUY / SELL /
entry / exit / target / stop. Its discrete outputs are analytical labels:
`STRONG_BEARISH, BEARISH, NEUTRAL, BULLISH, STRONG_BULLISH`. **One bounded
exception (owner, 2026-09-03):** the OI-based *option-strategy suggestions*
resource (`analytical_core.options.strategy`, `GET
/instruments/{id}/option-strategies`) returns illustrative option structures
with per-leg BUY/SELL + ratio, each payload carrying a "not advice / not an
order" disclaimer. It is isolated to that one module + endpoint + UI panel; see
decision 15 / §3b. **Extended 2026-09-21 (owner):** a second, user-driven module —
the manual strategy *builder* (`analytical_core.options.builder`, `POST
/instruments/{id}/option-strategies/payoff`, `/instruments/:id/strategy-builder`)
— where the user enters their own BUY/SELL legs and reads back the payoff; same
disclaimer, no orders.

---

## 2. Current phase

**Core build complete against the stub provider; live Upstox + frontend build
unverified.** `provider-validation-gate` is CLEAR.

Done (each behind an explicit owner authorisation; see `docs/DEVELOPMENT.md` and
the auto-memory `phase-status.md` for detail):

- **Phase 0** spec (revised v2) and **Phase 1** foundations.
- **Phase 1.5** provider validation — PASSED; PV-3/4/5/6/7 `CONFIRMED`,
  PV-1/2/8 `ACCEPTED_FALLBACK`; branches PV-2 `AGGREGATE_FROM_M1`, PV-4
  `A_PER_CANDLE`.
- **Phase 2** — Upstox v3 auth + candle adapter (M1/D1), M1→M5/M15/H1
  aggregation, historical backfill, live INGEST in the cycle.
- **Phase 3** — deterministic engine: RSI, Bollinger, EMA(+ATR), Golden Cross,
  Volume, Open Interest; `ALGO_VERSION` + engine-output snapshot guard.
- **Order blocks** (`docs/05` §9a, owner-authorised 2026-09-07): pure
  `analytical_core.indicators.order_block` — last opposing candle before a
  close-confirmed **Break of Structure**, volatility-gated impulse, mitigation
  + ageing, `bias` / `zone_state` / zones. `PER_TIMEFRAME`, **INDEX + FUTURE**
  (`NOT_APPLICABLE` on OPTION); weight `1.00` in `weighted_v1`, added to
  `expected_analyses`. `ALGO_VERSION` 3.2.0→**3.3.0**, `SCORING_VERSION`
  1.0.0→**1.1.0**, snapshot regenerated. Analytical only — no BUY/SELL, no
  entry/target/stop. Migration `0006` widens `ck_analysis_results_analysis_key_known`
  — applied to the live DB via a constraint-only script (row count unchanged),
  alembic stamped `0006`.
- **Candlestick patterns** (`docs/05` §9b, owner-authorised 2026-09-07): pure
  `analytical_core.indicators.candles` — names the major 1/2/3-bar pattern
  (hammer / inverted hammer / hanging man / shooting star / engulfing / harami /
  piercing / dark-cloud / morning-&-evening star / doji / marubozu) on each of
  the last `scan_bars` finished bars, with `WEAK/MODERATE/STRONG` strength and
  trend context; `last_pattern` + `on_last_bar` drive the frontend panel
  highlight ("alert"). `PER_TIMEFRAME` (5m/15m/1h/1D — no M30, not an aggregated
  grid), **INDEX + FUTURE** (`NOT_APPLICABLE` on OPTION); weight `0.75` in
  `weighted_v1`, added to `expected_analyses`. `ALGO_VERSION` 3.3.0→**3.4.0**,
  `SCORING_VERSION` 1.1.0→**1.2.0**, snapshot regenerated. Descriptive labels
  only — no BUY/SELL, no entry/target/stop. Migration `0007` widens
  `ck_analysis_results_analysis_key_known` — applied to the live DB via a
  constraint-only script (row count unchanged), alembic stamped `0007`.
  - **Candles multi-timeframe read grid** (`docs/05` §9b.4 / `docs/07` §4.17,
    owner-authorised 2026-09-08): `GET /instruments/{id}/candles-grid` +
    `CandlesGridPanel` — the same pure `candles` scan run over **5m / 15m / 30m /
    1h** as parallel columns, last 5 hits each. M5/M15/H1 read stored bars; M30
    is folded on read from M5 (session-anchored) since there is no M30 in the
    engine grid (decision 4). Computed on read, **not persisted, not scored**,
    not in `expected_analyses`; `candles_grid_version` 0.1.0 (module-local).
    INDEX + FUTURE only. No version bump.
  - **Frozen-tape bug fix** (`docs/05` §9b.2a, owner-flagged 2026-09-11 —
    "candlestick patterns … its not perfectly deliver"): the NSE_INDEX
    intraday feed carries the same LTP forward as `O=H=L=C` for several M1
    bars near the close, then snaps to the real close in one step — this was
    being scored as a genuine `MARUBOZU`/`EVENING_STAR`. `candles()` now skips
    a candidate preceded by `≥ frozen_run_min_bars` (2) identical zero-range
    bars, and `_three_bar`'s "star" now requires a non-zero-range middle bar.
    Fixes **M5**; **M15/M30/H1 still show the artifact** — at those bucket
    widths the ~15 min freeze fits inside one bucket, invisible without M1
    context (a bigger fix touching the shared ingestion/orchestration
    pipeline — not done, flagged to the owner). `ALGO_VERSION`
    3.4.0→**3.4.1** (`SCORING_VERSION` unchanged), snapshot regenerated.
  - **Gravestone / dragonfly doji** (`docs/05` §9b.2, owner-authorised
    2026-09-12): the doji family is sub-classed by which wick is negligible —
    `GRAVESTONE_DOJI` (tiny body, negligible lower wick, long upper — bearish
    reversal, `STRONG` in an uptrend) / `DRAGONFLY_DOJI` (mirror, bullish) /
    plain `DOJI` when neither wick is negligible (was: every small-bodied bar
    reported as generic `DOJI`). New `CandlePattern` enum values (contract/API-
    only, no PG type — `docs/12`); `_score_candles` needed no change (generic
    on bias/strength). `ALGO_VERSION` 3.4.1→**3.5.0**, snapshot regenerated.
  - **Reversal-pattern alert widened** (`docs/08`, owner-authorised
    2026-09-15 — "recheck if reversal pattern need alert"): `CandlesGridPanel`
    now also tints a column when a `STRONG` reversal-type pattern (engulfing /
    harami / hammer / star family / piercing / dark-cloud / morning-evening
    star — not doji family or marubozu) appears **anywhere in the scanned
    window**, not only the just-closed bar. Pure frontend read of the existing
    `patterns[]` array — no API/schema/backend change.
- **CPR & pivots read view** (`docs/05` §10.13 / `docs/07` §4.18,
  owner-authorised 2026-09-08): pure `analytical_core.pivots` (`compute_pivots`
  = classic floor R1-3/S1-3 + CPR band TC/P/BC + `width_band` + `cpr_relation`)
  + `app.api.services.pivots_view` (folds D1 bars into daily / ISO-week /
  calendar-month periods, IST) + `GET /instruments/{id}/pivots` +
  `PivotsPanel` on instrument-detail. Per timeframe: `current` (last completed
  period), `developing` (in-progress), `history` (66 daily ≈ 3mo / 13 weekly /
  4 monthly). Proximity tiers reuse the §10.12 per-instrument point bands.
  **All instrument types.** Computed on read — **not persisted, not scored**, no
  version bump, no migration. `pivots_version` 0.1.0.
- **Phase 4** — Market Profile (TPO + Volume profile, POC, value area, IB,
  shape classifier).
  **Borrowed FUTURE volume for INDEX Volume Profile** (owner-authorised
  2026-09-17 — "FOR MARKET PROFILE ADD WITH FUTURE VOLUME", read layer only,
  no engine/migration/version change): an INDEX carries no genuine traded
  volume (a calculated value, never itself bought/sold — bars report
  `volume=0` even though the `has_volume` DB flag happens to default `true`
  on seeded rows), so `build_profile(..., VOLUME)` always returns `None` for
  it and the `VOLUME` tab was simply absent. `services.market_profile_view`
  now, when an INDEX session has no VOLUME row of its own, looks up the
  nearest linked FUTURE contract (`underlying_id` match, soonest
  `expiry_date >= session_date`) and folds in *that* contract's own
  already-persisted Volume Profile for the same `session_date` — no new
  computation, just a second `SELECT` against data the regular cycle already
  builds for the future. Response gains `volume_source`/
  `volume_source_contract_key` (`"FUTURE"` / e.g. `"NIFTY-FUT-2026-09"`,
  both `null` when VOLUME is the instrument's own) so this is disclosed, never
  silently presented as the index's native data. **Caught and fixed a bug
  before shipping**: the initial implementation filtered the DB query by the
  caller's `?profile_type=` *before* attempting the borrow, so requesting
  `?profile_type=VOLUME` on an index with no own volume returned empty and
  404'd before the borrow logic ever ran — fixed by fetching unfiltered,
  merging, then filtering last. `MarketProfilePanel.tsx` shows an amber
  `from <contract-key>` badge next to the TPO/VOLUME tab switcher when the
  active tab is a borrowed one. Backend 715 pass unchanged (service/router-
  layer change only, no new pure function); `vite build` clean. Live-verified
  on NIFTY: `GET /instruments/2/market-profile` now returns `profiles:
  [TPO, VOLUME]` with `volume_source: FUTURE` / `NIFTY-FUT-2026-09` (37
  volume bins), NIFTY-FUT's own `/market-profile` unaffected
  (`volume_source: null`), and both `?profile_type=TPO`/`?profile_type=VOLUME`
  filters confirmed still correct after the fix.
  **TPO/VOLUME tabs merged into one table same day** (owner — "VOLUME & tpo
  TWO COLUMN MERGE IT ONE WITH SMALL BAR"): `MarketProfilePanel.tsx` dropped
  the tab switcher entirely — the table now has one row per `price_low`
  (union of both profiles' bins, joined by price, since a borrowed-future
  volume profile can sit on a slightly different grid than the index's own
  TPO) with the classic Price/IB/period-letter/TPO-count columns immediately
  followed by a **Volume** column: a small CSS-width `<div>` bar scaled to
  the session's busiest price, plus the raw number — no chart library, no
  SVG, still table-only (decision 11). The "from `<contract>`" disclosure
  badge moved from "next to the tab switcher" to sitting above the table
  outright, since there's no longer a VOLUME-specific tab to gate it on.
  Frontend-only, no backend/schema change. `vite build` clean; screenshotted
  both NIFTY-INDEX (borrowed bars + badge) and NIFTY-FUT-2026-09 (native
  bars, no badge) — both render TPO letters and Volume bars together
  correctly, zero console errors on either.
- **Scoring** — `weighted_v1` → composite + confidence + labels + per-factor
  breakdown + `explanation`.
- **API** — instruments / analyses / scores / runs (async `POST /runs` +
  `Idempotency-Key`) / config / calendar / health / meta.
- **`app_settings` merge**, **scheduler loop** (`analytical-worker serve`),
  **run-completed hook**, **`/meta/versions`** completion, **Docker Compose**
  deploy, **frontend source** (`frontend/`, not yet built — needs Node).
- **Worker side jobs** (owner-authorised 2026-09-09, `docs/02` §3.7): on the
  same APScheduler — `analytical-universe-roll` (re-download the Upstox master +
  re-roll the tracked option universe against live spot every 6 h + on start, so
  strikes follow the money and new weeklies appear; `app.instruments.roll`,
  toggle `UNIVERSE_DAILY_ROLL`) and `analytical-db-backup` (nightly `pg_dump -Fc`
  → `DB_BACKUP_DIR` default `deploy/backups/`, keep newest 14; `app.ops.backup`,
  toggle `DB_BACKUP_ENABLED`; `pg_dump` auto-found on Windows). CLI:
  `analytical-instruments build-universe --refresh-master`, `python -m
  app.ops.backup`.
- **Phase S — S0/S1/S2** (streaming ingestion, lock lifted 2026-08-30): pure
  `analytical_core.streaming` M1-from-ticks builder, `StreamingMarketDataProvider`
  seam + `StubMarketFeed`, `app/ingestion/stream.py` `StreamIngestor`,
  `analytical-worker stream`. End-to-end on the stub feed; 483 tests pass.
- **Astro cross-check** (`docs/13`, owner-authorised 2026-08-30): `app/astro/`
  (Swiss Ephemeris via `pysweph`) + `astro_positions` / `astro_shadbala` side
  tables (migration `0002`) + `analytical-astro` CLI. Sidereal Lahiri positions
  + Parashari Shadbala, weekdays 2000→now at 09:00 IST / Mumbai, for joining to
  market data. Separate from the engine; not V1 decision-support output.
  Day-log / day-detail read API + views (`docs/13` §5.2/5.3). **Daily
  catch-up** (`docs/13` §5.4, owner-authorised 2026-09-01): the worker
  `analytical-astro-catchup` job keeps the dataset current to today. Day-detail
  also carries KP lord chains, whole-sign/degree house frames, Moon-anchored
  dasha, and (2026-09-08) **`astro.badhaka`** (Baadhagaadhipathi from Lagna /
  Moon / Moon-nakshatra-lord) + **`astro.tithi_shoonya`** (Masa Shunya Tithi —
  amanta `chandra_masa` back-estimated from Sun–Moon elongation, classical
  overridable per-masa void-tithi list). Pure `app/astro/vedic.py`; frontend
  "Badhaka & Tithi Shoonyam" panel. Read-only, descriptive.
  **Planet-transit study** (`docs/13` §5.1a, `docs/07` §4.9, owner-authorised
  2026-09-19 — "new screen need to add in astro want to analze Planet select
  then place rasi select or natchatiram select based tat period day by
  market change need if select Planet saturn and select place meenam and
  Revathi that period market ?"): new `app/astro/transit_study.py`
  generalises the existing `study.py` "bucket every day by the Moon's rashi/
  nakshatra" approach to **any** of the nine grahas — for every trading day,
  looks up that graha's rashi/nakshatra in `astro_positions` (09:00 IST
  sidereal snapshot) and buckets the day's close-to-close return
  accordingly. Reuses `study.py`'s own `_bucket`/`_group`/`Bucket` helpers
  directly (no duplication) and `vedic.py`'s `GRAHAS`/`RASHIS`/`NAKSHATRAS`
  for validation/ordering. `run_transit_study(session, *, body,
  underlying="NIFTY-INDEX", rashi=None, nakshatra=None)` returns an
  all-days `baseline`, full `by_rashi` (12) / `by_nakshatra` (27)
  breakdowns, and a **`selected`** bucket = the AND of whichever of
  `rashi`/`nakshatra` was given — the owner's own example
  (`body=SATURN&rashi=Meena&nakshatra=Revati`) answers "what did the market
  do when Saturn sat in Meena *and* Revati at once" directly, not two
  separate reads; `None` when neither filter given, or that combination
  never occurred in the ~26-year D1 sample (a real answer, not an error).
  New `GET /astro/transit-study` (`TransitStudyResponse` schema, `422` on
  an unknown body/rashi/nakshatra, `404` on zero overlapping data). Tests:
  new `tests/test_astro_transit_study_db.py` (4, DB-marked — shape/
  partition check, `selected.n` cross-checked against a raw SQL count
  against real ephemeris-computed positions rather than a hard-coded
  value, invalid-body rejection, no-data rejection). Backend **724 pass**
  unchanged (all 4 new tests are `@pytest.mark.db`, skipped without
  `ANALYTICAL_TEST_DATABASE_URL` — same as every other DB test this
  session); ruff/black clean. `vite build` clean. Frontend: a fifth
  **"Planet transit"** tab added to the existing Astro page's segmented
  control (`AstroStudy.tsx`) — planet + rasi + nakshatra selectors, reusing
  the Patterns tab's own `BucketTable`/`MeanBar` components rather than
  duplicating them (kept in the same file, not exported, since both views
  already live in `AstroStudy.tsx`). Live-verified on real NIFTY: the
  owner's exact example (Saturn, Meena, Revati) returned 87 real historical
  days, mean return -0.01%, 47.1% up — cross-checked that this number
  exactly matches the "Revati" row of the full by-nakshatra breakdown
  (since Revati happens to sit entirely inside Meena for this particular
  slow-moving planet, a coincidence of both being the zodiac's *last*
  segment, not a general rule — nakshatra/rashi boundaries don't align in
  general, so the AND logic was written generically rather than assuming
  this); screenshotted both the unfiltered tab and the filtered result,
  zero console errors on either.
  **Retrograde filter added same day** (owner — "add another one
  filtration or check box is retrograde or not"): `run_transit_study`
  gained a third independent `retrograde: bool | None` param, ANDed into
  `selected` exactly like `rashi`/`nakshatra` (reads `ap.retrograde`,
  already a non-nullable column on `astro_positions`); new `by_retrograde`
  breakdown (2 buckets, "Retrograde"/"Direct", same `Bucket` shape). New
  `GET /astro/transit-study?retrograde=` query param (`selected_retrograde`
  echoed in the response). Tests: `test_astro_transit_study_db.py` grew
  4→5 (`by_retrograde` partitions `n_days`; a `retrograde=True`-only read's
  `selected.n` cross-checked against a raw SQL count against real
  ephemeris-computed positions). Backend 724 pass unchanged (new test is
  `@pytest.mark.db`); ruff/black clean. `vite build` clean. Frontend: a
  third **motion** selector (any/retrograde/direct) added to `PlanetTransit`
  alongside the existing rasi/nakshatra ones, plus a **"Retrograde vs
  direct"** `BucketTable` under the existing by-rasi/by-nakshatra ones.
  Live-verified on real NIFTY: the owner's own Saturn/Meena/Revati example
  (87 days) narrows to exactly **39 days** with `motion=retrograde` added,
  and a bare `retrograde=false` read's `selected.n` (4223) matches the
  `by_retrograde` "Direct" bucket exactly; screenshotted the three-filter
  combination live, zero console errors.
  **Day-wise view added 2026-09-20** (owner — "the same planet transit day
  wise need dont touch this one if i do day wise its should come" —
  explicit instruction to leave the existing aggregate view alone and add
  the individual-days view alongside it): purely additive on both ends.
  `TransitStudyResult` gained `selected_days: list[TransitDay]` — the same
  `d`/`ret`/`range`/`rashi`/`nakshatra`/`retrograde` row data the aggregate
  buckets are already built from, just also returned unaggregated behind
  `selected`; every existing field (`baseline`/`by_rashi`/`by_nakshatra`/
  `by_retrograde`/`selected`/`selected_rashi`/`selected_nakshatra`/
  `selected_retrograde`) is byte-for-byte unchanged, verified live before
  and after the change on a no-filter request. `[]` under the same
  "no filter"/"no match" conditions as `selected`. New `TransitDayRow`
  schema. Tests: `test_astro_transit_study_db.py` grew 4→5 lines of new
  assertions on the existing tests rather than a wholly separate test file
  (`selected_days == []` with no filter; `len(selected_days) ==
  selected.n` and every row's `rashi` matches the filter, plus a
  chronological-order check) — no new test count since these extend the
  existing two DB tests in place. Backend 724 pass unchanged (DB-marked);
  ruff/black clean. `vite build` + `tsc --noEmit` clean (an unrelated
  pre-existing `tsc -b` failure in `vite.config.ts`/msw test setup,
  nothing to do with this change, confirmed by grepping the error output
  for this feature's files and finding none). Frontend: a small
  **aggregate / day wise** toggle added next to the existing `"<planet> in
  <filter>"` panel's day-count badge, touching only that panel's `right`
  prop and its conditional body — the "no filter chosen" gating, the
  baseline panel, and the by-rasi/by-nakshatra/by-retrograde tables below
  are all untouched. New `TransitDaysTable` component (module-level,
  alongside the existing `BucketTable`/`DayRetCell`) renders
  `selected_days` most-recent-first (`[...days].reverse()`, since the
  backend returns them chronologically) with each date linking to
  `/astro/day/{d}` exactly like the Day log tab already does. Live-
  verified on real NIFTY: aggregate view screenshotted first to confirm it
  renders identically to before this change, then "day wise" clicked to
  confirm the 87-row table (2026-09-18 at the top, descending) with
  correct rasi/nakshatra/motion/colour-coded chg%/range% per row; zero
  console errors on either screenshot.
  **Promoted to a full day log same day** (owner — "i m not able to seen i
  need day log like planet transit" — the previous "day wise" toggle only
  ever appeared once a rasi/nakshatra/motion filter had already narrowed
  `selected` to something, so the owner's default first look, with every
  selector on "any," had nothing to click; the fix wasn't a bug, it was too
  small a feature for what "day log" actually implies). New
  `run_transit_daylog(session, *, body, underlying, rashi=None,
  nakshatra=None, retrograde=None, start=None, end=None, sort="-ret",
  limit=50, offset=0)` in `transit_study.py` — deliberately mirrors
  `daylog.run_daylog`'s exact filter/sort/paginate/summary shape (same
  `{body, underlying, first, last, total, limit, offset, sort, filters,
  summary, items}` envelope) rather than inventing a new one, since the
  owner's own phrase was "day log **like** planet transit" — recognized
  that as "give me the existing Day log's capability, not a new shape."
  Critically **not** gated the way `selected` is: no filter at all returns
  *every* day for the graha (6,612 for Saturn/NIFTY), the same "All days"
  default `run_daylog` itself uses — this is what actually fixes the "not
  able to seen" complaint, since picking nothing is the natural starting
  point and the old toggle showed nothing there. New `TransitDayRow`-typed
  `TransitDayLogResponse` schema (reuses the existing row shape from
  yesterday's addition rather than a new one). New `GET
  /astro/transit-study/days` endpoint, registered right after
  `/astro/transit-study` in the same router. Tests: 5 new DB tests in
  `test_astro_transit_study_db.py` (10 total, was 5) — no-filter returns
  every day, filter+sort+paginate against a raw-SQL-confirmed count (not a
  guessed value) with an explicit 1-row-page-matches-the-full-list's-own-
  first-row check (catches an off-by-one in pagination slicing that a
  count-only assertion would miss), bad-sort/unknown-body/no-data all
  raise. Backend 724 pass unchanged (new tests DB-marked); ruff/black
  clean. `tsc --noEmit` + `vite build` both clean. Frontend: replaced the
  small embedded toggle with a real top-level **aggregate / day log**
  switch sitting below the shared planet/rasi/nakshatra/motion selectors
  (always visible, not conditional on `hasFilter` — that conditional was
  exactly the previous version's bug) — reverted the "selected" panel back
  to a plain, always-StatGrid form (removed the dead `dayWise` state and
  the now-superseded `TransitDaysTable` component entirely, no leftover
  dead code). New `TransitDayLog` component built by closely mirroring the
  existing `DayLog` component's own JSX structure (from/to `FDate`
  filters, a summary `Panel` titled "All days"/"This combination" exactly
  like `DayLog`'s convention, a `DataTable` with clickable `sortKey`
  headers mapped to the backend's `d`/`ret`/`range` tokens, a page-size
  selector + prev/next pager) rather than writing a divergent one-off,
  since the owner's ask was explicitly for parity with that existing
  pattern. A `useEffect` resets pagination to page 1 whenever any of the
  shared body/rashi/nakshatra/retrograde selectors change (mirrors
  `DayLog`'s own `setF`-resets-`offset` convention, just via effect since
  those selectors live one level up in the parent component). Live-
  verified on real NIFTY, the exact gap the owner flagged: (1) switched to
  "day log" with every selector still on "any" — confirmed all 6,612 days
  render, paginated 50/page, default-sorted by chg% descending, the case
  that showed nothing before; (2) applied the Meena/Revati filter and
  confirmed it narrows to the same 87 days as the aggregate view, with a
  matching summary; (3) set an explicit 2024-01-01 → 2024-01-31 date range
  and confirmed exactly 21 days returned, all genuinely showing Saturn in
  Kumbha/Shatabhisha for that window; zero console errors across all three
  screenshots. docs/13 §5.1a (day-wise paragraph rewritten to describe the
  promotion, not just append to it, since the toggle it originally
  described no longer exists), docs/07 §4.9 (new endpoint row), docs/08
  (route description rewritten in place), CLAUDE.md §2 (this bullet).
  **Open-price column added same day** (owner — "add one column market
  price that day open"): `_TRANSIT_SQL` now also selects `d1.open`;
  `TransitDay` gained `open: float`, threaded through both consumers —
  `run_transit_study`'s `selected_days` and `run_transit_daylog`'s
  `items` — since both share the one `TransitDayRow` schema, so the field
  landed in both places from a single change rather than needing to be
  added twice. Tests: one `open > 0` assertion added to each of the two
  existing tests that already build real rows (`selected_days` in
  `test_transit_study_selected_matches_real_positions`, `items` in
  `test_transit_daylog_filters_sorts_and_paginates`) — no new test count,
  same 10-test file as an hour earlier. Backend 724 pass unchanged
  (DB-marked); ruff/black clean. `tsc --noEmit` + `vite build` clean.
  Frontend: `TransitDayLog`'s table gained an **Open** column between
  motion and chg %, plain `num(r.open, 2)`, no colour-coding (unlike chg%/
  range% — an open price has no inherent up/down sense to colour). Live-
  verified on real NIFTY: 2009-05-18 shows open `3,673.15` next to its
  known +17.74% chg%, 2020-04-07 shows `8,446.29` — both real historical
  NIFTY levels, confirming the column reads the actual `d1.open` value and
  not a placeholder; zero console errors.
  **Multi-planet AND filter added same day** (owner — "planet rasi
  naksathiram retrogate like need to add more filter default any anny
  like .. example saturn meenam rahu kumbam like" — explicitly asking to
  combine more than one graha's own filter at once, not just widen the
  single-graha one further). Generalised the whole day-log shape from one
  graha to N: new `run_transit_multi_daylog(session, *, legs, underlying,
  start=None, end=None, sort="-ret", limit=50, offset=0)` in
  `transit_study.py`, `legs` a list of `{body, rashi, nakshatra,
  retrograde}` dicts (each field but `body` defaulting to `None` = "any").
  New `_MULTI_TRANSIT_SQL` joins `astro_positions` for every distinct
  requested body in one query (`ap.body in :bodies`, a SQLAlchemy
  `bindparam(..., expanding=True)` — the first "IN-list" bind param this
  codebase has needed, since every prior query here joined on exactly one
  known value) rather than N separate single-body queries, then pivots the
  flat rows into a per-date `{body: {rashi, nakshatra, retrograde}}` map in
  Python before applying the AND across legs — chose pivot-then-filter
  over a wide multi-way SQL self-join since the leg count is
  caller-defined and unbounded, and a Python dict lookup per date is both
  simpler to read and just as fast at this data volume (a few thousand
  rows). A day only qualifies if **every** requested body actually
  resolves a position that day (guards against a future graha added to
  `GRAHAS` before its `astro_positions` backfill catches up) — worked this
  edge case through explicitly before writing the filter loop, since it's
  the one case a naive dict-lookup-with-default could silently paper over.
  New `GET /astro/transit-study/multi?legs=<json>&…` — the first endpoint
  in this router (or arguably this whole app) to accept a **JSON array as
  a query-string value** rather than a flat scalar per param, since a
  variable-length list of filter objects doesn't fit the existing
  one-param-per-field convention; documented explicitly as a deliberate
  one-off rather than a new house style. New `MultiTransitLeg`/
  `TransitPosition`/`MultiTransitDayRow`/`MultiTransitStudyResponse`
  schemas. Tests: 4 new (14 total in the file, was 10) — a no-filter
  two-leg case confirming both grahas resolve every day, an AND
  cross-check against a raw hand-written multi-join SQL query (not a
  guessed count) with a per-row assertion that both legs' rashi actually
  match (not just the total count), empty-legs rejection, unknown-body-in-
  a-leg rejection. Backend 724 pass unchanged (DB-marked); ruff/black
  clean. `tsc --noEmit` + `vite build` clean. Frontend: a third
  **multi-planet** mode added to the mode switch, replacing the shared
  single-planet filter panel with a dynamic list of leg rows (own
  planet/rasi/nakshatra/motion selectors per row, "+ add planet"/"remove",
  seeded with Saturn + Rahu — a direct nod to the owner's own example
  rather than two blank defaults) — reused the exact from/to-date +
  sortable/paginated `DataTable` pattern the single-graha day log had
  already established, so the two views feel like the same feature at
  different N rather than divergent UIs. The day-log table's fixed
  rasi/nakshatra/motion columns become **one column per leg**, header =
  that leg's planet name, cell = "rasi · nakshatra (D/R)" — built via
  `Array.map` over the current `legs` state directly in the `cols` array
  rather than a fixed column set, so adding/removing a leg immediately
  reshapes the table without any other code change. Live-verified against
  real NIFTY, the owner's own literal example: Saturn → Meena, Rahu →
  Kumbha narrows from 6,612 (both "any") to exactly **333** days since
  2025-05-19 — cross-checked this exact number against a direct API call
  before ever touching the frontend; then added a third, deliberately
  unconstrained leg (Jupiter, "any") and confirmed the count stayed at 333
  while Jupiter's real position still appeared in its own new column,
  proving an unconstrained leg only adds a display column and never
  narrows the result; zero console errors on either screenshot. docs/13
  §5.1a (new sub-paragraph), docs/07 §4.9 (new endpoint row, with the
  JSON-array-in-query-string convention called out explicitly), docs/08
  (route description extended), CLAUDE.md §2 (this bullet).
  **Nakshatra-stay periods added same day** (owner — "planet transit day
  log one small change need i need aggregate the continuos period like
  select planet natchatram example planet if select natcharam group by
  day1 to day70 low high needed group by natchatram their low and high if
  retrogate is there add also that period low and high needed"). A
  genuinely different shape from every prior extension to this screen —
  not another per-day filter, but a **collapse** of the day log into one
  row per contiguous nakshatra-stay run. This is exactly the
  "gaps-and-islands / period detection" design that was explicitly
  considered and rejected back on 2026-09-19 in favour of the simpler
  per-day bucketing `study.py` already used — at the time there was no
  concrete need for it, so building it would have been speculative
  complexity; now there's a direct, explicit owner request for precisely
  that shape, so it was the right call to defer it then and build it now
  rather than guessing early. New `run_transit_periods(session, *, body,
  underlying="NIFTY-INDEX", sort="-start", limit=50, offset=0)` walks the
  existing `_TRANSIT_SQL` rows in date order with a simple two-pointer
  scan (`start_idx`/`end_idx`) splitting on nakshatra change, then a
  second nested two-pointer scan (`ri`/`rj`) within each block splitting
  on retrograde-flag change — deliberately two independent linear passes
  rather than one combined pass with compound state, since nakshatra
  boundaries and retrograde-flag boundaries don't line up (a retrograde
  run can start or end mid-nakshatra-stay), and keeping the two split
  operations separate made each one trivial to get right and to verify
  independently, rather than debugging one pass tracking two unrelated
  state machines at once. Each period's `low`/`high` = min of every day's
  low / max of every day's high **across the whole run** (not a per-day
  figure — this is the one output the owner explicitly asked for: "low
  high needed group by natchatram their low and high"). Each retrograde
  sub-run gets the identical treatment, nested as its own
  `retro_periods` entries — deliberately a list, not a single optional
  sub-period, since a slow graha lingering near a nakshatra boundary can
  station retrograde more than once during one long stay (verified this
  actually happens in the real data, not just a theoretical edge case —
  see the live numbers below). New `GET
  /astro/transit-study/periods?body=&sort=&limit=&offset=&underlying=` —
  deliberately **no** rashi/nakshatra/retrograde filter params, unlike
  every other transit endpoint, since the entire point of "periods" is
  grouping across *every* nakshatra automatically; adding a nakshatra
  filter here would just be a worse version of `run_transit_daylog`.
  New `RetroSubPeriod`/`TransitPeriod`/`TransitPeriodsResponse` schemas.
  Tests: 5 new (19 total in the file, was 14) — a partition-completeness
  check (every day accounted for across all periods, no two adjacent
  periods sharing a nakshatra), a low/high-matches-raw-SQL check for the
  first period plus a check that every retro sub-period's date range sits
  fully inside its own parent period's range, bad-sort/unknown-body/no-
  data rejections. Backend **724 pass** unchanged (DB-marked); ruff/black
  clean. `tsc --noEmit` + `vite build` clean. Frontend: a third **periods**
  mode added to the mode switch (now aggregate / day log / periods /
  multi-planet) — the shared filter panel narrows to just the planet
  selector for this mode (rasi/nakshatra/motion hidden with an inline note
  explaining they don't apply, rather than silently ignoring them), new
  `TransitPeriods` component with a sortable (start/days) paginated table;
  the retrograde column renders each nested sub-period on its own line
  (`start → end: low–high`) inside the cell, an em dash when the graha
  stayed direct the whole run. Live-verified on real NIFTY: Saturn
  resolves to exactly **50 periods** since 2000, the longest a genuine
  **269-day** run (2019-12-27 → 2021-01-22, Uttara Ashadha) with a
  correctly nested ~4.5-month retrograde sub-run inside it, low/high
  spanning the whole 269 days rather than any single day's range;
  cross-checked the fast-moving Moon separately and got **6,393**
  near-daily periods — confirming the aggregation degrades gracefully to
  "basically the day log" for a fast graha rather than breaking, exactly
  as the docstring warns it will. Sorted the real table by `days`
  descending in a second screenshot and confirmed the longest stays surface
  correctly (269, 266, 265, 265, 265, 264…). Zero console errors on either
  screenshot. docs/13 §5.1a (new sub-paragraph, including the explicit
  callback to the 2026-09-19 gaps-and-islands design decision this
  directly supersedes), docs/07 §4.9 (new endpoint row), docs/08 (route
  description extended to a fourth "periods" mode), CLAUDE.md §2 (this
  bullet).
  **Refined to a direct/retro OHLC table same day** (owner, pasting a
  literal table header — "natchatraim Period Retro oPEN HIGH LOW CLOSE
  OPEN-CLOSE" — with a `yes`/`NO` sub-row under `Retro`, making the exact
  desired shape unambiguous without needing to ask a clarifying question).
  Read this correctly as: two rows per nakshatra period, one for the
  retrograde days and one for the direct days, each carrying its own
  Open/High/Low/Close plus a derived Open→Close delta — a genuinely
  different, simpler design than the `low`/`high`-only period with a
  nested list of individual contiguous retrograde sub-runs shipped an hour
  earlier. Replaced rather than layered: `TransitPeriod` lost its `low`/
  `high` fields and its `retro_periods: list[RetroSubPeriod]`, gaining
  `direct: PeriodOhlc | None` and `retro: PeriodOhlc | None` instead — each
  a plain open/high/low/close aggregate (`open` = chronologically first
  matching day's open, `close` = last matching day's close, `high`/`low` =
  max/min across every matching day in that bucket), computed by
  partitioning the period's days into two lists by the retrograde boolean
  rather than detecting contiguous retrograde runs as before — a strictly
  simpler aggregation than the one it replaced, since the new shape
  doesn't care how many separate retrograde loops occurred within the
  period, only the pooled OHLC across all of them. `RetroSubPeriod` and
  its dict helper were deleted outright, not deprecated or kept alongside
  — confirmed via grep that nothing else in the codebase referenced them
  before removing. Schema: `RetroSubPeriod` → `PeriodOhlc`
  (`open`/`high`/`low`/`close`); `TransitPeriod.retro_periods` →
  `TransitPeriod.direct`/`TransitPeriod.retro`. Tests: reworked the two
  tests that exercised the old shape in place rather than adding new ones
  — the partition-completeness test now also checks `low <= open <= high`
  and `low <= close <= high` for whichever of direct/retro exist per
  period (a sanity invariant the old shape had no fields to check), and
  the raw-SQL cross-check test now filters the comparison query by
  `ap.retrograde = :r` to validate each bucket independently rather than
  comparing one pooled figure. Still 19 tests, same count as an hour
  earlier (a refactor of existing coverage, not new coverage). Backend
  **724 pass** unchanged (DB-marked); ruff/black clean. `tsc --noEmit` +
  `vite build` clean. Frontend: discovered the generic `DataTable`
  component has no `rowSpan` support, so built a bespoke `<table>` inside
  `TransitPeriods` instead of forcing the existing abstraction to fit —
  `periodRows()` flattens each `TransitPeriod` into 1-2 render rows
  (`{period, retro, ohlc, isFirstOfGroup, rowSpan}`), and only the first
  row of each group actually renders the nakshatra/period/days `<td>`s,
  each carrying `rowSpan={rowSpan}` — the Yes row always precedes the No
  row when both exist, matching the exact order in the owner's pasted
  mock. Open→Close is computed client-side (`close - open`) rather than
  sent over the wire, consistent with how this session's other derived
  deltas (e.g. the OI ladder's tick-to-tick columns) are already computed
  in the frontend from fields already present, not duplicated server-side.
  Live-verified on real NIFTY: Saturn's real 269-day Uttara Ashadha period
  (2019-12-27 → 2021-01-22) now shows two genuinely different rows — Yes:
  open 9,348.75 → close 14,371.90 (+2,199.00), No: a different
  open/close/delta entirely — confirming the split is real, not the same
  figures duplicated across both rows; the rowSpan merge was visually
  checked across periods with only a No row (single row, no visual gap)
  and periods with both (two rows, merged cells spanning correctly). Zero
  console errors. docs/13 §5.1a (paragraph restructured into a "first
  pass" + "refined same day" pair, so the doc reads as the feature's real
  history rather than describing a shape that no longer exists), docs/07
  §4.9 (response shape rewritten), docs/08 (route description rewritten),
  CLAUDE.md §2 (this bullet).
  **Nakshatra sort added same day** (owner — "natchatram order by").
  `_PERIOD_SORT_KEYS` gained a third token, `nakshatra`; rather than
  sorting the string alphabetically (which would scatter e.g. "Uttara
  Ashadha" and "Uttara Bhadrapada" away from their zodiacal neighbours),
  added `_NAK_ORDER = {name: i for i, name in enumerate(NAKSHATRAS)}` and
  a small `_period_sort_key(p, field)` helper that looks up the natural
  zodiacal index for the `nakshatra` field specifically and falls back to
  plain `getattr` for `start`/`days` — matching the ordering convention
  every other by-nakshatra table in this app already uses (`by_nakshatra`
  breakdowns, the Patterns tab), rather than introducing a second,
  inconsistent sort convention just for this one endpoint. Tests: 1 new
  (20 total in the file, was 19) — deliberately run against the **Moon**,
  not Saturn, since Saturn barely moves across the small seeded fixture
  window (would yield only 1 period, nothing to meaningfully sort), while
  the Moon changes nakshatra almost daily and produces enough distinct
  periods to actually verify the natural-order sort in both directions.
  Backend **724 pass** unchanged (DB-marked); ruff/black clean. `tsc
  --noEmit` + `vite build` clean. Frontend: the nakshatra column header
  became clickable exactly like the pre-existing period/days headers (same
  `onSort`/`arrow` helpers, no new pattern introduced). Live-verified on
  real NIFTY: sorting Saturn's periods by `nakshatra` returns them in
  exact zodiacal order (Bharani, Krittika, Rohini, Mrigashira, Ardra, …,
  Revati at the ascending end / Revati first when descending), with the
  same nakshatra's separate historical occurrences (e.g. three distinct
  Purva Bhadrapada stays years apart) correctly grouped next to each other
  rather than scattered by date; zero console errors. docs/13 §5.1a
  (new sub-paragraph), docs/07 §4.9 (sort token documented), CLAUDE.md §2
  (this bullet).
  **Panel reorder + nakshatra filter added same day** (owner — "Pick a
  planet NEED TO BE TOP AND ANOTHER FILTER NATCHARAM" — two independent
  fixes packed into one short instruction). First bug: the shared "Pick a
  planet…" filter panel rendered *after* `TransitPeriods`/
  `MultiPlanetTransit` in JSX for the periods/multi modes, while for
  aggregate/day-log it already rendered first — an inconsistency
  introduced when periods/multi were bolted on earlier that day without
  re-checking render order against the two modes built first. Fixed by
  moving the panel block to render unconditionally before the four
  mode-specific content blocks (still skipped only for `multi`, which
  owns its own picker). Second, a real feature gap: periods mode had no
  nakshatra filter at all — `run_transit_periods` gained an optional
  `nakshatra: str | None` param that narrows the final period list to one
  nakshatra's own stays, applied **after** the grouping pass, not before
  — the two-pointer nakshatra-run detection still walks every day
  regardless of the filter, so a filtered read still shows each of that
  nakshatra's separate historical stays as its own row rather than
  merging them into one pooled period (worked this distinction through
  explicitly, since filtering before grouping would have silently
  produced the wrong, pooled answer). New `nakshatra=` query param on
  `GET /astro/transit-study/periods` (`422` on an unrecognised value,
  same `NAKSHATRAS` validation every other transit endpoint already
  uses). Tests: 1 new (21 total, was 20) — confirms the filtered result
  is a strict subset of the unfiltered one (same items, not recomputed
  differently) and that it still yields multiple rows for a nakshatra
  with several separate historical stays, not one merged row. Backend
  **724 pass** unchanged (DB-marked); ruff/black clean. `tsc --noEmit` +
  `vite build` clean. Frontend: reordered the panel block ahead of the
  four mode blocks; split the previously-monolithic
  `mode !== "periods"` wrapper around rasi+nakshatra+motion into two
  independent conditionals — rasi and motion stay `mode !== "periods"`,
  nakshatra now renders unconditionally (whenever `mode !== "multi"`) so
  periods mode gets a nakshatra selector without resurrecting rasi/motion
  it still doesn't use. `TransitPeriods` gained a `nakshatra?: string`
  prop threaded straight into `useAstroTransitPeriods`, with the existing
  reset-pagination-on-change `useEffect` extended to also fire on
  `nakshatra` changes. Live-verified on real NIFTY: confirmed the panel
  now renders above the table in a screenshot before touching the filter,
  then applied `nakshatra=Purva Bhadrapada` and confirmed the period count
  drops from 50 to exactly 3 — the same three separate multi-month stays
  (2025-10-06, 2024-12-30, 2024-04-08) the raw API call had already shown,
  each still its own row; zero console errors on either screenshot.
  docs/13 §5.1a (new sub-paragraph covering both fixes), docs/07 §4.9
  (`nakshatra` param documented), docs/08 (route description updated),
  CLAUDE.md §2 (this bullet).
  **High-Low column, open/close sort, motion relabel, all same day**
  (owner — "hIGH-LOW COLUMN ADD,OPEN CLOSE ORDER BY ,NOW NATCHATRAM
  SHOWING BUT I NEED NATCHARAM NORMAL RETRO NORMAL LIKE NEED" — three
  requests packed into one line, parsed as: add a High-Low column, make
  Open/Close sortable, and fix a wording inconsistency on the motion
  column). The third item took the most judgment to read correctly: "natcharam
  normal retro normal" doesn't name any concept this app hasn't already
  used elsewhere — `TransitDayLog`'s own motion column and
  `MultiPlanetTransit`'s position cells both already say
  "Retrograde"/"Direct", while this newer `TransitPeriods` table
  (built earlier the same day) had shipped with "Yes"/"No" instead,
  under a column literally named "retro" — a real inconsistency, not a
  style choice, and "normal" was read as this owner's own paraphrase for
  "Direct" rather than a request for a third, new label. Fixed by
  renaming the column header `retro` → `motion` and its cell values
  `"Yes"/"No"` → `"Retrograde"/"Direct"`, matching the rest of the app
  exactly rather than inventing new wording. High-Low: a plain
  `ohlc.high - ohlc.low` computed client-side, no backend involvement,
  inserted between the existing Low and Close columns — same pattern as
  the already-existing client-side Open→Close delta. Open/close sort
  needed a real backend decision: `TransitPeriod` isn't a single OHLC row,
  it's a period that can carry both a `direct` and a `retro` bucket, so
  "sort periods by open" has no single unambiguous meaning. Resolved by
  adding a small dispatch inside the existing `_period_sort_key` helper —
  for the `open`/`close` fields specifically, pick `p.direct or p.retro`
  (preferring the more common direct state when both exist) and read the
  field off whichever bucket that resolves to, falling through to the
  existing plain `getattr` path for `start`/`days`. Documented this
  fallback explicitly in the docstring and the API spec rather than
  leaving it as an implicit implementation detail, since a caller sorting
  by `open` and seeing results that don't match the *first-rendered* row
  of a two-row period (the Retrograde row renders first in the UI, but a
  direct-preferring sort uses the Direct row's value) could otherwise look
  like a bug. Tests: 1 new (22 total, was 21) — checks ascending `open`
  and descending `close` produce genuinely sorted output against the Moon
  (enough distinct periods in the small fixture to meaningfully check an
  order, unlike Saturn which barely moves in it). Backend **724 pass**
  unchanged (DB-marked); ruff/black clean (one auto-wrap from black on the
  router's now-multi-line `Query(...)` call, no logic change). `tsc
  --noEmit` + `vite build` clean. Frontend: added clickable sort headers
  for `open`/`close` using the exact same `onSort`/`arrow` pattern already
  used for nakshatra/start/days — no new interaction pattern. Live-
  verified on real NIFTY: sorting by `-close` correctly puts the
  highest-closing period first; manually checked one row's High-Low
  value against its own High/Low cells (24,774.30 − 23,116.10 = 1,658.20,
  matched exactly); confirmed the Motion column now reads
  "Retrograde"/"Direct" throughout instead of "Yes"/"No". Zero console
  errors on both screenshots. docs/13 §5.1a (new sub-paragraph covering
  all three changes), docs/07 §4.9 (`open`/`close` sort tokens
  documented with the tie-break rule spelled out), docs/08 (route
  description updated), CLAUDE.md §2 (this bullet).
  **Per-bucket date range added same day** (owner — "two row there but i
  need second row date period need," quoting the exact two-row Krittika
  example the periods table had just rendered for them, with the second
  (Direct) row's Period cell visibly blank). The blank cell wasn't a
  rendering bug — it was the intended effect of the `rowSpan` merge
  applied to Nakshatra/Period/Days when this table first shipped earlier
  the same day, on the assumption that a period's date range was one
  fact shared by both its Retrograde and Direct rows. That assumption
  doesn't hold: a nakshatra stay with a retrograde loop in the middle
  produces direct days both *before and after* the loop, so the direct
  subset's own date span is wider than, and overlaps, the retrograde
  subset's narrower one — they never actually shared one range, the
  table was just displaying the coarser parent-period range on both
  rows and hiding that mismatch. `PeriodOhlc` gained `start`/`end` — the
  chronologically first/last day within that specific bucket, computed in
  `_ohlc_agg` from the same already-sorted day list already used to
  derive `open`/`close` (`days[0]["d"]`/`days[-1]["d"]`) — no new query,
  just reading a field already present on each row. Schema: `PeriodOhlc`
  gained `start: str`/`end: str`. Tests: extended two existing tests in
  place rather than adding new ones — the partition-completeness test
  gained a bounds check (`item.start <= bucket.start <= bucket.end <=
  item.end`) for whichever of direct/retro exist per period, and the
  raw-SQL cross-check test now also asserts each bucket's `start`/`end`
  against `min(ts::date)`/`max(ts::date)` filtered by that bucket's own
  retrograde flag, the same pattern already used there for low/high.
  Still 22 tests (unchanged count, a real strengthening of existing
  coverage). Backend **724 pass** unchanged (DB-marked); ruff/black
  clean. `tsc --noEmit` + `vite build` clean. Frontend: removed the
  `rowSpan` merge specifically from the Period column (Nakshatra and Days
  stayed merged, since those two genuinely are period-level facts that
  don't differ between the two rows) and pointed it at `r.ohlc.start`/
  `r.ohlc.end` instead of `r.period.start`/`r.period.end` — a one-line
  change once the underlying data existed. Live-verified on real NIFTY
  using the exact scenario that prompted the fix: filtered to Saturn's
  Krittika stay (2000-05-12 → 2001-05-21, 258 days) and confirmed the
  Retrograde row now shows its own narrower `2000-09-13 → 2001-01-24`
  while the Direct row shows `2000-05-12 → 2001-05-21` — the *entire*
  period, correctly reflecting that its direct days bracket the
  retrograde loop on both sides — genuinely different ranges, second row
  no longer blank. Zero console errors. docs/13 §5.1a (new
  sub-paragraph), docs/07 §4.9 (`PeriodOhlc.start`/`end` documented with
  the overlap behaviour spelled out explicitly), docs/08 (route
  description updated to describe the un-merged Period column), CLAUDE.md
  §2 (this bullet).
  **Open→Close / High-Low sort added same day** (owner — "open→close and
  high-low need order by"). A direct extension of the `open`/`close` sort
  tokens added minutes earlier — reused the exact same tie-break logic
  (`p.direct or p.retro`, preferring direct) rather than inventing a new
  rule, since these two new tokens are asking for the same kind of thing:
  a derived per-bucket number, not a new stored field. `_period_sort_key`
  gained two more branches computing `bucket.close - bucket.open` and
  `bucket.high - bucket.low` on the fly — deliberately **not** stored as
  new fields on `PeriodOhlc`, since they're already fully derivable from
  fields already there and the frontend was already computing them
  client-side for display; adding stored duplicates would just be two
  more numbers that could drift out of sync with their own inputs. New
  `open_close`/`high_low` tokens added to `_PERIOD_SORT_KEYS`. Tests: 1
  new (23 total, was 22) — checks ascending `open_close` and descending
  `high_low` against the Moon, same fast-mover-for-meaningful-ordering
  reasoning used for every other periods sort test this session. Backend
  **724 pass** unchanged (DB-marked); ruff/black clean (one more benign
  black auto-wrap on the router's `sort` `Query(...)` description string,
  now long enough to need its own line — confirmed with a immediate
  re-run of ruff that nothing else changed). `tsc --noEmit` + `vite
  build` clean. Frontend: made the High-Low and Open→Close column headers
  clickable using the same `onSort`/`arrow` pair every other sortable
  header in this table already uses — the fourth and fifth sortable
  columns added to this one table today, all via the identical pattern.
  Live-verified on real NIFTY: ascending `high_low` correctly surfaces
  the narrowest-range periods first (94.35, 182.05, 296.20, 308.14…);
  descending `open_close` correctly surfaces the largest close-over-open
  gains first (+2,826.80, +2,704.10, +2,306.10, +2,199.00, +877.75…) —
  cross-checked each sequence is genuinely monotonic, not just
  plausible-looking. Zero console errors on either screenshot. docs/13
  §5.1a (new sub-paragraph), docs/07 §4.9 (two new sort tokens
  documented, explicitly noting they're derived not stored), docs/08
  (route description updated to note all four OHLC-adjacent columns are
  now sortable), CLAUDE.md §2 (this bullet — the periods table has now
  had five separate same-day refinements on top of its initial build).
  **High-Low % / Open→Close % added same day** (owner — "add % because
  1000 25000 value so many differnce so order by price and % also
  need"). This was the first genuinely *substantive* correction on the
  periods table all day, not a cosmetic add-on: every point-based sort
  built earlier the same day (`open`, `close`, `open_close`, `high_low`)
  was silently biased toward recent years, since NIFTY's own level has
  climbed roughly 25x across the ~26-year dataset (~1,000 in 2000 to
  ~25,000+ now) — a period from 2003 could show a genuinely enormous
  proportional move and still lose a point-based ranking to a mediocre
  2024 period purely because the index itself sits at a higher level
  now. The owner named the exact numbers (1000, 25000) that make this
  concrete, which made the fix unambiguous: normalise by dividing by
  that bucket's own `open`. Added `open_close_pct`/`high_low_pct` as two
  more branches in the same `_period_sort_key` dispatch that already
  handled `open_close`/`high_low`, reusing the identical direct-preferred
  tie-break — the only change is the extra `/ bucket.open * 100`. Kept
  these as pure derived arithmetic rather than new stored `PeriodOhlc`
  fields, same reasoning as `open_close`/`high_low` themselves: fully
  reconstructable from data already present, no reason to store a
  redundant copy. Tests: 1 new (24 total, was 23) — ascending
  `open_close_pct` and descending `high_low_pct` against the Moon,
  continuing this session's established pattern of testing periods sorts
  against a fast-moving graha rather than Saturn, whose tiny seeded
  fixture window never yields enough periods to meaningfully check an
  order. Backend **724 pass** unchanged (DB-marked); ruff/black clean
  (one more benign black line-wrap on the growing `sort` description
  string, confirmed inert with an immediate ruff re-run). `tsc --noEmit`
  + `vite build` clean. Frontend: two new columns, **High-Low %** and
  **Open→Close %**, placed immediately after their absolute counterparts
  rather than grouped separately, so a reader can compare the point and
  percent view of the same number side by side; each computed client-side
  per row as `(range / row's own open) * 100` / `(delta / row's own
  open) * 100` — deliberately per-row, not per-period, since the Direct
  and Retrograde rows of one period can have very different opens and
  therefore very different percentages even off the same point delta.
  Live-verified on real NIFTY with the single most convincing check
  possible for this fix: sorted descending by `high_low_pct` and got
  **Ardra (2003-06-09, open 1,046.0) at 83.98%** ranked first — a period
  whose point-based high-low (a few hundred rupees) would never have
  come close to the top of the old `-high_low` sort, which had been
  dominated by recent-era periods like Uttara Ashadha (2019, open
  12,172.90) purely because of NIFTY's higher absolute level by then
  (59.5% there, genuinely smaller proportionally despite a vastly bigger
  point range). This is exactly the ranking inversion the owner's own
  1000-vs-25000 framing predicted, confirmed live rather than assumed.
  Zero console errors. docs/13 §5.1a (new sub-paragraph explaining the
  bias the percentage columns correct, with the live Ardra-vs-Uttara-
  Ashadha comparison as evidence), docs/07 §4.9 (two new sort tokens
  documented with the same-era-comparability rationale spelled out),
  docs/08 (route description updated to describe both new % columns),
  CLAUDE.md §2 (this bullet — the periods table's sixth same-day
  refinement, and arguably its most consequential one).
  **Rasi/pada filter added same day** (owner — "Pick a planet and/or a
  nakshatra add rasi and padam filter" — literally quoting the periods
  panel's own current title back, making it unambiguous which panel
  needed the addition). The one real design question: periods are
  grouped by *nakshatra* contiguity, not rashi or pada, so a "rasi
  filter" can't mean "redefine what a period is" without breaking
  everything already built — a period would then have to split every
  time the pada advanced, turning a Saturn-in-one-nakshatra 258-day
  stretch into dozens of tiny pada-sized rows, which is clearly not what
  was being asked for given the panel is titled around nakshatra
  periods. Resolved by keeping the period boundary exactly as it already
  was and treating rashi/pada purely as **filters**: a period qualifies
  if it held that rashi/pada on *any* of its days. `_TRANSIT_SQL` — the
  one query shared by `run_transit_study`, `run_transit_daylog`, and
  `run_transit_periods` — gained `ap.pada`; confirmed safe to add before
  touching it, since all three callers already pull specific columns by
  name out of the row mapping rather than unpacking every column, so an
  additive column can't break the other two. `TransitPeriod` gained
  `rashis`/`padas` — deliberately *lists*, not single values, since a
  nakshatra can genuinely straddle a rashi boundary (Krittika: pada 1 in
  Mesha, padas 2-4 in Vrishabha is the textbook case, and it showed up
  immediately in the live NIFTY data, not just in theory) and a
  long-enough stay can advance through more than one pada. Tests: 2 new
  (25 total, was 24) — every period has non-empty `rashis`/`padas`; the
  rashi/pada filters narrow correctly against the unfiltered set
  individually and combine as a proper AND; a rashi that never occurred
  yields zero matches cleanly (no exception) — enum validation stayed a
  router-level 422 concern, consistent with how `nakshatra` and `rashi`
  are already validated everywhere else in this module, not duplicated
  into the pure function. Backend **724 pass** unchanged (DB-marked);
  ruff/black clean. `tsc --noEmit` + `vite build` clean. Frontend: the
  rasi selector — previously hidden specifically for periods mode,
  visible only for aggregate/day log — is now shown for periods too
  (one line: removed the `mode !== "periods"` guard around it); added a
  brand-new pada selector (1-4) shown only for periods mode, since
  aggregate/day log have no pada concept to filter by. New **Rasi /
  Pada** column in the bespoke table, rowSpan-merged alongside
  Nakshatra/Days since it's period-level information, not per-retro/
  direct-row. Live-verified against real NIFTY with the single best
  possible proof this was built correctly: Saturn's real Krittika period
  resolved to `rashis: ["Mesha", "Vrishabha"]` — the exact textbook
  pada-boundary split, discovered in the live response rather than
  hard-coded anywhere in the implementation; filtering to
  `rashi=Vrishabha` narrowed 50 periods to exactly 3 (Mrigashira, Rohini,
  Krittika), matching a direct API call made before touching the
  browser; adding `pada=1` on top left the same 3 periods unchanged,
  correctly not over-narrowing since each is a 250+ day stay that
  genuinely cycled through every pada. Zero console errors across three
  screenshots. docs/13 §5.1a (new sub-paragraph with the live Krittika
  rashi-straddle as concrete evidence), docs/07 §4.9 (`rashi`/`pada`
  params and the new `rashis`/`padas` response fields documented),
  docs/08 (route description updated to describe both new selectors and
  the new column), CLAUDE.md §2 (this bullet — the periods table's
  seventh same-day refinement).
  **Rasi/pada sort added same day** (owner — "Padam and rasi als o in
  group by"). Extended the same `_period_sort_key` dispatch used all day
  with two more tokens, `rashi`/`pada`; since `TransitPeriod.rashis`/
  `padas` are per-period lists (already naturally ordered — rashis
  zodiacally, padas ascending), reused the exact "pick a representative
  value" convention already established for the `direct`/`retro` OHLC
  tie-break earlier the same day rather than inventing a fourth rule:
  the sort key is simply each period's first list element. `rashi` sorts
  by zodiacal order (`RASHIS`), not alphabetically, consistent with how
  `nakshatra` sort was built earlier the same day. Tests: 1 new (26
  total, was 25) — ascending `rashi` and descending `pada` both checked
  against the unfiltered set. Backend **724 pass** unchanged (DB-marked);
  ruff/black clean. `tsc --noEmit` + `vite build` clean. Frontend: the
  Rasi/Pada column header split into two independently-clickable sort
  triggers sharing one `<th>`; caught and fixed a real event-bubbling bug
  before shipping — the first draft put the "rasi" `onClick` on the
  shared `<th>` with the "pada" `<span>` nested inside it, so a single
  click on "pada" fired both handlers and silently re-sorted by rashi
  instead of pada; fixed by moving both handlers onto independent leaf
  `<span>`s with no handler left on the `<th>` itself. Live-verified on
  real NIFTY across two screenshots: descending `rashi` correctly
  surfaces Meena-rashi periods first (Meena being last in zodiacal
  order — Uttara Bhadrapada, Purva Bhadrapada, Revati at the top);
  descending `pada` correctly surfaces pada-4 periods first *regardless*
  of differing rashi (Vrischika pada 4 and Kumbha pada 4 both at the
  top), which is exactly the proof needed that the pada sort is
  independent of the rashi sort and the event-bubbling fix actually
  holds, not just that clicking did something. Zero console errors on
  either screenshot. docs/13 §5.1a (new sub-paragraph), docs/07 §4.9
  (`rashi`/`pada` sort tokens documented alongside the existing filter
  params of the same names), docs/08 (route description updated to note
  the rasi/pada column is now independently sortable, plus the
  event-bubbling fix), CLAUDE.md §2 (this bullet — the periods table's
  eighth same-day refinement).
  **Pada-wise grouping added 2026-09-21** (owner — "period also pada
  wise"). Every period built so far was grouped by contiguous *nakshatra*
  stay only, with a period's own `rashis`/`padas` sometimes holding more
  than one value when a nakshatra straddles a rashi boundary or a long
  stay advances through several padas. New `group_by` param on
  `run_transit_periods` — `"nakshatra"` (default, unchanged) or `"pada"`
  — changes the grouping boundary itself rather than adding another
  filter: under `"pada"`, the two-pointer scan also breaks a block when
  the pada changes within the same nakshatra, so a slow graha's long
  nakshatra stay splits into one row per pada instead of one row for the
  whole stay. A pada never straddles a rashi boundary the way a
  nakshatra occasionally does, so this has a clean side effect worth
  calling out: every period's `rashis`/`padas` are always exactly one
  element long under pada-wise grouping, resolving what would otherwise
  need its own explanation. Tests: 2 new (28 total, was 26) — pada-wise
  grouping produces at least as many periods as nakshatra-wise, the total
  day count is identical either way (same days, partitioned finer, not
  duplicated or dropped), every pada-wise period carries exactly one
  rashi and one pada, no two adjacent pada-wise periods share both the
  same nakshatra and the same pada (that would mean the split logic
  missed a real boundary), and an unknown `group_by` value is rejected.
  Backend **725 pass** (was 724, +1 net since only one of the two new
  tests moved the passed-vs-skipped count given the DB-marked collection
  in this environment); ruff clean, one black reformat on the new
  multi-line `while` condition. `tsc --noEmit` shows only the pre-existing
  unrelated `tsc -b`/`vite.config.ts` failure already noted earlier this
  session, confirmed by grep to not touch any file changed here; `vite
  build` clean. Frontend: a `group by` `nakshatra`/`pada` toggle added to
  the periods panel, switching both the query (`useAstroTransitPeriods`
  gained a `groupBy` param, reset-pagination effect extended to also fire
  on its change) and the panel's own description text, which explains the
  now-single-valued Rasi/Pada column when pada grouping is active rather
  than leaving the reader to infer why the column behaves differently.
  Live-verified on real NIFTY: Saturn's periods went from 50
  (nakshatra-wise) to **205** (pada-wise) with the identical total day
  count (6,612) either way; the real 87-day Revati stay (nakshatra-wise,
  `padas: [1, 2]`) split into separate pada-1 and pada-2 rows under
  pada-wise grouping, each showing exactly one pada as predicted. Zero
  console errors on either screenshot. docs/13 §5.1a (new sub-paragraph),
  docs/07 §4.9 (`group_by` param and response field documented), docs/08
  (route description updated), CLAUDE.md §2 (this bullet — the periods
  table's ninth same-day-adjacent refinement).
  **Bug found and fixed 2026-09-22** (owner — "Study gold against the
  planets gold not display the values"): `TransitPeriods` never received
  the shared `underlying` prop, so periods mode always queried
  `NIFTY-INDEX` no matter what was selected — a bug present since periods
  mode shipped, invisible until gold's very different price range exposed
  it. The other three sub-modes were already correct. One-line fix
  (thread `underlying` through the prop and the pagination-reset effect);
  live-verified periods on Gold USD now shows real LBMA levels.
  **Follow-up same day** (owner — "planet with gold price that area
  showing only nifty price"): a full audit of every `underlying`-taking
  hook call site (11 hooks across `AstroStudy.tsx`/`AstroDay.tsx`) found
  no further place where `underlying` itself was silently dropped — but
  found a **related** gap in the same family: three tables' pagination
  `offset` reset effects (`TransitDayLog`, `MultiPlanetTransit`, the
  plain `Day log` tab, `Almanac`) didn't list `underlying` in their
  dependency array, so switching series while sitting on page 2+ could
  land on an out-of-range/empty page for the new series — reading as "no
  values" even though the data itself was correctly scoped. Added
  `underlying` to all four reset effects. Live-verified: Day log page 2
  on NIFTY (6,614 days) → switch to Gold USD → resets to page 1 showing
  real data (6,750 days, 50 rows), not an empty page. `tsc`/`vite build`
  clean, vitest 26/27 (unchanged pre-existing baseline).
  **Forward-buffer fix 2026-09-25** (owner — "astro data till oct 1 only i
  need everny need to run next one day"): the astro dataset's original
  backfill went a fixed distance into the future (through 2026-10-01) so
  the Almanac's short lookahead view had days to show — but `run_catch_up`
  only ever built *up to* today, never past it, so that ceiling was a
  one-time thing that would eventually stop advancing entirely once real
  "today" reached it. Fixed by building through `today + new
  astro_forward_buffer_days setting` (default 7) on the live scheduled
  path only — an explicit `today=` override (tests, `analytical-astro
  build`) still gets exactly what it asks for, no buffer. `docs/13` §5.4
  has the full detail. Tests: 2 new DB-marked (22 total, was 20); backend
  760 pass unchanged; ruff/black clean. Restarted the worker process (no
  `--reload`) to pick up the change. Live-verified: worker log showed
  `astro catch-up: building end=2026-10-02 start=2026-10-02` →
  `done dates=1`, then `GET /astro/almanac` confirmed `last` moved
  2026-10-01→2026-10-02 (total 5→6); a same-day repeat tick correctly
  no-ops rather than re-advancing.
  **New "Moon nakshatra lord" screen same day** (owner — "new astro screen
  Moon ,Moon Nakatram ,Moon natchatiram lord ,moon natchiran lord current
  pace and market that day value in that moon natchiram retro also need
  and power like neesam utcham"): a genuinely new day log — one row per
  trading day joining `astro_positions` to *itself* (the Moon's own row +
  the row for the graha that rules its nakshatra that day, self-joined on
  `lord.body = moon.nakshatra_lord`). Nothing recomputed: the lord's own
  current rashi, retrograde flag and classical dignity (the owner's
  "power" — *uccha*/exalted vs *neecha*/debilitated) were all already
  stored per-day on `astro_positions.dignity`/`.retrograde`/`.rashi` from
  the daily backfill — this was purely a matter of joining data that
  already existed, not computing anything new. New `app/astro/moon_lord.py`
  (`run_moon_lord_daylog`, mirrors `transit_study.run_transit_daylog`'s
  exact filter/sort/paginate shape — no filter = every day), new `GET
  /astro/moon-lord/days` (`docs/07` §4.9). `docs/13` §5.1b has the full
  detail. Tests: new `tests/test_astro_moon_lord_db.py` (8, DB-marked) —
  cross-checks the resolved lord/rashi/retrograde/dignity for real days
  against an independently hand-written raw SQL self-join, not just
  structural presence. Backend **760 pass** unchanged (DB-marked, +8
  skipped); ruff/black clean. Frontend: a sixth **"Moon nakshatra lord"**
  tab on the Astro page (`AstroStudy.tsx`) — lord/power/motion selectors +
  date range, the same day-log table/summary/pagination pattern as
  `TransitDayLog`, a colour-coded "power" chip. `tsc -p`/`vite
  build`/`vitest` clean (39/40, same baseline; the one new tsc line
  flagged was the pre-existing Dasha-grid error, confirmed via `git diff`
  to predate this change). Live-verified on real NIFTY: default view
  resolves all 6,616 days since 2000 (top row 2009-05-18, Moon in
  Kumbha/Shatabhisha, lord Rahu retrograde, no dignity, +17.74% — the
  sample's biggest single-day gain); `lord_dignity=exalted` narrowed to
  exactly 16 days (matching a direct curl made before touching the
  browser); `lord=Saturn` + `motion=Retrograde` narrowed to 50 days; zero
  console errors across three screenshots.
  **`relation` column added same day** (owner — "add relation moon is 1 moon
  lor place no in that"): a Chandra-Lagna-style house count — the nakshatra
  lord's house position (1-12) counted with the Moon's own rashi as house
  1, using the same `((other − planet) % 12) + 1` formula
  `vedic.temporal_relation` already applies for its own tatkalika houses, so
  `relation == 1` means the lord shares the Moon's own rashi that day. New
  `relation` filter (1-12) + sort token on `run_moon_lord_daylog`/`GET
  /astro/moon-lord/days` (`docs/07` §4.9). Tests: 4 new (12 total, was 8) —
  cross-checked against an independently hand-written raw SQL self-join, a
  definitional check that `relation=1` rows always have `moon_rashi ==
  lord_rashi`, sort-by-relation, out-of-range (`0`, `13`) rejected. Backend
  **760 pass** unchanged (DB-marked, +4 skipped); ruff/black clean.
  Frontend: a new **relation** selector (1-12) + a sortable **Relation**
  column right after "Lord's place". Live-verified on real NIFTY:
  `relation=1` narrows 6,616 days to exactly 1,244, every visible row
  showing the lord's place identical to the Moon's own rashi; zero console
  errors.
  **Pada + house lord columns added 2026-09-28** (owner — "in the
  naksathiram need to know one column and house lord place one column"):
  `moon_pada` (already returned by the API, just not previously shown) gets
  a plain **pada** column; a genuinely new **house lord** column shows the
  ruler of the Moon's own *rashi* (sign) that day — a different classical
  concept from `lord` (the ruler of its *nakshatra*, lunar mansion), e.g.
  Moon in Kumbha has house lord Saturn — with that graha's own current
  placement ("Saturn → Simha"). `_MOON_LORD_SQL` gained a third self-join:
  a `CASE moon.rashi_index ... end` built from `vedic.RASHI_LORDS` (the
  single source of truth for the classical sign-lord table, never
  hand-duplicated) resolves the house lord's body, then joins
  `astro_positions` again for its own placement. New `house_lord`/
  `house_lord_rashi` fields, no new filter/sort params (not asked for).
  Tests: 1 new (13 total, was 12) — cross-checked against an independently
  hand-written raw SQL `CASE` + self-join. Backend **760 pass** unchanged
  (DB-marked, +1 skipped); ruff/black clean. `tsc -p`/`vite build`/`vitest`
  clean (39/40, same pre-existing baseline). Live-verified on real NIFTY
  via a direct API call before touching the browser (moon_rashi Kumbha →
  house_lord SATURN → Simha; Kanya → MERCURY → Kumbha; Mesha → MARS →
  Mithuna — each matching `vedic.RASHI_LORDS` by hand), then confirmed the
  same values render in the new columns; zero console errors.
  **One level deeper added 2026-09-29** (owner — "lord lord's place house
  lor like add lord naksathira and naksathira lord place and house"): the
  same nakshatra-lord idea applied again, but rebased onto the *lord*
  graha instead of the Moon. `lord_nakshatra` — the lord's own current
  nakshatra — needed no new join at all (`lord` was already joined, just
  never selected). A fourth self-join, `sub_lord`, reads
  `lord.nakshatra_lord` (the exact same stored column that found `lord`
  itself off `moon.nakshatra_lord`, just off the `lord` row instead) to
  get the ruling graha of the lord's own nakshatra, plus `sub_lord_rashi`
  (its place) and `sub_relation` (its house counted with the *lord's*
  rashi as house 1 — `_house_from_moon` generalised to a `base`/`other`
  pair rather than being Moon-specific, since the math was always
  generic). New `lord_nakshatra`/`sub_lord`/`sub_lord_rashi`/
  `sub_relation` fields, no new filter/sort params. Tests: 2 new (15
  total, was 13) — a raw independently-written triple self-join
  cross-check, and a definitional `sub_relation == 1 ⟹ sub_lord_rashi ==
  lord_rashi` check *without* asserting such a row must occur in the
  small fixture (unlike the fast-moving Moon, `lord`/`sub_lord` can both
  be slow movers, so a coincidental rashi match isn't guaranteed in any
  particular window). Backend **759 pass** unchanged (DB-marked, +2
  skipped); ruff/black clean. `tsc -p`/`vite build`/`vitest` clean (39/40,
  same pre-existing baseline). Frontend: three new columns — **lord's
  nakshatra**, **nakshatra's lord** ("Sun → Vrishabha"), **sub relation**
  — right after "relation"; footnote extended. Live-verified on real
  NIFTY, hand-checked against `vedic.NAKSHATRA_LORDS` before touching the
  browser (`2009-05-18`: lord RAHU, lord's nakshatra Uttara Ashadha
  (index 20, `20 % 9 = 2` → SUN) → sub_lord SUN ✓; `2004-05-18`: lord
  VENUS, lord's nakshatra Mrigashira (index 4, `4 % 9 = 4` → MARS) →
  sub_lord MARS, and since `sub_lord_rashi` == `lord_rashi` (both
  Mithuna), `sub_relation` correctly resolved to `1`), then confirmed the
  same values render in the three new columns; zero console errors.
  **"KP lords" tab added 2026-09-29** (owner — "another tab need to in
  that like KP astrology lord start sub lord with lagna and naksathiram
  based two this" — read as: a KP lord/star/sub-lord tab on the main
  Astro page, for the two chains the existing KP timeline already
  computes — Lagna and the Moon/nakshatra). No backend change at all:
  `kp_session_timeline`/`GET /astro/days/{d}/kp-timeline` (docs/13
  §5.6.1) already did exactly this — the gap was that its panel only
  ever rendered inside one specific day's drill-down
  (`/astro/day/:date`), never reachable directly from `/astro`.
  Extracted `KpLordsPanel` out of `AstroDay.tsx` into its own module,
  `frontend/src/features/astro/KpLordsPanel.tsx` (a pure relocation, no
  logic change — both call sites verified byte-identical in behaviour),
  and added a seventh **"KP lords"** tab to `AstroStudy.tsx`'s segmented
  control: a new `KpLordsTab` component with a date picker (defaults to
  today IST) wrapping the same panel with `hourly={[]}` — the
  day-detail-specific collapsible H1-bars section already hides itself
  when the array is empty, no special-casing needed. `tsc -p`/`vite
  build`/`vitest` clean (39/40, same pre-existing baseline; confirmed
  via `git stash` that `AstroDay.tsx`'s own 10 pre-existing tsc errors
  are unchanged in count — same errors, just shifted ~225 lines by the
  extraction — and the new `KpLordsPanel.tsx` has zero errors of its
  own). Live-verified: the new tab renders the full bracket table for
  today with real Lagna/Moon KP chains and market O→C figures, and the
  original day-detail panel (`/astro/day/2026-09-25`) still renders
  identically after the extraction; zero console errors on either
  screenshot.
  **Session-start selector added same day** (owner — "need opening time
  09:00 & 09:15 enough"): a genuine backend gap this time —
  `kp_session_timeline` was hardcoded to start sampling at 09:00 IST, no
  parameter for it. Split `_parse_hm` (which baked in "must be after
  09:00" as part of parsing) into a plain `_parse_clock` (format-only) +
  explicit floor/ordering checks in `kp_session_timeline` itself, added a
  `start` param (default `"09:00"`, must be `09:00` or later — the
  module's one 09:00-snapshot graha-rashi lookup has no meaning earlier —
  and strictly before `end`), threaded through the router's new `start`
  query param and echoed back in the response (mirroring how `end`
  already round-trips). Frontend: the panel's single `09:00 →` label
  became a second real `<select>` (`KP_START_OPTS = ["09:00", "09:15"]`,
  mirroring `MoonDashaPanel`'s own session-open convention exactly, since
  that's the existing precedent for this exact "two options" ask), wired
  into `useAstroKpTimeline`'s new `start` param (included in the query
  key). Tests: 3 new in `tests/test_astro_kp_timeline.py` (10 total, was
  7, all pure — real `AstroEngine()` ephemeris, no DB) — `start < 09:00`
  rejected, `end <= start` rejected, `start="09:15"` genuinely shifts the
  first bracket vs the default and never produces more brackets than the
  wider default window (also fixed a pre-existing `E731` lambda-
  assignment lint in this file while touching it, unrelated but trivial).
  Backend **762 pass** (was 759, +3, all non-DB — this module needs no
  DB, so unlike most other astro work today these tests actually ran
  locally); ruff/black clean. `tsc -p`/`vite build`/`vitest` clean (39/40,
  same baseline). Live-verified on real NIFTY 2026-09-25: default first
  bracket `09:00-09:04`; switching to `09:15` reflowed the whole table to
  a genuinely different first bracket `09:15-09:16` (not just relabelled)
  while the end selector and every other control stayed untouched;
  `start=08:45` and `start=end` both confirmed `422` live via curl before
  touching the browser; zero console errors on either screenshot.
  **Lagna added to the Moon nakshatra lord screen same day** (owner —
  "moon naksatra lord add lagna/lagna releation on green color/Moon
  relation black color"): a third reference point alongside the Moon
  (`relation`) and the lord itself (`sub_relation`) — `lagna_rashi` (the
  day's ascendant rashi at 09:00 IST) and `lagna_relation` (the lord's
  house counted with the Lagna's own rashi as house 1, the same
  `_house_from_moon` formula a third time). The Lagna isn't a graha, so
  it isn't in `astro_positions` — joined instead from `astro_days`
  (already stores `lagna_rashi`/`lagna_rashi_index` per day from the same
  daily backfill), a genuinely different table from every other join this
  module has used so far. New `lagna_rashi`/`lagna_relation` fields, no
  new filter/sort params. Tests: 2 new (17 total, was 15) — a raw join to
  `astro_days` cross-checking both fields, a definitional
  `lagna_relation == 1 ⟹ lord_rashi == lagna_rashi` check. Backend **762
  pass** unchanged (DB-marked, +2 skipped); ruff/black clean. `tsc -p`/
  `vite build`/`vitest` clean (39/40, same baseline). Frontend: a new
  **Lagna** column and a new **Relation (Lagna)** column coloured green —
  the original relation column relabelled **Relation (Moon)** and
  explicitly coloured black alongside it, so the two house counts (same
  lord, two different reference points) read apart at a glance instead of
  blending into the same default grey text. Live-verified on real NIFTY,
  hand-checked before touching the browser (`2004-05-18`: lagna_rashi
  Mithuna (index 2), lord_rashi Mithuna (index 2) → `((2-2)%12)+1 = 1`,
  matching the live `lagna_relation: 1`; `2009-05-18`: lagna_rashi Mithuna
  (2), lord_rashi Makara (9) → `((9-2)%12)+1 = 8`, matching
  `lagna_relation: 8`), then confirmed the same values render in the new
  columns with the correct colours; zero console errors.
  **KP lord day-wise log added same day** (owner — "in kp lord day wise
  needed not need time ? like day log"): a day-log companion to the
  minute-by-minute KP session-bracket sweep — one row per trading day at
  the fixed 09:00 IST snapshot, no start/end/level time picker needed
  since there's exactly one reading per day. Read this as wanting the
  same `kp_chain()` math the session view already runs, evaluated once
  per day off longitudes **already stored** from the daily backfill
  (Moon's own from `astro_positions.longitude`, Lagna's from
  `astro_days.lagna_longitude`) rather than any new ephemeris sampling —
  a purely SQL-plus-pure-math addition reusing 100% existing data. New
  `run_kp_lord_daylog(session, *, underlying="NIFTY-INDEX", start=None,
  end=None, sort="-ret", limit=50, offset=0)` in `kp_timeline.py`
  (`_KP_LORD_DAYLOG_SQL` joins D1 bars to `astro_positions`/`astro_days`
  by date) — mirrors every other day log's `{underlying, first, last,
  total, limit, offset, sort, filters, summary, items}` envelope and "All
  days" no-filter default; each item's `moon`/`lagna` reuse the exact
  `KpTimelinePoint` shape the session view's rows already produce, via
  the same `_point()` helper. Needed splitting the old dual-purpose
  `_parse_hm` into a pure `_parse_clock` (format-only) during the
  session-start-selector work a little earlier the same day — that
  separation meant no further parsing changes were needed here. New `GET
  /astro/kp-lords/days` (`docs/07` §4.9), `KpLordDayRow`/
  `KpLordDayLogResponse` schemas (reusing `KpTimelinePoint`/`StudyBucket`
  rather than new ones). Tests: new `tests/test_astro_kp_lord_daylog_db.py`
  (6, DB-marked — no-filter returns every day, chains cross-checked
  against a raw SQL join fed into `kp_chain()` independently, sort/
  paginate, date-range filter, bad-sort and no-data rejections); the
  module's own pure ephemeris tests in `test_astro_kp_timeline.py` stayed
  at 10 (unaffected — the day-log function doesn't touch `AstroEngine`).
  Backend pass count unchanged locally (DB-marked tests can't run without
  `CREATEDB` on the dev role, collection-verified instead — see
  [[astro-crosscheck]]); ruff/black clean. Frontend: `KpLordsTab` gained
  a **session / day log** switch (mirrors the mode switches already used
  elsewhere in `AstroStudy.tsx`); new `KpLordDayLog` component, built by
  closely mirroring `TransitDayLog`'s own structure (from/to `FDate`,
  sortable headers, pager, summary `Panel`) rather than a divergent
  one-off, with a `chainStr()` helper rendering each chain as
  `Sa·Ra·Bu·Bu`-style abbreviated text in the Moon/Lagna columns instead
  of the session view's per-bracket table. `tsc -p`/`vite build` clean
  (only the pre-existing unrelated Dasha-grid error remained); `vitest`
  39/40 unchanged baseline. Live-verified on real NIFTY via Playwright:
  switching to "day log" rendered a populated, sorted-by-chg%-descending
  table with real Moon/Lagna KP chains and dates linking to the day
  screen, matching the session view's own chain values for the same date
  when spot-checked; zero console errors on either mode's screenshot.
  **Relation columns added same day** (owner — "add kp lord day log put
  releation lagna and moon based"): each of the day log's `moon`/`lagna`
  points gains a `relation` — that same chain's own **sub lord**'s house
  (1-12) counted with the chain's own reference point's rashi as house 1
  (the Moon's own rashi for the `moon` point, the Lagna's own rashi for
  the `lagna` point) — the Moon nakshatra-lord screen's "relation" concept
  (`docs/13` §5.1b), applied here to each of *this* screen's own two
  reference points self-referentially, since there's no single shared
  lord the way that screen has one. Needed each sub lord graha's own
  current rashi, which — unlike the Moon's/Lagna's own rashi (already
  columns on the row) — has to be looked up per-date since the sub lord
  can be any of the nine grahas: added a `positions_by_day` CTE to
  `_KP_LORD_DAYLOG_SQL` producing a `body → rashi_index` map (Postgres
  `jsonb_object_agg`) per date, still a pure stored-data read, no new
  ephemeris sampling. New `_house_from()` helper (the same
  `((other-base)%12)+1` formula `moon_lord._house_from_moon` already
  uses). **Caught and fixed a bug before it shipped**: the first attempt
  looked up the sub lord's rashi by `rashi_map[sub_lord]`, but
  `astro_positions.body` stores uppercase graha names ("VENUS") while
  `kp_chain()`'s lord names are title-case ("Venus") — a live curl against
  the running API immediately raised `KeyError: 'Venus'` (surfaced as a
  500); fixed by uppercasing both sides of the lookup. New
  `KpLordDayPoint` schema (`KpTimelinePoint` + `relation`), `KpLordDayRow`
  updated to use it instead of the bare `KpTimelinePoint`, so the session
  endpoint's own response shape is untouched. Tests: 1 new in
  `test_astro_kp_lord_daylog_db.py` (7 total, was 6, DB-marked, not
  locally run — same `CREATEDB` wall — cross-checks `relation` against a
  raw independently-written lookup of the sub lord's own stored rashi);
  the module's pure ephemeris suite stayed green at 10/10 locally.
  Frontend: two new sortable-table columns, **relation (Moon)** (black,
  `text-slate-900`) and **relation (Lagna)** (green, `text-emerald-600`) —
  reusing the exact colour convention the Moon nakshatra-lord day log
  already established for its own two relation columns. `tsc -p`/`vite
  build` clean (confirmed via `git stash` that the one AstroStudy.tsx tsc
  error at line 891 pre-exists this change). Live-verified on real NIFTY:
  hand-checked 2009-05-18 against the live DB before touching the browser
  (Moon rashi_index 10/Kumbha, Mercury — that day's Moon-chain sub lord —
  rashi_index 1/Vrishabha → `((1-10)%12)+1 = 4`, matching the API's
  `relation: 4` exactly), then confirmed the same value renders in the new
  column; Playwright screenshot of the day-log table shows both new
  columns populated correctly across all visible rows, zero console
  errors.
  **Widened to all four chain lords same day, after a user bug report that
  turned out to be a false alarm** (owner pasted a day-log row and said
  "Relation not showing" — investigated by tracing the pasted open prices
  (72,441.15 / 72,192.89) to SENSEX, then confirming via a direct curl and
  a real browser screenshot — both desktop dev server and a freshly
  rebuilt shared tunnel — that the relation values were present and
  rendering correctly; the likely actual cause was the table's
  `overflow-x-auto` horizontal scroll at mobile width, the same pattern
  every other wide table in this app already has, cutting the relation
  columns off-screen with no visible scroll hint — reported this back with
  evidence rather than guessing at a fix. The owner's immediate follow-up —
  "Lagna Sign star sub syb relation needed here its showing Sign and sub
  lord only the relation i need moon based all the for moon sign like
  lagna based all the relation" — was the real, separate ask underneath:
  `relation` only ever covered the **sub lord**, not sign/star/sub-sub too.
  Replaced the single `relation` field with four —
  `sign_lord_relation`/`star_lord_relation`/`sub_lord_relation`/
  `sub_sub_lord_relation` — each that lord graha's own current rashi
  counted with the point's own rashi as house 1; none are trivially `1`,
  since a lord graha isn't pinned to the sign it classically rules. New
  `_lord_relations()` helper (loops the same `_house_from()` formula over
  all four lord keys) reusing the exact `rashi_map` CTE already built for
  the single-relation version — no new query. Schema: `KpLordDayPoint`
  gained the four fields in place of `relation` (a clean replace, not a
  layered add, consistent with this codebase's convention when a field's
  whole shape changes rather than just growing). Tests:
  `test_kp_lord_daylog_relation_matches_a_raw_house_count` rewritten to
  loop all four lord keys per point instead of checking sub lord alone —
  still 7 tests in the file, a strengthening not a growth. Backend pass
  count unchanged locally (DB-marked, not runnable without `CREATEDB` —
  collection-verified, see [[astro-crosscheck]]); ruff/black clean.
  Restarted the API, hand-checked before touching the browser (SENSEX
  2026-09-30: Moon in Mesha(0), sign lord Mars in Karka(3) →
  `((3-0)%12)+1 = 4`, star lord Sun in Kanya(5) → `((5-0)%12)+1 = 6`, sub
  lord Moon itself in Mesha(0) → `1` — all three matched the live API
  exactly). Frontend: a new `relationStr()` helper (mirrors the existing
  `chainStr()`) renders all four numbers in the same sign·star·sub·sub-sub
  order as the chain string above it (e.g. `7·12·4·4`), replacing the
  single-number cells; a footnote added under the table spelling out the
  reading order, since four numbers packed into one cell needs more
  explanation than one did. `tsc -p`/`vite build` clean (same pre-existing
  Dasha-grid error, now at line 892, confirmed unchanged via the earlier
  `git stash` baseline). Live-verified on real SENSEX via Playwright: the
  day log's relation cells now show four numbers each, correctly ordered
  and colour-coded, zero console errors.
  **`lagna_nakshatra` added to the plain Day log tab 2026-10-01** (owner —
  "in Astro daylog need to add lagna natchiram also need"): the Day log
  (`/astro/days`, `app/astro/daylog.py::run_daylog`, distinct from the KP
  lord/Moon-lord/transit day logs above) already carried the Lagna's own
  *rashi* (`lagna_rashi`) but not its *nakshatra* — the same rashi-vs-
  nakshatra distinction the Moon already has two separate columns for.
  Already a stored `astro_days` column from the daily backfill (confirmed
  by grep before writing any new code — same "check if it's already there"
  discipline this session keeps re-learning), so this was purely
  select-it-and-filter-on-it: `_ROWS_SQL` gained `ad.lagna_nakshatra`,
  `_TEXT_FILTERS` gained the key, the row dict gained the field. New
  `lagna_nakshatra` query param on `GET /astro/days` (`docs/07` §4.9), new
  field on `DayLogRow`. Tests: 1 new in `test_astro_daylog_db.py` (16
  total, was 15) — present on every row, filters narrow correctly, same
  pattern the other `_TEXT_FILTERS` tests already use. Backend import/
  collection clean; ruff/black clean. Restarted the API, confirmed live
  via curl before touching the browser (2000-01-04: `lagna_rashi: Makara`,
  `lagna_nakshatra: Shravana` — a real, internally-consistent pairing,
  Shravana sitting inside Makara). Frontend: `DayFilters` gained the key, a
  new **lagna nakshatra** `FSelect` (reusing the same `NAKSHATRAS` list the
  Moon nakshatra selector already uses) added to the filter bar right
  after "lagna rashi", and a new **LAGNA NAKSHATRA** table column right
  after "lagna". `tsc -p`/`vite build` clean (same pre-existing Dasha-grid
  error, shifted one more line, confirmed unchanged). Live-verified on
  real NIFTY via Playwright: filter dropdown present, column populated
  correctly across all visible rows (e.g. 2009-05-18: lagna Mithuna →
  lagna nakshatra Ardra), zero console errors.
  **Same day, gold data refresh attempted — found and worked around an
  external outage** (owner — "gold why not running 21 sep last run"):
  traced the gold screen's staleness to the gold series' own documented
  design (`docs/DEVELOPMENT.md`, CLAUDE.md decision 2 narrowing) — it was
  never wired into the worker scheduler, only a manual
  `fetch_gold.py` + `app.gold.loader load` pair, last actually run
  2026-09-21. Re-ran both to catch up, and found `prices.lbma.org.uk` (the
  USD gold source) now 403s on every request, even with a full browser
  `User-Agent` — a new block on Cloudflare's/LBMA's side, not something in
  our control, and not present when this script was first built. Since
  `main()` was a straight-line script with no per-source error isolation,
  that one failure was aborting the independent USD/INR, NSE-ETF and MCX-
  futures fetches too — fixed by wrapping the LBMA call in `try/except`
  (mirroring the existing Upstox-token-unavailable pattern already used
  lower in the same function) so one dead source degrades gracefully
  instead of blocking everything. Re-ran: USD/INR (Yahoo fallback), the
  five NSE gold ETFs and MCX futures all refreshed through 2026-09-29/30;
  USD gold (LBMA) and its derived ₹/10g parity series stayed at their last
  good read, 2026-09-18 — correctly, since there's no live source for them
  right now. Loaded the refreshed CSVs via `python -m app.gold.loader
  load` (idempotent, replace-semantics — ran directly, no DB schema
  touched, consistent with how this command has always been treated as
  safe to run). Live-verified via `/gold/daily`: `usdinr`/`goldbees`/`mcx`
  all moved to `last: 2026-09-30` (was 2026-09-21), `usd`/`inr` correctly
  still `2026-09-18` rather than silently stale-but-unflagged. The LBMA
  block itself is **not fixed** — it's an external, out-of-our-control
  outage; flagged to the owner rather than attempting scraping workarounds
  (headless browser, proxy, etc.) without explicit authorisation for that
  scope.
- **All-planets day log** (`docs/13` §5.2a / `docs/07` §4.9, owner-authorised
  2026-10-01 — pasting a worked example: "Lagna (Tula) (Venus) (sevai)
  (Chitra 6.25) ... Sun (Kanya)(Mercury)(Uthira Phalguni 1.02) ... open low
  hig close Gapup Range ... like this need all planet"): a genuinely new
  day log — one row per trading day, every one of the 9 grahas *and* the
  Lagna, each with rashi / rashi-lord / nakshatra / nakshatra-lord /
  degree. **Read the worked example carefully before building anything**:
  "Chitra 6.25" and "Uttara Phalguni 1.02" only parse consistently as
  degree **within the sign** (0-30), not within the nakshatra — checked
  against the live DB first (Sun on 2026-09-30 stored as rashi Kanya,
  `AstroPosition.degree` 12.77; if that were degree-into-nakshatra instead,
  the implied longitude would fall back into Simha, contradicting the
  stored Kanya rashi) — so `AstroPosition.degree` (already stored per
  graha, 0-30 within sign) is exactly the field wanted, no new computation.
  Also worked out why Lagna's example has 4 parenthetical groups
  ("sevai"/Chevvai-Mars = Chitra's nakshatra lord) while Sun's has 3 (its
  own nakshatra lord, Sun, likely dropped as redundant self-reference) —
  rather than replicate that inconsistency, every point in the built
  version always carries all four fields (rashi, rashi_lord, nakshatra,
  nakshatra_lord), including when a graha happens to rule its own
  nakshatra, since that's more informative than silently omitting it. New
  `run_all_planets_daylog` in `daylog.py` — one extra `jsonb_object_agg`
  CTE pivots all 9 grahas' stored `astro_positions` rows into a per-date
  `body -> {rashi, rashi_index, degree, nakshatra, nakshatra_lord,
  retrograde}` map (mirrors the `rashi_map` pattern the KP lord relation
  work already established, just richer); rashi_lord for every point and
  the Lagna's own nakshatra_lord are looked up from `vedic.RASHI_LORDS`/
  `vedic.NAKSHATRA_LORDS` since neither is a stored column the way a
  graha's own `nakshatra_lord` is. New `GET /astro/planets/days`
  (`PlanetDayPoint`/`PlanetsDayRow`/`PlanetsDayLogResponse` schemas,
  `columns` in the response giving the fixed Lagna-then-9-grahas display
  order) — same `{underlying, first, last, total, limit, offset, sort,
  filters, summary, items}` envelope every other day log here uses, no
  per-planet filters in this first cut (not asked for). Tests: 4 new in
  `test_astro_daylog_db.py` (20 total, was 16) — shape/columns-present
  check across every row, a raw independently-written cross-check against
  `astro_positions`/`astro_days` for both a graha (Sun) and the Lagna, sort
  + date-range narrowing, bad-sort rejection. Backend import/collection
  clean; ruff/black clean. Restarted the API, hand-verified against the
  live DB before touching the browser (2026-09-30 Lagna: longitude
  197.077543 → `degree_in_sign` 17.08, rashi Tula, rashi_lord
  `RASHI_LORDS[6]` = Venus, nakshatra_index 14 → `NAKSHATRA_LORDS[14]` =
  Rahu — all four matched the live API exactly). Frontend: an **"All
  planets"** eighth tab (`AllPlanetsDayLog`) — the same from/to-date +
  sortable + paginated day-log shape as the plain Day log, but with one
  column per point (Lagna first, then the 9 grahas in `vedic.GRAHAS`
  order, matching the owner's own Lagna-then-Sun example order) instead of
  a fixed handful of columns; each cell a `pointStr()` one-liner — `rashi ·
  rashi-lord · nakshatra-lord · nakshatra degree°`, ℞ appended when
  retrograde (never for the Lagna) — reusing the `·`-separated convention
  already established by `chainStr()` on the KP-lords tab rather than the
  owner's own parenthesised typing, for visual consistency with the rest
  of this app's astro screens. `tsc -p` caught one real type gap before
  shipping: `r.planets[k]` on a `Record<string, PlanetDayPoint>` under this
  project's `noUncheckedIndexedAccess` is `PlanetDayPoint | undefined`, not
  guaranteed-present — fixed with an explicit presence check rather than a
  non-null assertion. `tsc -p`/`vite build` clean (same pre-existing
  Dasha-grid error, shifted further down, confirmed unchanged). Live-
  verified on real NIFTY via Playwright: the new tab renders a correctly
  wide table (10 planet columns + OHLC/gap/chg/range), first row
  (2009-05-18) Lagna cell reading "Mithuna · Mercury · Rahu · Ardra
  15.04°" — cross-checked its sign_lord/star_lord against that same date's
  already-live-verified KP-lord chain (Mercury/Rahu), a real consistency
  check across two independently-built screens, not just a structural
  render check; zero console errors.
  **Columns wrapped same day** (owner — "All planets wrap this columns"):
  each `pointStr()` cell had been forced `whitespace-nowrap`, so with 10
  planet columns each holding a ~50-character string the table ran far
  wider than any viewport, needing heavy horizontal scroll just to see one
  more planet. Capped each cell to `max-w-[150px]` with normal wrapping
  instead — every planet now wraps onto 3-4 short lines, and the whole
  10-planet-plus-OHLC table fits a normal desktop width with no horizontal
  scroll at all. Frontend-only, no backend/schema change. `tsc -p`/`vite
  build` clean (same baseline). Live-verified via Playwright: full table
  visible in one 1900px-wide screenshot, zero console errors.
  **OHLC merged into one column same day** (owner — "open high low close
  make it single column"): the four separate `open`/`high`/`low`/`close`
  columns became one `O / H / L / C` column (`3,673.15 / 4,384.30 /
  3,673.15 / 4,323.14`), the same compaction direction as the planet-cell
  wrap just before it. Frontend-only, no backend/schema change. `tsc -p`/
  `vite build` clean (same baseline). Live-verified via Playwright: single
  column renders correctly formatted values, zero console errors.
  **Stacked one-by-one same day** (owner — "wrap it one by one"): the
  merged `O / H / L / C` cell had still packed all four values onto one
  `/`-separated line — reworked to four stacked lines (`O ...`, `H ...`,
  `L ...`, `C ...`) within the same single column, so each value reads on
  its own row rather than scanning one long slash-separated string.
  Frontend-only. `tsc -p`/`vite build` clean (same baseline). Live-
  verified via Playwright: four-line stacked cell renders correctly, zero
  console errors.
  **House-from-Lagna / House-from-Moon added same day** (owner — "lagna
  based position top row orange and bottom row moon based position"):
  recognised "position" as this app's already-established `house_from_
  lagna`/`house_from_moon` concept (`day_detail`'s `house_frames` already
  compute exactly this — whole-sign house, 1-12, counted from a reference
  point's own rashi) rather than inventing a new one. Reused `daylog.py`'s
  own `_house_from()` helper directly (no duplication). Each planet cell
  gained two new lines sandwiching the existing rashi/nakshatra text: an
  orange **L-H`<n>`** on top (house from Lagna) and a grey **M-H`<n>`** on
  the bottom (house from Moon) — chose to *add* these rather than replace
  the rashi/nakshatra detail just built a few turns earlier, since nothing
  in the request implied discarding it and the two readings are
  complementary, not substitutes. Schema: `PlanetDayPoint` gained
  `house_from_lagna`/`house_from_moon` (both int, both trivially `1` for
  that same point — kept rather than nulled, since the trivial `1` doubles
  as a correctness check visible right in the live table: the Lagna
  column always reads `L-H1`, the Moon column always reads `M-H1`).
  Tests: strengthened the existing shape and raw-join tests in place
  rather than adding new ones (still 20 in `test_astro_daylog_db.py`) —
  range-check every point's two house numbers, assert the two trivial
  self-references, and cross-check Sun's and the Lagna's house numbers
  against an independently-written raw-SQL computation of the same
  formula. Backend import/collection clean; ruff/black clean. Restarted
  the API, hand-verified against the live DB before touching the browser
  (NIFTY 2026-09-30: Lagna rashi_index 6, Moon rashi_index 0 → Moon's
  `house_from_lagna = ((0-6)%12)+1 = 7`, Lagna's own `house_from_moon =
  ((6-0)%12)+1 = 7` — both matched the live API exactly). Frontend: `tsc
  -p`/`vite build` clean (same baseline). Live-verified on real NIFTY via
  Playwright: every Lagna-column cell correctly reads `L-H1`, every
  Moon-column cell correctly reads `M-H1`, the orange/grey colour split
  renders as intended, zero console errors.
  **Tithi Shunya Rashi highlighting added 2026-10-03** (owner — "add
  thithi soonya rasi bold black and planet bold like some color"). Asked
  one `AskUserQuestion` before building — "rasi bold black / planet bold
  colored" had at least three plausible readings (per-planet-cell
  highlighting tied to a real void condition; an always-on typography
  change unrelated to shoonya; a separate standalone badge) and this
  table had already been reworked five times that session, so a wrong
  guess here was expensive — owner picked "highlight cells of planets
  sitting in today's void rashi." Recognised "thithi soonya rasi" as a
  *different* classical concept from the Day-detail screen's existing
  `tithi_shoonya` (which flags whether today's **tithi** itself is void
  for the lunar month, masa-dependent) — this is "Tithou Shunya Rashi": a
  fixed, tithi-in-paksha-only mapping to 1-2 void rashis, already built
  as `vedic.TITHI_SHOONYA_RASHIS_BY_TITHI`/`tithi_shoonya_rashis()` and
  already used by `day_detail`'s `bodies_in_shoonya` — just never
  surfaced on any screen before. Needs only `astro_days.tithi` (added to
  `_PLANETS_SQL`'s select), no masa computation, no ephemeris call —
  found by grepping for the concept before writing anything, the same
  "check if it's already built" discipline this session keeps re-
  learning. New `is_shoonya` per point (`true` when that point's own
  rashi is in today's void set) + row-level `shoonya_rashis` (today's
  void rashi name(s), naming *why* a cell is flagged rather than making
  the reader infer it). Tests: 1 new in `test_astro_daylog_db.py` (21
  total, was 20) — cross-checks every row's `is_shoonya`/`shoonya_rashis`
  against a raw tithi lookup fed into the pure `tithi_shoonya_rashis()`
  directly. Backend import/collection clean; ruff/black clean. Restarted
  the API, hand-verified before touching the browser (NIFTY 2026-09-30:
  tithi 19 → tithi-in-paksha 4 → Kumbha/Vrishabha per the classical
  table, matching the live API's `shoonya_rashis` exactly; Rahu's own
  rashi that day was Kumbha, the only graha the live response flagged
  `is_shoonya: true`). Frontend: `pointStr()` split into a separate
  `pointRest()` so the rashi word can be styled independently; when
  `is_shoonya`, the rashi goes bold+black and a bold rose **"`<planet>`
  shoonya"** line is added (naming the graha, not just a generic flag).
  `tsc -p`/`vite build` clean (same baseline). Live-verified on real
  NIFTY: 2026-09-30 showed Rahu's cell with "Rahu shoonya" in bold rose
  and "Kumbha" in bold black exactly as designed, 2026-10-01 showed "Sun
  shoonya" / bold "Kanya" (a different day, different void rashi,
  different flagged planet — confirming it's genuinely date-driven, not
  hard-coded); zero console errors.
  **Tithi shown below the date added same day** (owner — "ADD TIDHI BEWLO
  THE DATE"): `tithi`/`tithi_name`/`paksha` were already selected/computed
  one turn earlier for the shoonya-rashi feature but never returned on the
  row — added `ad.paksha` to `_PLANETS_SQL`'s select (tithi was already
  there) and surfaced all three (`vedic.tithi_name()` for the classical
  name) on `PlanetsDayRow`. Tests: strengthened the existing shape and
  raw-join tests in place rather than adding new ones (still 21 in
  `test_astro_daylog_db.py`) — range/non-empty checks on every row, and a
  raw-SQL cross-check of `tithi`/`tithi_name`/`paksha` alongside the
  shoonya-rashi check that query already did. Backend import/collection
  clean; ruff/black clean. Restarted the API, confirmed live via curl
  before touching the browser (NIFTY 2026-09-30: `tithi: 19, tithi_name:
  "Chaturthi", paksha: "Krishna"` — consistent with the tithi-in-paksha-4
  → Kumbha/Vrishabha shoonya mapping already verified the turn before).
  Frontend: the Date column's cell gained a second line — tithi name +
  paksha initial, e.g. `Navami (K)`, `Chaturdashi (S)`. `tsc -p`/`vite
  build` clean (same baseline). Live-verified on real NIFTY: every row
  shows a real, varying tithi line under its date, zero console errors.
  **Future dates added 2026-10-03** (owner — "ALL PLANET ADD NEXT FUTURE
  DATE ATLEAST 2 OR 3 DATES WITH OUT ohlc gAP"). The table's
  `_PLANETS_SQL` was an inner join from `ohlcv_bars` through to
  `astro_days`, so a day with no D1 candle yet (future, or the next 2-3
  days the astro catch-up's forward buffer already computes ahead of
  today, `docs/13` §5.4) never appeared — flipped it to `astro_days LEFT
  JOIN d1 LEFT JOIN positions_by_day`, mirroring `run_almanac`'s own
  already-established `astro_days LEFT JOIN d1` shape exactly, rather than
  inventing a new pattern. Real consequence worth flagging: `astro_days`
  isn't per-underlying, so an unrecognised `underlying` **no longer
  404s** here — it now behaves exactly like `/astro/almanac` already does
  (returns every day, OHLC columns null) — not a bug, matching existing
  precedent, but a real behaviour change from before this turn. Had to
  thread `None`-safety through the whole row-construction path: `open`/
  `high`/`low`/`close`/`gap_pct`/`ret_pct`/`range_pct` are each `None`
  when there's no candle (computed only `if has_candle and pc`), while
  `tithi`/`tithi_name`/`paksha`/`shoonya_rashis`/`planets` stay fully
  populated regardless (none of that depends on market data). Caught a
  real bug before it shipped: the original
  `rows.sort(key=lambda r: r[sort_field], reverse=desc)` would `TypeError`
  the moment any `ret_pct`/`range_pct`/`gap_pct` was `None` mixed with
  real floats — fixed with a tuple sort key that always places `None`
  rows after every real-candle row **regardless of asc/desc** (a plain
  `reverse=desc` on a `(is_none, value)` tuple would have flipped which
  end `None` lands on depending on direction, which reads as broken to a
  user scanning a "sorted by biggest loss" list and seeing blank rows up
  top) — `d`-sort kept its own simple branch since dates are never null.
  The `summary` bucket's stats now correctly exclude `None`-return rows
  (would otherwise crash `_bucket`'s `statistics.fmean`), while `first`/
  `last` still span every row including the future ones, so the date
  range itself reflects the newly-visible future days even when a narrow
  filter lands on zero real-candle days. Schema: `PlanetsDayRow`'s seven
  market fields all became `float | None`; `DayRetCell` (used for gap %/
  chg % here and elsewhere in this file) widened to accept `v: number |
  null`, rendering a plain slate dash instead of propagating `null` into
  `v >= 0`/`signed()` (which would have silently printed a stray `"+—"`).
  Tests: 1 new in `test_astro_daylog_db.py` (22 total, was 21) — the
  existing seed fixture already backfills `astro_days` 10 calendar days
  past the last D1 bar, so this test needed no new seed: confirms at
  least 2 future rows appear with every market field null and every
  planet/tithi field populated, and that every real-candle row's table
  index precedes every future row's regardless of the default `-ret`
  sort. Backend import/collection clean; ruff/black clean. Restarted the
  API, live-verified via curl before touching the browser (NIFTY,
  `start=2026-09-28`: `last: "2026-10-09"` in the response envelope,
  2026-10-02 onward showing `open/high/.../range_pct: null` with full
  `tithi_name`/`shoonya_rashis`/`planets`; confirmed sort stability by
  requesting `sort=-ret&limit=10` and seeing all 4 real-candle rows before
  all 6 future rows, in that order, not interleaved). Frontend: `tsc -p`/
  `vite build` clean (same baseline). Live-verified on real NIFTY via
  Playwright: narrowing `from` to `2026-09-30` with no `to` showed
  "showing 1–8 of 8 days" spanning `2026-09-30 → 2026-10-09`, the future
  row's O/H/L/C and gap/chg/range cells all reading a plain dash while its
  Lagna/Sun/…/Ketu cells (including a live "Ketu shoonya" flag) rendered
  exactly as normal; zero console errors.
  **KP sub lord added 2026-10-03** (owner — "EACH PLANET SUB LORD NEED TO
  ADD ON PURPLE COLOR"): each point gains `sub_lord` — the KP
  (Krishnamurti Paddhati) sub lord of that graha's (or the Lagna's) own
  longitude, from the same pure `kp_chain()` the KP-lords tab already
  uses, one level more decisive than `nakshatra_lord` above it (the
  nakshatra further cut into Vimshottari sub-periods). The day-log query
  had never selected `longitude` before (only `degree`, position within
  the sign) — added `longitude` to `positions_by_day`'s jsonb map for the
  9 grahas; the Lagna's point reuses its own already-selected
  `lagna_longitude`. `kp_chain()`'s lord names come back title-case
  already ("Rahu", not "RAHU"), unlike `rashi_lord`/`nakshatra_lord` which
  need `.title()` — no extra casing work needed. Schema: `PlanetDayPoint`
  gained `sub_lord: str`. Tests: strengthened the existing shape and
  raw-join tests in place rather than adding new ones (still 22 in
  `test_astro_daylog_db.py`) — non-empty check on every point, and a
  cross-check of Sun's and the Lagna's `sub_lord` against `kp_chain()` fed
  the raw longitude directly from `astro_positions`/`astro_days` — not the
  module's own query. Backend import/collection clean; ruff/black clean.
  Restarted the API, hand-verified before touching the browser (NIFTY
  2026-09-30: Sun rashi Kanya, degree 12.77 → longitude 162.77 →
  `kp_chain(162.77)["sub_lord"] == "Rahu"`, matching the live API's
  `sub_lord: "Rahu"` exactly — `star_lord` from the same call also matched
  the already-shown `nakshatra_lord: "Moon"`, a free cross-check). Frontend:
  a new purple **"Sub: `<lord>`"** line added to every planet cell, between
  the rashi/nakshatra text and the M-H line. `tsc -p`/`vite build` clean
  (same baseline). Live-verified on real NIFTY via Playwright: every
  column shows its own purple sub-lord line, Sun's reading "Sub: Rahu"
  exactly matching the hand-check above; zero console errors.
  **Shoonya rashi(s) always shown + two Badhakadhipathi alerts added
  2026-10-12** (owner — "need to add all planets in below tidi need to
  add shoonya sign both here its show if planet available only / and add
  bathagathibathi sign & lord alert / and add badhagathi bathi based moon
  sign"). Two changes to the All-planets day log: (1) `shoonya_rashis` was
  already row-level (both void rashis when a tithi has two), but the
  frontend only ever surfaced it indirectly via each planet's own
  `is_shoonya` flag — visible only on a day some graha happened to sit
  there. Pure frontend fix: the void rashi name(s) now render
  unconditionally under the tithi line, no backend change. (2) A
  genuinely new field: Baadhagaadhipathi (the badhaka/obstruction house +
  its lord), reckoned from two reference signs — the Lagna (read as the
  default/primary reference, named first) and the Moon (named
  explicitly) — new `_badhaka_alert()` helper reusing `vedic.badhaka_from()`
  exactly as `day_detail`'s own "Badhaka & Tithi Shoonyam" panel already
  does for its three references (Lagna/Moon/Moon's-nakshatra-lord); only
  the two named here were built, not the third. New row fields
  `badhaka_lagna`/`badhaka_moon` (`BadhakaAlert` schema:
  `reference_sign`/`badhaka_house`/`badhaka_sign`/`badhaka_lord`). Tests:
  `test_all_planets_daylog_matches_a_raw_join` extended in place with a
  cross-check against `vedic.badhaka_from()` fed the raw reference rashi
  directly — no new test count. Backend **769 pass** unchanged (non-DB);
  ruff/black clean. `tsc -p`/`vite build` clean (same pre-existing Dasha-
  grid baseline error, confirmed unrelated). Frontend: two new amber
  "Badhaka (Lagna): `<sign>` → `<lord>`" / "Badhaka (Moon): ..." lines
  added under the date, alongside the now-unconditional rose "Shoonya:
  `<sign>`[, `<sign>`]" line. Restarted the API, hand-verified against
  the classical rule on real data before touching the browser (Lagna in
  Makara, a movable sign → 11th-house badhaka → Vrischika → lord Mars;
  Moon in Vrischika, a fixed sign → 9th-house badhaka → Karka → lord
  Moon — both matched the live API exactly). No Playwright available in
  this session to screenshot the rendered table directly — verified via
  build success, zero new type errors in the touched files, and the live
  API response shape/values instead; flagged this limitation rather than
  claiming a browser check that didn't happen.
  **Per-planet badhaka highlighting added same day** (owner — "IN THE
  COLIMNS PLANET ALSO NEED HIGH LIGHT DIFFERNT COLOR"): the two row-level
  badhaka alerts name a sign but didn't flag *which planet* sits there —
  the same gap `is_shoonya` already closed for the Tithi Shunya Rashi
  concept. Changed `_badhaka_alert()` to return `(alert_dict,
  badhaka_sign_index)` instead of just the dict, so the already-computed
  sign can be reused to flag matching points with no second lookup.
  `_graha_point`/`_lagna_point` gained `is_badhaka_lagna`/
  `is_badhaka_moon`. **Caught and fixed an F841 before shipping**: the
  first draft kept both the new `badhaka_sign_lagna`/`badhaka_sign_moon`
  locals (via a second `vedic.badhaka_from()` call) *and* the original
  `_badhaka_alert()`-returned dicts, then rebuilt the dicts a second time
  inline when assembling the row — ruff caught the now-unused first-call
  locals; fixed by changing `_badhaka_alert`'s own return shape rather
  than computing the same pure function twice per row. New
  `PlanetDayPoint` fields of the same names. Tests:
  `test_all_planets_daylog_shape_and_columns` strengthened in place with
  a definitional check per point per row (no new test). Backend 769
  non-DB pass unchanged; ruff/black clean. Frontend: indigo "`<planet>`
  badhaka (L)" / cyan "`<planet>` badhaka (M)" tags added beside the
  existing rose shoonya tag — three deliberately distinct colours, since
  a cell can carry more than one at once. `tsc -p`/`vite build` clean
  (same baseline, confirmed the one flagged line is the pre-existing
  Dasha-grid error). Live-verified on real data: 2000-01-03's Lagna-based
  badhaka sign (Vrischika) correctly flagged *both* Moon and Venus (two
  planets genuinely sharing that rashi that day) while the independent
  Moon-based badhaka sign (Karka) flagged Rahu — proof the two flags
  discriminate by actual rashi match rather than only ever lighting up
  one body. No Playwright available this session (confirmed again) —
  verified via build + live API values, same disclosed limitation as the
  prior turn.
  **Tags compacted same day** (owner — "(L),(M) ENOUGH AND COLOR BOLD IN
  THE PLANET"): dropped the "`<planet>` badhaka (L/M)" block lines for a
  bare bold `(L)`/`(M)` suffix set right beside the rashi word, same
  indigo/cyan — no backend change, pure frontend trim. `tsc -p`/`vite
  build` clean (same baseline); confirmed the new suffix strings landed
  in the shipped bundle and the running `vite preview` on :5173 is
  already serving that exact build (same file hash), no restart needed.
  **Date-cell alert labels shortened same day** (owner, pasting a
  before/after example — current "Shoonya: ... / Badhaka (Lagna): ... /
  Badhaka (Moon): ..." then the desired "(S): ... / Badhaka (L): ... /
  Badhaka (M): ..."): read as asking to extend the same abbreviation the
  per-planet tags just adopted up to the date cell's own three alert
  lines — `Shoonya:` → `(S):`, `Badhaka (Lagna):` → `Badhaka (L):`,
  `Badhaka (Moon):` → `Badhaka (M):`, colours/data unchanged, label-only.
  `tsc -p`/`vite build` clean (same baseline); confirmed the new label
  strings landed in the bundle and the running preview already serves
  that exact build.
  **"Badhaka" abbreviated to "(B)" same day** (owner — "Badhaka -> (B)"):
  `Badhaka (L):`/`Badhaka (M):` → `(B) L:`/`(B) M:` on the date cell's
  two alert lines. Label-only; colours/data unchanged. `tsc -p`/`vite
  build` clean (same baseline); confirmed in the bundle, preview already
  serving that build.
  **Shoonya rashi's own lord added same day** (owner — "badaga lord
  /shoonya lord little symbol"): `shoonya_rashis` was a bare `list[str]`
  of rashi names — changed to `list[ShoonyaRashiLord]` (`{rashi, lord}`,
  a clean break, consistent with how this project has handled a few
  other same-day schema reshapes rather than a parallel array or a
  migration path) with each rashi's classical ruling lord from
  `vedic.RASHI_LORDS`. Rendered paired with the same `→` ("little
  symbol") the two badhaka lines already use:
  `(S): Tula → Venus, Makara → Saturn`. Tests: the existing tithi-shoonya
  cross-check test extended in place, no new test count. Backend 769
  non-DB pass unchanged; ruff/black clean. `tsc -p`/`vite build` clean
  (same baseline). Hand-verified on real data across two days
  (Tula→Venus, Makara→Saturn, Vrischika→Mars, Simha→Sun) — all match
  classical rulership.
  **Shoonya tags renamed (SP)/(SS) same day** (owner — "Shoonya planet
  (SP)and Shoonya sign(SS)"): the per-planet "`<planet>` shoonya" block
  line compacted the same way the badhaka per-planet tags already were
  — dropped for an inline bold rose `(SP)` suffix right beside the
  rashi, alongside the existing `(L)`/`(M)` badhaka suffixes. The date
  cell's own row-level `(S):` alert label renamed `(SS):` to
  disambiguate from the new per-planet `(SP)` tag now sitting right next
  to it. Label/presentation only, no schema change. `tsc -p`/`vite
  build` clean (same baseline); confirmed both new marker strings in the
  bundle and the running preview already serving that exact build.
  **`(SS)` pairs stacked one per line same day** (owner, pasting a
  comma-joined four-rashi example — "/one by one below"): each
  `rashi → lord` pair under `(SS):` now renders on its own line instead
  of comma-joined on one row — the same "one by one" treatment this
  screen's O/H/L/C column already got earlier in its history. Pure
  frontend, no backend/schema change. `tsc -p`/`vite build` clean (same
  baseline); confirmed the running preview already serves that exact
  build.
  **Default sort changed to date descending same day** (owner —
  "default order by need date desc"): was `-ret` (biggest up-day first,
  the convention most other day logs in this app default to) — changed
  for this screen only, in the three places that each carried their own
  default (router `Query`, `run_all_planets_daylog`'s own parameter
  default, frontend `useState`). Tests: the existing sort/date-range test
  extended in place with a row-for-row comparison of the no-`sort` call
  against an explicit `sort="-d"` call, not just a reordering guess.
  Backend 769 non-DB pass unchanged; ruff/black clean. `tsc -p`/`vite
  build` clean (same baseline). Live-verified via a direct curl with no
  `sort` param before touching the browser: echoed `sort: "-d"`, dates
  `2026-10-19, 2026-10-16, 2026-10-15, ...`; confirmed the running
  preview already serves the matching frontend build.
  **Shoonya lord flag added same day** (owner — "shoonya lord note in
  planet columns (S) or some color bold"): a different concept from
  `is_shoonya` — new `is_shoonya_lord` flags the graha that classically
  *rules* one of today's void rashi(s), even when it isn't physically
  sitting there (always `False` for the Lagna). **Caught and fixed a
  real bug by checking live data rather than trusting the test suite**:
  the first cut compared `body.lower()` against un-upper-cased
  `vedic.RASHI_LORDS` values, but `RASHI_LORDS` stores upper-case
  ("VENUS") on direct inspection — the comparison silently always
  failed, every planet showed `is_shoonya_lord: false` regardless of
  day, *and* the test's own `expected_lords` had the identical
  mismatch baked in, so it passed for the wrong reason (`False ==
  False`) until a live curl exposed it. Fixed by explicitly
  upper-casing both sides — same bug class and fix as the earlier
  KP-lord-relation casing bug. Frontend: fuchsia bold `(SL)` suffix
  beside `(SP)`/`(L)`/`(M)` — a deliberately distinct code/colour from
  `(SP)`, not the bare `(S)` the owner floated as an alternative (would
  have collided with `(SS)`/`(SP)` already in use). Tests: the existing
  shoonya cross-check extended in place with the same upper-cased fix,
  no new test count. Backend 769 non-DB pass unchanged; ruff/black
  clean. Live-verified post-fix: 2000-01-03's void rashis Tula (lord
  Venus) / Makara (lord Saturn) now correctly flag Venus/Saturn `true`
  while each sits elsewhere that day (Vrischika/Mesha) — proving the
  flag tracks rulership, not occupancy. No frontend rebuild needed for
  this turn's fix (backend-only).
  **Same four flags brought onto the Day-detail screen's intraday chart,
  2026-10-13** (owner, pasting an All-planets row for a future date —
  "these value Market — intraday below need to show this row in the
  chart below"): asked via `AskUserQuestion` which of two readings was
  meant — a new table under the chart, or enriching the chart's own
  planet-places lane with the same highlighting — since this touches a
  different screen (`daylog.day_detail` / `AstroDay.tsx`) with real
  design tradeoffs; owner picked the lane enrichment. Added `is_shoonya`/
  `is_shoonya_lord`/`is_badhaka_lagna`/`is_badhaka_moon` to `day_detail`'s
  own `positions` entries (new `DayPlanet` fields), computed by reusing
  the already-built sibling `badhaka`/`tithi_shoonya` fields in the same
  response rather than a second ephemeris pass. `SessionDashaPlot`'s
  bottom planet-places lane gained small coloured dots stacked on each
  flagged planet's own vertical tick line — rose/fuchsia/indigo/cyan,
  the exact same colours the All-planets tab's `(SP)`/`(SL)`/`(L)`/`(M)`
  tags already use — chosen as dots on the existing tick line rather
  than more text, since the lane is already tight on room for 10
  bodies. Tests: `test_day_detail_has_market_and_astro` extended in
  place — cross-checks every position's four flags against the same
  response's own sibling `badhaka`/`tithi_shoonya` fields, no new test
  count. Backend 769 non-DB pass unchanged; ruff/black clean. `tsc -p`/
  `vite build` clean — confirmed via `git stash` that `AstroDay.tsx`'s
  existing TS2532/TS18048 errors (unrelated array-indexing/string-split
  patterns) are at the same count in the committed baseline, none
  inside the new code. Live-verified on real data (2000-01-03,
  BANKNIFTY) via a direct curl before touching the frontend: Venus/
  Saturn correctly flagged `is_shoonya_lord` (lords of that day's void
  rashis Tula/Makara) while sitting elsewhere, Moon/Rahu correctly
  flagged `is_badhaka_lagna`/`is_badhaka_moon` matching the `badhaka`
  list's own signs, Lagna/Ketu correctly flagged `is_shoonya` for
  sitting in Makara — all six hand-checked against the response's own
  sibling fields, no casing bug this time (used `.title()` consistently
  on both sides, avoiding the earlier bug class by construction).
  **Same four flags brought to the existing "Planets" table too, same
  day** (owner — "Market — daily candle below need to show all planet
  position on the particular day but not showing previous command also
  same"): asked via `AskUserQuestion` to pin down the ask, since the Day-
  detail screen already has a "Planets — sidereal positions" panel
  further down the page (not literally under "Market — daily candle")
  that wasn't yet showing the new flags — owner confirmed "add flags to
  the existing panel," not a new/duplicated/relocated one. No backend
  change (the flags were already on each position from the prior turn).
  `planetCols`'s existing "state" column (which already holds retro/
  dignity/changed-retrograde badges) gained the same four small coloured
  pills, plus a one-line legend above the table. Pure frontend. `tsc -p`/
  `vite build` clean — same 10 pre-existing `AstroDay.tsx` errors,
  unchanged count; confirmed the new tag classes/strings landed in the
  bundle and the running preview already serves that exact build.
  **All-planets row added to the Day-detail screen, same day** (owner —
  "Market — intraday below need to add that all planet particular date
  row here"): a genuine new display, not another flag-only pass — the
  exact All-planets day log row rendered directly below the "Market —
  intraday" chart. `day_detail`'s positions gained `rashi_lord`/
  `sub_lord` (one-liners from `vedic.RASHI_LORDS`/`kp_chain()`, both
  already available in this module) — the two fields the All-planets row
  shape needed that `is_shoonya`/etc. hadn't already added. Rather than a
  second divergent rendering, extracted the existing inline per-planet
  cell JSX out of `AllPlanetsDayLog` into a shared `frontend/src/
  features/astro/PlanetCell.tsx` — same precedent as the earlier
  `KpLordsPanel` extraction. **Caught and fixed a real type mismatch
  during the extraction**: `PlanetDayPoint.house_from_lagna`/`_moon` are
  always non-null on the All-planets log, but `day_detail`'s own
  `DayPlanet` types them nullable (a real possibility there, same reason
  the existing "Planets" table's own `houseOf()` helper already handles
  `null`) — widened `PlanetCellData`'s two house fields to `number |
  null` with a dash fallback, rather than narrowing day_detail's type to
  match a false assumption. New `AstroDay.tsx` panel, "All planets —
  this day," a horizontally-scrollable row of 10 `PlanetCell`s placed
  right after "Market — intraday," before "Panchang" — exactly where
  pointed. **Also caught and removed a second, genuinely new type error
  the refactor itself introduced**: with the inline cell gone,
  `AstroStudy.tsx`'s `PlanetDayPoint` type import became unused
  (TS6196) — removed before shipping. Tests: `test_day_detail_has_
  market_and_astro` extended in place — cross-checks every position's
  `rashi_lord`/`sub_lord` against `vedic.RASHI_LORDS`/`kp_chain()`
  directly, no new test count. Backend 769 non-DB pass unchanged; ruff/
  black clean. `tsc -p`/`vite build` clean — `AstroDay.tsx` still exactly
  10 pre-existing errors, `AstroStudy.tsx` back to its own 1,
  `PlanetCell.tsx` zero. Live-verified on real data (2026-10-12,
  BANKNIFTY): every position's `rashi_lord` hand-matched classical
  rulership (Tula→Venus, Kanya→Mercury, Karka→Moon, Meena→Jupiter,
  Kumbha→Saturn, Simha→Sun); confirmed the new panel's title string and
  the build hash match the running preview before calling it done.
  **Moved inside the chart panel, same day** (owner — "good before the
  time one div ahead move up" — ambiguous enough to ask via
  `AskUserQuestion`; confirmed it meant moving the new row inside
  "Market — intraday," right after the chart and before the hourly-bars
  table, not as its own separate panel after the whole intraday
  section). Relocated the row's own wrapper div from a standalone Panel
  into that same panel's `bars.length > 0` branch, between
  `SessionDashaPlot` and the `MD / AD / PD` caption — it now shares the
  chart's own bars-exist gating instead of always showing independently.
  Pure reposition, no new logic. `tsc -p`/`vite build` clean — same
  10/1 pre-existing baseline counts; confirmed in the bundle and the
  preview serves that exact build.
  **Row wraps instead of scrolling, same day** (owner — "remove scroll
  wrap it row"): the all-planets row's container swapped
  `overflow-x-auto` for `flex-wrap`, so all 10 cells are visible
  without scrolling. Pure CSS change; confirmed in the bundle, preview
  already serving that exact build.
  **Previous / Next date navigation added same day** (owner — "in that
  screen next previous in link button to move dates"): a plain calendar
  ±1 day `Link` either side of the date heading — every astro day, not
  only trading days, matching how this screen already handles any date.
  New `shiftDate(iso, days)` helper, local-time `Date` math consistent
  with `longDate`'s own parsing convention in this file (not UTC);
  `underlying` carried over in both links. Hand-verified the date math
  node-side across a year boundary both directions and a leap day
  before touching the browser. Pure frontend, no backend change. `tsc
  -p`/`vite build` clean — same 10 pre-existing baseline errors;
  confirmed the new link labels in the bundle and the preview serves
  that exact build.
  **All-planets row made price-independent, same day** (owner — "price
  there or not need to show planet details"): the earlier "move inside
  the chart panel" turn had nested the row inside `bars.length > 0`'s
  true branch only, so it silently disappeared on any date with no
  intraday bars (e.g. anything before the 2022 M1 floor) even though
  astro positions exist for every date regardless of market data.
  Extracted it into its own small `AllPlanetsThisDay({ positions })`
  component — a plain null-returning function, not a precomputed JSX
  variable (needed to dodge a TS possibly-undefined complaint on `d` at
  the point a variable would have been declared) — and rendered it in
  **both** branches: right after the chart when bars exist, right after
  the "no bars stored" message when they don't. Pure frontend
  reposition/refactor, no backend change — the data was always there,
  just not rendered on this path. Live-verified the exact gap via a
  direct curl before touching the browser: 2000-01-03 (BANKNIFTY) has 0
  hourly bars and `market.d1: null` but a full 10-position
  `astro.positions`. `tsc -p`/`vite build` clean — same 10 pre-existing
  `AstroDay.tsx` errors (same codes, shifted lines), zero new ones;
  confirmed the component's string in the bundle and the preview serves
  that exact build.
  **`lord_relation_moon` added 2026-10-17** (owner, pasting an All-planets
  row and asking for "another one" — "here its Moon naksatra based
  another one add moon based also add"; genuinely ambiguous, disambiguated
  via `AskUserQuestion` into three candidate readings, owner picked "each
  lord's house counted from Moon's rashi"). A new value per point on the
  All-planets day log only (day_detail wasn't the screen asked about this
  time): that point's own nakshatra-lord's house (1-12), counted with the
  Moon's own rashi as house 1 — the exact same "relation" concept the Moon
  nakshatra-lord screen built back on 2026-09-25 (`docs/13` §5.1b), applied
  here to every point's own lord instead of only the Moon's. New
  `_lord_relation_moon()` helper looks the lord graha's own current rashi
  up in the already-built `positions` map this function already threads
  through for the badhaka/shoonya work, rather than a second query —
  upper-cased explicitly on both sides of the dict lookup, the same bug
  class as the earlier KP-lord-relation and shoonya-lord casing bugs,
  caught by pattern-matching those past fixes proactively rather than by a
  live-data surprise this time. New `PlanetDayPoint.lord_relation_moon:
  int`. The shared `PlanetCell` gained it as an **optional** field —
  day_detail's own `DayPlanet` positions don't carry it yet, so the cell
  only renders the new black "Relation (Moon): `<n>`" line when present,
  rather than forcing an unrequested day_detail backend change. Tests:
  the existing shape test gained a range check (1-12) for every point on
  every row; the existing raw-join test gained a definitional cross-check
  for Sun against two further independently-written raw lookups (the
  lord's own rashi that day, the Moon's own rashi) — no new test count,
  both extended in place. Backend 769 non-DB pass unchanged; ruff/black
  clean. `tsc -p`/`vite build` clean — same 10/1 pre-existing baseline
  counts, `PlanetCell.tsx` itself zero. Live-verified on real data
  (2000-01-03, BANKNIFTY) via a direct curl before touching the frontend,
  hand-checking all 10 points against the classical formula — including
  the self-referential case of Mars ruling its own nakshatra that day
  (`((10-7)%12)+1 = 4`, matching the live value exactly) and the Lagna's
  own lookup through the shared `positions` map (`((7-7)%12)+1 = 1`,
  matching exactly) — confirmed before the frontend was ever touched.
- **Read-only sharing — Tailscale or a temporary tunnel** (owner requests 2026-09-21: "i have
  installed login tailscale can we show my other friend access it" → "they need install … any other
  way access the url" → "a temporary tunnel … its ok"; `docs/DEVELOPMENT.md`). Findings that
  shaped it: the API had **no auth** and listened on `0.0.0.0`; the dev server had the client
  passcode gate off (`VITE_SHARE_MODE=0`, left over from testing); the client passcode's hash ships
  in the JS (brute-forceable offline); and **Vite 6.0.3's dev server leaks files** —
  `/@fs/<abs path>?import&raw??` returned `backend/pyproject.toml` from outside the project (so
  `backend/.secrets/upstox_token.json` was readable by anyone reaching :5173). Now: (1) the API binds
  `127.0.0.1`; (2) **`:5173` is `vite preview` of the built app** (static only, no `/@fs`; dev runs on
  `:5174`, localhost); (3) `frontend/vite.share.ts` — a **server-side login** for everything that is
  not this PC/LAN (or that carries a forwarding header: cloudflared/ngrok/`tailscale serve`),
  password = `SHARE_PASSWORD` env at server start (never in the bundle; unset ⇒ remote refused,
  503), HttpOnly/SameSite/`Secure` 12 h in-memory session, rate-limited login (429), safe `next=`
  redirect; (4) `frontend/vite.guard.ts` — after login viewers are **read-only** (403 on every
  non-GET `/api` except the stateless payoff POST). **`scripts/share.ps1`** builds the static app,
  fetches Cloudflare's `cloudflared.exe` into git-ignored `tools/`, starts preview with a fresh
  random password, opens a quick tunnel and prints link + password (`-Stop` closes it).
  Tests: `tests/viteShare.test.ts` + `viteGuard.test.ts`, 21 vitest cases (fake req/res — the repo's
  MSW setup blocks real sockets). **Live-verified through a real `*.trycloudflare.com` link:**
  anonymous 401, wrong password 401, right password 303 + HttpOnly+Secure cookie, read chain 200,
  payoff POST 200, DELETE/PATCH/`POST /runs` 403 (Cloudflare's forwarding headers are recognised —
  which also settles the earlier "does `tailscale serve` add them?" doubt only for Cloudflare, not
  Tailscale), `/@fs` trick returns the SPA page (0 token strings), a real browser logs in and renders
  the builder with 39 live strikes, zero page errors. **Test-workflow consequence:** Playwright must
  target a throwaway `VITE_SHARE_MODE=0 npm run dev -- --host 127.0.0.1 --port 5174`; the shared
  `:5173` is a *built* bundle, so run `scripts/share.ps1 -Rebuild` (or `npx vite build`) after
  frontend changes. **Done 2026-12-06:** Vite upgraded to 6.4.6, so the dev server's
  `/@fs` trick now returns 403 too. Accepted weak points: one shared
  password; viewers can read everything; quick tunnels have no uptime guarantee.
- **Gold / USD-INR history — data, front UI and Astro** (owner 2026-09-21 — "gold data day wise inr and india can we get as
  much can inr and usd" → "front ui and astro also need mainly need to astro planet transit also"; `docs/DEVELOPMENT.md`,
  `docs/07` §4.28, `docs/08`, `docs/13` §5.1a): `backend/scripts/fetch_gold.py` (stdlib only) pulls LBMA USD/GBP/EUR AM+PM fix
  **1968→** (14.8k days), USD/INR (**2003→**; Yahoo fallback — FRED timed out), a *derived* ₹/10 g **parity** series (5.7k days; ex
  duty/GST — MCX ran ~15% above it on 2026-09-18), NSE gold ETFs (GOLDBEES **2007→**, 3.8k days) and MCX GOLD futures front-month
  stitched (**~1 year only** — Upstox serves candles for still-listed contracts). **`python -m app.gold.loader load|remove`**
  (`app/gold/`) loads them as five **untracked, inactive `INDEX`-type instruments** (`GOLD-USD-INDEX`, `GOLD-INR-INDEX`,
  `USDINR-INDEX`, `GOLDBEES-INDEX`, `MCXGOLD-INDEX`; 30,521 D1 bars at first load) — **no schema change / migration**, idempotent,
  replace-semantics, reversible; the worker never touches them. `GET /api/v1/gold/daily` (`app/gold/daily.py`, 60 s cache) pivots
  them by date with each series' own day-over-day %; the **Gold** screen (`/gold`, nav link) is a sortable/paginated table + date
  filters + links into Astro; the **Astro** underlying dropdown now offers the gold series, `?underlying=&view=` deep-links, and a note
  for single-price series (range 0, gap = whole move). Because they are ordinary instruments with D1 bars, the **planet-transit study
  and every other astro view work on gold with no study-code change** (live: Saturn in Meena on Gold USD = 372 of 6,750 days, mean
  +0.11% vs +0.05% baseline, 54.0% up; Saturn periods on GOLDBEES = 34; multi-planet Saturn-Meena + Rahu-Kumbha = 340 days). Tests:
  `tests/test_gold.py` — 9 pure (CSV→bar conversion, AM fallback, weekend rule, `clean_fx`, pivot/change/None handling) + 3
  DB-marked (idempotent load, reversibility, no forming-day bars, endpoint read); backend **754 pass** (was 745), 154 skipped.
  **Data-quality catches (each found by checking the numbers, not assumed):** Upstox's Cloudflare returns 403 (error 1010) to scripts
  with no browser `User-Agent`; Stooq serves a bot-check page; Yahoo `range=max&interval=1d` silently returns *monthly* rows;
  Yahoo's USD/INR carried **691 weekend prints** (they leaked into the gold table as fake days) and **glitch prints** (52.49 on
  2012-01-27/-31 while the rate was ~49.4 → a fake ±6% "USD/INR day" and a fake ₹ gold jump) — now weekday-only with a
  spike filter that removed exactly 5 prints and kept real stress days (Lehman 2008, March 2020, Aug 2013). Decision 2 (NSE
  index/derivatives scope; no commodity/forex source) is **narrowed** — see §3b. **Known baseline, not mine:**
  `frontend/tests/dashboard.test.tsx` fails since the initial commit (the Dashboard uses `/api/v1/board`; the MSW handlers only mock
  `/scores`).
- **IRDAI life-insurance master data** (owner 2026-11-25 — "Insurance & Through basic web crawler
  can we put some real data" → IRDAI industry data, "its master data for pull up and fill"; data
  only, no UI yet). `backend/scripts/fetch_irdai_life.py` (stdlib only — `.xlsx` read as zip+XML, no
  openpyxl) walks IRDAI's paginated "Monthly Business Figures — Life" list, downloads each "First
  year premium of Life Insurers as at DD.MM.YYYY" `.xlsx` into git-ignored `backend/data/insurance/raw/`
  (cached; re-runs fetch only new months), parses the English sheet — per insurer + Private/Grand
  Total, per category (Total + 5 premium types), current-year **month** and **FY-to-date** First Year
  Premium (₹ cr), policies, group lives, sum assured (₹ cr), FYP market share — into
  `data/insurance/irdai_life_fyp.csv`. New table `irdai_life_new_business` (migration **`0012`**,
  additive; identity `(as_of, entity, category)`), loader `python -m app.insurance.loader
  load|remove` (idempotent upsert, per-month replace). **First crawl: 53 months, 8,496 rows** —
  Apr 2023 → Oct 2026 continuous, plus 10 scattered 2020–23 months (IRDAI's older files are `.xls`/PDF,
  not parsed — would need `xlrd`). Verified every month reconciles exactly: insurers sum to IRDAI's
  Grand Total, categories sum to each insurer's Total (e.g. Oct 2026 FY-to-date ₹2,88,518 cr, LIC
  58.8% share). Insurer names are stored as printed that month (IRDAI renames over time). Tests:
  `tests/test_irdai_life_parse.py` (4, pure, synthetic xlsx incl. the 2022-23 "Premium" header
  variant); `test_db_schema.py` counts 29→30 / 37→39. **Migration applied to the live DB 2026-12-06** (owner request, after a `pg_dump` backup). Not wired into the worker.
- **Paper trading — steps 1–3 of 4** (owner-authorised 2026-12-06, `docs/18`, decision 15 extended — see §3b): pure core `app/paper/` — `charges` (Fyers-style per-fill table, GST 18% of brokerage+exchange+SEBI+IPFT, buy-only stamp duty, DP on delivery/MTF sells, MTF interest via the real slab table), `rules` (owner's starting rules; exits never blocked), `ledger` (fills -> average-cost positions, realised P&L, capital in use), `autoclose` (stop / target / 15:15 square-off; stop wins a tie). `tests/test_paper_core.py` 21 pass, ruff/black clean. Default charge rates are the published rate card as understood, **not yet checked against a real contract note**. Step 2 (same day): migration `0013` (`paper_accounts` / `paper_orders` incl. rejected + violations / `paper_fills` / `paper_position_levels` — **applied to the live DB 2026-12-06** at the owner's request, after a `pg_dump` backup; `GET /paper/account` live-verified 200), `app/paper/market.py` (F&O by tracked `contract_key`, stocks by NSE symbol → `NSE_EQ|ISIN` from the local Upstox master; live LTP, M1-close fallback; option expiry rank + strikes-from-ATM), `app/paper/service.py` (place / close / set stop-target / auto-close / account, positions, fills, stats), 8 endpoints under `/api/v1/paper/*` (`docs/07` §4.29; 503 until 0013 exists; a rule breach is a 200 `accepted=false`), worker job `analytical-paper-autoclose` (60 s, in session, toggle `paper_autoclose`). `tests/test_paper_service_db.py` 7 DB-marked (not run locally — no test DB); backend 943 pass; ruff/black clean. Live read-only check: IRCTC → `NSE_EQ|INE335Y01020` ₹445.15, NIFTY 25700 CE resolved rank 1 / 0 strikes from ATM / lot 65 ₹167. Step 3 (same day): `/paper` screen (`frontend/src/features/paper/PaperTrading.tsx`, nav link "Paper") — account + rule usage, order form (tracked F&O pickers / NSE stock symbol), open positions with inline stop/target + close, stats, orders incl. blocked, fills with charge breakdown, editable rules — plus a "Paper-trade these legs" panel in the strategy builder (`PaperLegs.tsx`). `vite build` clean, no new tsc errors, vitest 39/40 baseline; not screenshot-verified (no Playwright here). (The migration has since been applied.) Step 4 (same day, owner "go charges and replay"): **charges** re-priced the owner's 23 real Fyers charge days with the paper model — fixed three gaps (no IPFT; SENSEX/BSE options 0.0415% exchange; MTF/delivery same-day round trips charged as intraday, `fill_charges_same_day`); now F&O within ₹0.80/day, equity within ₹0.82 on 15 of 17 days (`docs/18` §4). **Replay** of Fri 4 Dec from stored M1 with a fake clock in a rolled-back transaction: every rule, stop auto-close, 15:15 square-off and manual close behaved; it found that three in-limit positions lost ₹4,462 against the ₹2,000 daily limit, so (owner chose both, as toggles) `count_open_risk` and a `daily_loss_autoclose` kill switch were added — re-run ends at −₹2,085. Backend 955 pass. Remaining: a short live-session check.
- **Options: chain-only** (owner-authorised 2026-09-01). Tracked NIFTY /
  BANKNIFTY / SENSEX option contracts (ATM ± `strike_window`, next
  `max_expiries`) ingest M1 + OI only and, in ANALYZE, run **only**
  `open_interest` — every premium-series technical is `NOT_APPLICABLE` and
  `expected_analyses(OPTION) = {open_interest}` (`docs/04` §2.3/§4). Read views:
  **option chain** (IV/greeks/PCR/max-pain, `docs/05` §11.3) and **OI pulse**
  (trending OI: strike-ladder ΔOI + buildup, PCR/max-pain vs. open, OI walls,
  net bias, 5-min session time-series trace — `docs/05` §11.4, `docs/07` §4.11).
  Pure `analytical_core.options`; computed on read, not persisted.
  **Big OI movers** (owner-authorised 2026-09-10, `docs/05` §11.4 / `docs/07`
  §4.22): `GET /instruments/{id}/oi-movers` — the near-expiry option strikes that
  added / reduced the most session OI, two split lists, each row with session
  ΔOI + last-15-min ΔOI + buildup label + moneyness; a thin re-shape of the
  OI-pulse ladder (`services.oi_movers`). `/instruments/:id/oi-movers` screen.
  Options only, positioning labels only.
  **CE/PE split** (owner-authorised 2026-09-17 — "CE PE sepearte box"):
  `OiMovers.tsx` splits each Added/Reduced panel into side-by-side `Calls
  (CE)` / `Puts (PE)` boxes (`CePeBoxes`) instead of one mixed table; the two
  Added/Reduced panels stack full-width rather than sitting side by side so
  each CE/PE box keeps a full half-page width for its 8-column table.
  **LTP trace tab** (owner-authorised 2026-09-17 — "oI price build more one
  area hope fully they will sl some where will find liquidity can u give
  another tab with time ltp and nifty ltp"): new pure
  `analytical_core.options.build_ltp_trace` (reuses `oi_pulse`'s existing
  `_at_or_before` lookup) pairs one strike's session M1 premium ticks with
  the underlying's own LTP at/just-before the same instant — no indicator,
  no resampling, no positioning label, just the raw time/price/price triple
  a trader watches to see where a crowded strike's premium tracks or breaks
  from the underlying. `services.oi_mover_ltp_trace` resolves the option
  instrument for `(strike, option_type)` on the same near expiry as
  `oi-movers`/`oi-pulse`. `GET
  /instruments/{id}/oi-movers/ltp-trace?strike=&option_type=`. Frontend adds
  a `Movers` / `LTP trace` tab switcher to `OiMovers.tsx`; clicking a strike
  in the Movers tab jumps straight to its trace (`onSelect` on
  `MoversTable`), or it can be picked from a dropdown defaulting to today's
  top OI add. Backend **711 pass** (was 708); ruff/black clean. `vite build`
  clean. Live-verified on NIFTY: 385 per-minute ticks for the top add
  (23,300 PE), option LTP and NIFTY LTP correctly paired tick-for-tick,
  zero console errors on screenshot.
  **OI column added same day** (owner — "Strike LTP trace WITH oi NEEDED"):
  `build_ltp_trace` gained an `oi_series` param (`LtpTracePoint.oi`, same
  `_at_or_before` fallback as the underlying side); `oi_mover_ltp_trace`
  loads the resolved option instrument's `OpenInterest` rows the same way
  `oi_pulse` already does and threads them through. Table gained an **OI**
  column between time and LTP, colour-coded vs. the previous tick like the
  price columns. Backend **713 pass** (was 711). Live-verified: strike OI
  moved 67,85,155 → 75,71,460 across the trace, correctly aligned tick-for-
  tick with LTP/NIFTY LTP; zero console errors on screenshot.
  **OI Δ column added same day** (owner — "aDD oi CHANGE ALSO"):
  `LtpTracePoint.oi_change` = `oi` minus the passed-in `oi_series`'s own
  first sample (not a fresh session-open lookup — `oi_series` is already
  pre-filtered to `ts >= session_open` by the caller, same convention as
  `option_premium`/`spot_series`, so its first entry already *is* the
  session-open read). Table gained an **OI Δ** column between OI and LTP,
  signed + colour-coded, reusing the existing `sInt` helper. Backend
  **715 pass** (was 713); one black reformat on `oi_pulse.py`. `vite build`
  clean. Live-verified: `oi_change` reads `0` at the trace's first tick and
  `+35,54,915` by 15:39 IST for the 23,300 PE, tracking `oi` correctly at
  every tick; zero console errors on screenshot.
  **Tick-to-tick OI Δ column added same day** (owner — "PREVIOUS ROW -
  CURRENT ONE COLUMN ADDITONAL NEED", distinct from the cumulative
  `oi_change` above): pure frontend, no backend/schema change — the table
  already has the full ordered series client-side, so "row above it" is
  computed inline (`oiTickDelta`) the same way the existing colour-coding
  already compared adjacent rows. Renamed the existing column `OI Δ` →
  `OI Δ (session)` and added `OI Δ (prev)` beside it so the two are never
  confused. `vite build` clean; live-verified the two columns disagree in
  sign on down-ticks (e.g. `OI Δ (prev) -2,74,430` while `OI Δ (session)`
  stays positive), confirming they're reading different baselines; zero
  console errors on screenshot.
  **1-minute recent-band added + SENSEX near-expiry bug fixed** (owner —
  "ONE MORE FILTER 1MIN OR3 MIN 5 MIN OR10 MIN OR 15 MIN" / "SENSEX SHOWING
  11:45 AM ONLY?"): `time_band`/`recent_window_min` now accepts `1` (router
  `_TIME_BANDS`, frontend `TIME_BANDS`) alongside 3/5/10/15. Separately
  investigated and confirmed the SENSEX report was a real bug, not a
  perception issue — live DB check showed SENSEX's OI for its own weekly
  expiry (2026-09-17, landing that trading day) genuinely stopped updating
  at 11:45/11:46 IST, the exact moment `app.instruments.roll`'s periodic
  universe roll dropped those contracts from `is_tracked` and moved tracking
  to the next expiries (2026-09-24/10-01, both fresh to 15:39); NIFTY never
  hit this since its own near weekly (2026-09-22) wasn't expiring that day.
  Root cause: `services.option_expiries()` never filtered on `is_tracked`,
  so "pick the nearest expiry ≥ today" (used by `option_chain`/`oi_pulse`/
  `oi_mover_ltp_trace` whenever no `?expiry=` is given) kept silently
  resolving to that now-frozen, no-longer-ingesting expiry since its rows
  are still in the table. Fixed with `option_expiries(..., only_tracked=)`
  + a new `services._pick_near_expiry` helper (prefers the nearest tracked
  expiry, falls back to the full list only if nothing at all is tracked),
  wired into all three auto-pick call sites; the full `expiries[]` list
  returned to the frontend is unchanged (still browsable/pickable
  explicitly). Backend 715 pass unchanged (service-layer fix, no new pure
  function); ruff/black clean. Live-verified: `GET
  /instruments/255/oi-movers` now returns `expiry: "2026-09-24"` (was
  `"2026-09-17"`), NIFTY's own `expiry: "2026-09-22"` unaffected, `422`
  still correctly rejects an invalid `time_band`; screenshotted both the
  `1m` band button and SENSEX's corrected expiry live, zero console errors.
  **LTP trace grouping with a low–high band** (owner — "i NEED FILTRATION
  IN ltp TRACE IF LTP LOW HIGH BAND LIKE IF 5 MIN MULTIPLE PRICE MEANS"):
  100% frontend, no backend/schema change. New `bucketTrace(series,
  bucketMin)` in `OiMovers.tsx` groups the raw 1-min `series` into
  session-open-anchored N-min windows (`1m` = 1:1 passthrough, the default);
  each window reports `optLow`/`optHigh`/`optClose` (+ the underlying's own
  low/high/close) and the window's *last* tick's OI/`oi_change` (a running
  value, not banded). A new `band(lo, hi, fmt)` helper renders a single
  price when `lo === hi`, a `low–high` string otherwise — directly matching
  the request ("if 5 min multiple price means" → show the band, else just
  the one price). Row up/down colouring compares each window's **close**
  (last tick) to the previous window's close, not high-to-high — avoids a
  fragile `||`-chained fallback an earlier draft used and was caught before
  shipping. New `group` button row (`1/3/5/10/15m`, same values as the
  Movers tab's recent-band) sits next to the strike picker; time column
  becomes a range (`15:35–15:39`) once grouped; column headers gain
  `(low–high)` while grouped. `vite build` clean. Live-verified on NIFTY
  23,300 PE: 385 ticks → 77 rows at `5m` (385/5, exact), e.g. `15:35–15:39`
  showing PE LTP `99.00–104.70` and NIFTY LTP `23,270.60` (single value —
  NIFTY didn't move within that window); zero console errors on either
  granularity screenshotted.
  **LTP Δ / underlying Δ price-difference columns added same day** (owner —
  "CAN U ADD PRICE DIFFERNCE IN ltp TRACE"): new `sPrice` signed-price
  formatter (mirrors the existing `sInt`); `optDelta`/`undDelta` = each
  row's `optClose`/`undClose` minus the previous row's (the same close
  fields the grouping feature already computes for colouring — no new
  data, just surfaced as its own cell), rendered right after their
  respective LTP/band columns. `vite build` clean; screenshotted both `1m`
  and `5m` showing signed deltas alongside the bands (e.g. `5m` window
  `15:35–15:39`: PE LTP `99.00–104.70`, `LTP Δ -7.70`), zero console errors.
  **OI ladder — a new third tab** (2026-09-18, owner: "OI Delta only that
  time change only ... like this one more display option in LTP Trace [/]
  oi movers", pasted a mocked-up time × price grid — confirmed via
  `AskUserQuestion` before building as a classic CE | strike | PE
  option-chain ladder, mirrored, showing OI **change between time columns**
  rather than a snapshot). New pure `analytical_core.options.build_oi_ladder`
  (+ `OiLadder`/`OiLadderRow`/`OiLadderCell` dataclasses) in `oi_pulse.py`:
  per strike, CE/PE OI at each of N ascending time marks via `_at_or_before`,
  each cell's `oi_delta` = that mark's OI minus the mark before it (`None`
  on the first column — deliberately delta-only per the owner's framing, not
  raw OI), optionally windowed to strikes within `window_up`/`window_down`
  of ATM (reuses the same step-inference convention as `build_oi_pulse`'s
  own `trace_window_up`/`_down`). New `services.oi_ladder` generates
  `n_marks` `step_min`-spaced times ending at `min(now, session_close)`
  (default 3 marks, 1 min apart — matches the owner's pasted mock exactly),
  resolves the near expiry via yesterday's `_pick_near_expiry` fix, loads
  only each strike's OI series (no premium/volume needed for an OI-only
  view). New `GET /instruments/{id}/oi-ladder?marks=&step_min=&window_up=
  &window_down=` (`OiLadderResponse`/`OiLadderRow`/`OiLadderCell` schemas,
  `422` on a bad `step_min`, `404` on no options/spot) registered in the
  existing `oi_movers.py` router (same screen family as `oi-movers`/`oi-
  movers/ltp-trace`). Tests: `tests/test_oi_pulse.py` grew 18→23 (per-mark
  OI+delta shape, ATM-nearest-to-spot, window restricts rows, no-window
  keeps every strike, empty legs/marks) — all passed first run. Backend
  **720 pass** (was 715); ruff/black clean. `vite build` clean. Frontend:
  third `OI ladder` tab in `OiMovers.tsx` (`OiLadderPanel`) — `step`
  (1/3/5/10/15m) and `columns` (3/4/5/6) controls, a **Calls (CE) OI Δ |
  strike | Puts (PE) OI Δ** table with calls reading left→right (oldest →
  newest, toward the strike column) and puts right→left (mirrored, newest
  closest to the strike column, achieved by reversing both the PE header
  marks and each row's own `put` cell array together so they stay aligned),
  ATM row amber-highlighted, rows sorted highest-strike-first (classic
  ladder convention). Live-verified on real NIFTY: default view (±6 strikes,
  1m×3 columns) showed 13 rows, ATM 23,300 correctly highlighted; switching
  to 5m×5 columns showed genuine non-zero OI-Δ values varying by both strike
  and column (e.g. CE 23,350 `+2,37,055` at one mark, `+13,975` at the next)
  — confirming the per-strike-per-mark math is live and not just structurally
  correct; zero console errors on either screenshot.
  **Per-column max-|Δ| elevation added same day** (owner — "each maximum no
  oI change back ground color elevate"): new `maxAbsDeltaStrikePerColumn`
  (per time column, per side, finds the strike with the single biggest
  `|oi_delta|`) and `ladderCellCls` helper — that cell gets an elevated
  background (`bg-emerald-100`/`bg-rose-100` + bold) on top of the usual
  text colour, so the standout mover in each column is visible at a glance
  rather than requiring the reader to scan every number. A `0` delta is
  never elevated regardless of the max-per-column math (an early return in
  `ladderCellCls`), since a flat column has no meaningful "biggest" mover.
  PE-side elevation required mapping the reversed render index back to the
  original `marks` column index (`r.put.length - 1 - i`) so the highlighted
  cell aligns with the correct column even though puts render right→left —
  got this right on the first pass by reusing the exact same index-mapping
  reasoning already needed for the PE header/cell alignment when the tab was
  first built. `vite build` clean; live-verified on real NIFTY at 15m×6
  columns with genuinely varying non-zero deltas — each column's biggest
  mover (e.g. CE `+9,41,460` at one mark, PE `+17,70,925` at another)
  visibly highlighted, zero console errors.
  **Defaults widened** (owner — "default 3 min and 6 columns and add
  another strike above and below"): `OiLadderPanel`'s initial state changed
  `stepMin` 1→**3**, `marks` 3→**6**, and the (previously hardcoded,
  unexposed) `windowUp`/`windowDown` 6→**7** each — one more strike above
  and below ATM. Frontend-only, no backend/schema change (the API's own
  `marks`/`step_min`/`window_up`/`window_down` query defaults are untouched
  — this only changes what the frontend widget requests on first load).
  `vite build` clean; had to restart the dev server mid-verification since
  an unrelated earlier fix that session (binding Vite to the LAN interface
  for `192.168.0.235:5173` access) had dropped the `VITE_SHARE_MODE=0`
  bypass, so the passcode gate briefly blocked the Playwright screenshot —
  restarted with it set, then confirmed live: default view now shows 15
  rows (22,950–23,650, ±7 around ATM 23,300) with `3m`/`6` correctly
  highlighted as the active step/column buttons, zero console errors.
  **Widened again to ±10 + underlying LTP on hover** (owner — "±10 around
  ATM and mouse hover can we show price"): frontend window default 7→**10**
  each side (21 rows now, not 15). Backend: `OiLadder` gained
  `underlying_at_marks: tuple[float | None, ...]`; `build_oi_ladder` gained
  an `underlying_series` param resolved via the same `_at_or_before` lookup
  already used for OI — the underlying's own LTP at/just-before each mark,
  disclosed for hover context, not part of the OI-only cell data.
  `services.oi_ladder` loads the underlying's M1 close series the same way
  `oi_pulse` already does for its own spot series, passes it through.
  Schema: `underlying_at_marks: list[float | None]` added to
  `OiLadderResponse`. Tests: `tests/test_oi_pulse.py` grew 23→25
  (`underlying_at_marks` resolves at/before each mark and carries the last
  known value forward on a gap; all-`None` when no series is given) — both
  passed first run. Backend **722 pass** (was 720); ruff/black clean.
  `vite build` clean. Frontend: each time-column header (both CE ascending
  and PE reversed, using the same original-column-index mapping the
  elevation feature already established) gets a dotted-underline
  `cursor-help` style and a native `title` tooltip — `"NIFTY 23,323.55 @
  12:34"` — no chart, no new UI chrome, a plain hover disclosure. Live-
  verified on real NIFTY: 21 rows (22,850–23,850, ±10 around ATM 23,350),
  header hover confirmed via Playwright reading the `title` attribute
  directly (`"NIFTY 23,323.55 @ 12:34"`), elevation still correct at the
  wider window; zero console errors.
  **Per-cell tooltip + option LTP, replacing the broken native one** (owner
  — "tool tip is a good idea if possible add option price also and tool tip
  not working showing symbol '?'"): the header `title` from the previous
  turn only ever showed the `cursor-help` question-mark cursor to the
  owner, no visible text — native browser tooltips are unreliable to style/
  trigger consistently. Replaced entirely with a real CSS tooltip
  (`group`/`group-hover:block`) on every OI-Δ **cell**. Backend:
  `OiLadderCell` gained `ltp: float | None`; `build_oi_ladder` resolves it
  per mark via `_at_or_before(lg.premium, mk)`; `services.oi_ladder` now
  also loads each option's M1 close series (mirrors the existing OI-series
  query) and passes it into `OiLegSeries.premium` (previously always `()`
  for this endpoint, since it was thought to be OI-only). Schema:
  `OiLadderCell.ltp` added. Tests: `tests/test_oi_pulse.py` grew 25→27
  (option LTP resolves per mark; `None` when no premium series supplied) —
  passed first run. Backend **724 pass** (was 722); ruff clean, one black
  reformat. `vite build` clean. Frontend: new `LadderCell` component
  wrapping each `<td>` in `group relative`, with a `bg-slate-900` tooltip
  showing strike/side/time, OI (+ Δ), LTP, and the underlying's LTP —
  removed the header `title`/`cursor-help` entirely. **Caught and fixed two
  real clipping bugs by screenshotting the actual edge cases, not by
  inspection**: (1) a centred (`left-1/2 -translate-x-1/2`) tooltip on the
  table's outermost columns got cut off by the table's own
  `overflow-x-auto` wrapper — fixed by anchoring to the cell's own edge
  instead (`left-0` for CE cells, `right-0` for PE cells, since CE sits on
  the ladder's left half and PE on its right); (2) a downward (`top-full`)
  tooltip on the table's last row got clipped too — `overflow-x-auto` alone
  computes `overflow-y: auto` per the CSS spec's automatic axis-pairing
  rule (confirmed via `getComputedStyle` in a debug script, not assumed),
  so a tooltip escaping the wrapper's bottom edge is invisible; fixed by
  flipping only the last row's tooltips to open upward (`openUpward` prop,
  `bottom-full` instead of `top-full`). Live-verified on real NIFTY: hover
  tooltips fully visible and correctly positioned at all four extremes
  tested (top-left cell, a middle cell, the last row) — e.g. `"22,850 PE ·
  15:15 / OI 30,50,320 / LTP 6.30 / NIFTY 23,341.85"` for the last row, no
  longer clipped; zero console errors throughout.
  **Column count widened to 25, verified on SENSEX** (owner — "Big OI
  movers — SENSEX options only column scroll view 25 columns check"): the
  `columns` control was capped at `[3, 4, 5, 6]`; 25 at a 15m step is the
  whole 375-minute NSE session in one ladder (375/15 = 25), so widened to
  `[3, 4, 5, 6, 10, 15, 20, 25]`. Backend: the router's `marks` query param
  was separately capped `le=8` (never actually reachable from the old UI
  options, but would have 422'd the moment the frontend offered anything
  above 8) — raised to `le=30`. The table's own `overflow-x-auto` wrapper
  already scrolled correctly; this only needed the two caps raised, no new
  layout work. Tests: 2 new DB-marked cases appended to
  `tests/test_api_option_chain_db.py` (`marks=25` → 200 with exactly 25
  marks/cells per row; `marks=31` → 422) — backend 760 pass unchanged
  (DB-marked, +2 skipped), ruff/black clean. Frontend `tsc`/`vite build`
  clean (confirmed via `git stash` that the file's existing 8 tsc errors
  predate this change byte-for-byte, just shifted 3 lines by the new
  comment — none introduced). Live-verified on real SENSEX end to end:
  curl confirmed `marks=25`→200/`marks=31`→422; in the browser, selected
  `15m` step + `25` columns and scrolled through all three positions
  (Calls start, strike/ATM middle, Puts end) — 25 real columns throughout,
  ATM row and per-column max-Δ elevation both intact, horizontal scroll
  container measured `scrollWidth 3007 > clientWidth 1340` confirming it
  genuinely needs and provides the scroll; zero console errors.
  **Step widened to 30m/1h same day** (owner — "step 1m 3m 5m 10m 15m need
  to ad 30 min and 1 hr"): the request named the ladder's **"step"**
  control specifically — not the Movers tab's identically-valued "recent
  band" toggle, which shares the frontend `TIME_BANDS` constant and the
  backend's `time_band` param but wasn't named. Backend: split a new
  `_LADDER_STEPS = (1, 3, 5, 10, 15, 30, 60)` out of the shared
  `_TIME_BANDS = (1, 3, 5, 10, 15)`, used only by `step_min` on
  `/oi-ladder` — `_TIME_BANDS` (and the Movers tab's `time_band`) stay
  exactly as they were, deliberately not widened alongside it. Frontend:
  `LADDER_STEPS` gained `30`/`60`, with a small `stepLabel()` helper so the
  button reads **"1h"**, not "60m". Tests: 3 new DB-marked cases (30/60
  accepted with the right `step_min` echoed back, `20` correctly `422`,
  and — the one that actually proves the split — the Movers tab's own
  `time_band=30` is *still* `422`, confirming the two weren't accidentally
  widened together). Backend 760 pass unchanged (DB-marked, +3 skipped);
  ruff clean, one black reformat each on the router and the test file.
  Frontend `tsc -p`/`vite build`/`vitest` clean (same pre-existing 8-error
  baseline in this file, now shifted 4 lines). Live-verified on real
  SENSEX: curl confirmed `step_min=30`→200, `step_min=60`→200,
  `step_min=20`→422, Movers `time_band=30`→422 unaffected; in the browser,
  selected the new **"1h"** button and got 6 real hourly columns
  (10:30→15:30) with genuine OI-Δ values and the ATM row still correctly
  highlighted; zero console errors.
  **From/to time window added 2026-09-29** (owner — "need to set from and
  to time because track old today"): the ladder always anchored its
  columns to "now," so there was no way to look at an earlier stretch of
  today's session without waiting for real time to pass. New
  `from_time`/`to_time` query params (`HH:MM`, 24h, IST, given together or
  not at all — `422` on only one given, `from_time >= to_time`, a bad
  format, or a range/`step_min` combination over a new
  `_LADDER_RANGE_MAX_MARKS` (50) cap) — when given, `services.oi_ladder`
  generates columns `step_min` apart across that explicit window instead of
  the default "`marks` recent columns ending now," `marks` itself then
  ignored; `session_open` (the OI/premium series query bound) widens to
  cover `from_time` when it's given, since the existing `now - 1h` heuristic
  was tuned for the default recent-marks mode and would otherwise silently
  truncate an older explicit window. Tests: 5 new DB-marked cases appended
  to `tests/test_api_option_chain_db.py` (valid range produces the derived
  column count, not `marks`; missing one of the pair; `from >= to`; a
  genuinely malformed hour — caught before shipping that `strptime` accepts
  "9:15" without a leading zero, so the test uses "25:00" instead; a
  too-wide range/step). Backend **759 pass** unchanged (DB-marked, +5
  skipped — could not be run locally this session, no `CREATEDB` on the dev
  role, see [[astro-crosscheck]]); ruff/black clean. Frontend: two
  `<input type="time">` fields next to `step`/`columns` in
  `OiLadderPanel`; filling both dims and disables the `columns` buttons
  (a derived-count note in their place) and a `clear` button appears;
  `useOiLadder` only sends `from_time`/`to_time` when both are set, and
  turns off the 45 s in-session auto-refetch for a fixed range (nothing new
  to fetch for a past window). `tsc -p`/`vite build`/`vitest` clean (39/40,
  same pre-existing baseline). Live-verified on real NIFTY: `09:15`→`10:15`
  at `3m` step returned exactly 21 columns of genuine non-zero OI-Δ values
  (not the `marks=6` the buttons were still set to), the `columns` buttons
  visibly dimmed/disabled with the "ignored" note, and `clear` correctly
  returned to the live recent-columns view; zero console errors across both
  screenshots.
  **Premium decay** (owner-authorised 2026-09-11, `docs/05` §11.6 / `docs/07`
  §4.23): `GET /instruments/{id}/premium-decay` — per strike, the theta-implied
  decay since today's session open (linear estimate at the option's current
  Greeks) vs. the premium's actual move, with a `decay_state` (`AS_EXPECTED` /
  `DECAYING_FASTER` / `OFFSET_BY_MOVE` / `NO_DATA`); ATM call/put/straddle
  θ-per-lot + a `fast_decay_zone` flag (`dte ≤ 5`). Built on `option_chain`
  (`analytical_core.options.decay`). `/instruments/:id/premium-decay` screen
  (CALLS\|STRIKE\|PUTS ladder). Options only, descriptive only — no BUY/SELL.
  **Expiry picker narrowed to tracked expiries only 2026-09-28** (owner —
  "option chain need to move one by one near expiry old expiry data no
  need to show if its much more data data need to move historical
  data"): `option_expiries()` (unfiltered — every expiry ever tracked for
  an underlying) was being read straight into the `expiries[]` list the
  Option chain / OI pulse / Premium decay dropdowns render from, with no
  pruning — a just-rolled-off expiry's instrument rows (and its OI/price
  history) never get deleted, `is_tracked` just flips to `false`. A live
  DB check confirmed this was already a real problem, not hypothetical:
  **874 untracked option instruments carrying 3M+ stale OHLCV bars and
  3M+ stale OI rows**, dwarfing the 372 currently-tracked ones. New
  `services.option_expiries_for_display(db, underlying_id, current_expiry)`
  — `option_expiries(..., only_tracked=True)`, always including
  `current_expiry` even if it just rolled off tracking (so the dropdown
  never shows blank/missing its own selection) — wired into all three
  routers' `expiries[]` in place of the unfiltered call. Deliberately a
  **display-only** change: nothing is deleted, moved, or archived — the
  internal `option_chain()` resolution still reads the full, unfiltered
  `option_expiries()`, so an explicit `?expiry=` deep link to an old date
  still resolves exactly as before, it's just no longer *offered* in the
  picker. Tests: 1 new DB-marked case appended to
  `tests/test_api_option_chain_db.py` — seeds one extra untracked old
  expiry, confirms it's absent from `expiries[]` while an explicit
  `?expiry=` to it still returns 200. Backend 759 pass unchanged
  (DB-marked, +1 skipped — could not be run locally this session, no
  `CREATEDB` on the dev Postgres role and the live DB can't be pointed at
  the destructive `migrated_engine` fixture; see [[astro-crosscheck]]);
  ruff/black clean. `vite build` clean (frontend needed no code change —
  it already just renders whatever `expiries[]` the API sends). Live-
  verified on real NIFTY: `expiries` went from 6 dates
  (2026-09-01..2026-10-06) to exactly the 2 still-tracked
  (2026-09-29, 2026-10-06); confirmed in the browser via Playwright that
  the dropdown itself now lists only those two; `?expiry=2026-09-01`
  (no longer in the list) still resolves 200 with that exact expiry
  echoed back; zero console errors. Same narrowing applied identically to
  `/oi-pulse` and `/premium-decay`. The larger "move historical data
  [out of the live tables]" half of the request — actually archiving or
  pruning the 3M+ stale rows — was **not** done: that's a retention/
  deletion decision with real data-loss risk, out of scope for a UI
  fix, flagged to the owner for an explicit call on whether/how to
  archive vs. delete vs. leave as-is.
  **Old option data archived same day** (owner, asked via a clarifying
  question — "archive to a separate table/DB, then delete from the live
  tables"): the follow-up the previous bullet flagged. New
  `ohlcv_bars_archive` / `open_interest_archive` tables (migration `0008`
  — exact same shape as `ohlcv_bars`/`open_interest` plus `archived_at`,
  same identity unique constraint so archive-then-delete is idempotent)
  + `app.ops.archive.archive_option_history()` (CLI
  `analytical-option-archive` / `python -m app.ops.archive`, `--dry-run`,
  `--yes` gate) — selects OPTION instruments `is_tracked=false` and
  expired more than `option_archive_min_days_expired` days ago (default
  7, a grace period), moves their `ohlcv_bars`/`open_interest` rows into
  the archive tables in batches of `option_archive_batch_instruments`
  (default 25), then deletes the live copies — the `instruments` row
  itself is kept (cheap metadata, the bulk was always the bar/OI history).
  **Not** wired into the worker scheduler — a manual/on-demand cleanup,
  not an automatic recurring job, since making it recurring is a further,
  separate decision (the live tables would then lose option history past a
  fixed age as ongoing behaviour). Tests: new `tests/test_ops_archive_db.py`
  (6, DB-marked) — eligibility (untracked + past grace period only, a
  just-rolled-off contract inside the grace window is untouched),
  dry-run writes nothing, a real run moves exactly the eligible
  instrument's rows and leaves everyone else's alone, a second run is a
  true no-op (no duplicate archive rows), a small batch size still
  archives everything correctly, archive-table shape sanity check.
  `tests/test_db_schema.py` updated in place for the 2 new tables (offline
  `alembic upgrade head --sql` table count 25→29 — each new table is
  double-counted by design, once from baseline `create_all` now that
  they're tracked models, once again from migration 0008's own
  `IF NOT EXISTS` re-emission, exactly the existing `index_weights`
  precedent; `Base.metadata.sorted_tables` count 23→25). Backend **759
  pass** unchanged (DB-marked, +6 skipped — could not be run locally, no
  `CREATEDB` on the dev role, see [[astro-crosscheck]]); ruff/black clean.
  **Neither migration 0008 nor any real (non-dry-run) `app.ops.archive`
  run was executed against the live `127.0.0.1:5432` database** — per the
  standing `never-bare-alembic` rule ("any command that writes to
  127.0.0.1:5432 is the user's to run"), that step is the owner's to do
  by hand: `cd backend`, `ANALYTICAL_DATABASE_URL=<the live URL> python -m
  alembic upgrade head` (creates the two archive tables, additive/
  non-destructive), then `python -m app.ops.archive --dry-run` to see the
  real counts, then `python -m app.ops.archive --yes` to actually
  archive-and-delete. **Take a `python -m app.ops.backup` (or manual
  `pg_dump`) first** — the delete step is real, even though the data
  survives in the archive tables. `docs/03` §5.9/§6 has the full spec.
- **Manual strategy builder** (owner-authorised 2026-09-21 — "option strategy
  builder need to develop based LTP buying value when store also booked option also
  in the payoff … when i do adjustment close the position the open the new position
  need charges need to put 50 flat for per trade same strike booked again open mean
  new 50 … good pay off", `docs/05` §11.7 / `docs/07` §4.13 / `docs/08`): pure
  `analytical_core.options.builder.build_payoff` — each leg is a **ledger row**
  (`option_type, strike, side, lots, entry_price, exit_price?`); setting
  `exit_price` *books* it (P&L realised, drops out of the expiry payoff). **Charges =
  flat `charge_per_trade` (default ₹50) per executed trade — every opening order and
  every closing order**, independent of lots, so re-opening a booked strike is a
  fresh row and a fresh charge. Money in rupees (points × `lot_size` × lots).
  **Partial exit** (owner: "if exit one lot means how can i do"): the book box has a *lots to exit* input; exiting fewer lots than a row holds splits it into a booked row + an open remainder at the same entry with `opening_charge: false` (new per-leg flag, default true) — the remainder came out of the same opening order, so no second opening charge (3 lots sold, 1 exited = 1 opening + 1 closing = ₹100; a plain row-split would have overcounted to ₹150). Backend 745 pass (+1 pure test, +1 DB-marked). Live-verified: 3 × SELL 23,450 CE @44.65, exit 1 lot @30 → realised +₹952, 2 lots left open, charges ₹100, if-closed-now +₹802. Returns realised / unrealised / `net_now` (after charges) / `net_if_closed_now`
  (incl. the exit charges), the expiry payoff **ladder** (net of every charge paid,
  booked P&L included; spot / strike / breakeven rows tagged), breakevens, max
  profit / loss (`null` = unbounded upside tail only), and a lognormal PoP on the
  ATM IV. `BUILDER_VERSION` 0.1.0 — module-local, **no `ALGO_VERSION` bump**, not
  scored. `services.option_strategy_payoff` resolves LTP / lot size (from the
  option contract) / ATM IV from the live chain; **`POST
  /instruments/{id}/option-strategies/payoff`** is stateless (a POST only because
  the leg list is a body) — `422` on a bad body / unknown lot size / an open leg
  with no LTP and no entry price. Frontend `/instruments/:id/strategy-builder`
  (`StrategyBuilder.tsx`, linked from the INDEX detail screen): add-leg strip,
  legs ledger with **book** / **re-open** / **undo book**, position-P&L + at-expiry
  panels, payoff ladder with CSS diverging bars (no chart lib); the working legs auto-save
  **in the browser's localStorage only** (no DB table, no migration — server-side
  saved positions would be a separate owner-authorised change, and the migration
  would have to be run by the owner). **Named saved strategies** (owner: "save option
  with name delete and modify need") — `SavedStrategies.tsx`: save as new / update /
  rename / delete / load / new blank, dirty (`● unsaved changes`) tracking, plus JSON
  **export / import** (validated, name-clash suffix) because localStorage is per
  browser *and per origin* (`127.0.0.1` ≠ `192.168.x.x`). Frontend-only, no API
  change; live-verified end-to-end in Playwright (save, modify+update, second save,
  new blank, load, rename, reload-persistence, export→import, delete, bad-file
  rejection), zero console errors. Tests: new
  `tests/test_options_builder.py` (19, pure — golden iron-condor numbers by hand,
  booked-then-reopened charge counting, unbounded tails, MTM, PoP ordering, ladder
  tags, validation) + 5 DB-marked endpoint tests appended to
  `tests/test_api_option_chain_db.py`. Backend **744 pass** (was 725; +19),
  145→150 DB-marked skipped; ruff/black clean (the F841 in `strategy.py` predates
  this). `vite build` clean. **Live-verified on real NIFTY (lot 65):** an iron
  condor at LTP → credit ₹3,019.25, max profit ₹2,819.25, max loss −₹3,680.75,
  breakevens 23,206.63 / 23,493.37 — all matching a hand calculation; then a booked
  short (44.65 → 30 = +₹952) plus a re-opened 23,450 CE gave charges of exactly
  5 opening + 1 closing = ₹300, net now +₹652, if-closed-now +₹452, max profit
  ₹3,672, breakevens 23,194 / 23,506; Playwright drove the whole flow (add ×4, book,
  re-open), zero console errors. **Caught while building:** the ladder's breakeven
  rows dropped the second breakeven (a range bound read off a list being mutated in
  the loop) — found by the ladder test, fixed; and `-0.0` P&L on a freshly re-opened
  leg — normalised. **Tooling finding worth knowing:** the frontend's plain `tsc
  --noEmit` is a no-op here — a pre-existing TS6310 error on `tsconfig.json`'s
  `references` aborts it before any semantic check (earlier "`tsc --noEmit` clean"
  notes in this file therefore meant only "no new *config* error"). A real check
  is `tsc -p` on a copy of `tsconfig.json` without `references`; it shows ~72
  pre-existing errors in other files (`AstroDay`, `EventCalendarPanel`,
  `AstroStudy` Dasha grid — `noUncheckedIndexedAccess`), none in the builder.
- **Compare a swap — preview, then apply** (owner 2026-09-22 — "not trading advice can we build alert if we adjust or replace this pe it will be taken small risk like my stragy 23200 pe instead 23100 pe might be loss will very small but break even upper side will be 40 point sonly like"; `docs/05` §11.7, `docs/07` §4.13, `docs/08`). Preceded by an exploratory question ("can we build strategy builder with Claude ... AI chat?") that was answered but not built — recommended scoping any LLM feature to *read-only explanation*, not adjustment advice, since an LLM proposing trade changes would cross decision 15 in a way the two narrow, formula-based BUY/SELL exceptions never do; the owner's follow-up reframed the actual want as a **deterministic what-if calculator**, which needed no AI and no backend change at all. `frontend/src/features/option-strategy/SwapCompare.tsx`: the owner picks one **open** leg to replace and a candidate strike/side/type from the loaded chain (defaults = the same side/type, live LTP for both the old leg's close price and the new leg's entry) — the panel calls the **existing** stateless `POST .../option-strategies/payoff` a **second time** with that one leg booked out and the candidate opened in its place, and shows **current vs after-swap** side by side: net-if-closed-now, max profit/loss, and a new **room-to-breakeven** reading (points from spot to the nearest breakeven each side — directly the "break even upper side will be 40 points" framing from the request), plus the charges the swap itself costs. Nothing is written to the real position until an explicit **Apply this swap** click, which does exactly what the Legs table's own book+add-leg actions already do (reused, not reimplemented). No new pure function, no new endpoint, no new backend code at all — pure frontend composition of an already-authorised capability. **Caught and fixed a real bug before shipping**: the first cut put the post-apply "applied" confirmation *inside* the comparison block, which is gated on the leg-being-replaced still being open — the instant you apply, that leg becomes booked, the gate goes false, and the confirmation vanished along with everything else, so the click looked like it silently did nothing. Fixed by hoisting the confirmation to its own always-visible state or hidden by the same clause. Live-verified on real NIFTY with the exact strategy the owner described: a SELL 23,200 PE / BUY 23,000 PE credit spread (lot 65), comparing a swap of the short leg to 23,100 PE — max profit +₹743 (was +₹2,305), max loss −₹5,757 (was −₹10,695), breakeven room down 273 pts (was 197), swap cost ₹200−₹100=₹100 in extra charges — every figure hand-verified against the per-leg payoff formula (not just structurally plausible), then applied for real and the Legs table matched the preview exactly. `tsc`/`vite build` clean (only the pre-existing unrelated AstroStudy:881 error, as before); `vitest` 26/27 (the 1 failure is the pre-existing `dashboard.test.tsx` baseline, unrelated).
- **Smart View — empty per-instrument scaffold** (owner-authorised 2026-09-23 —
  "instrument view need to develop a like smart view in that smart view i am
  planning to add my requirements need to be a link next strategy builder",
  `docs/08`): `frontend/src/features/smart-view/SmartView.tsx` +
  `/instruments/:id/smart-view`, linked on the INDEX-only strip immediately
  after `strategy builder` (the owner's own anchor point). Deliberately built
  with **no content** — a header + one placeholder panel ("nothing on this
  view yet ... say what to add") — since the owner named the screen, not what
  goes in it; per §2's standing discipline, a panel gets added here only on
  its own explicit instruction, reusing existing hooks/components rather than
  guessing ahead. No backend change (pure frontend scaffold — `useInstrument`
  only). `tsc`/`vite build` clean; `vitest` 26/27 unchanged (pre-existing
  `dashboard.test.tsx` baseline). Live-verified: "smart view" renders right
  next to "strategy builder" in that order, the route resolves, zero console
  errors.
  **First panel moved in 2026-09-24** (owner — "Key levels — last 2 sessions
  need to be in smart view not instrument"): `KeyLevelsPanel` (with its
  same-day price ladder) relocated from `InstrumentDetail.tsx` onto
  `SmartView.tsx` — import/render removed from the former, added to the
  latter, same component, no changes inside it. Since Smart View is
  currently INDEX-only-linked, this narrows the panel's reach from every
  instrument type to INDEX, a direct consequence of the move rather than a
  separate call. `tsc -p`/`vite build` clean, `vitest` 33/34 unchanged.
  Live-verified via Playwright: 0 "Key levels" matches on
  `/instruments/2`, 1 match (11-row ladder intact) on
  `/instruments/2/smart-view`, zero console errors.
  **Second panel added same day** (owner — "Golden Cross — 5m / 15m / 1h /
  1D add in smart view"): no "not instrument" qualifier this time, so this
  is an *add*, not a move — `GoldenCrossGridPanel` stays on
  instrument-detail and is also rendered on Smart View (same
  `!== "OPTION"` gate instrument-detail already applies to it). `tsc -p`/
  `vite build`/`vitest` all clean, 34/35 unchanged baseline. Live-verified:
  present on both `/instruments/2` and `/instruments/2/smart-view`, M5/M15
  correctly tinted (golden cross, near-50 support/resistance), zero console
  errors.
  **Key Levels ladder gains 1H/1D MA values same day** (owner — "Key
  levels — last 2 sessions area need plot values of 50 200 1h / 1D enough
  only that values"): two more ladder columns, **1H MA** / **1D MA**, each
  a plain read of the Golden Cross grid's own 1H/1D `fast`/`slow` values
  (`docs/05` §10.12 has the full detail) — values only, no cross-state,
  merging into an existing row when a value lands on a session level's
  exact price. `KeyLevelsPanel` now also calls `useGoldenCrossGrid`,
  treated as a pure enhancement that never blocks the ladder. Tests grew
  8→10 (`tests/keyLevelsLadder.test.ts`). `tsc -p`/`vite build`/`vitest`
  clean (36/37, same baseline). Live-verified on real NIFTY: 4 MA rows
  plotted at the exact values shown in the Golden Cross panel above it.
  **M15 EMA(7) added same day** (owner — "7EMA 15 min add"): a 5th ladder
  column, sourced differently from the other two — the Golden Cross grid is
  fixed to one configured period pair (50/200) across its 4 fixed
  timeframes, so a 7-on-M15 value needed real backend work: new
  `services._ema7_m15` loads the instrument’s own M15 bars and calls the
  pure `golden_cross()` with `overrides={"ma_type": "EMA", "fast_period":
  7, "slow_period": 8}`, reading only `.values["fast"]`. New
  `KeyLevelsResponse.ema7_m15: float | None`. Restarted the local API
  (no `--reload`) to pick up the change — confirmed via curl before
  touching the browser. Tests: new `tests/test_key_levels_db.py` (2,
  DB-marked, cross-checks the API value against `ema_series()` run
  directly on the real stored M15 closes) + 1 new frontend ladder case
  (11 total, was 10). Backend 754 pass unchanged (DB-marked); ruff/black
  clean. Frontend 37/38 vitest, `tsc -p`/`vite build` clean. Live-verified
  on real NIFTY: `ema7_m15: 23433.8734` via curl, then confirmed as a
  fifth `M15 EMA` column in the UI at the same value, correctly
  positioned by price; zero console errors.
  **CPR D1/W1 + Bollinger D1 + VWAP added same day** (owner — "add cpr
  daily and weekly/and bollinger upper lower middle /vwap"): three more
  columns, two pure frontend reuse (`CPR D1`/`CPR W1` from the existing
  `usePivots` hook's `timeframes.DAILY/.WEEKLY.current.{tc,pivot,bc}`; `BB
  D1` from `useInstrumentAnalyses(id, "D1")`'s `bollinger` item), one real
  backend addition (`VWAP` — today's running session VWAP, nothing else in
  the app exposed this). New `services._vwap_from_rows` (pure weighting
  math, unit-tested standalone) + `services._session_vwap` (loads M5 bars
  since today's session open, borrows the linked FUTURE's volume for an
  INDEX — same precedent as the Market Profile volume borrow). New
  `KeyLevelsResponse.vwap`/`vwap_source`/`vwap_source_contract_key`.
  Renamed `MaLevel`→`ExtraLevel`, `MA_SESSION_ORDER`→`EXTRA_SESSION_ORDER`
  in the same change (the ladder plots more than MAs now). Restarted the
  local API again to pick up the backend change. Tests: 6 new pure cases
  (`tests/test_key_levels_vwap.py`) + 1 new DB-marked case (fields present,
  correctly null against the fixture's stale-relative-to-real-time bars);
  backend **760 pass** (was 754, +6), 157 DB-marked skipped (was 156, +1).
  Frontend `keyLevelsLadder.test.ts` grew 11→13. **39/40 vitest**, `tsc
  -p`/`vite build` clean. **Caught and fixed before shipping:** the VWAP
  footnote sentence had a stray space before its period when
  `vwap_source` wasn't `"FUTURE"` (JSX whitespace-collapsing across a
  conditional) — fixed by building that clause as one template literal.
  Live-verified on real NIFTY: CPR D1 (`BC 23,387.38`/`P 23,367.92`/`TC
  23,348.46`) and CPR W1 exactly matched a direct `/pivots` curl; BB D1
  (`UPPER 24,347.41`/`MIDDLE 23,657.28`/`LOWER 22,967.14`) exactly matched
  a direct `/analyses/bollinger?timeframe=D1` curl. VWAP itself correctly
  absent — confirmed via curl that both NIFTY-INDEX and its linked
  NIFTY-FUT have no M5 bars for "today" in this dev environment (worker
  not actively ingesting right now, pre-existing and unrelated to this
  change), so `_session_vwap` correctly returns `null` rather than
  fabricate a value; the column will appear once ingestion resumes, no
  further change needed. Zero console errors.
- **Golden-cross-grid MA-proximity alert** (owner-authorised 2026-09-15 —
  "need alert like 200 moving average near by support and resistance",
  `docs/05` §7 / `docs/07` §4.19): each of the grid's 5m/15m/1h/1D columns now
  also reads the 50/200 MAs as dynamic support (price above) / resistance
  (below) — `near_fast` / `near_slow` when within `golden_cross.near_ma_pct`
  (`app_settings` key, default 0.3%, read-view-only — does not touch the
  scored `golden_cross` analysis's `params_hash`), `nearest_ma`/
  `nearest_ma_side` when the closer one wins. `GoldenCrossGridPanel` takes an
  amber tint + `● near 50/200 (support|resistance)` when not already
  cross-tinted. `GOLDEN_CROSS_GRID_VERSION` 0.1.0→**0.2.0**.
  **EMA row** (owner-authorised 2026-09-16 — "DMA 50 200 like need EMA one
  box"): each column also reports `ema_fast`/`ema_slow` — the same
  fast/slow periods run through `golden_cross()` a second time with
  `overrides={"ma_type":"EMA"}`, regardless of the configured `ma_type`. A
  supplementary read only — the cross/regime/near-MA logic stays tied to the
  one configured `ma_type`, not duplicated. Panel gains an **EMA (50/200)**
  row. `GOLDEN_CROSS_GRID_VERSION` 0.2.0→**0.3.0**.
  **Fix same day** (owner-flagged — "200 EMA showin 24300 around but in our
  analytical showin 24453 ? D1"): the grid's per-column bar load
  (`_GC_GRID_LOAD`) was `280` — fine for the windowed 200-bar SMA, far too
  short for EMA(200) to converge (its exponential memory extends well before
  the window). Raised to `1500`; NIFTY D1 `ema_slow` moved from 24453→24286,
  matching the owner's external reference. `GOLDEN_CROSS_GRID_VERSION`
  0.3.0→**0.3.1**.
  **Display bug fix same day** (caught during a live app run-through, not
  owner-reported): `GoldenCrossGridPanel.tsx`'s `dPct` helper, the
  `Separation` row, and the near-MA footnote all called `pct(v * 100, 2)` —
  but `lib/format.ts`'s `pct()` already multiplies its input by 100
  internally (it expects a raw fraction). Every percentage in this panel
  (Fast/Slow distance, Separation, "near ___% of a moving average") was
  rendering **100× too large** (e.g. a real −0.04% showed as "−4.37%") since
  the MA-proximity feature shipped 2026-09-15 — pure display, the underlying
  `dist_to_fast_pct`/`dist_to_slow_pct`/`separation`/`near_ma_pct` API values
  were always correct. Fixed by dropping the erroneous `* 100` at all three
  call sites.
- **Daily digest** (`docs/07` §4.12, owner-authorised 2026-09-01): per-instrument
  `GET /instruments/{id}/daily-digest` — one row per trading day with D1 OHLC,
  gap / range %, previous-day-high & previous-day-low **break flags** + a
  range-type label, and the day's TPO profile (shape / day-type / POC / VAH /
  VAL / IB / close-vs-value) where a `market_profile_sessions` row exists. Pure
  DB read in `app.api.services.daily_digest`; frontend screen + route.
  **Gap/close filter** (owner-authorised 2026-09-15 — "open gapup like more
  than .5% and close -.5% the days"): `gap_min_pct`/`gap_max_pct` (on
  `gap_pct`, open vs prior close) and `chg_min_pct`/`chg_max_pct` (on
  `change_pct`, close vs prior close), inclusive, any combination, applied
  before pagination so `total`/`summary` reflect only matching days; the
  trailing-14-day range average still sees every day regardless. Summary
  gained `mean_change_pct`. Frontend: 4 filter inputs + a one-click "gap-up
  fade preset" (0.5 / −0.5) + a `filtered: …` summary badge. Live-verified:
  60 NIFTY days since 2000 match gap ≥0.5%/close ≤−0.5%, mean gap +0.86% /
  mean close change −1.33%.
- **Index constituents / weightage** (`docs/15`, owner-authorised 2026-09-03):
  `index_weights` seeded table (migration `0005`, owner-maintained via
  `analytical-index-weights load`) + pure `analytical_core.indices`
  (`build_constituent_view` — weight-ordered names, cumulative weight, sector
  rollup, concentration/HHI, day contribution `weight·change/100`, breadth,
  beta/correlation) + `GET /instruments/{id}/constituents` (quote-on-read;
  degrades to weights-only; `?include_beta`) + `ConstituentsPanel` on the INDEX
  instrument-detail screen. Constituents are **not** tracked instruments and are
  **not** ingested. Descriptive — no signal, no BUY/SELL.
- **ORB backtest** (`docs/16`, owner-authorised 2026-09-04 — narrows decision
  23): pure `analytical_core.backtest.orb` (`run_orb` — range-window high/low,
  first breakout of a later window, target `k·range` vs opposite-edge stop,
  configurable `measure_until`, per-target hit-rates + weekday split) +
  `GET /instruments/{index_id}/backtest/orb` (M1/M15 index bars, computed on
  read, not persisted) + `/instruments/:id/backtest` screen. One bounded study,
  not a framework. Descriptive — no signal.
- **ICT swing Fair Value Gaps** (`docs/05` §9c, owner-authorised 2026-09-09):
  pure `analytical_core.fvg.scan_swing_fvgs` — the "left-side" FVGs that form
  into a swing high/low and then act as **inversion** arrays; each with CE (50%)
  and a `PRIMED / TESTED / RESPECTED / BREACHED` state (wick-violated /
  body-respected tracked). A **read view** (no factor score, no version guard,
  enums module-local), exposed only as `GET /instruments/{id}/fvg-grid` +
  `FvgGridPanel` over 5m/15m/30m/1h (M30 folded from M5), INDEX + FUTURE.
  `FVG_VERSION` 0.1.0. Descriptive — no bias score, no BUY/SELL.
- **Candle Range Theory (CRT)** (`docs/05` §9d, owner-authorised 2026-09-16):
  pure `analytical_core.crt.scan_crt` — a reference candle's High-Low range,
  read against the bars since it for **current position** (above high / below
  low / at midpoint / inside), **breakout** direction + hold/reject/retest,
  **range expansion** beyond the break (points + ×range multiple), and a
  **compression** flag when the reference candle sat fully inside its own
  prior ("mother") bar. A **read view** (no factor score, no version guard,
  enums module-local), exposed only as `GET /instruments/{id}/crt-grid` +
  `CrtGridPanel` over 5m/15m/30m/1h (M30 folded from M5), INDEX + FUTURE.
  `CRT_VERSION` 0.1.0. Descriptive — not "green candle = bullish", no
  BUY/SELL. *Scoped out:* the ICT/HTF→LTF variant (owner flagged as a
  possible follow-up) is a different method, not built here.
- **Gann time cycles** (`docs/05` §9e, owner-authorised 2026-09-16 — "Gann
  Days / Gann Time Cycles can we implement in our logic?" → "previous low day
  and high [day], then low high based on period with gann ideas"): pure
  `analytical_core.gann_cycles.scan_gann_cycles` — the previous swing low/high
  (the window's own extreme over ~1y of D1 bars) each projected forward by
  the classic Gann day-counts (45/90/120/144/180/270/360 calendar days);
  projections whose target dates land within `cluster_tolerance_days` of each
  other are grouped into confluence **clusters**. A **read view** (no factor
  score, no version guard, enums module-local), exposed only as
  `GET /instruments/{id}/gann-cycles` + `GannCyclesPanel` — one read per
  instrument (calendar-date based, not a 5m/15m/1h/1D grid), INDEX + FUTURE.
  `GANN_CYCLES_VERSION` 0.1.0. Descriptive — calendar dates where a turn is
  more likely by this method, not a signal; no BUY/SELL, no entry/target/stop.
  **Actual-value fill same day** (owner-flagged — "past data need fill the
  value"): each projection also carries `resolved_date`/`actual_close`/
  `actual_high`/`actual_low` — filled from the nearest trading date on/after
  `target_date` when that date already has a bar in the loaded series (still
  `null` for a genuinely future projection). `GannCyclesPanel`'s projections
  table gains an **actual** column so a past Gann date can be checked
  against what price really did there.
- **Gap-fade streak study** (`docs/05` §9f, owner-authorised 2026-09-16 —
  "gapup day and close much lower... continuos down... streak end
  shortterm consolidation and breakout need find", explicitly "its not
  backe test i need to analysis"): pure
  `analytical_core.gap_fade_study.scan_gap_fade_study` — **not a backtest**
  (no entry/exit/target/stop), a descriptive historical study over the
  **entire** D1 series. Reuses the Daily Digest gap-filter event definition
  (`gap_pct >= gap_min_pct` and `change_pct <= chg_max_pct`, default
  0.5/−0.5); for every qualifying day, measures the down-streak that
  followed, a **simple-box** consolidation (owner-picked over an ATR
  squeeze) from the days right after the streak ends, and the eventual
  **breakout** (owner-picked: close clears the box by a buffer, over a bare
  box-touch), direction UP/DOWN. Aggregated into a summary (occurrence
  count, streak-length histogram, consolidation days, breakout up/down
  split) plus every individual occurrence. A **read view** (no factor
  score, no version guard, enums module-local), exposed only as
  `GET /instruments/{id}/gap-fade-study` + `GapFadeStudyPanel` (live
  gap/close threshold inputs) — INDEX + FUTURE. `GAP_FADE_STUDY_VERSION`
  0.1.0. Live-verified on NIFTY: 60 historical occurrences, median 2-day
  down-streak, median 5-day consolidation, breakouts resolve UP 61% of the
  time. Descriptive — no BUY/SELL, no entry/target/stop, no hit-rate.
  **Extended 2026-09-17** (owner — "like open low close/open high close
  actually it represent the reversal"): the first version only covered the
  gap-**up**-then-close-down case — its mirror, gap-**down**-then-close-up
  (a bullish reversal), was entirely missing. Generalised to both
  directions: `UP` tracks a down-streak (unchanged), `DOWN` tracks an
  up-streak; params doubled (`gap_up_min_pct`/`chg_down_max_pct` for UP,
  `gap_down_max_pct`/`chg_up_min_pct` for DOWN); box/breakout logic stays
  direction-agnostic (a DOWN event's box can still break either way).
  Restructured `summary` (singular) → `summaries` (one per direction,
  always both present) — a clean break, not worth a migration path this
  soon after shipping. `GAP_FADE_STUDY_VERSION` 0.1.0→**0.2.0**. Panel now
  shows two boxes side by side (`Gap-up fade — bearish reversal` /
  `Gap-down fade — bullish reversal`), one ± magnitude input pair applied
  symmetrically instead of four separate fields. Live-verified on NIFTY:
  DOWN direction — 33 occurrences (previously zero, since it didn't exist),
  median 1-day up-streak, breakouts resolve UP 54.5% of the time.
- **Economic event calendar** (`docs/05` §9g, owner-authorised 2026-09-16 —
  "news driven i need basic news like fed powell and Auto sale and indian
  Gst... predefined news... calander based on the calander view", explicitly
  **not live news**): pure `analytical_core.event_calendar.scan_event_calendar`
  — `US_JOBS_REPORT` (1st Friday/month) and `INDIA_GST_COLLECTION` (~1st/month,
  from 2017-07-01) generated by deterministic calendar rule, fully backfilled
  across all D1 history; `FNO_EXPIRY` supplied as real dates from the tracked
  universe (current + next contract only — **not backfilled**, `instruments`
  doesn't retain expired contracts and NSE's expiry weekday has changed over
  the years, flagged to the owner before building). Every occurrence within
  the loaded series carries `prior_close`/`close`/`change_pct` +
  `next_close`/`next_change_pct`; per-type `summary.pct_notable_move` = the
  real historical % of occurrences moving `>= notable_move_pct` (default
  0.5%) — a genuine empirical answer to the owner's own "75% will not
  happen, 25% will" framing, not an assumed number. A **read view** (no
  factor score, no version guard, enums module-local), exposed only as
  `GET /instruments/{id}/event-calendar` + `EventCalendarPanel` — an actual
  month-grid calendar (prev/next/today nav, colour-coded per-event badges),
  INDEX + FUTURE. `EVENT_CALENDAR_VERSION` 0.1.0. Live-verified on NIFTY:
  323 jobs-report occurrences (median move 0.66%, 59% notable), 113 GST
  occurrences (median 0.59%, 57% notable), 0/2 F&O expiry resolved (exactly
  as disclosed). Descriptive — anticipatory context, not a prediction; no
  BUY/SELL, no entry/target/stop.
  **Extended same day** (owner — "fed rate decision not coming and need
  gold expiry silver expiry gst collection all old data need and meal
  while future also"): added `GOLD_EXPIRY`/`SILVER_EXPIRY` (MCX's 5th-of-
  month rule, snapped backward to the nearest earlier trading day —
  approximate, no MCX holiday calendar in this system, NSE days stand in;
  fully backfilled, 323 occurrences on NIFTY, median move 0.53%, 54%
  notable) and `FED_RATE_DECISION` (owner-authorised — FOMC dates aren't a
  formula, so a small hand-maintained seed list,
  `_FOMC_RATE_DECISION_DATES` in `app/api/services.py`, 2023-2025 only,
  seeded from training knowledge at moderate-not-certain confidence,
  explicitly **not** extended further back or into 2026+ to avoid
  presenting unverified dates as fact — 24 occurrences on NIFTY, median
  move 0.32%, **22% notable**, notably closer to the owner's original "25%"
  guess than the jobs-report/GST rates turned out to be). GST already had
  full history back to 2017-07-01 and future dates were already included
  for every type via `future_horizon_months` — both carried over
  unchanged, no gap to fix there.
  **Fix same day** (owner — "Fed rate decision yesterday but its not
  showing"): the 2023-2025 seed list had no 2026 entries at all
  (deliberately — 2026 is at/past this model's knowledge cutoff, so nothing
  was guessed). Added `2026-09-16` on the owner's direct confirmation it
  happened — **owner-confirmed dates only for 2026+, never recalled from
  training knowledge** — live-verified: NIFTY +0.43% that day, +0.29% the
  day after. Extend the same way going forward.
  **Extended 2026-09-17** (owner referenced investing.com's own economic
  calendar — "most bullishness gold expiry us and usdinr india like all
  data needed"): fetched that page to check what it flags as genuinely
  high-impact — added `US_JOBLESS_CLAIMS` (every Thursday, a real weekly
  formula the page itself lists as high-impact, zero guessing needed,
  fully backfilled — 1404 occurrences on NIFTY, median move 0.69%, 61%
  notable). Explicitly did **not** add US CPI/GDP or RBI policy decisions
  from the same page — those are agency/committee-scheduled with no clean
  formula, same reliability problem as FOMC, not built without further
  owner input. USD/INR flagged as **not trackable** as its own series —
  this system has no forex data source (decision 2 locks scope to NSE
  index/derivatives) — existing events already serve as the relevant
  triggers, impact stays measured on NIFTY. Caught and fixed a real bug
  while building the weekly generator: the shared `horizon_end` is only the
  *first* day of the horizon's last month (fine for the month-granularity
  generators, which don't care about the exact day) but a day-by-day
  Thursday walk against it silently produced **zero** occurrences for any
  horizon before this was caught — added `horizon_end_day` (the true last
  day of that month) for `_thursdays()` specifically.
  **Extended again same day** (owner — "US gold expiry ? need to fill next
  60 days enough india even us event europe events enough"): asked before
  guessing since two real forks existed — owner confirmed both (a) add
  COMEX gold/silver expiry despite the accuracy caveat (COMEX/NSE share no
  holiday calendar, unlike MCX/NSE which do — a materially rougher
  approximation, disclosed upfront), and (b) add ECB rate decision the same
  way as Fed (hand-maintained seed list, 2023-2025, moderate confidence).
  Renamed `GOLD_EXPIRY`/`SILVER_EXPIRY` → `MCX_GOLD_EXPIRY`/
  `MCX_SILVER_EXPIRY` for clarity now that a second exchange exists; added
  `COMEX_GOLD_EXPIRY`/`COMEX_SILVER_EXPIRY` (27th-of-month rule-of-thumb,
  backward-snapped — deliberately a *different* day-of-month anchor than
  MCX's 5th, so the two exchanges land on genuinely different dates) and
  `ECB_RATE_DECISION` (`_ECB_RATE_DECISION_DATES` in `app/api/services.py`,
  same treatment/caveats as `_FOMC_RATE_DECISION_DATES`). 60-day forward
  window already existed (`future_horizon_months` default 2) — confirmed,
  no change needed. Now **10 event types** total. Live-verified on NIFTY:
  COMEX gold 62% notable (vs MCX gold 54%), ECB 56.5% notable — all fast
  (0.39s for 3183 combined occurrences).
  **Extended 2026-09-17** (owner's detailed events priority table, RBI MPC
  flagged 🔴 very high priority — "hope thease all coverd?"): added
  `RBI_RATE_DECISION` — structurally identical to Fed/ECB, a small
  hand-maintained seed list (`_RBI_RATE_DECISION_DATES` in
  `app/api/services.py`), 2023-2025 only, moderate-not-certain confidence,
  bi-monthly (6/year, unlike Fed/ECB's 8), no 2026+ entries. Now **11 event
  types** total. Live-verified on NIFTY: 18/18 resolved, median move 0.52%,
  50% notable, 8 up / 10 down. Explicitly declined the rest of the owner's
  priority-table list as out of scope for this feature shape: US CPI/GDP/
  PPI/Retail Sales/ISM PMI and India CPI/GDP/IIP/PMI (agency-scheduled, no
  clean formula, lower confidence in exact recall than 6-8x/year committee
  dates — same reliability problem as FOMC/RBI, not seeded without further
  owner input); FII/DII flows (a different data shape entirely — flows, not
  calendar-date events); India company earnings (per-company, doesn't fit a
  global calendar); global geopolitical events (unschedulable by nature).
- **Key levels — last 2 sessions** (`docs/05` §10.12, owner-authorised
  2026-09-07): pure `analytical_core.market_profile.build_key_levels` — POC /
  VAH / VAL / IB / session hi-lo from the previous two completed TPO sessions,
  price-sorted, each with signed distance + a proximity `tier` (AT / NEAR /
  APPROACHING / FAR — bands default per instrument, NIFTY 15/30/45 vs BANKNIFTY
  40/80/120, overridable) + an acceptance/rejection read on the AT/NEAR levels
  from recent M5 bars. `GET /instruments/{id}/key-levels` + `KeyLevelsPanel` on
  instrument-detail. A read view — not an engine analysis (no factor score, no
  version guard, enums module-local). Descriptive — no bias, no BUY/SELL.
  **Price ladder added 2026-09-24** (owner, pasting a rough spreadsheet mock:
  a price-sorted column, `D1`/`D2` sessions colour-coded, `Current Price`
  inserted at its own spot, coinciding levels from both sessions merged into
  one row — e.g. "Low-D0D1"): `KeyLevelsPanel.tsx` gained `buildLadder`/
  `groupByKind` (pure, exported for testing) + a `PriceLadder` component,
  rendered above the existing detail table — same `levels` array, no
  backend/schema change. Merges rows landing on the *exact same* price into
  one row listing every `(kind, session)` there; inserts `last_price` as its
  own amber row, or amber-highlights the level's own row when price sits
  exactly on one, rather than duplicating it. Table-only (decision 11).
  Tests: `tests/keyLevelsLadder.test.ts` (7, pure) — exact-price merge,
  current-price-as-own-row, current-price-on-a-level (no duplicate),
  descending sort, `IB_*` excluded, cross-session kind-grouping. Frontend
  **33/34 vitest pass** (was 26/27 — the 1 failure is the pre-existing
  unrelated `dashboard.test.tsx` MSW gap); `tsc -p` (temp config) clean;
  `vite build` clean. Live-verified on real NIFTY: 11 ladder rows, correctly
  price-sorted, current price (23,431.35) landing between VAH-D1 and
  POC-D1; zero console errors on screenshot.
  **Moved off instrument-detail onto Smart View same day** (owner — "Key
  levels — last 2 sessions need to be in smart view not instrument"):
  `KeyLevelsPanel` (detail table + ladder) no longer renders on
  instrument-detail; it's the first panel on `/instruments/:id/smart-view`
  instead (§2 Smart View bullet has the full detail). `GET
  /instruments/{id}/key-levels` itself is unchanged.
  **Session-tag order fixed same day** (owner — "D1 D0 can u change column
  slightly move D1 then D0"): a merged ladder row's session tags could show
  `D-2` before `D-1` depending on the API's own listing order for that
  price; `groupByKind` now sorts them so `D-1` always comes first. Test
  added (8 total, was 7) with a reversed-input case that would have failed
  before. `vitest` 34/35 unchanged baseline; `vite build` clean.
  **Redesigned to real per-session columns same day** (owner, pasting a
  mock — "Low-D0 LowD1 like this"): replaced the single merged-tags column
  with a genuine **price | D-1 | D-2** table — each session gets its own
  cell, blank where it has nothing at that row, both filled when the two
  sessions coincide at one price. `groupByKind` removed (obsolete),
  replaced with `kindsForSession(entries, session)`. Tests still 8 (swapped
  the `groupByKind` block for 3 `kindsForSession` cases). `tsc -p`/`vite
  build`/`vitest` all clean. Live-verified on real NIFTY: headers `price |
  D-1 | D-2`, 11 rows, each level isolated to its own session's column.
- **Market structure — HH/HL/LH/LL + Change of Character (COC) / Change of
  Structure (COS)** (`docs/05` §9h / `docs/07` §4.29, owner-pasted a full
  algorithm 2026-10-07 then "for 5,15,30,1h 4h 1Day"): a genuinely new
  pure indicator, `analytical_core.structure.scan_structure` — classic
  ICT/SMC market structure. Before writing any code, spawned a research
  agent to check whether `order_block.py`'s existing "last opposing candle
  before a close-confirmed Break of Structure" swing/BOS logic could be
  reused — found it's module-private and that `fvg.py` already
  independently reimplements its OWN, *differently-behaved* fractal swing
  finder (different tie-handling), so there's no shared swing/BOS helper
  in this codebase to import from; the established convention for this
  "read view" family (`crt.py`/`fvg.py` — module-local enums, module-local
  `DEFAULTS`, frozen dataclass returns, raw-array signatures, no
  `AnalysisResult`/`params.py` integration) is clearly "reimplement
  locally," so that's what this module does too, reusing only the one
  genuinely general-purpose piece (`wilder_atr` from `indicators/
  _common.py`) for the optional noise filter. Read the owner's algorithm
  closely rather than simplifying it: a bullish structure tracks the last
  HL; a close below it is a bearish **COC** — a *pending* warning, not yet
  a confirmed reversal; only once a subsequent LH **then** LL both confirm
  does the bearish **COS** fire and the tracked `bias` actually flip
  (mirrored for bearish→bullish). Built as a genuine bar-by-bar state
  machine, not a naive `high>prev_high` check, exactly as the owner's own
  closing note asked for. **Found and fixed two real bugs by hand-testing
  interactively before writing formal pytest tests** (built a small
  deliberate zigzag bar sequence, ran it through the function, inspected
  the actual output at each step): (1) `coc_index or -1` would have
  treated a legitimate `coc_index == 0` as falsy, silently breaking the
  "swing occurred after the COC" comparison — fixed to an explicit `is not
  None` check (not currently reachable given `swing_lookback`'s minimum,
  but a real latent bug, not hypothetical); (2) when a swing high and swing
  low both confirm on the exact same bar (genuinely happens — a low and
  high swing centred on the same source index), the confirmation order
  was built from two `set()`s and gave a *different* bootstrap/COS result
  run-to-run for that one edge case — fixed by sorting into lists and
  always processing LOWs before HIGHs, a fixed documented tie-break.
  New `_fold_h1_to_h4` in `services.py` (session-anchored, identical
  convention to the existing `_fold_m5_to_m30`, just a 4h step) — the
  **first H4 support anywhere in this app** (decision 4 locks the engine
  grid to 5m/15m/1h/1D; M30 was already a read-only fold, H4 now is too).
  New `structure_grid(db, instrument_id)` across **5m/15m/30m/1h/4h/1D**,
  INDEX+FUTURE only (`NOT_APPLICABLE` on OPTION, same server-side-status
  convention CRT/FVG already use — the frontend panel only gates on
  `!== "OPTION"` and reads each column's own status). New `GET
  /instruments/{id}/structure-grid`, `StructureGridResponse`/
  `StructureColumn`/`StructureRead` schemas. Tests: new `tests/
  test_structure.py` (6, pure, no DB — ported the exact hand-verified
  interactive scenario into a golden test rather than inventing a new one,
  plus a truncated-mid-COC state check, the ATR-noise-filter check, a
  swing-label invariant check, and a cap/ordering check). Backend **730
  pass** (was 724, +6, all non-DB so they ran locally); ruff/black clean.
  Restarted the API, live-verified on real NIFTY: all 6 columns return
  `OK` with genuine COC→COS sequences in the real M5/M15 history (e.g. M15
  showing an alternating COC-BULLISH→COS-BEARISH→COC-BEARISH→COS-BULLISH
  chain across early October), H4 folding into two sensible session-wide
  bars/day with plausible longer-horizon swing levels, and a real OPTION
  instrument correctly returning `NOT_APPLICABLE` on every column.
  Frontend: new `StructureGridPanel` (bias-tinted header, pending-COC /
  last-event / tracked-levels / recent-swings rows, green/rose throughout
  for bullish/bearish) embedded right after `CrtGridPanel` on
  instrument-detail. `tsc -p`/`vite build` clean (same 113-error baseline,
  zero in any changed file). Live-verified via Playwright screenshot: the
  panel renders between CRT and Gann cycles exactly as wired, real bias
  tints and swing chips across all 6 columns, zero console errors.
  **Third, more significant bug found and fixed same day** (owner pasted
  the actual rendered panel output and asked "can u check thease values
  right i m not sure COC COS" — read as a request to rigorously verify,
  not just reassure): re-fetched the live API response and ran a small
  invariant checker against it (COC/COS must strictly alternate in kind and
  direction, no two events may share the same bar) rather than trusting the
  rendered panel by eye — it found a real violation on real NIFTY M30 data:
  a simultaneous `COC BEARISH` + `COS BULLISH`, both at the same bar
  (`2026-09-30T08:45:00+00:00`). Root cause: the per-bar loop processed that
  bar's swing confirmations (which can fire a COS, flipping `bias` and
  updating the tracked level) *before* that same bar's own COC-check — so a
  COS firing on bar `i` could immediately contaminate the same bar's
  COC-check with the just-flipped bias and a newly-adopted but
  `swing_lookback`-bars-stale tracked level, firing a contradictory COC in
  the opposite direction on the identical bar. Fixed by reordering each
  bar's body so the COC-check runs *first*, using only the bias/tracked
  level exactly as they stood at the end of the *previous* bar — any COS the
  bar's own swing confirmations go on to fire only takes effect from the
  next bar onward. Verified via: the existing 6-test suite (still green),
  local reproduction against the real pickled M30 NIFTY dataset that
  exposed it (clean alternating sequence post-fix), a new hand-built minimal
  regression test, `test_coc_and_cos_do_not_collide_on_the_same_bar` (26
  synthetic bars engineered so an HL confirms while a COC is still pending,
  then an HH confirms one bar later firing the COS while that same bar's
  close sits below the HL — explicitly confirmed this construction fails
  under the pre-fix ordering, by mechanically re-deriving the old-order
  result via `exec` on a reordered copy of the module, and passes under the
  fix), and a live re-check across three real instruments (NIFTY,
  BANKNIFTY, SENSEX) across all six timeframes with the expanded invariant
  checker — zero violations anywhere. Backend **770 pass** (was 769, +1);
  ruff/black clean (black reformatted the new test to its own style). Also
  investigated H4 showing `bias=BEARISH` with zero events as a possible
  second bug — confirmed via local reproduction that this is correct,
  intended behaviour (the silent bootstrap path, which deliberately records
  no event, just happens to be more visible on H4 given its low
  bars-per-day), no change made. docs/05 §9h gained a new bullet describing
  this fix in the same place the earlier same-bar-tie-break fix is
  documented.
- **Fyers charges / MTF interest reporting** (`docs/17`, owner-authorised
  2026-10-24 — "i have fyers login i need to analysis my trade book and
  Charges and MTF charges only"): a new, isolated top-level module,
  `app/fyers/` — sibling to `app/gold/`/`app/astro/`, **not** under
  `app/providers/` and **not** a `MarketDataProvider` (skips the whole
  provider-validation-gate/capabilities/registry/factory apparatus
  entirely, confirmed via exploration that it's specific to that
  protocol). Strictly scoped to the owner's own request: per-trade/day
  charge breakdown, MTF interest tracking, daily/monthly/by-instrument
  rollups — **no** order placement, no P&L, no signals.
  Auth: an Individual App (`client_id`/`app_secret`/`redirect_uri`),
  daily OAuth (`oauth.py`/`token_store.py`/`auth.py` mirror the existing
  Upstox trio's shape exactly), but a different documented expiry —
  **06:30 IST**, not Upstox's 03:30. `analytical-fyers login/set-token/
  show/clear/sync/inspect` (new console script). Data source: Fyers'
  Reports API (Charges/Ledger/Trade History) — documented only via SDK
  method calls, not raw REST paths (unlike the auth endpoints, confirmed
  directly from docs text), so `client.py` uses Fyers' own official
  `fyers-apiv3` SDK (**owner sign-off** — new dependency) rather than
  guessing at unconfirmed paths. **Packaging finding:** `fyers-apiv3`'s
  own pins (`aiohttp==3.9.3`, `aws_lambda_powertools==1.25.5`,
  `websocket-client==1.6.1`, `setuptools==68.0.0`, and a defunct
  `asyncio==3.4.3` PyPI package that must never be installed on Python
  3.12+) have no cp313 wheel; worked around with `pip install
  fyers-apiv3==3.2.0 --no-deps` + current versions of the four real
  runtime deps, documented in `pyproject.toml` and `docs/17` for
  reproducibility. Persisted (owner's explicit choice over compute-on-
  read) to three new tables — `fyers_trades`/`fyers_charges`/
  `fyers_ledger_entries`, migration `0009_fyers_tables` (chained off
  `0008`, written but **not run** against the live DB — the owner's own
  step, same as 0008) — no FK to `instruments` (Fyers' own symbols don't
  map to this app's `contract_key`). `app/fyers/charges.py` (pure) builds
  defensively against two real doc inconsistencies (epoch-ms-vs-string
  dates, int-vs-string `transaction_type`) and derives
  `is_mtf`/`is_mtf_interest`/`is_mtf_trade` — all three explicitly
  flagged for a live spot-check once credentials exist, since Fyers'
  own docs never show a worked MTF example. `charges-by-symbol` is an
  explicit **estimate** (the Charges Report has no symbol field — proportional
  allocation by each day's trade-value share), always returned with
  `estimated: true`. `GET /fyers/charges`, `/fyers/mtf-interest`,
  `/fyers/charges/by-symbol`; `/fyers` screen (table only, decision 11),
  nav link added. Tests: `tests/test_fyers_oauth.py` +
  `tests/test_fyers_auth.py` (mirroring the existing Upstox provider
  test files' own structure) + `tests/test_fyers_charges.py` (55 new,
  all pure, golden-number hand checks for the proportional-allocation
  math). Backend **825 pass** (was ~770); `test_db_schema.py`'s
  hardcoded table/CREATE-TABLE counts updated (25→28, 29→35) for the 3
  new tables, same convention as 0008. `ruff`/`black` clean. `vite
  build`/`vitest` clean (39/40, same pre-existing baseline) — caught and
  fixed two real bugs via a standalone `tsc -p` pass before shipping
  (two `Col` definitions missing their `cell` prop; three `?? []`
  fallbacks needed for optional list fields, the same
  `Field(default_factory=list)` → optional-in-OpenAPI pattern already
  seen throughout this app). API boots with all three routes registered;
  live-verified that hitting them before the migration is applied fails
  cleanly with a plain "relation does not exist" 500, not a crash.
  **Still blocked on the owner's own Fyers API app credentials** for:
  the live login flow, confirming the MTF-detection/date-parsing
  assumptions against real account data, running the migration, a real
  `sync` + cross-check against Fyers' own statement — all flagged
  explicitly in `docs/17`'s own Verification section rather than
  claimed as done.
  **Sync now also fires immediately on every fresh token, 2026-11-04**
  (owner — "order sync need to done every day after token create"):
  `run_fyers_sync` (already defensive, never raises) is called right
  after a token is stored — from `app.fyers.cli` (`login`/`set-token`,
  synchronous) and from `POST /fyers/auth/exchange` (via FastAPI
  `BackgroundTasks`, fired after the response is sent) — not just on
  the standing `fyers_daily_sync` 6h timer. `docs/17` has the full
  detail.
  **Live-verified end-to-end same day** once the owner created their
  Fyers Individual App and ran the login flow: migration `0009` applied
  (chained off `0008`, which had also never actually been run against
  the live DB until now). Login itself surfaced two real bugs, neither
  in our own code logic: the pasted App Secret had a leading `/` left
  over from Fyers' own "APPID/SECRET" copy format (causing a silent
  `-5 invalid app id hash`, found by asking the owner to re-confirm the
  secret rather than guessing at hash variants), and our own frontend
  (running on the same port, `:5173`, as the registered redirect URI)
  swallowed the `auth_code` via its own router before it could be
  copied — worked around by stopping the frontend for the one redirect.
  Real `inspect` data then confirmed every parsing assumption
  **without needing a fix**: `product_type == "MTF"` matches exactly;
  `transaction_type` genuinely is free text (`"Trading"`/`"MTF"`/
  `"Funds added"`), never the documented int code, confirming the
  text-fallback path is the one that actually fires; `is_mtf_interest_row`
  correctly isolated exactly the 2 real interest rows out of 20
  MTF-tagged ones (₹487.25 total, hand-matched). **One genuine bug found
  and fixed from live data**: `fyers_ledger_entries`' identity key,
  `(entry_date, running_balance)`, collided on two different real
  same-day entries that coincidentally shared a running balance —
  `sync` failed with `CardinalityViolation`; widened the constraint to
  the full row content in the model/migration/upsert, applied directly
  to the live (still-empty) table since `0009` had only ever been
  applied once, in this same session. **Also found, not a bug**: the
  Reports API silently returns zero rows (no error) for any date range
  crossing an Indian financial-year boundary — confirmed by testing
  both a cross-FY range (empty) and a within-FY range (real data);
  `sync` does not yet auto-chunk by FY, flagged as a future enhancement
  since the owner's own account has no activity before the current FY
  anyway. Final live result: 119 trades, 10 charge-days (₹3,024.61
  total), 58 ledger entries synced for 2026-04-01..2026-10-24,
  confirmed idempotent on a second sync; `GET /fyers/charges` and
  `/fyers/mtf-interest` both verified returning this real data through
  the API. Still pending: a cross-check against Fyers' own account
  statement UI for the same period, and a spot-check of the
  `charges/by-symbol` estimate against a real multi-symbol day.
  **Equity/FNO filter added same day** (owner — "need a filter equity
  and FNO"): Fyers' own `segment_type` (1 equity, 2 FNO) is the basis,
  but the Charges Report merges both into one combined row per day with
  no way to split afterwards, and Trade History's response-side
  `segment` field uses a *different* code scheme (`10`/`11` live) from
  the request-side filter — so `sync.py` now calls both reports twice
  per sync, once per segment, tagging each row at fetch time rather than
  trying to decode it after the fact. New `fyers_trades.segment_type`
  column (migration `0010`); `GET /fyers/charges` and `/charges/by-
  symbol` gained `segment=all|equity|fno` (MTF stays unfiltered — it's
  inherently equity-only in practice, confirmed live). **A second real
  bug found from live data**: an unfiltered "all" read can carry two
  rows sharing one date (one per segment) — the day view showed two
  identically-keyed rows, and `aggregate_by_symbol`'s dict comprehension
  silently dropped one segment's charges for that date. Fixed with a
  new `merge_same_date()` pure function, applied in both call sites;
  live-verified the real `2026-10-08` double row (₹229.05 equity +
  ₹340.90 FNO) now merges to ₹569.95, and equity (₹973.53) + FNO
  (₹2,051.08) sums exactly to the "all" total (₹3,024.61). 3 new tests,
  828 backend pass; `vite build`/`vitest` clean (39/40, same baseline);
  segment selector live-verified shipped in the frontend bundle.
  **Realised P&L added same day** (owner — "add P/L and daya wise and
  stock wise" — a deliberate reversal of this module's original
  "Charges and MTF charges **only**" scope, recorded as such, not
  silently expanded). Reads Fyers' own already-computed Realised P&L
  Report rather than re-deriving buy/sell cost-matching ourselves (real
  money figure — too risky to reimplement). **Real design problem found
  before coding**: that report's response has no date field at all —
  confirmed live it's one row per fully-closed position for whatever
  window was queried, so day-wise P&L only exists by querying one
  calendar day at a time; `sync.py` narrows this to one call per (day
  that actually had a trade, segment) using the Trade History data
  already fetched in the same sync, not one call per calendar day.
  New `fyers_realized_pnl` table (migration `0011`), `GET /fyers/pnl?
  group_by=day|symbol&segment=`, a new P&L panel on `/fyers` with a
  day/stock toggle. 7 new pure tests (828→ pass). **Live-verified**: 19
  real closed positions for 2026-04-01..2026-10-24; day-wise and
  stock-wise totals cross-check to the identical −₹12,351.50; the
  equity-only total (₹1,265.00) matches **exactly** the `gross_pnl`
  Fyers' own API had already returned in the pre-build research probe —
  an independent confirmation the parsing is correct, not just internally
  consistent. `vite build`/`vitest` clean (39/40, same baseline).
  **Open positions + breakeven, trade log added same day** (owner —
  garbled worked example about buy/sell lot-matching, clarified via
  `AskUserQuestion` into: "I WANT EACH BUY NEED TO SHOW SELL ALSO ... NEED
  TO SHOW EXACT BREAK EVEN TO GET PROFIT AFTER mtf AND CHARGES BECAUSE I M
  USING mtf SO EVERY DAY COUNT CHANGES p/l AND BROKER FEE"). Two reads:
  (1) **live** open positions via Fyers' Trading API (`positions()` →
  `netPositions`, not a Reports endpoint — the one live, non-historical
  call this module makes; never persisted, fetched fresh per request,
  same "quote-on-read" treatment as Index Constituents); (2) the raw
  chronological **trade log** (`GET /fyers/trades?symbol=&segment=`) — not
  Fyers' own FIFO lot-matching (not exposed), just every buy/sell in order
  so a position's own trades line up for reading. **A second
  `AskUserQuestion` scoped the breakeven itself**: Fyers exposes neither
  the exact amount borrowed per MTF position nor real-time unposted
  interest (accrues daily, posts weekly — confirmed against real
  Funds/Holdings/Positions responses, no "accrued so far" field exists
  anywhere) — owner picked **"let me enter my own rate on the screen"**
  (default 16.49% p.a.) over a hardcoded guess. New
  `estimate_position_breakeven` (simple daily MTF interest since the
  earliest synced BUY trade for that symbol, `0` for non-MTF or when no
  matching trade is found; charges at this account's own observed
  `total_charges/total_turnover` rate) + `open_positions_report`/
  `trade_log_report` in `reports.py`; `GET
  /fyers/positions?interest_rate_pct=` + `GET /fyers/trades`. Every
  estimated figure is disclosed as such everywhere (API, schema
  docstrings, amber UI text) — `qty`/`buy_avg`/`ltp`/`unrealized_pnl` are
  the sole exact fields. Tests: 5 new pure + 6 new DB-marked (new
  `test_fyers_reports_db.py`) — DB-marked not runnable locally this
  session (no `CREATEDB`, standing limitation). Backend **837 pass**, 214
  skipped; ruff/black clean. `tsc -p`/`vite build` clean; `vitest` 39/40
  (same baseline). Frontend: an always-visible "Open positions" panel
  (independent of sync, since it's live) with the editable MTF-rate
  input, and a "Trade log" panel with a symbol filter. No Playwright this
  session (standing limitation) — verified via build/bundle-content/asset-
  hash checks instead of a screenshot. **Live-verified against the real
  account**: the account's real 4 open MTF positions (NHPC/TATASTEEL/
  IRCTC/HDFCBANK) with hand-cross-checked charge figures; `/fyers/trades?
  symbol=NSE:TATASTEEL-EQ` returned exactly the "each buy, then its
  sells" shape asked for (7 buys @172.51 on 10-08, sells @173.90 and
  @176.15 on 10-09/10-15) — directly answering the original worked
  example; segment counts (47 equity + 69 fno) sum correctly;
  `interest_rate_pct=150` and `segment=bogus` both correctly `422`.
  **Charges-by-symbol drill-down added same day** (owner — "CLICK EQUITY
  NEED DETAIL BREAK UP BUY SELL ORDER", disambiguated via
  `AskUserQuestion` into three readings — a segment-badge jump, a
  dedicated side-by-side Equity panel, or a "Charges by symbol" row click
  — owner picked the row click). Pure frontend, no backend/schema change:
  each symbol in "Charges by symbol" is now a button; clicking it opens a
  "Buy / sell orders" panel reusing the existing `GET /fyers/trades?
  symbol=` endpoint (`useFyersTradeLog` gained an `enabled` option so it
  only fires once a symbol is clicked), split client-side into two
  tables — BUY orders / SELL orders — each with its own count/qty/value
  summary; a second click or "close" collapses it; honours whatever
  date-range/segment filter is already active. `tsc -p`/`vite build`
  clean; `vitest` 39/40 (same baseline). No Playwright this session
  (standing limitation) — verified via the bundle/asset-hash match plus
  the same `/fyers/trades?symbol=NSE:TATASTEEL-EQ` real data already
  confirmed earlier the same day (7 BUY + 2 SELL rows, the exact split
  the new tables would show).
  **Open-positions value totals + breakeven breakdown added same day**
  (owner — "NEED THIS WITH AGGRGATED ON VALUE AND WHEN I CLICK THAT NEED
  REALIZED AND BREAK EVEN mtf CHARGES AND VIRUTUAL PAY OFF THIS DAYA THIS
  AMOUNT", disambiguated via two `AskUserQuestion` rounds: owner picked a
  totals row (not sort/band) for "aggregated on value," and a breakeven
  math breakdown only (not a what-if date/price calculator) for the
  click-detail). New totals strip above the Open Positions table (total
  value, total unrealised P&L, total est. interest, total est. charges —
  client-side sums of fields already on the response); clicking a
  position's symbol opens a formula breakdown (buy value → entry charges
  → MTF interest → exit charges → total cost → ÷ qty = breakeven price),
  plus that symbol's own realised P&L looked up via a second, independent
  `useFyersPnl({groupBy:"symbol"})` call (decoupled from the page's own
  day/stock toggle) — since "need realized" meant wanting to see any
  earlier partial-close P&L for a still-open position. No backend/schema
  change. `tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline).
  Live-verified via direct curls (no Playwright this session): real
  `NSE:TATASTEEL-EQ` is simultaneously an open 500-qty position and
  carries ₹1,605.00 realised P&L from 2 earlier closures, confirming the
  lookup finds a real match rather than always showing a dash; the totals
  strip's math hand-checked against the same 4 real positions (value
  ₹3,15,117 / unrealised −₹3,882.00 / interest ₹1,076.90 / charges
  ₹7,101.65) and matched exactly.
  **Payoff ladder + real charge components + interest accrual ladder
  added same day** (owner — "pAY OFF GRAph AND EXECUTION CHARGES AND
  INTEREST BREAKUP NEEDED", disambiguated via three `AskUserQuestion`
  rounds: payoff "graph" → a table ladder, not a chart — decision 11
  bars charts outside one narrow astro exception; charges breakup → real
  components, not a per-execution list; interest breakup → a day-by-day
  accrual ladder, not just the lump formula). New pure functions —
  `symbol_charge_components`/`component_mix`/`split_lump_charge`
  (generalises the existing per-symbol allocation to every real charge
  component; exit-side is an explicit approximation via the account's
  own component mix, since no real Charges Report row exists for a
  hypothetical future exit), `interest_accrual_ladder` (day-by-day,
  cumulative), `build_payoff_ladder` (mirrors the option Strategy
  Builder's own payoff-ladder shape — decision 11). **Caught and fixed a
  real Decimal-precision bug while writing its own test**: accumulating
  the interest ladder's cumulative total via repeated `+=` re-rounds at
  Decimal's 28-sig-fig boundary and drifted from the single-shot lump
  formula; fixed by computing `daily × day` directly instead — exact and
  simpler. New `position_detail_report` + `GET /fyers/positions/detail?
  symbol=&interest_rate_pct=` (404 when not an open position). Tests: 16
  new pure + 2 new DB-marked; backend **848 pass** (was 837); ruff/black
  clean. Frontend: the existing per-position click-through now fetches
  this endpoint and adds a side-by-side entry/exit charge-components
  table, a scrollable interest accrual table, and a `PayoffLadder`
  component reusing the Strategy Builder's exact `Ladder`/`PayoffBar`
  CSS-diverging-bar pattern (table, not a chart). `tsc -p`/`vite build`
  clean; `vitest` 39/40 (same baseline). Live-verified against the real
  account: `NSE:TATASTEEL-EQ`'s detail returned entry charges ₹724.29
  (reallocated across its own real multi-day buy history), exit charges
  ₹950.53 (approximated from the account's component mix), a 16-row
  interest ladder summing exactly to ₹613.27, and a 12-row payoff ladder
  with exactly one current-LTP and one breakeven row; `404`/`422`
  confirmed for a non-open symbol / bad params. **A known, disclosed
  residual, not a bug**: the breakeven row's net payoff came out to
  −₹40.03, not exactly ₹0 — because the already-shipped breakeven
  formula fixes exit charges at the current LTP rather than solving
  self-consistently; the new tests correctly check row-internal
  consistency rather than asserting a wrong "≈0" expectation.
  **MTF buy/sell ladder replaces "earliest buy ever" as the days-held
  basis, same day** (owner — "I ENTERED DIFFERNT TIME AND UNLOADED
  DIFFERENT HOW ITS CALCULATED ?" → after `AskUserQuestion`, "I WANT TO
  TELL BUYING AND SELLING mtf LADDER"). The old `_earliest_buy_date`
  (`MIN(traded_at)` over every BUY ever synced) had two real gaps:
  ignored quantity (one share on day 1 and 999 on day 15 both counted as
  "day 1"), and never reset after a full exit + later re-entry. New pure
  `build_mtf_ladder(trades, symbol)` walks the full trade history as a
  **moving-average-cost ledger** — each buy weights the running average
  by its own qty; a sell reduces qty without touching the average;
  `held_since` resets to `None` the instant qty returns to flat, so a
  re-entry gets its own date. `current_holding_since(ladder)` is now the
  sole days-held basis in both `open_positions_report` and
  `position_detail_report`; `_earliest_buy_date` removed outright. New
  `mtf_ladder` field on `GET /fyers/positions/detail` — the full
  reconstruction, not just the final number. Tests: 6 new pure + 1 new
  DB-marked (seeds a genuine round-trip-then-re-entry, asserts
  `days_held` ≈3 days since the re-entry, not ≈200 since the original
  closed entry); **854 pass** (was 848); ruff/black clean. **Live-
  verified, and a real sync gap caught and fixed in the process**:
  `NSE:TATASTEEL-EQ`'s ladder first reconstructed to qty 250 @ ₹172.51,
  inconsistent with the live Positions call's qty 500 @ ₹169.68 —
  investigated via `analytical-fyers inspect` straight against Fyers'
  own API (not assumed to be a bug in the new code) and found an
  11th trade (2026-10-23, BUY 250 @ ₹166.85) not yet synced, predicted
  algebraically first then confirmed exactly. Ran `analytical-fyers
  sync` to catch it up; the ladder's final row then came out to
  **running_qty 500, running_avg_cost 169.68 — matching Fyers' own live
  `buy_avg` to the cent**, a strong independent cross-check. Flagged as
  a standing caveat: the ladder (and `days_held`) are only as fresh as
  the last sync — not auto-synced, by design (sync stays manual). `tsc
  -p`/`vite build` clean; `vitest` 39/40 (same baseline). Frontend: a new
  "Buying & selling — MTF ladder" table in the position breakdown panel,
  between the charge components and the interest accrual ladder.
  **Split-fill orders collapsed into one row, same day** (owner — "I
  EXECUTED ONE BUT ITS SPILITTED 7", after asking how a pasted ₹345.62
  brokerage figure was computed — answered by reconstructing it live
  from real per-day brokerage × TATASTEEL's trade-value share across 4
  contributing days, summing exactly). That led to the real finding: one
  08-Oct buy showed as 7 trade rows. Checked directly against Fyers' raw
  API (`inspect --report trades`, not assumed a bug) — all 7 share one
  `orderNumber` but 7 distinct `tradeNumber`s: Fyers reports one row per
  exchange **fill**, not per order; a single order can be matched in
  several partial fills. New pure `group_fills_by_order(trades)` collapses
  same-order fills into one row (total qty, quantity-weighted avg price,
  `fill_count`); `build_mtf_ladder`/`trade_log_report` both group fills
  into orders before anything else — a weighted average is associative,
  so this changes row count only, never the final math. New `fill_count`
  field on `GET /fyers/trades` and `mtf_ladder`. **Caught a latent test-
  helper bug while adding tests**: `_t()` hard-coded the same literal
  `order_number="O"` for every synthetic trade, so the *existing*
  multi-tranche/reset tests had been silently collapsing into one fake
  order the moment grouping was added — fixed with a distinct default
  order number per call. Tests: 6 new pure + 1 new DB-marked end-to-end;
  backend **860 pass** (was 854); ruff/black clean. **Live-verified**:
  `NSE:TATASTEEL-EQ`'s 11 raw fills collapsed to exactly 4 real orders
  (08-Oct BUY 1000 `fill_count:7`, 09-Oct SELL 500 `fill_count:2`, 15-Oct
  SELL 250, 23-Oct BUY 250), running average cost still 169.68 — unchanged
  by the grouping, exactly as predicted. `tsc -p`/`vite build` clean;
  `vitest` 39/40 (same baseline). Frontend: a **fills** column added to
  the Trade Log, buy/sell-orders drill-down, and MTF ladder tables
  (muted "1" when unsplit, a highlighted count badge when split); "price"
  headers relabelled "price (avg)" throughout.
  **Order P/L ladder — Buy/Sell charges, MTF charges, MTF interest, FIFO
  P/L, per order, same day 2026-10-26** (owner, pasting a mock table).
  Resolved via a three-part `AskUserQuestion`: a new dedicated view (not
  merged into the MTF ladder's own columns); "Buy/Sell Charges" = this
  order's own real reallocated charges, not a flat guess; P/L via FIFO
  matching against the symbol's own order history (our own
  reconstruction — Fyers doesn't expose per-lot FIFO detail). "MTF
  Charges" column meaning worked out empirically: checked the real
  ledger first and found no distinct real "MTF charges" line item at
  all (only weekly interest + pure fund-transfer bookkeeping rows) — so
  it reads as a forward-looking exit-charge estimate for whatever's
  still open from a buy order, at per-lot granularity. New pure
  `build_order_pnl_ladder` (`app/fyers/charges.py`): FIFO queue of open
  buy lots; a sell consumes oldest-first, one chunk at a time; interest
  accrues **per chunk**, stopping at that chunk's own closure date (not
  the whole order's lifetime) and shown on both the originating buy row
  and the closing sell row (informational, not double-counted); charges
  reallocate each order's own day's real total by that **order's own**
  trade-value share (not the whole symbol's day share, so two same-day
  orders split correctly). New `order_pnl_ladder_report` + `GET
  /fyers/positions/order-pnl` (same open-position precondition as
  `position_detail_report`). Tests: 5 new pure — including a **golden
  hand-computed FIFO scenario** (two lots, one partial-closing sell,
  every figure independently recomputed by formula in the test) — + 2
  new DB-marked; backend **865 pass** (was 860); ruff/black clean.
  **Live-verified, fully hand-cross-checked against real
  `NSE:TATASTEEL-EQ` data**: realized P/L on both sells matched exactly
  (₹695.00, ₹910.00); open qty after FIFO (250 + 250 = 500) matched the
  live position exactly; unrealised on both open lots matched exactly
  (−₹1,240.00, +₹175.00); the 08-Oct buy's total interest (₹526.07)
  decomposed into three independently-verified per-chunk pieces summing
  correctly, with two of them matching the corresponding sell rows'
  own displayed interest exactly. `404`/`422` confirmed live. `tsc -p`/
  `vite build` clean; `vitest` 39/40 (same baseline).
  **Per-day interest column + Order P/L ladder becomes the default view,
  same day** (owner, pasting a refined mock with a new "Per day
  intetest" column — "like this needed all need to hide"). New
  `per_day_interest` field: a BUY order's today-only daily interest rate
  on its still-open qty (a one-day slice, distinct from the cumulative
  `interest` total), `0` on sell/fully-closed/non-MTF rows. Second part
  resolved via `AskUserQuestion` — owner picked **collapse, not
  delete**: the breakeven table, charge-components tables, MTF ladder,
  interest accrual ladder, and payoff ladder now sit behind a single
  "show ... details" toggle (default collapsed); the Order P/L ladder
  stays always visible as the new default view, since it now carries
  charges/MTF charges/interest/P/L/unrealised all in one place. Tests: 3
  new pure; backend **867 pass** (was 865); ruff/black clean. `tsc -p`/
  `vite build` clean (confirmed the 5-sections-behind-one-toggle JSX
  restructuring compiles correctly — a mismatched fragment would have
  failed the build immediately); `vitest` 39/40 (same baseline).
  Live-verified: `per_day_interest` for `NSE:TATASTEEL-EQ`'s two open
  lots (₹19.48, ₹18.84) hand-recomputed and matched exactly; confirmed
  in the built bundle and the running preview serves that exact build.
  No Playwright — the toggle's actual rendered collapse/reveal behaviour
  was not screenshot-verified, only confirmed to compile/build cleanly;
  disclosed rather than claimed as visually checked.
  **Options cross-check + display restricted to equity-only, same day**
  (owner — "hope check all the charges once equity and options?" then
  "can u please remove option data now"). Cross-checked a real pasted
  8-day equity charges table field-by-field against our own synced
  `GET /fyers/charges?segment=equity` — exact match on every field;
  independently confirmed GST = 18% × (brokerage + transaction charges)
  consistently across all 8 rows (the real regulatory formula, answering
  the owner's own "3.67 ratio?" question — no such ratio exists; the
  real one is 18%). FNO's own 3 synced days confirmed internally
  consistent at the same ratio. "Remove option data" disambiguated via
  `AskUserQuestion` given the real range of stakes (UI change vs. DB
  deletion vs., worst case, a live trading action this tool must never
  do) — owner picked **display only, don't delete, will revisit later**.
  Pure frontend: the shared `segment` filter (drives Charges by day/
  month, Charges by symbol, Realised P&L, Trade Log) now defaults to and
  can only be set to `"equity"` — `"all"`/`"fno"` `<option>`s commented
  out, not deleted, with an inline restore note. No backend/sync/DB
  touched; Open Positions untouched since no option position is
  currently open (all 4 live positions are `-EQ`). `tsc -p`/`vite build`
  clean; `vitest` 39/40 (same baseline); confirmed in the bundle and the
  running preview serves that exact build.
  **Manual trade entry for not-yet-synced fills + a real FIFO-sequencing
  bug fixed, same day** (owner — "Today sold tata stell not reflecting"
  → confirmed via `analytical-fyers inspect` as a Fyers Trade-History
  reporting lag, zero real rows for a fill the live Positions call had
  already reflected → "yes then only average will work out"). New pure
  `parse_manual_trade_leg` builds a synthetic `Trade` (`is_manual=True`)
  from a plain `{traded_at, side, qty, price}` dict; `build_order_pnl_
  ladder` merges manual legs into the real FIFO walk (closing real open
  lots exactly like a real fill) but excludes them from the real-order
  day-value-share calc and always reports `charges: 0` for them (no real
  Charges Report row exists yet). **A genuine, pre-existing bug found
  while building this — not caused by the manual-trade feature, only
  exposed by it**: inserting the manual leg changed the relative order
  of two unrelated, already-synced real sells, and their realised P/L
  changed with it. Root cause: `fyers_trades.traded_at` is a `Date`
  column — the real fill time was never persisted — so two of a
  symbol's own orders landing on the same calendar date (confirmed live
  on real NHPC data: two real sells both on 2026-10-21, 09:22 and 09:28)
  sorted in whatever arbitrary order the DB happened to return, not
  their real sequence. Fixed with `_order_sort_key`, a same-date
  tiebreaker using Fyers' own order numbers (observed chronologically
  increasing within a day); a real schema fix (persisting the actual
  fill timestamp) would be more robust but needs a migration — flagged
  as a candidate for later, this tiebreaker ships now. `GET` →
  **`POST /fyers/positions/order-pnl`** (symbol/rate moved into the body
  alongside `manual_trades`, mirroring the Strategy Builder's own
  stateless-POST precedent exactly). Tests: 7 new pure — including a
  regression test fed the two real same-date sells in reverse order to
  prove the fix doesn't rely on input order — + 2 new DB-marked; backend
  **874 pass** (was 871); ruff/black clean. **Live-verified**: re-ran
  the same NHPC read three times and got identical, correct figures
  every time post-fix (−₹1,130.00 / +₹790.00 on the two 10-21 sells,
  stable — before the fix these had silently swapped and changed value
  between calls); the manual leg (SELL 500 @70.62) correctly FIFO-
  matched against the right remaining lot, realised exactly
  `(70.62−71.07)×500 = −₹225.00`, `charges: 0` as designed. `404`/`422`
  confirmed live on the new POST endpoint. `tsc -p`/`vite build` clean;
  `vitest` 39/40 (same baseline). Frontend: an amber "add a trade Fyers
  hasn't posted yet" form above the Order P/L ladder, a removable
  pending-legs list in `localStorage` per symbol (same precedent as the
  Strategy Builder's own saved-legs storage), manual rows tinted amber
  with an "unconfirmed" tag in the ladder itself.
  **MTF funding & interest — real ledger, same day** (owner, pasting a
  real day-by-day "Funding added / (reversed) / Estimated cumulative
  funding / Daily interest / Cumulative interest" table). A genuinely
  different, more real-grounded model than the Order P/L ladder's own
  per-order FIFO reconstruction. New `is_mtf_funding_row` matches
  **only** "MTF funding amount for .../reversed" rows — narrower than
  `is_mtf_ledger_row`, which also catches internal margin-transfer
  bookkeeping that isn't a real funding change (confirmed by tracing
  every value in the owner's pasted table back to the real ledger). New
  `build_mtf_funding_ledger`: one row per calendar day, real funding
  delta, running real cumulative funded balance, daily/cumulative
  interest on that real balance. Fyers' ledger has **no symbol field**,
  so this is necessarily account-wide — a new supplementary panel
  (owner confirmed via `AskUserQuestion`), not a replacement. New `GET
  /fyers/mtf-funding-ledger`. Tests: 4 new pure, including a golden
  cross-check against the owner's own real pasted table —
  `cumulative_funding` matched exactly (a sum of real numbers); the
  interest figures matched within a tolerance *hand-derived* by
  independently recomputing the whole series (the owner's own
  spreadsheet rounds each day before summing, the exact drift this
  module's `interest_accrual_ladder` fix earlier the same day
  deliberately avoids — drift grows from ~1 cent to ~24 cents over the
  19-day range, confirmed by hand, not guessed). Backend **877 pass**
  (was 874); ruff/black clean. **Live-verified**: real `cumulative_
  funding` matched the owner's own pasted figures exactly at every
  spot-checked date; `real_posted_interest_total: 487.25` exactly
  matched the sum of the two real MTF interest postings already
  confirmed earlier this session. `tsc -p`/`vite build` clean; `vitest`
  39/40 (same baseline). Frontend: a new "MTF funding & interest — real
  ledger" panel (explicitly labelled account-wide), signed/coloured
  funding deltas, the real posted-interest total disclosed inline.
  **Manual lot-pairing override + a separate what-if calculator, same
  day** (owner, pasting the Order P/L ladder's own real NHPC output —
  "i want to pair this 71.07-72.02 to match" / "i want to pair this 69.3
  to 72.65 to match manual or also ok"). Two different asks,
  disambiguated via `AskUserQuestion`: pinning 71.07→72.02 would close
  the *newer* lot instead of FIFO's default oldest-first — asked whether
  that meant switching to LIFO or a manual per-pair override; owner
  picked **manual**. Pinning 69.3→72.65 has the buy happening *after*
  the sell it would close — chronologically impossible under any real
  method — confirmed it's a **hypothetical what-if**, shown separately,
  never applied to the real ladder. Built both: `build_order_pnl_ladder`
  gains `manual_pairs` (`ManualPair{buy_order_number, sell_order_number,
  qty}`) — when the FIFO walk reaches a pinned sell, its pin(s) apply
  first (searching `lots` by order number, not assuming the oldest), then
  whatever's left falls through to ordinary FIFO; a pin naming an
  already-closed/unknown buy is silently skipped. New
  `OrderPnlRow.manual_pair_applied` flags affected rows. New `GET
  /fyers/positions/order-pnl` body field `manual_pairs`, stateless and
  `localStorage`-backed per symbol, same precedent as `manual_trades`.
  Separately, a pure-frontend `WhatIfPairing` calculator — any buy +
  any sell from the symbol's own orders, no chronological constraint,
  computed client-side, clearly labelled hypothetical — answers the
  second request without touching the real ladder. Tests: 6 new pure
  (the owner's own exact NHPC shape as the golden case — the 72.02 sell
  now closes the 71.07 lot as asked, while the *other* sell, 72.65,
  correctly still falls through to ordinary FIFO since it carries no pin
  of its own). Backend **881 pass** (was 877); ruff/black clean (one
  B023 loop-variable-closure catch, fixed by passing the sell order as
  an explicit parameter instead of a closure capture). `tsc -p`/`vite
  build` clean — zero errors in any Fyers file; `vitest` 39/40 (same
  baseline). Frontend: a sky-blue "pin a sell to a specific buy lot" box
  above the ladder (buy/sell selects + optional qty), pinned rows tinted
  sky-blue with a "paired" tag; the what-if calculator sits below the
  ladder in its own sky-blue box. Not live-verified against a real Fyers
  session this turn (no running backend/token in this environment) — the
  owner's own real NHPC figures were used as the golden test instead.
  **"Add to ladder" button added to the what-if calculator, same day**
  (owner, pasting the what-if panel's own output for the 71.07/72.02
  pairing — "this one i need to add"): a one-click way to turn a what-if
  result into a real manual-pair override, instead of re-entering the
  same buy/sell in the separate pinning box. `WhatIfPairing` gained an
  `onApply` prop wired to the same `addManualPair` the pinning box
  already uses — one mechanism, two entry points. New button beside the
  hypothetical P&L; a transient confirmation notes the one real limit
  that can't be papered over — the pairing only actually lands if the
  buy happened on/before the sell (the ladder's own FIFO walk can't add
  a buy lot that hasn't been chronologically processed yet), so a
  non-chronological what-if (69.30 → 72.65) stays a what-if regardless.
  Pure frontend, no backend/schema change. `tsc -p`/`vite build` clean
  (zero Fyers-file errors); `vitest` 39/40 (same baseline).
  **"Added but ladder not displaying" — root cause found and fixed same
  day** (owner, after clicking "add to ladder"): the running backend API
  process (no `--reload`) hadn't been restarted since the manual-pairing
  feature was added, so it was silently serving the *old* code —
  `manual_pairs` in the request body was ignored entirely (not even a
  `manual_pair_applied` field in the response) rather than erroring, so
  the symptom looked like a frontend bug. Confirmed via direct curl
  before touching anything else: baseline and "with override" requests
  returned byte-identical results. Restarted the API process; the
  already-running `vite preview` frontend bundle needed no rebuild (same
  asset hash as the latest build). **Live-verified post-restart against
  real NHPC data**: sell 72.02 → `realized_pnl: 950.0`,
  `manual_pair_applied: true` on both it and the 71.07 buy; the other
  sell (72.65) correctly fell through to ordinary FIFO against the
  73.15 lot → `realized_pnl: -250.0` — exactly the owner's original ask.
  **Closed positions panel added same day** (owner — "Open positions —
  breakeven after MTF & charges / add closed also", prompted by
  discussing NHPC moments earlier, which turned out to have just fully
  closed). New `closed_positions_report`: "closed" = any symbol with
  synced trade history that Fyers' *live* Positions call no longer
  reports open — deliberately the live call, not our own net-qty
  reconstruction, as the source of truth (ours can lag a real closing
  fill by up to a day, confirmed live on NHPC itself: our own 7 synced
  orders still showed 500 shares open while Fyers already reported it
  fully flat). Per symbol: `realized_pnl`/`n_closures` exact (Fyers' own
  Realised P&L Report); `total_charges`/`total_interest` our own
  per-order FIFO sum (`build_order_pnl_ladder`); `net_pnl` = realised
  minus both — the closed-position analogue of the open-position
  breakeven figure. `pending_sync: true` flags a symbol with leftover
  open qty in our own reconstruction — found **two** distinct real
  causes building this: an unsynced closing trade, or an option that
  expired/was exercised with no explicit closing trade at all (common
  on the account's own expired `SENSEX26O...` symbols). New `GET
  /fyers/positions/closed`. `tsc -p`/`vite build` clean (zero Fyers-file
  errors); `vitest` 39/40 (same baseline). Frontend: a new "Closed
  positions" panel below Open Positions, same totals-strip + table
  shape, a "sync pending" tag on flagged rows. **Live-verified**: 17
  closed symbols returned including `NSE:NHPC-EQ` (`realized_pnl:
  -530.0`, `net_pnl: -1940.32`, correctly `pending_sync: true`) and
  multiple expired SENSEX options correctly flagged `pending_sync` for
  the *other* reason (no closing trade at all); API restarted (no
  `--reload`) and frontend bundle rebuilt + preview restarted to serve
  both.
  **MTF interest basis corrected to the actual borrowed amount, same
  day** (owner, pasting Fyers' own rule — "interest on the amount
  borrowed, not the total trade value" — then confirming the real
  split, "actual value 70% 30% my own amount"). Checked Fyers' raw
  Positions API directly first: no borrowed/funded-amount field exists
  at all, confirming every MTF interest estimate in this module had
  been using the full trade value as its basis since the feature first
  shipped. New `DEFAULT_MTF_FUNDED_PCT = Decimal("70")` (percentage-
  scaled, same convention as `interest_rate_pct`), threaded as a new
  `funded_pct` param through every interest calculation
  (`estimate_position_breakeven`, `interest_accrual_ladder`,
  `build_payoff_ladder`, `build_order_pnl_ladder`) and every endpoint
  that touches MTF interest. Also closed out two pieces of earlier
  mid-flight work found while doing this: ~18 test call sites still
  unpacking `build_order_pnl_ladder`'s tuple return as a single list
  (fixed), and the `FyersAppliedManualPair` schema/
  `applied_manual_pairs` response field that `order_pnl_ladder_report`
  was already building but had never been added to the Pydantic
  schemas (added, plus new tests for the tracking itself). **Caught a
  real Decimal-precision mismatch while testing**: two mathematically
  identical interest figures, computed via different multiplication
  orders, differed by 1 at the 28th significant digit — fixed by
  rounding both sides before comparing, same fix class as this module's
  `interest_accrual_ladder` needed earlier. Backend 95 pure tests pass
  (was 88, +7 net — some extended existing coverage rather than adding
  new cases); ruff/black clean. Frontend: a second "MTF funded %" input
  (default 70) beside the existing MTF-rate one, threaded through all
  four position hooks; also finished the frontend half of the "if qty
  balance not available need to remove" feature — a `useEffect` now
  auto-removes any pending manual pair whose `applied_manual_pairs`
  entry reports `qty_matched: 0`, with a transient removal note. `tsc
  -p`/`vite build` clean; `vitest` 39/40 (same baseline). **Live-
  verified**: NHPC's own MTF interest dropped from ₹861.50 (the old
  full-trade-value basis) to ₹603.05 at the new default — exactly 70%,
  hand-confirmed by re-requesting with `funded_pct=100`; a real open
  position's order-pnl read with a deliberately fake manual pair
  correctly round-tripped `qty_matched: 0`. API and frontend preview
  both restarted and confirmed serving the new code.
  **Real MTF interest slab table + refined funded % (72.5), same day**
  (owner — "70% only MTF interest i think am i right?", then pasting
  Fyers' own real slab-rate article after the flat-70% model, checked
  against two real posted weekly interest entries already in the
  ledger (₹245.02, ₹242.23), didn't reconcile — and the mismatch wasn't
  even the same sign between the two weeks, ruling out a fixed
  discount). The article: interest isn't one flat rate, it's a single
  per-day rate keyed to that day's **total borrowed amount** (0% up to
  ₹1,000; 16.49% to ₹1,00,000; 15.49% to ₹10,00,000; 14.49% to
  ₹25,00,000; 12.49% above). New `MTF_INTEREST_SLABS`/`mtf_slab_rate()`
  in `charges.py` (verbatim from the article), wired into
  `build_mtf_funding_ledger` — the one model already grounded in a
  real, account-wide, day-by-day borrowed balance — **replacing** its
  flat `interest_rate_pct` param outright, not just defaulting it.
  Separately, a second real data point refined `funded_pct` itself: the
  owner had just pasted a real ledger row showing the *full* trade value
  funded (seeming to argue for 100%), but Fyers' own MTF calculator
  worked example (₹10,000 paid / ₹27,000 funded on a ₹37,000 trade =
  72.97%) closely matched the owner's earlier real margin breakup
  (72.02%) — averaged to **72.5%**, replacing the flat 70% guess
  everywhere it's used. **Checked the combined model against the same
  two real posted weeks and it still doesn't reconcile exactly**
  (model under one week, over the other) — disclosed explicitly in
  `mtf_slab_rate`'s docstring and the panel's own UI text as an
  unresolved residual, most likely a settlement-timing effect that two
  real data points can't pin down; both real inputs are still a real
  improvement over the flat-rate/arbitrary-discount guesses they
  replace. New `MtfFundingDayRow.borrowed_amount`/`.slab_rate_pct`
  fields; `GET /fyers/mtf-funding-ledger` dropped `interest_rate_pct`
  entirely, gained `funded_pct` (default 72.5) — a real shape change to
  this one endpoint, not a default tweak. Tests: rewrote the golden
  ledger test with independently-recomputed expected values spanning
  both the 16.49% and 15.49% tiers within one real date range, plus new
  slab-boundary and default-value tests, plus the five existing
  `funded_pct` ratio tests moved 70%→72.5%. Backend **97 pure tests
  pass** (was 95); ruff/black clean. Frontend: the MTF funding ledger
  panel no longer uses the flat-rate input at all (just "MTF funded %",
  default 72.5, shared with the other panels); two new columns,
  **borrowed amount (funded %)** and **slab rate**; description text
  rewritten to disclose the residual gap rather than claim an exact
  match. `tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline).
  **Live-verified**: `GET /fyers/mtf-funding-ledger?funded_pct=72.5`
  returned `borrowed_amount: 125069.75`/`slab_rate_pct: 15.49` for
  2026-10-09 (the real ₹1,72,510 funding day) exactly matching the new
  test's own independently-computed figures. API and frontend preview
  both restarted and confirmed serving the new code.
  **Closed positions — equity-only display + Order P/L ladder click-
  through, same day** (owner — "Closed positions — realised outcome
  after charges & MTF interest / NEED TO SHOW EQUITY ONLY" then "WHEN
  CLICK EQUITY IT NEED TO ELABORATE LIKE OPEN POSITION"). Equity-only:
  pure frontend `isEquitySymbol` filter (symbol ends `-EQ`) applied
  before totals/row-count/empty-state, hiding the account's own expired
  `SENSEX26O...` option contracts from this list — display only, same
  "don't delete, will revisit later" precedent as the earlier charges/
  P&L equity restriction. Click-through: generalised
  `order_pnl_ladder_report` to also work for a fully-closed symbol —
  it previously 404'd for anything not in Fyers' live Positions call,
  now falls back to that symbol's own last synced trade price as `ltp`
  (the same fallback `closed_positions_report` already used internally,
  just not exposed here before) and only returns `None` when the symbol
  has no synced trades at all. `position_detail_report` (breakeven/
  payoff-ladder) was deliberately left open-only — those concepts need
  an open qty to resolve against, which a closed symbol never has.
  Frontend: the Closed positions symbol cell became a button (mirrors
  Open Positions' own `setPositionDetail` pattern), a new independent
  `closedPositionDetail` state, a second `useFyersOrderPnlLadder` call
  (no manual-trade/pair inputs — those are for a position still being
  actively traded), reusing the existing `OrderPnlTable` component
  as-is. Tests: `tests/test_fyers_reports_db.py` — renamed the
  now-inaccurate `..._returns_none_when_not_an_open_position` test and
  added `..._works_for_a_closed_symbol_using_last_trade_price` (13 in
  the file, was 11, DB-marked, collection-verified only — standing
  `CREATEDB` limitation). Backend 97 pure tests pass unchanged; ruff/
  black clean. `tsc -p`/`vite build` clean (zero Fyers-file errors);
  `vitest` 39/40 (same baseline). Not live-verified against a real
  Fyers session this turn (no running backend/token in this
  environment) — verified via the DB test's own hand-derived FIFO
  numbers and a clean build/typecheck instead.
  **What-if pairing on closed positions + a reverse-pairing UI guard,
  same day** (owner — "What-if pairing ... ON CLOSED POSITION ONLY ON
  p&l NOT CHARGES AND mtf INTEREST", then pasting a real rendered row —
  "REVERSE ORDER CANT BE PAIRED"). `WhatIfPairing` was already P&L-only
  by construction, so adding it to Closed positions trivially satisfies
  the p&l-only scope; generalised `addManualPair`/`removeManualPair` to
  an explicit symbol (same pattern as the manual-trade generalisation),
  added `closedManualPairs` + a parallel stale-pair auto-removal effect.
  **Checked the backend first rather than assuming a bug**: re-ran the
  owner's exact pasted reverse pairing (buy 69.30/10-23 vs. sell
  72.65/10-21) via curl and confirmed `build_order_pnl_ladder` already
  correctly rejects it (`qty_matched: 0`) — the real gap was that
  nothing in the UI stopped a reverse pairing from being *added* in the
  first place (both the What-if calculator's "add to ladder" and the
  "Pin a sell to a specific buy lot" form let any buy/sell combination
  through, relying on the backend's silent no-op + the existing
  auto-removal effect to clean it up a cycle later). Added an explicit
  `buy.traded_at > sell.traded_at` guard in both places — the apply
  button is now `disabled` with a `title` tooltip, and a rose message
  names the two actual dates instead of the old generic "silently
  skipped" wording. The pasted screenshot's own stale pairing (added to
  `localStorage` before either the closed-positions wiring or this
  guard existed) self-corrects via the existing auto-removal effect on
  the next load. `tsc -p`/`vite build` clean (zero Fyers-file errors);
  `vitest` 39/40 (same baseline); confirmed the running preview serves
  the exact rebuilt bundle (a hard refresh is still needed in any
  already-open browser tab, since `vite preview` doesn't push updates
  to a loaded page).
  **Collapse + pinned-pairings visibility on closed positions, same
  day** (owner — "Charges by symboL / COLLAPSE" then, pasting a
  legitimately-paired row — "PAIRED MISTAKELY HOW CAN I CHNAGE?"):
  "Charges by symbol" got the same collapse toggle every other heavy
  table on this screen already has. Separately, a real UI gap: the
  "Pending pairs" remove-list had only ever existed inside the Open
  positions pinning form, so a pairing applied while a symbol was still
  open became permanently stuck-but-invisible once it closed — Closed
  positions had no way to see or undo it. Extracted a shared
  `ManualPairsList` component and rendered it in both panels. `tsc -p`/
  `vite build` clean; `vitest` 39/40 (same baseline).
  **Daily automatic Fyers sync, same day** (owner — "FYERS LIMIT"
  [the normal daily token expiry, not a rate limit] → "27TH DATA NOT
  FILLALSO NOT RUNNING" → confirmed via `AskUserQuestion` → "FILL ORDER
  Order P/L ladder — NSE:NHPC-EQ / EVERYDAY" = auto-sync daily). Twice
  in one morning stale Fyers data went unnoticed purely because `sync`
  had always been manual-only — a whole trading day (2026-10-27) went
  unsynced until spotted by hand. Generalised the same way every other
  side-effecting worker job here already is: new
  `analytical-fyers-sync` APScheduler job
  (`app.worker.scheduler.run_fyers_sync`), toggle `fyers_daily_sync`
  (default on), `fyers_sync_interval_seconds` (default 6h, also once on
  start), re-pulling a trailing `fyers_sync_lookback_days` window
  (default 7, not just "today" — Fyers' own Trade History report can
  itself lag a fill by up to a day). Skips quietly (not a logged
  failure) when no `fyers_client_id` is configured or the token's
  currently expired — both routine daily states, not errors. Still
  strictly read-only reporting — only pulls/upserts the same three
  report types `analytical-fyers sync` always has. Tests: 5 new in
  `tests/test_worker_scheduler.py` (job wiring, skip-unconfigured,
  skip-invalid-token, correct lookback window, never-raises). Backend
  **896 pass** (was 891, +5, all non-DB); ruff/black clean.
  **Live-verified**: started `analytical-worker serve` for the first
  time this session (owner confirmed first, since it also runs the
  main engine cycle/astro catch-up/universe roll/DB backup) — the new
  job fired on start: `fyers sync done charges=5 end=2026-10-28
  ledger_entries=25 realized_pnl=4 start=2026-10-21 trades=59`;
  confirmed `NSE:NHPC-EQ` immediately showed `last_traded_at:
  2026-10-27, pending_sync: false` via the live API.
  **"MTF interest" tile label clarified same day** (owner — "NHPC 636
  MTF charge total MTF charge 880.98 but dont know whats the issue"):
  not a bug — `636.14` is Closed positions' own per-order FIFO
  *estimate* for NHPC alone; `880.98` is `/fyers/mtf-interest`'s real,
  already-posted interest summed across the *whole account* (every MTF
  position, three real weekly postings), since Fyers' ledger has no
  symbol field. The Charges Summary tile showing `880.98` only said
  "(not segment-filtered)" — true but not the actual source of
  confusion, since it never said *account-wide*. Reworded to match the
  MTF funding ledger panel's own clarity. Label-only, no backend
  change. `tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline).
  **"MTF charges (exit est.)" scoped to the MTF-funded share, same
  day** (owner — "no need to calculate whole amount, calculate 72% of
  amount in equity also", disambiguated via `AskUserQuestion` to the
  Order P/L ladder's "mtf charges (exit est.)" column). Flagged first
  that real charges (brokerage/STT/GST) genuinely are levied on the
  whole trade value even on MTF, so scaling the *real* "Buy/Sell
  charges" column would be wrong — the owner's pick was the one
  column where it's actually consistent: "MTF charges" is a
  hypothetical future-exit *estimate*, named for the MTF-funded
  portion, so scoping it to `funded_pct` (same share `interest`
  already uses) isn't an error, it's the column finally matching its
  own name. `exit_est` is now `open_qty * ltp * (funded_pct/100) *
  charge_rate` for MTF orders; a non-MTF (CNC) order keeps the
  full-value basis — no borrowed share to scope down to. Tests: 2 new
  pure (99 total, was 97). Backend **898 pass** (was 896); ruff/black
  clean. **Live-verified** on a real open position (`NSE:TATASTEEL-EQ`,
  250 qty @166.85, LTP 169.27): exit estimate came back `285.12` —
  exactly the old full-value figure (`393.27`) × 0.725. `tsc -p`/`vite
  build` clean; `vitest` 39/40 (same baseline); API restarted, preview
  confirmed serving the exact rebuilt bundle.
  **Real bug found: Closed positions' total_interest was ~2x too
  high, same day** (owner, pasting their own hand-built day-by-day
  spreadsheet reconstruction of NHPC's MTF funding — their model
  landed on 345.00 cumulative interest, ours reported 636.14).
  Reconstructed their spreadsheet by hand first (a single pooled
  "72%-funded running balance" with simple daily interest) and
  confirmed every one of their 18 rows reproduces exactly — a
  genuinely different, simpler methodology than our per-order FIFO,
  so some divergence is expected. What wasn't expected: `sum(buy-row
  interest) == sum(sell-row interest) == 318.07` for NHPC, exactly
  half the reported `636.14`. Root cause: `_apply_match` deliberately
  adds each closed chunk's interest to *both* the buy order and the
  sell order that closed it — correct for per-row display, but
  `closed_positions_report`'s own aggregate summed every row,
  silently doubling every closed chunk. Fixed at the source: new
  `OrderPnlRow.interest_unique_to_this_row` (a sell's own `interest`
  in full; a buy's only its still-open portion, tracked in a new
  `open_lot_interest_by_order` dict) — `closed_positions_report` now
  sums this instead of `interest`. New `FyersOrderPnlRow` schema
  field. Tests: extended the existing golden FIFO test with the exact
  invariant that exposed this, + 1 new DB-marked end-to-end test on
  `closed_positions_report` (14 in the file, was 13, not run locally).
  Backend **898 pass** unchanged (non-DB); ruff/black clean.
  Regenerated `schema.ts`; no runtime frontend change needed (bundle
  hash unchanged). **Live-verified on real NHPC data**: `total_interest`
  dropped `636.14` → `318.07` (exactly half) and `net_pnl` flipped
  **−49.20 → +268.87** — a materially different, now-correct bottom
  line.
  **Day-wise lot interest ladder added same day** (owner, pasting a
  real Order P/L ladder row — "elaborate detail button 14 15 16 like
  MTF brokerage charhs like each dayy wise mostly mtf only days wise
  and fund boorows"): new pure `build_lot_interest_ladder` breaks each
  BUY row's lump-sum `interest` into one row per calendar day that
  order's own lot was held — open qty that day, fund borrowed, that
  day's own interest, running cumulative — reusing a new
  `closures_by_buy_order` dict recorded at the exact point
  `build_order_pnl_ladder`'s own FIFO walk already prices each closed
  chunk. **Caught and fixed a real rounding-drift bug before shipping**
  (not just style): accumulating each day's cumulative via a running
  `+=` re-rounds Decimal's 28-sig-fig result every day, leaving the
  ladder's own final total a hair off `OrderPnlRow.interest` — fixed by
  re-deriving each day's cumulative as a **direct sum of each chunk's
  own `lot_interest`-shaped formula** (same operand order, divide-by-
  365 last) rather than an accumulated running delta; verified bit-
  exact against `o.interest` via a golden test. New
  `LotInterestDayRow`/`OrderPnlRow.interest_ladder` (BUY-only, empty on
  SELL); new `FyersLotInterestDayRow` schema field. Tests: 4 new +
  existing golden FIFO test extended with exact day-by-day shape
  checks (103 pure, was 99). Backend **902 pass** unchanged; ruff/black
  clean. **Live-verified on real NHPC data**: every BUY order's ladder
  total matched its own `interest` field bit-for-bit, each lot's figure
  matching the owner's own earlier pasted table exactly (167.72 /
  104.75 / 34.05 / 11.55), the 2026-10-19 lot correctly stepping 1000→
  500 open the day after a sell closed half of it; every SELL row's
  ladder empty as designed. API restarted (replaced a stale orphaned
  parent/child uvicorn pair found holding port 8000). Frontend:
  `OrderPnlTable` gained an "elaborate"/"hide" toggle per BUY row
  revealing a `LotInterestLadderTable` (date/open qty/fund borrowed/
  interest for day/cumulative) — `interest_ladder` optional on the
  generated type (same `?? []` pattern used throughout this app),
  caught by `tsc` before shipping. `tsc`/`vite build`/`vitest` clean
  (39/40, same baseline); running `vite preview` already serves the
  fresh build (matching asset hash, no restart needed).
  **Clickable Fyers login link + auto-captured OAuth, same day** (owner —
  "can u display link fyers url instead of error mssage", after three
  real manual-login failures): root cause was Fyers' one-time auth code
  being consumed well inside the time a human needs to copy a redirect
  URL and paste it into chat, not a config mismatch (ruled out via
  `AskUserQuestion` against the owner's real Fyers dashboard settings).
  Fixed with a server-side auto-capture: new `POST /fyers/auth/exchange`
  + a `FyersAuthCapture` component on the Dashboard (the registered
  redirect URI) that strips `?auth_code=` from the URL and exchanges it
  automatically on mount, no human copy-paste needed. Separately, every
  Fyers panel's `ProblemError` now detects the exact "token is EXPIRED"
  message and shows a clickable **"Log in to Fyers"** link (new `GET
  /fyers/auth/login-url`) instead of raw error text — one shared
  component change covers every panel. `tsc`/`vite build`/`vitest`
  clean (same baseline). Live-verified the login-url endpoint returns
  the real Fyers authorize URL with the account's own `client_id`.
  **Charges by order size + split-vs-single comparator, same day**
  (owner — "overall elaborate per stocks & Buy Sell Charges 250 500
  1000 fixed charges and dynamic charges arrive percentage so i can
  sell part or full i can decide because 72.65/72.92 250 250 is it
  good? i hope both not getttig any different"): checked this account's
  own real segment-1 charge rows against real order counts before
  building anything — confirmed brokerage is charged **per order**
  (≈₹20/order, not per share, not proportional to value), while STT/
  GST/exchange/stamp duty/SEBI genuinely are proportional to trade
  value regardless of how an order is split. New `ChargeRateModel`/
  `derive_charge_rate_model`/`estimate_order_charge`
  (`app/fyers/charges.py`, segment-scoped) + `GET
  /fyers/charges/rate-model?segment=&symbol=&price=` (ladder at
  250/500/1000 shares, fixed vs dynamic). No new endpoint for the split
  comparison — computed client-side (`estimateFyersOrderCharge`,
  mirrors the Python formula exactly), since the dynamic part is linear
  in trade value. Tests: 5 new pure, including a golden reproduction of
  the owner's own 250@72.65/250@72.92 scenario proving the extra cost
  of splitting equals `per_order_fee` exactly. Backend **906 pass**
  (was 902); ruff/black clean. Frontend: new `ChargeRateModelPanel`
  rendered inside both Open and Closed position detail, a 250/500/1000
  ladder plus a reactive two-leg split-vs-single calculator. `tsc`/
  `vite build`/`vitest` clean (same baseline). **Live-verified with a
  real browser screenshot** (throwaway `VITE_SHARE_MODE=0` dev server
  on `:5174`, since the shared `:5173` preview's passcode gate blocks
  Playwright): real NHPC data gave `per_order_fee: 19.48`,
  `dynamic_rate_pct: 0.322%`; filling the owner's own literal
  72.65/72.92 example in the browser showed "as two separate orders:
  156.19 / as one order: 136.71 / extra cost of splitting: 19.48",
  matching a hand-run Python reproduction to the cent; zero console
  errors. Direct answer given to the owner: selling 250 then 250
  separately costs ~₹19.48 more than one combined 500-share order,
  purely from the extra per-order brokerage.
  **Redesigned standalone + named-component break up, same day** (owner —
  "no need to set one stock its common Buy Sell Partly if i sell 100
  quantity 1 rupee means 20 20 Chages Dp charges 14 and STT will be
  dybnamic like i need a break up"): two real fixes. (1) Decoupled from
  any one symbol — the fee structure is the same for every equity symbol
  in a segment, so `GET /fyers/charges/rate-model` dropped `symbol`/
  `price`/`qty`/`ladder` entirely, now returns just the rate model;
  `ChargeRateModelPanel` moved out of the Open/Closed position
  click-throughs into one standalone top-level panel. (2) Checked DP
  (Depository Participant) charges against the real account before
  modelling anything — confirmed live in `fyers_ledger_entries` as their
  own `"DP transaction charges"` row (not in the Charges Report at all,
  posted on a real settlement lag), real observed range ₹14.75–₹84.96
  across 12 postings, no clean per-order/per-scrip formula recoverable
  from this account's own data — made it an owner-editable input (default
  ₹14.75, the real observed minimum) rather than assert an unconfirmed
  formula. `ChargeRateModel` rebuilt with one rate per real named
  component (brokerage per order, transaction/STT/stamp duty/SEBI/IPFT
  each their own %-of-value rate, stamp duty correctly scoped to
  **buy-side-only turnover** per the real rule, GST computed as the
  confirmed real `18% × (brokerage + transaction charges)` rather than
  its own rate). This GST fix caught a real correction to the earlier
  split-vs-single math: since GST includes 18% of the fixed brokerage, an
  extra order's true cost is `brokerage × 1.18 + dp_charge`, not just
  `brokerage + dp_charge` — found by a test assertion failing by a clean
  ₹3.6 (18% of ₹20) and tracing it to the real formula. Tests: 7 (110
  pure total, was 103 before this feature). Backend **908 pass** (was
  906); ruff/black clean. Frontend: a Brokerage/DP/Exchange/GST/STT/Stamp
  duty/SEBI/IPFT breakdown table for buy and sell side by side + round
  trip total, a sell-side qty ladder, segment toggle, and the corrected
  compare box. `tsc`/`vite build`/`vitest` clean (same baseline).
  **Live-verified with a real browser screenshot**: real
  `dp_observed: {count: 12, min: 14.75, max: 84.96}` matched a direct DB
  query exactly; entering qty 100 / buy 1.00 / sell 1.05 showed
  Brokerage 19.48 on both legs, DP 0.00 (buy) / 14.75 (sell), STT
  genuinely dynamic (0.27 vs 0.28) — directly matching the owner's own
  "20 20 ... Dp charges 14 ... STT dynamic" framing; the split compare
  on the owner's own 72.65/72.92 example showed extra cost of splitting
  37.73, matching `19.48 × 1.18 + 14.75` exactly; zero console errors.
  **Three execution-planning ladders added same day** (owner — "price for
  buy order for 250,500,750,1000 and Price for Sell order 250,500,750
  amount 25k,50k,75k,1L,2L3 Charges based on quantity and amount no of
  times then will plan for how to execute"): pure frontend, no backend
  change — added to the same panel, all from the already-fetched rate
  model. **Charges by quantity** (buy/sell charge at 250/500/750/1000).
  **Charges by amount** (₹25k/50k/75k/1L/2L/3L, qty = `floor(amount ÷
  price)` per side). **No. of times** (splitting the form's own qty into
  1–5 equal orders, total charge + extra vs. one order — a direct view of
  the `per_order_fee × 1.18 + dp_charge` per-extra-order cost found the
  turn before). Kept distinct from the existing two-leg "Compare" box
  (each piece can carry its own price there; this one is equal-split at
  one price). `tsc`/`vite build`/`vitest` clean (same baseline).
  **Live-verified**: qty 1000 / buy 72.00 / sell 72.80 — quantity
  ladder's 1000-row matched the breakdown table's own totals exactly
  (234.21/240.89); amount ladder's ₹1L row resolved buy qty 1388 / sell
  qty 1373 correctly; times-ladder stepped 240.89 → 278.62 → 316.35 →
  354.09 → 391.82, a constant +37.73/order; zero console errors.
  **Real bug found and fixed same day** (owner — "when we look fyers
  1000 qt 50 buy sell 51 they showing charges 159 around only",
  pointing at Fyers' own public calculator as a reference). Fetched
  Fyers' own real rate card and checked this account's real DB rows
  directly: `derive_charge_rate_model`'s `total_turnover` (the STT/
  transaction/SEBI rate denominator) was summed from the Charges
  Report's own `turnover` column — flat `0` on several real trading
  days with genuinely nonzero brokerage/STT that same day — a ~2.86x
  understated denominator that inflated `stt_rate_pct` to 0.268% (real
  published rate 0.1%, a ~2.7x overstatement). Fixed by summing
  `FyersTrade.trade_value` instead (the same reliable source
  `buy_turnover` already used); identical fix in
  `reports._observed_charge_rate`, used by every open/closed-position
  exit-charge estimate. 1 new pure test + 1 existing DB test's own wrong
  expected value corrected; backend **909 non-DB pass** (was 908); ruff/
  black clean. No schema change. **Live-verified**: `stt_rate_pct` now
  0.0939%, `transaction_charges_rate_pct` now 0.00307% — both matching
  Fyers' published rates; the owner's own qty 1000/buy 50/sell 51
  example now computes to ≈₹166 (was ≈₹349 before the fix), within ~5%
  of the real Fyers calculator's own ₹159 for the same inputs.
  **Payoff ladder "rises" data + a running interest-delta column, 2026-11-06**
  (owner — "can u show break even chart rises data and MTF interest 0th
  day charges and MTF 10 charges not varient but MTF changes like
  change", disambiguated via `AskUserQuestion`). Two pure-frontend fixes,
  no backend change: (1) the Payoff Ladder table's bars alone read as
  nearly flat/invisible near the centre (net payoff genuinely is close to
  zero right around breakeven, so a bar scaled to the ladder's own
  extremes looks like a hairline there) — added explicit **vs breakeven**
  and **% move** columns per row, derived client-side from the row
  already flagged `is_breakeven`, so the rise reads as numbers, not just
  bar width. (2) confirmed the owner's "day 0 vs day 10 not variant"
  observation on the per-order Lot Interest Ladder (the "elaborate"
  drill-down under the Order P/L ladder) is correct, by design — daily
  interest is flat while a lot's own open qty is unchanged, stepping only
  on a partial closure — and added a **Δ vs prev day** column (owner's
  explicit pick) so that's visible as its own number (0.00 on a flat run)
  instead of left to eyeball across far-apart rows. `tsc -p`/`vite build`
  clean (zero Fyers-file errors); not live-screenshotted (no Playwright
  this session) — verified via a clean build and confirming the running
  `:5173` preview served the exact rebuilt bundle.
  **Day-wise breakeven-point ladder added same day** (owner — "horizant
  day breakeven point day wise line chart", read as: a table ladder
  (decision 11 bars charts outside one narrow exception), not a new chart
  library — showing how the breakeven price itself drifts upward day by
  day purely because more MTF interest accrues while entry value, qty
  and charges stay fixed). `InterestAccrualRow` gained `breakeven_price`;
  `interest_accrual_ladder` gained optional `qty`/`entry_charges`/
  `exit_charges` params (0 qty, the pre-existing default, keeps every
  other caller's rows at breakeven `0` — no behaviour change for them) —
  each day's breakeven = `(buy_val + entry_charges + that day's own
  cumulative interest + exit_charges) / qty`, the exact same formula
  `estimate_position_breakeven` uses for its one lump-sum figure, just
  evaluated at each day's own cumulative interest instead of the final
  total. `position_detail_report` now passes qty/entry/exit charges
  through. New `FyersInterestAccrualRow.breakeven_price` field. Tests: 2
  new pure (drifts strictly upward day over day, matches the formula
  exactly; stays `0` without qty) — backend **917 non-DB pass** (clean
  run without the live Upstox/Fyers env sourced into the test shell,
  which otherwise trips 2 unrelated pre-existing tests that expect no
  real credentials present); ruff/black clean. Frontend: the "MTF
  interest — day-by-day accrual" table gained a **breakeven price**
  column, the last (today's) row highlighted, and an "ltp above/below"
  tag per row. Regenerated `schema.ts` against the restarted API.
  **Live-verified** on the real open `NSE:IRCTC-EQ` position: the
  15-row ladder's own last-day breakeven (452.647819102756) matched the
  position's top-level `breakeven_price` exactly, climbing monotonically
  450.59 → 452.65 across the 15 days as interest accrued, LTP (456.95)
  correctly "above" every row so far. `tsc -p`/`vite build` clean; the
  running `:5173` preview confirmed serving the exact rebuilt bundle.
  **Standalone breakeven calculator — Price × Day grid, same day**
  (owner, pasting a worked spreadsheet example: buy 1000/qty 100/
  2x-3.4x-3.7x-5x leverage tiers with "U Pay"/"Fyer Pays"/16.49%/per-day
  interest, then a Price (rows, ₹1 steps) × Day (columns) grid with
  "BREAK EVEN" stepping diagonally across as interest accrues).
  Disambiguated via `AskUserQuestion`: a brand-new **standalone**
  calculator (no real position needed), in that exact **Price × Day
  matrix** shape, not the day-list format the real per-position ladder
  above already uses. Pure frontend, no backend change — new
  `BreakevenCalculator` component reusing `estimateFyersOrderCharge`
  (same observed rate model as "Buy / sell charges") for entry/exit
  charges and the identical breakeven formula `interest_accrual_ladder`
  already uses, computed client-side. Leverage preset buttons (2x/
  3.4x/3.7x/5x + custom) derive `funded_pct = (L-1)/L` directly from the
  owner's own "U Pay/Fyer Pays" framing (3.7x → 72.97%, matching Fyers'
  own published worked example already confirmed earlier this session);
  a flat simple-interest model at the owner's own entered rate (default
  16.49%), deliberately not the real slab-rate table (no real borrowed-
  balance history exists for a hypothetical trade). Grid: rows = price
  at a configurable step from buy price to a target/ceiling price,
  columns = day 0..N (capped 90), "BREAK EVEN" marked in the first day
  each row's breakeven price is reached — reproducing the owner's own
  diagonal mock exactly; a summary line also states the day the
  ceiling price is reached directly. Exit charges are approximated at
  the target price for every row (disclosed), same limitation the real
  payoff ladder already carries. Defaults reproduce the owner's own
  pasted example (1000/100/2x/1010/16.49%) as the first render, doubling
  as a live cross-check of their own numbers. `tsc -p`/`vite build`
  clean (zero errors in the file); `vitest` 39/40 (same baseline); the
  running `:5173` preview confirmed serving the exact rebuilt bundle.
  **Embedded on a real open position, same day** (owner — "WHEN I
  CLICK OPEN POSITION NEED Breakeven calculator — day wise"): extracted
  the grid math/table into shared `computeBreakevenGrid`/
  `BreakevenGridTable` (used by both the standalone calculator and this
  new view, no duplication), then added `PositionBreakevenGrid`,
  rendered inside the existing open-position "show ... details" toggle
  right after the Payoff Ladder — pre-filled from that real position's
  own qty/buy avg/buy val/funded %/rate/entry charges (the same fields
  the "Breakeven breakdown" table just above already uses), target
  price defaulting to the position's own current LTP, still editable.
  `key={symbol}` resets it to fresh defaults on a different position.
  Pure frontend, no backend change. `tsc -p`/`vite build` clean (zero
  errors in the file); `vitest` 39/40 (same baseline); the running
  `:5173` preview confirmed serving the exact rebuilt bundle.
  **Standalone calculator also auto-fills from real open positions,
  same day** (owner, quoting the panel's own intro text back — "THEASE
  VALUE NEED TO FILLE ON OPEN POSITIONS ITS DEFAULT SHOWING NOW": the
  standalone panel always defaulted to the hypothetical worked example
  even with real positions open). `BreakevenCalculator` now also calls
  `useFyersPositions({})` and, on first load, auto-fills qty/buy price/
  target price from the first real open position (a one-shot
  `useEffect`, not re-overwriting on every refetch); a new "load from
  open position" `<select>` lets the owner switch positions or pick
  "— manual entry —". Only the three real facts (qty, buy avg, LTP)
  are pulled — leverage/rate/step/days/DP charge stay the owner's own
  assumptions, same reasoning as the embedded grid above (Fyers exposes
  no real per-position borrowed amount). Pure frontend, no backend
  change. `tsc -p`/`vite build` clean (zero errors in the file);
  `vitest` 39/40 (same baseline); the running `:5173` preview confirmed
  serving the exact rebuilt bundle.
  **Explicit horizontal scroll for the Price × Day grid, same day**
  (owner — "GIVE A HORIZONTAL SCROLL FOR DAYS"): the grid's
  `<table className="w-full ...">` was letting the browser shrink every
  "Day N" column to fit the container instead of overflowing, so
  widening "days to show" just squeezed columns thinner rather than
  producing a scrollbar. Fixed in the shared `BreakevenGridTable` (used
  by both the standalone and embedded grids): `w-max min-w-full` +
  fixed `min-w`/`whitespace-nowrap` per day column so the table
  genuinely exceeds the container past a handful of columns and the
  wrapper's `overflow-x-auto` scrolls, with the sticky price column
  (now `z-10` + a right border) staying pinned while scrolling. Pure
  frontend, no backend change. `tsc -p`/`vite build` clean (zero errors
  in the file); `vitest` 39/40 (same baseline); the running `:5173`
  preview confirmed serving the exact rebuilt bundle.
  **Grid simplified — no price column, cell shows the price directly,
  same day** (owner — "DONT SHOW THE PRICE LEFT REPLACE THEIR IN
  BREAK EVEN TEXT TO PRICE"): the Price × Day matrix (one row per price
  level, a "BREAK EVEN" badge marking the day that reached it) is gone
  entirely — no price axis any more. One row, Day 0 across to the
  right, each cell holding the actual breakeven price for that day
  directly in place of the old "break even" label. `computeBreakevenGrid`
  dropped `buyPrice`/`step`/`priceRows`/`markerDayForRow`, now just
  returns `breakevenAt`/`ceiling`/`dayCols`/`dayReachesCeiling`;
  `BreakevenGridTable` renders one row of `breakevenAt(d)` values. The
  "price step" input disappeared from both the standalone and embedded
  grids (nothing left for it to control). The horizontal-scroll fix
  from moments earlier still applies unchanged. Pure frontend, no
  backend change. `tsc -p`/`vite build` clean (zero errors in the
  file); `vitest` 39/40 (same baseline); the running `:5173` preview
  confirmed serving the exact rebuilt bundle.
  **Default days widened to 50, same day** (owner — "NEED FOR NEXT 50
  DAYS"): `daysToShow` default `15` → `50` in both grids (still capped
  90, still editable). `tsc -p`/`vite build` clean; `vitest` 39/40
  (same baseline); the running `:5173` preview confirmed serving the
  exact rebuilt bundle.
- **Aggregate / Market Profile gap fixes** (2026-12-06, after the owner found "no hourly
  bars stored" for 25 Nov–4 Dec). (1) `BackfillService._plan` now fetches M1 from the
  most-lagging of the M1/M5/M15/H1 watermarks (INDEX/FUTURE only) — an M1-only run no
  longer leaves a permanent aggregate hole; the regular cycle self-heals within its
  lookback (`docs/02` §3). 3 new tests in `test_backfill.py` (the lagging-watermark one
  fails on the old code). (2) New catch-up command `python -m app.analysis.mp_backfill`
  for past Market Profile sessions the cycle (today-only) never built; the cycle and the
  command share `app.analysis.mp_sessions.build_and_store_session` (`docs/05` §10). 4 new
  pure tests (`test_mp_sessions.py`); backend 950 pass. A live `--days 30 --dry-run` found
  22 missing sessions (9 & 20 Nov everywhere, 16–20 Nov on the Jan futures) — **not yet
  written; the owner runs it without `--dry-run`.**

- **Frontend tooling fix** (2026-12-06, owner "go both"): Vite 6.0.3 → **6.4.6** (closes the dev-server
  `/@fs` file leak — verified 403) and `@types/node` 24.19.4 added. TS configs restructured the way
  Vite's templates do: `tsconfig.json` is now a solution file referencing `tsconfig.app.json`
  (src + tests + vitest.setup.ts, the old root options) and `tsconfig.node.json` (vite.config /
  vite.share / vite.guard) — the config errors that used to stop `tsc -b` before any real check
  are gone, and `npx tsc -p tsconfig.app.json` / `-p tsconfig.node.json` are now the real checks
  (no more temp copy). Vitest stays 2.1.8 (its types target its own Vite 5), so the `test` block
  is typed as `InlineConfig` and passed via `as UserConfig`. Node config type-checks clean;
  vitest 39/40 (old dashboard baseline); `vite build` clean. **`npm run build` still fails** — the
  type-check now reaches the ~451 pre-existing app type errors (mostly `noUncheckedIndexedAccess`,
  ~60 files). Use `npx vite build` until those are fixed.
Not done: live Upstox checkpoints A–G (need a real token); frontend
build/lint/test; **Phase S — S3/S4** (real Upstox WS adapter once `docs/11` §5
S-1..S-7 is confirmed + `protobuf` signed off; then deploy).

**Still do not begin a new area of work without an explicit owner instruction
naming it** — this discipline stays regardless of phase.

---

## 3. Locked decisions (do not silently revisit)

| # | Decision |
|---|----------|
| 1 | Market data provider: **Upstox API** first, behind a **provider abstraction** (`MarketDataProvider` + `AuthProvider`). Providers must be replaceable. |
| 2 | Asset scope: **NSE** — NIFTY, BANKNIFTY (INDEX); NIFTY/BANKNIFTY FUTURES; NIFTY/BANKNIFTY OPTIONS. Instrument-type abstraction (`INDEX / FUTURE / OPTION`); nothing instrument-specific in the engine. **Narrowed 2026-09-21 (owner):** read-only gold / USD-INR *reference* series are also permitted (untracked, never ingested/scored) — see §3b. |
| 3 | Cadence: **intraday periodic**, target 1–5 min cycle. **Streaming is in scope (lock lifted 2026-08-30, owner)** but strictly bounded: a WebSocket feed supplies **only the forming M1 bar + live OI**; the deterministic engine still runs on the periodic cycle; REST stays authoritative for history / backfill / disconnect gap-fill; the streamer is a **separate optional process**. |
| 3.1 | Streaming feed: **Upstox Market Data Feed v3 (WebSocket, protobuf)**, behind a `StreamingMarketDataProvider` seam. Runtime deps `protobuf` + `websockets` — **owner sign-off 2026-08-31**; `MarketDataFeed_pb2.py` generated & committed. `docs/11` §5.1 confirmed; `app/providers/upstox/feed.py` (`UpstoxMarketFeed`) built (S3). The machine PV gate stays scoped to the Phase-2 REST surface (PV-1..PV-8); the adapter carries its own `stream_enabled` guard. |
| 4 | User-facing analysis timeframes: **5m, 15m, 1h, 1D**. `M1` is an ingestion/aggregation source only. All intraday grids are **session-open-anchored**. |
| 5 | Market Profile: **TPO** and **Volume Profile**, modular, deterministic, configurable. 30-min TPO / 70% VA / NSE session are **defaults derived from parameters**, not hard-coded. |
| 6 | Golden Cross: default **50 / 200 SMA / Daily**, fully configurable; **primarily an INDEX analysis** — `NOT_APPLICABLE` on dated FUTURE/OPTION by default. |
| 7 | Users: **single-user / internal**. Global config + global tracked universe. No per-user resources in V1. Auth seam does not block multi-user later. |
| 8 | Deployment: **Docker Compose** — `db`, `backend`, `frontend` (+ optional `worker`). |
| 9 | Database: **standard PostgreSQL 16**. **No TimescaleDB.** Partition-ready schema, verified by a structural test. |
| 10 | Frontend: **React + TypeScript + Vite + Tailwind + TanStack Query**. |
| 11 | **No charts in V1** — *narrowed 2026-09-03 (owner):* one deliberately rough hand-drawn **inline SVG** on the astro day screen only (open-price line, timeframe dropdown H1/M15/M5, over the Moon-anchored dasha bands, `docs/13` §5.6.1). No charting library, no charts anywhere else. See §3b. |
| 12 | Architecture: **modular monolith**. No microservices, no Kafka, no Kubernetes, no ML infra. |
| 13 | The deterministic **analysis + scoring engine (`analytical_core`) is pure** — no FastAPI, no SQLAlchemy, no IO. It receives series + parameters; scoring receives `instrument_type` + `expected_analyses` **as data**. |
| 14 | Architecture must leave room for: backtesting, charts, alerts, more providers, more instruments, ML, AI explanations, mobile. Seams listed in `docs/02` §7 / `docs/10`. |
| 15 | **Analytical decision-support only.** No brokerage orders, no automated execution. **BUY/SELL output narrowed 2026-09-03 (owner):** still barred from the scoring engine, the analyses, and every other screen; *permitted only* in the OI-based option-strategy resource (`analytical_core.options.strategy` + `GET /instruments/{id}/option-strategies` + the `StrategyBook` panel), which returns illustrative structures with per-leg BUY/SELL + ratio and a mandatory "not advice / not an order" disclaimer. No order placement, ever. **Extended 2026-09-21 (owner):** the same exception now also covers the user-driven strategy builder (`analytical_core.options.builder` + `POST /instruments/{id}/option-strategies/payoff` + the `/instruments/:id/strategy-builder` screen) — the user enters their own legs; nothing is suggested or ordered. **Extended 2026-12-06 (owner) — paper trading:** the user enters simulated trades (`app/paper/`, `docs/18`); the app may auto-close a paper position only on the user's own stop / target / square-off rules, never opens one, and never sends anything to a broker. Live trading is future work needing its own authorisation. See §3b. |
| 16 | **Analysis applicability is per instrument type**, defined by the matrix in `docs/04` §4. `NOT_APPLICABLE` ≠ `INSUFFICIENT_DATA`. |
| 17 | **Analysis scope model** (`docs/12`): `PER_TIMEFRAME / SESSION / SNAPSHOT`. Invalid timeframe values are never used to represent session or snapshot analyses. |
| 18 | **Exactly one `analysis_run` per execution cycle**, covering INGEST + ANALYZE + SCORE, with per-phase and per-instrument status. |
| 19 | **Hot reads come from `current_*` projection tables.** Dashboard/detail never scan historical `analysis_results` / `signal_scores`. |
| 20 | **All timestamps are bar-open, tz-aware UTC**, everywhere. OI is explicitly aligned to bar-open (branch A) or a poll instant (branch B). |
| 21 | **Enums are defined once** in `analytical_core.enums` (`docs/12`); DB + API derive from it; a CI test enforces parity. |
| 22 | **No Upstox capability is assumed** until the matching item in `docs/11` is `CONFIRMED` or `ACCEPTED_FALLBACK`. Enforced mechanically: `docs/11-provider-validation.status.yaml` + the `provider-validation-gate` CI job + the Upstox adapter startup guard. `OPEN` blocking row ⇒ adapter refuses live calls and Phase 2 cannot start. |
| 23 | **Backtesting is future work, not built in V1** — *narrowed 2026-09-04 (owner):* one bounded study is permitted, the opening-range-breakout (ORB) backtest (`analytical_core.backtest.orb`, `GET /instruments/{id}/backtest/orb`, `/instruments/:id/backtest` screen). Pure, computed on read, not persisted, descriptive (no signal/label/BUY-SELL), no engine wiring. Not a general framework — a second pattern needs its own authorisation. `docs/16`, §3b. |

### 3b. Decision revisions (post Phase 0)

- **2026-09-21 — decision 2 (asset scope) narrowed for gold / USD-INR reference series (owner).** Decision 2 limits the system
  to NSE index/derivatives and had recorded that there is no commodity/forex source. It now also permits **read-only reference
  series** — gold in USD (LBMA) and INR (derived parity, Gold BeES ETF, MCX front-month) and USD/INR — loaded as untracked,
  inactive `INDEX`-type instruments (`python -m app.gold.loader`), shown on a **Gold** screen (`GET /gold/daily`) and usable as the
  Astro `underlying`. *Scope stays tight:* no ingestion by the worker, no analysis/scoring, no provider mapping, no signal, no
  BUY/SELL, no schema change; the derived INR series is disclosed everywhere as international parity, not the Indian price. This
  is **not** a general commodity/forex ingestion capability — a second asset class needs its own authorisation. `docs/07` §4.28,
  `docs/08`, `docs/13` §5.1a, `docs/DEVELOPMENT.md`.

- **2026-09-21 — option-strategy BUY/SELL exception extended to a user-driven
  strategy builder (owner).** "option strategy builder need to develop based LTP
  buying value when store also booked option also in the payoff … charges … 50
  flat for per trade, same strike booked again open mean new 50 … good pay off".
  Decision 15 / hard rule 7 now also permit `analytical_core.options.builder`
  (`build_payoff`), `POST /instruments/{id}/option-strategies/payoff` and the
  `/instruments/:id/strategy-builder` screen: the **user** enters BUY/SELL legs
  (entry price defaults to the live LTP), *books* legs (exit price), and reads back
  the payoff with **flat per-trade charges (default ₹50 — one per opening trade and
  one per closing trade; re-opening a booked strike is a new trade)**. *Scope stays
  tight:* pure & deterministic, stateless (the endpoint is a POST only because the
  leg list is a body — nothing is stored or ordered; the leg list persists in the
  browser's localStorage only), computed on read, every payload carries the
  disclaimer, table + CSS-bar ladder only (decision 11 — no chart). It suggests
  nothing: the engine never picks legs for the user. `docs/05` §11.7,
  `docs/07` §4.13, `docs/08`.

- **2026-09-04 — "No backtesting in V1" narrowed (owner).** Decision 23 now
  permits **one** bounded study: the **opening-range-breakout (ORB) backtest**
  (`analytical_core.backtest.orb.run_orb`; `GET
  /instruments/{index_id}/backtest/orb`; the `/instruments/:id/backtest` screen).
  Per day: high/low of a *range window* → first cross of an edge in a *breakout
  window* (LONG/SHORT, or immediate if already outside) → did price reach
  `k·range` (targets, default 0.5× / 1.0×) before the opposite edge (stop), by a
  configurable `measure_until`? Intrabar target+stop tie ⇒ stop-first. Aggregates
  breakout rate, per-target hit-rate, stop rate, minutes-to-target, weekday
  split, over M1/M15 index bars (2022→now). *Scope stays tight:* pure &
  deterministic, computed on read, not persisted, **no signal / label / BUY-SELL**,
  no engine or scoring wiring, no costs/sizing/equity-curve. Not a general
  backtest framework — a second pattern needs its own authorisation. `docs/16`,
  `docs/07` §4.15, `docs/08`.

- **2026-09-03 — "No BUY/SELL output" narrowed (owner).** Decisions 15 / hard
  rule 7 now permit **one** resource to emit trade structures: the OI-based
  **option-strategy suggestions** (`analytical_core.options.strategy` →
  `build_strategy_book`; `GET /instruments/{id}/option-strategies`; the
  `StrategyBook` panel on the option-chain and OI-pulse screens). It reads the
  chain's per-strike OI / ΔOI / LTP, classifies the positioning into one of six
  views (`RANGEBOUND / LEAN_* / TREND_* / VOL_EXPANSION`), and returns candidate
  structures — iron condor / fly, short & long strangle / straddle, 1:1
  verticals, 1×2 ratio spreads — with per-leg `BUY`/`SELL` + `lots`, strikes
  picked from the OI walls / ATM, approximate premium / max-P-L / breakevens,
  and per-structure caveats. **Every payload carries a mandatory disclaimer**
  ("illustrative … not investment advice, not a recommendation, not an order").
  *Scope stays tight:* pure & deterministic, computed on read, not persisted, no
  order placement; the scoring engine and every other surface stay
  analytical-labels-only. `docs/05` §11.5, `docs/07` §4.13, `docs/08`.
  **Extended 2026-09-08 (owner):** each suggestion now carries a lognormal
  **`pop`** (probability of profit at expiry, on the ATM IV), **`reward_risk`**
  (= max_profit / |max_loss|) and **`edge_score` = pop · reward_risk**; the book
  is ranked best-edge first (`ranked_by = EDGE`). Wing width is settable in
  **index points** (`?wing_points` / `options.strategy_wing_points`);
  `options.strategy_min_reward_risk` drops thin-payoff rows. Breakevens gain a
  band framing (`lower_breakeven` / `upper_breakeven` /
  `spot_inside_breakevens`). New **`CALENDAR`** family (`CALL_/PUT_CALENDAR` —
  sell near-expiry, buy the far expiry same strike) surfaced only on a range /
  lean read when a later expiry's chain is loaded (`?calendars`, default on).
  Still analytical-only, still disclaimed, still no order placement.

- **2026-09-03 — "No charts in V1" narrowed (owner).** Decision 11 now permits a
  single approximate **inline SVG** (no charting dependency) on the **astro day
  screen**: the session's **open-price line** (of the `H1` / `M15` / `M5` bars,
  whichever the panel's timeframe dropdown selects — 5m added 2026-09-11) over
  the Moon-anchored dasha mahadasha bands, an antardasha lane, a per-period
  approx % move, and a bottom **planet-places lane** (09:00 IST zodiac strip
  with each graha + the Lagna at its longitude) —
  `frontend/src/features/astro/AstroDay.tsx` `SessionDashaPlot`; `docs/13`
  §5.6.1, `docs/08`. *Why:* the dasha timeline only means something next to
  what price actually did during it, and against the day's graha placement.
  *Scope stays tight:* no library, no charts on dashboard / instrument detail /
  option / digest screens; those remain numeric/tabular. Revisit before adding
  any second chart.

- **2026-08-30 — "No streaming in V1" lifted (owner).** New scope (decision 3):
  a WebSocket feed supplies only the forming M1 bar + live OI; the deterministic
  engine still runs on the periodic cycle; REST stays authoritative for history,
  backfill, and disconnect gap-fill; the streamer is a separate optional process.
  *Why now:* live option-chain OI and a seconds-fresh forming minute.
  *Original exclusion rationale still holds for the engine:* it is a
  deterministic batch and needs no sub-minute data; the always-connected,
  stateful component is isolated in `app/ingestion/stream.py` and cannot affect
  a run's determinism.

### 3a. Phase 0 revision pass — what changed

Applied all CRITICAL/HIGH and correctness MEDIUM fixes from the consistency
review:
- **C1** analysis scope model (`PER_TIMEFRAME/SESSION/SNAPSHOT`) → `docs/03`,
  `docs/04`, `docs/05`, `docs/07`, `docs/12`.
- **C2** Upstox token lifecycle → `docs/11` PV-1, `docs/02` §3.2/§6.6.
- **C3** intraday OI availability → `docs/11` PV-4 (branch A/B), `docs/03`,
  `docs/05` §9.
- **C4** scoring input contract (`ScoringInput`, `aux` scalars,
  `expected_analyses` as data) → `docs/04` §3.3, `docs/06`.
- **H1** dated-contract Golden Cross → applicability matrix (`docs/04` §4),
  `docs/05` §7.
- **H2** one bar-open UTC timestamp convention + OI alignment → `docs/03` §2,
  `docs/05` §3/§9.
- **H3** NSE session + session-anchored M5/M15/H1 + M1 aggregation → `docs/05`
  §3, `docs/11` PV-2.
- **H4/H5** deterministic configurable Market Profile (period gen, IB count,
  partial policy, POC, VA one-sided expansion, shape classifier) → `docs/05`
  §10.
- **H6/H28** futures rollover + session-stable option universe (hysteresis) →
  `docs/04` §2.3.
- **H8** `current_*` hot-read projections → `docs/03` §5.5, `docs/07` §1.
- **H9/H10** deterministic missing-volume + RSI zero-variation → `docs/05`
  §4/§8.
- **H12** auth seam corrected (no phantom user-scoped tables) → `docs/02` §6.6,
  `docs/07` §2.
- **H13** one run per cycle + `run_phase_status` + `run_instrument_status` →
  `docs/03` §5.3.
- **H14** per-bar series vs per-run trail split → `docs/07` §4.4.
- **M5** single `contribution` formula; **M6** zero-usable-factors rule;
  **M7** deterministic OI change + epsilons; **M16** ingestion repair pass;
  **M17** `oi_snapshots` / `market_profile_sessions` defined; **M18** provider on
  watermarks; **M19** provenance columns (`params_id`, `params_hash`);
  **M20** enum contract (`docs/12`); **M21** e2e worker-cycle test;
  **M22** partition-readiness test; **M23** no-trade interval handling;
  **M24** throughput budget + recompute guard; **M25** market-profile response
  shape; **M26** label clamp semantics; **M27** calendar `segment`.
- New docs: `docs/11-PROVIDER-VALIDATION.md`, `docs/12-ENUM-CONTRACT.md`.

---

## 4. Stack: decided vs. proposed

**Decided:** Python 3.12+, FastAPI, PostgreSQL 16, SQLAlchemy + Alembic, React,
TypeScript, Vite, Tailwind, TanStack Query, Docker Compose.

**Proposed (locked at the Phase noted in `docs/02` §8):** `uv`, structlog,
APScheduler, httpx, numpy (pinned), pytest + hypothesis, Vitest + RTL + MSW,
react-router, openapi-typescript, ruff + black.

Flag any change to a *decided* item to the owner first.

---

## 5. Planned repo layout

```
Analytical/
  .claude/CLAUDE.md
  docs/                       # 01..12 — source of truth
  backend/
    analytical_core/          # pure: enums.py, series.py, indicators/, market_profile/,
                              #       scoring/, versioning.py, params.py  — NO FastAPI/DB/IO
    app/
      providers/              # base.py (MarketDataProvider, AuthProvider), upstox/, registry.py
      instruments/            # registry, selection.py (rollover + session-stable universe)
      ingestion/              # normalise, aggregation.py (M1->grid), watermarks, repair pass
      analysis/               # orchestration -> analysis_results (+ recompute guard)
      scoring/                # orchestration -> signal_scores / score_factors
      worker/                 # one run per cycle; phases; single-flight
      db/                     # models, repositories, projections/ (current_*)
      api/                    # routers, schemas/
    tests/
    pyproject.toml
  frontend/                   # src/, tests/, package.json
  deploy/                     # docker-compose.yml, backend.Dockerfile, frontend.Dockerfile
  README.md
  .gitignore
```

`analytical_core` imports nothing from `app/`. `app/` depends on
`analytical_core`, never the reverse.

---

## 6. Conventions

**Python** — 3.12+; separate `analytical_core` / `app` packages; full type
hints, `mypy`/`pyright` clean; `ruff` + `black`; **all timestamps stored and
computed as bar-open UTC** (IST only for session math + display); prices
`Decimal` at boundaries, `float64` inside the engine with explicit rounding.

**TypeScript** — `strict: true`; API types generated from OpenAPI; server state
in TanStack Query.

**Commits** — Conventional Commits; one logical change per commit.

**Tests** — every analysis ships golden + property + provenance tests before it
is "done" (`docs/09` §6). The e2e worker-cycle test is a Phase 6 exit gate.

---

## 7. Hard rules

1. **No silent architectural decisions.** If the spec doesn't cover it, write it
   into `docs/` first.
2. **No dependency installs / migrations without owner sign-off** during Phase
   0–1.
3. `analytical_core` must not import FastAPI, SQLAlchemy, httpx, or any IO
   library. Scoring gets `instrument_type` / `expected_analyses` as data, never
   an `Instrument`.
4. Provider-specific code stays behind the provider protocols. No `upstox`
   imports outside `app/providers/upstox/`.
5. **No Upstox API capability is coded until the matching `docs/11` item is
   `CONFIRMED` or `ACCEPTED_FALLBACK`** in
   `docs/11-provider-validation.status.yaml`. While any `blocks_phase_2` row is
   `OPEN`, `app/providers/upstox/` holds only the stub allow-list
   (`__init__.py`, `stub.py`, `capabilities.py`, `gate.py`) and the adapter's
   startup guard raises `ProviderValidationGateError` on any live call. The
   `provider-validation-gate` CI job enforces this on every PR.
6. Enums come from `analytical_core.enums` (`docs/12`); DB and API must match —
   enforced by `test_enum_contract`.
7. **Analytical labels only** — with the single 2026-09-03 exception: the
   OI-based option-strategy resource (`analytical_core.options.strategy`) may
   emit option structures with per-leg BUY/SELL + ratio, always behind the
   disclaimer — and, since 2026-09-21, the user-driven strategy builder
   (`analytical_core.options.builder`) may echo the user's own BUY/SELL legs in a
   payoff, same disclaimer. Nowhere else — the scoring engine, analyses, board, digests and
   every other surface never emit or render BUY/SELL/execution instructions, and
   nothing ever places an order.
8. Every analysis result and score carries provenance (`algo_version`,
   `params_id`, `params_hash`).
9. Keep the schema partition-ready (`docs/03` §2); the structural test must
   pass.
10. Read endpoints serve from `current_*` projections; only history endpoints
    touch `analysis_results` / `signal_scores`.
11. No bar is ever fabricated or carried forward for a no-trade interval.
12. Update the relevant `docs/` file in the same change that alters behaviour.

---

## 8. Document index

| File | Purpose |
|------|---------|
| `docs/01-PRODUCT.md` | Problem, users, V1 scope, non-goals, decision-support framing, success criteria |
| `docs/02-ARCHITECTURE.md` | Modules, dependency rule, run model, projections, token lifecycle, throughput budget, seams |
| `docs/03-DATABASE.md` | PostgreSQL schema, scope model, run model, `current_*`, FKs, provenance, retention, partition-readiness |
| `docs/04-DATA-MODEL.md` | Instrument abstraction, universe policy, applicability matrix, core + scoring types |
| `docs/05-ANALYSIS-ENGINE.md` | Session/timeframe model, every analysis (deterministic, configurable), Market Profile, provenance |
| `docs/06-SCORING-ENGINE.md` | `ScoringInput`, sub-scores, `weighted_v1`, labels + clamp, explainability, non-execution |
| `docs/07-API-SPEC.md` | REST resources, scope in payloads, projections, series-vs-runs split, errors |
| `docs/08-FRONTEND-SPEC.md` | Views, panels, applicability states, no charts, no execution language |
| `docs/09-TESTING.md` | Golden/property/provenance/session/enum/e2e tests, CI, per-analysis DoD |
| `docs/10-ROADMAP.md` | Phased plan; Phase 1.5 provider-validation gate; reserved seams |
| `docs/11-PROVIDER-VALIDATION.md` | Upstox capabilities that must be confirmed before Phase 2 (PV-1..PV-8); narrative + mechanical-enforcement description |
| `docs/11-provider-validation.status.yaml` | **Machine-readable source of truth** for the provider-validation gate (status/evidence/fallback/branch per PV item) |
| `docs/12-ENUM-CONTRACT.md` | Authoritative enum list + DB/API synchronisation + change procedure |
| `docs/13-ASTRO-CROSSCHECK.md` | Optional side module: sidereal (Lahiri) planetary positions + Parashari Shadbala → `astro_positions` / `astro_shadbala`, joined to market data by date. Not part of V1 output. |
| `docs/15-INDEX-CONSTITUENTS.md` | Side module (owner-authorised 2026-09-03): seeded `index_weights` + pure `analytical_core.indices` — index constituents **ordered by weight** with cumulative weight, sector rollup, concentration, day contribution, breadth, beta/correlation. Quote-on-read; not persisted; not tracked instruments. `GET /instruments/{id}/constituents`, `ConstituentsPanel` on the INDEX detail screen, `analytical-index-weights` CLI. Descriptive — no signal. **Extended 2026-09-08:** `GET /instruments/{id}/constituents/levels?n=` — for the top-N members by weight, prev-day CPR/pivots + 52w range + RSI(D1/H1) + Bollinger(D1) + MA-trend (EMA20/50, 50/200 cross) + a plain-language hint, all **fetched live per name on read** (D1 + M1→H1; ~2 provider calls/name); pure indicators, INDEX only, not persisted/scored. `ConstituentsPanel` Top-10 strip gets a "+ levels & indicators" toggle. |
| `docs/16-BACKTESTING.md` | Bounded first backtest (owner-authorised 2026-09-04, narrows decision 23): the **opening-range-breakout (ORB)** study — pure `analytical_core.backtest.orb`, `GET /instruments/{id}/backtest/orb`, `/instruments/:id/backtest` screen. Configurable range / breakout windows + `measure_until` + target multiples over M1/M15 index bars; per-target hit-rates, stop rate, weekday split. Computed on read, not persisted, descriptive — no signal/label/BUY-SELL. Not a general framework. |
| `docs/14-MARKET-PROFILE-EVENTS.md` | Phase 4 event layer extending `docs/05` §10: pure `analytical_core.market_profile.events` — FACTS→EVENTS→CLASSIFICATION with lifecycle, strength, no look-ahead. MVP event set (`MP-nnn`). Owner-authorised 2026-08-31; slices 1/3/4 done (engine + cycle wiring + `market_profile_sessions.events` blob + API + panel); slice-2 catalogue completeness / VOLUME basis / composites / FUT-as-profile-of-record are future work. |
| `docs/17-FYERS-CHARGES.md` | Owner-authorised 2026-10-24: a new, isolated module, `app/fyers/` — the owner's own Fyers trading account, read-only, strictly scoped to **charges + MTF interest reporting** (no orders, no P&L, no signals). Not a `MarketDataProvider`; own daily OAuth (06:30 IST expiry), own tables (`fyers_trades`/`fyers_charges`/`fyers_ledger_entries`, migration `0009`), own CLI (`analytical-fyers`). `GET /fyers/charges`, `/fyers/mtf-interest`, `/fyers/charges/by-symbol` (estimated), `/fyers` screen. |
| `docs/18-PAPER-TRADING.md` | Owner-authorised 2026-12-06: simulated trading — user-entered trades only, owner-set pre-trade rules, Fyers-style charges, auto-close on the user's own stop / target / square-off. No broker orders; live trading is future work. Pure core `app/paper/`, tables (migration `0013`, applied 2026-12-06), API, worker auto-close and `/paper` screen built; live-session check pending. |
