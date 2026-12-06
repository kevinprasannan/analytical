# 08 — Frontend Specification

## 1. Stack

- **React + TypeScript** (`strict: true`), **Vite**, **Tailwind CSS**,
  **TanStack Query** for all server state, **react-router** (proposed).
- API client + types **generated from OpenAPI** (`openapi-typescript` + a thin
  typed fetch wrapper). Enum values come from the generated schema; runtime
  schema-driven UI uses `GET /meta/enums`. Hand-written API types are not
  allowed.
- No component-library dependency assumed in V1 (small hand-built primitives).

## 2. Hard constraints

- **No charts** — one exception (owner, 2026-09-03): a single deliberately rough
  hand-drawn **inline SVG** on the **astro day screen** (`SessionDashaPlot` — the
  H1 hourly open-price line over the Moon-anchored dasha bands, `docs/13` §5.6.1).
  No charting library; every other screen stays numbers-and-tables only, no
  sparklines. `frontend/src/charts/` is still reserved and empty.
- **No execution language** — one bounded exception (owner, 2026-09-03): the
  `StrategyBook` panel on the option-chain and OI-pulse screens renders per-leg
  BUY/SELL for OI-based option structures (`docs/07` §4.13), always under the
  mandatory "not advice / not an order" disclaimer. Extended 2026-09-21 (owner) to
  the `/instruments/:id/strategy-builder` screen, where the *user* enters their own
  BUY/SELL legs and reads back the payoff — same disclaimer, nothing is ordered.
  Nowhere else: score labels
  stay analytical (`STRONG_BEARISH … STRONG_BULLISH`, with the numeric composite
  and confidence), and no screen shows entry/exit/target/stop or places orders.
- **No client-side computation of indicators or scores.** Display only. If a
  value is not in the API, it is not shown.

## 3. Routes

| Route | View |
|---|---|
| `/` → `/dashboard` | Watchlist — sortable table of tracked instruments, composite score + effective label + confidence for the selected timeframe (from `/scores`, i.e. the current projection). |
| `/instruments/:id` | Instrument Detail — per-analysis numeric panels + score breakdown + explanation for a chosen timeframe. For an `INDEX`, also `ConstituentsPanel` (`docs/15`, `/instruments/:id/constituents`): the constituents **ordered by weight** with running cumulative weight, a summary strip (index change %, top-5/10 weight, HHI, and — when per-name quotes resolve — advances/declines, weighted advance-decline, "move carried by top 5"), a sector-weight table, a **Top 10 by weight** strip (all weight columns — the "what carries the index" hint) with a **`+ levels & indicators`** toggle that fires `/constituents/levels` (`docs/07` §4.20, live per-name provider fetch, ~seconds, cached 5 min) and appends per-stock columns — last · P · vs P · R1/S1 · 52w % · RSI d/h · %B · 50/200 (`50›200`/`50‹200`, `●` on a recent cross) · a plain-language read — and the full constituent table `# · symbol · sector · weight % · cum % · chg % · contrib pts · contrib % · rank` with a **frozen header row** (sticky within a `max-h` scroll box) and a **beta / corr** toggle (adds two columns, asks the API for `include_beta`). Weights are seeded reference data. Table only; descriptive — no signal, no BUY/SELL. |
| `/instruments/:id/series` | Per-bar finalized series tables (one row per final bar) for each analysis. |
| `/instruments/:id/runs` | Per-run audit trail (intraday recompute log) for this instrument. |
| `/instruments/:id/option-chain` | Option chain for one expiry (INDEX only): expiry selector + summary (spot, ATM, PCR, max-pain, total CE/PE OI) + a strike ladder (CALLS \| STRIKE \| PUTS) of ΔOI · OI · θ · Δ · IV% · O/H/L · LTP. IV/greeks/PCR/max-pain computed on read (`/instruments/:underlying_id/option-chain`, `docs/07` §4.4). **ATM-centred & auto-adjusting:** the chain re-polls every 30 s in session; a **`±8 / ±12 / ±20 / all`** near-money window keeps `2k+1` strikes centred on the ATM (sliding the band if ATM is near an edge), a **`follow ATM`** toggle re-centres the table on the ATM row whenever spot crosses a strike (scrolls the table box only, not the page), and a **pinned ATM strip** (sticky) shows ATM strike · spot · CE/PE LTP + ΔOI · PCR · max-pain so the money row stays on screen. Sticky table header; ATM row ring-highlighted, ±1 rows tinted. Below the ladder, the **`StrategyBook`** panel (see the OI-pulse row). **Expiry selector narrowed 2026-09-28** (owner: "old expiry data no need to show") — the dropdown lists only the still-tracked expiries from the API's `expiries[]` (`docs/07` §4.4); nothing changed on the frontend itself, it simply trusts the now-narrower list the backend sends. Table only. |
| `/instruments/:id/daily-digest` | **Daily digest** (`/instruments/:id/daily-digest`, `docs/07` §4.12) — one row per trading day: date · day · O/H/L/C · change % · gap % · range % · PDH · PDL · a range-type chip (inside / PDH break / PDL break / outside, plus `c>PDH` / `c<PDL`) · **c-loc** (close position in the range) · **day type** (classified from the D1 candle for every day; the TPO day-type shown alongside when it differs) · the day's TPO profile (shape / POC / close-vs-value) where one exists. Filter bar (from / to date, sort, page size, **gap % ≥/≤ and close % ≥/≤** — owner-authorised 2026-09-15, e.g. a **"gap-up fade preset"** button sets gap ≥ 0.5 / close ≤ −0.5 in one click for "gapped up then faded to close down" days; a `clear` link when any is set), a summary strip (PDH/PDL break counts + %, inside/outside days, mean range/gap/**close change** %, days-with-TPO-profile) with a D1-day-type distribution and a **`filtered: gap […] · close […]`** badge when the gap/close filter is active, paged — `total` / the summary counts reflect only the matching days. INDEX / FUTURE (options are chain-only). Table only; descriptive, no execution language. |
| `/instruments/:id/oi-pulse` | **OI pulse** — trending open interest for one expiry (INDEX only, `/instruments/:underlying_id/oi-pulse`, `docs/07` §4.11). Panels: **Pulse** (spot, PCR open→now, max-pain open→now + shift, OI support/resistance strike, total & net-session ΔOI per side, a `bias` chip); **strike ladder** (CALLS \| STRIKE \| PUTS of OI · Δsession · Δ15m · buildup, support/resistance rows tinted, `S`/`R` marks); **session trace** (5-min time-series, newest first: spot · calls ΔOI + (Δ) · puts ΔOI + (Δ) · diff ΔOI · diff % · dir-of-change · PCR · COI PCR · VOL PCR · sentiment). `buildup`/`bias`/`sentiment` are positioning labels; table only, no charts. Auto-refreshes each minute. **`StrategyBook`** panel (shared with the option-chain screen, `/instruments/:underlying_id/option-strategies`, `docs/07` §4.13): a disclaimer banner, the classified positioning **view** (Rangebound / Leaning / Trending / Vol-expansion + confidence + evidence + walls/max-pain/PCR/net-ΔOI), then per structure a card — name, family/risk(defined·undefined)/net(credit·debit)/bias chips, a legs table (**BUY/SELL** · ×lots · CE/PE · strike · LTP · OI · ΔOI · role), and approx max-profit / max-loss / breakevens + rationale + caveats. Together with the user-driven **strategy builder** screen (`/instruments/:id/strategy-builder`, below) this is the **only** place in the UI that shows BUY/SELL — owner-authorised, always disclaimed. |
| `/instruments/:id/oi-movers` | **Big OI movers** — options only (INDEX detail link, `/instruments/:underlying_id/oi-movers`, `docs/07` §4.22). A context strip (spot · expiry · PCR · max-pain · support/resistance strike · net CE/PE ΔOI · which side drew the fresh OI) then **two stacked panels — `OI added` and `OI reduced`** — the near-expiry strikes with the biggest session ΔOI increase / decrease. **CE and PE render as separate boxes side by side within each panel** (owner-authorised 2026-09-17 — "CE PE sepearte box", `CePeBoxes`) rather than one mixed table sorted by magnitude — the redundant `type` column dropped in favour of a `Calls (CE)` / `Puts (PE)` box heading, the 🔥 crowded flag moved onto the strike cell. The two Added/Reduced panels stack full-width (not side-by-side) specifically so each CE/PE box gets a full half-page width — the row is wide (8 columns), and quartering it looked cramped in an early pass. Each row: strike + moneyness · OI · **Δ session** · Δ% · **Δ recent** · LTP · **LTP Δ%** (premium change vs today's open, with the last-band change shown small when it diverges) · a **buildup** chip (the *session* read — an `OI added` row is always a *buildup*, a `reduced` row a *unwinding / covering*; colour-coded) with a small **`now:`** tag when the last band's read diverges (the day's build accelerating or reversing). A **`1 / 3 / 5 / 10 / 15 m` recent-band toggle** (`1m` added 2026-09-17, owner: "ONE MORE FILTER 1MIN") sets the Δ-recent window; **moneyness chips** (deep ITM / ITM / ATM / OTM / deep OTM) filter the strikes. Click the `Δ session` / `Δ recent` header to re-rank a list, or a **strike** to jump straight to its trace. A **`Movers` / `LTP trace` tab switcher** (owner-authorised 2026-09-17 — "another tab with time ltp and nifty ltp") sits next to the recent-band toggle; the **`LTP trace`** tab (`docs/07` §4.22) shows a strike/option-type picker (defaults to today's top OI add) and a newest-first table — time (IST) · that strike's own **OI** · **OI Δ (prev)** (change vs. the row right above it, tick to tick — frontend-only, derived from adjacent rows already in the response, added same day, owner — "PREVIOUS ROW - CURRENT ONE COLUMN ADDITONAL NEED") · **OI Δ (session)** (cumulative change vs. the trace's own first tick, ≈ today's session open; server-computed `oi_change` field, added same day, owner — "aDD oi CHANGE ALSO") · that strike's LTP · the underlying's LTP at the same tick (OI column added same day, owner — "Strike LTP trace WITH oi NEEDED"), each price/OI/Δ cell colour-coded vs. the previous row. **`group` bucketing** (added 2026-09-17, owner — "i NEED FILTRATION IN ltp TRACE IF LTP LOW HIGH BAND LIKE IF 5 MIN MULTIPLE PRICE MEANS"): a `1 / 3 / 5 / 10 / 15 m` toggle (same values as the Movers tab's recent-band, `bucketTrace` in `OiMovers.tsx`, frontend-only — the raw 1-min series already has everything needed) groups consecutive 1-min ticks into N-min, session-open-anchored windows; each window's time column becomes a range (`15:35–15:39`) and its LTP columns become a **low–high band** (`99.00–104.70`) whenever that window actually saw more than one price, a plain single value when it didn't — OI / OI Δ columns read the window's *last* tick (a running value, not something to band). The up/down colour on a grouped row compares each window's **last** tick to the previous window's last tick (not high-to-high), so colouring stays meaningful once ranges are involved. **Price-difference columns** (added 2026-09-17, owner — "CAN U ADD PRICE DIFFERNCE IN ltp TRACE"): **LTP Δ** and **`<underlying>` Δ** sit right after their respective LTP columns — the plain signed price change (row's own close vs. the previous row's close, `sPrice`) next to each low–high band, so the reader isn't left inferring the delta from the band and the colour alone. A third **`OI ladder`** tab (`docs/07` §4.22, owner: "one more display option in LTP Trace [/] oi movers", confirmed via follow-up as a CE/PE-mirrored ladder) shows a classic **Calls (CE) OI Δ | strike | Puts (PE) OI Δ** table across `marks` recent time columns (`step`/`columns` controls, default **6 columns 3 min apart** — widened from the initial 3×1m same day, owner: "default 3 min and 6 columns and add another strike above and below") — calls read left→right (oldest → newest, toward the strike column), puts right→left (mirrored, newest closest to the strike column), each cell the OI **change since the column beside it** (not a running total), ATM row highlighted, strikes windowed to **±10** of ATM by default (widened 6→7→10 across two same-day requests). **Per-column max-|Δ| elevation** (added same day, owner — "each maximum no oI change back ground color elevate"): the single biggest `|OI Δ|` on each side in each time column gets an elevated background (on top of the usual green/rose text) so the standout mover per column reads at a glance; a `0` delta is never elevated. **Hover-for-price, per cell** (added same day, owner — "mouse hover can we show price" then "tool tip is a good idea if possible add option price also and tool tip not working showing symbol '?'"): the first pass used a native `title` on the header (`cursor-help`), which the owner reported showed only the `?` help-cursor icon with no visible tooltip text; replaced with a real always-rendering CSS tooltip on every OI-Δ cell — hovering shows that strike/side's own OI (+ change), its own **LTP** (server-added same day), and the underlying's LTP, all at that exact time mark. Anchored to the cell's own edge (not centred) and flipped to open upward only for the table's last row, both to avoid the tooltip clipping against the table's horizontal-scroll container edges. **`columns` widened to `3/4/5/6/10/15/20/25`** (was capped at 6, owner — "Big OI movers — SENSEX options only column scroll view 25 columns check", 2026-09-24): 25 columns at a `15m` step spans the whole 375-minute NSE session in one ladder; the table's pre-existing `overflow-x-auto` wrapper handles the wider layout without any other change, verified on real SENSEX by scrolling through the Calls start / strike-and-ATM middle / Puts end. **`step` widened to `30`/`60` (shown as `1h`) same day** (owner — "step 1m 3m 5m 10m 15m need to ad 30 min and 1 hr") — the ladder's own step sizes only; the Movers tab's identically-valued recent-band toggle above was deliberately left untouched since the request named "step" specifically, not that control. **`from`/`to` time window** (added 2026-09-29, owner — "need to set from and to time because track old today"): two `<input type="time">` fields next to `step`/`columns`; filling both replaces the default "recent columns ending now" view with columns spaced `step` apart across that explicit HH:MM (IST) window of today's session — the `columns` buttons dim and become disabled (with an "ignored — using from/to" note) since the column count is then derived from the range instead, and a `clear` button returns to the default. A range doesn't poll — the 45 s in-session refetch only applies to the default "now-anchored" mode, since a fixed past window has nothing new to fetch. Auto-refreshes ~45 s in session (default mode only). Positioning labels only — table only, no BUY/SELL. |
| `/instruments/:id/premium-decay` | **Premium decay** — options only (INDEX detail link, `/instruments/:underlying_id/premium-decay`, `docs/07` §4.23). A context strip (spot · expiry (+selector) · days-to-expiry · a **fast decay zone** badge when `dte ≤ 5` · ATM call/put/straddle θ per lot · session elapsed) then a single **CALLS \| STRIKE \| PUTS** ladder (mirrored columns, ATM row highlighted): **LTP** (+ IV%) · **θ/lot** (₹/day for one lot, + %/day of premium) · **expected → actual** (the theta-implied move since today's open vs. what the premium actually did) · a **state** chip — `as expected` / `decaying faster` / `offset by move` / `—`. Auto-refreshes ~45 s in session. Descriptive decay-vs-move read only — table only, no BUY/SELL. |
| `/instruments/:id/strategy-builder` | **Strategy builder** — INDEX detail link (owner-authorised 2026-09-21, `docs/05` §11.7, `docs/07` §4.13; the same bounded BUY/SELL exception as `StrategyBook`, always under a "not advice · not an order" badge + the server `disclaimer`). A hand-built position's payoff. Top: an expiry selector (open legs), a **charge per trade ₹** input (default 50) and a lot-size override (placeholder = the contract's). An add-leg strip — **BUY/SELL** · **CE/PE** · strike (the chain's strikes, ATM default) · lots · entry price (empty ⇒ the live LTP, which is **frozen into the row** when the leg is added; the placeholder shows the current LTP) · **+ add leg**. The **legs ledger** (one row per trade): `#` · `OPEN`/`BOOKED` chip · side · type · strike · lots (×qty) · **entry** (editable) · LTP now · **exit** · **P&L ₹** (live for an open leg, `realized` for a booked one) · charges (₹50 per opening trade, ₹100 for a booked row = open + close) · actions — **book** (inline exit-price box pre-filled with the LTP, plus — when the row holds more than one lot — a **lots to exit** box; Enter/confirm records the closing trade. Exiting fewer lots than the row holds **splits** it: the exited lots become a `BOOKED` row and the rest stays `OPEN` at the same entry with **no second opening charge**, since it came out of the same opening order) → the row turns `BOOKED`, then **re-open** (adds a *new* OPEN row on the same strike at the current LTP — a new opening trade, a new charge) / **undo book** / ✕. Below the disclaimer: **Position P&L** (net now after charges · if closed now incl. the exit charges · realized · unrealized · charges paid as `N opening + M closing × ₹50` · open-leg premium credit/debit) and **At expiry** (max profit / max loss — `unbounded` when so — breakevens, probability of profit, spot, lot size, the server caveats), then the **payoff ladder** — NIFTY-at-expiry (highest first) · vs spot % · net P&L ₹ (colour-coded, **net of every charge paid, booked P&L included**) · a diverging CSS bar (loss ◂ ▸ profit, scaled to the largest |P&L|; **no chart library**, decision 11) · chips for the spot row (amber), each strike, and each breakeven (own row, sky). When every leg is booked it shows the fixed net P&L instead of a ladder. The payoff re-fetches (POST, stateless) on every edit and every 30 s in session; the working legs, expiry, charge and lot override auto-save **in this browser's localStorage only** (`strategy-builder:v1:<id>`) — no server storage.  A **Compare a swap** panel (owner-authorised 2026-09-22 — "can we build alert if we adjust or replace this pe it will be taken small risk ... break even upper side will be 40 point sonly like", `SwapCompare.tsx`) sits below Legs: pick one **open** leg to replace and a candidate strike/side/type (defaulting to the same side/type as the leg, lots unchanged) from the loaded chain, with an editable close-price for the old leg and entry-price for the new one (both default to the live LTP). It runs the **same stateless payoff endpoint a second time** with that one leg booked out and the candidate opened in its place — no new endpoint, no suggestion, the owner picks the candidate — and shows **current vs after-swap** side by side: net-if-closed-now, max profit/loss, **room to breakeven** (points from spot to the nearest breakeven each side — up/down), and the charges the swap itself costs (1 closing + 1 opening trade). An **Apply this swap to my position** button turns the preview into the real thing (books the old leg, opens the new one, in the Legs table above) — nothing is written until that click. Read-only until applied; illustrative, no advice. A **Saved strategies** panel above *Legs* (`SavedStrategies.tsx`, owner request 2026-09-21 — "save option with name, delete and modify") keeps a named library per underlying (`strategy-builder:lib:v1:<id>`): a name box + **save as new** (an existing name asks before overwriting), **update "<name>"** (enabled only when the legs on screen differ from the saved copy; an `● unsaved changes` marker shows next to `editing <name>`), **new blank**, and a table of saved strategies (name · `N open · M booked` · expiry · saved time) with **load/reload**, **rename** and **delete** (confirmed); loading over unsaved legs asks first, deleting the strategy being edited leaves its legs on screen as an unsaved draft. **export** downloads the library as JSON and **import** merges a file back in (legs validated, name clashes get an ` (imported)` suffix, a bad file is rejected with a message) — the way to back up or move strategies, since browser storage is per browser *and per address* (`127.0.0.1` and `192.168.x.x` do not share it). All figures come from the API; the screen only formats. |
| `/instruments/:id/smart-view` | **Smart View** — INDEX detail link, next to `strategy builder` (owner-authorised 2026-09-23 — "instrument view need to develop a like smart view in that smart view i am planning to add my requirements need to be a link next strategy builder"). Started deliberately empty (a header + one placeholder panel); a per-instrument scaffold the owner fills in over time, one named piece at a time, the same "no new area of work without an explicit instruction naming it" discipline (`.claude/CLAUDE.md` §2) applied to a single screen rather than the whole app — a panel is added here only when the owner names it, reusing existing hooks/components before any new backend work. **First panel added 2026-09-24** (owner — "Key levels — last 2 sessions need to be in smart view not instrument"): `KeyLevelsPanel` (`docs/05` §10.12, incl. its price ladder) moved here from instrument-detail, no longer shown there. No client-side computation of its own beyond the moved panel, no charts, no BUY/SELL (decisions 11 and 15 apply here exactly as everywhere else). | **Second panel added same day** (owner — "Golden Cross — 5m / 15m / 1h / 1D add in smart view"): `GoldenCrossGridPanel` also rendered here (non-OPTION), in addition to — not instead of — its existing spot on instrument-detail.
| `/paper` | **Paper trading** — nav link "Paper" (owner-authorised 2026-12-06, `docs/18`, `docs/07` §4.29; decision 15 extended — simulated only, no broker order). Panels: **Account** (cash, capital in use, day P&L vs the daily-loss limit, entries today vs the cap, open positions vs the cap); **Order form** (product OPTION / FUTURE / equity delivery / intraday / MTF; F&O picked from the tracked universe by underlying → expiry → CE/PE → strike, stocks by NSE symbol; side, lots or qty, optional marketable limit, stop-loss, target) — the response shows the fill price or every rule the order broke; **Open positions** (qty, avg, LTP, unrealised P&L, inline stop/target edit, close with confirm); **Stats**; **Orders** (all / blocked only, with violations); **Fills** (charge breakdown on hover); **Rules & restrictions** (editable, collapsible). The strategy builder also has a collapsed **"Paper-trade these legs"** panel — one simulated order per open leg, each with its own stop/target. Tables only (decision 11). Until migration `0013` is applied every panel shows the API 503 "apply migration 0013" message. |
| `/instruments/:id/backtest` | **Opening-range breakout backtest** (INDEX only, `/instruments/:id/backtest/orb`, `docs/07` §4.15). A parameter form — from/to date, five IST `HH:MM` fields (range from/to, breakout from/to, measure-until), target multiples, an M1/M15 toggle, **Run** — then a result strip (days, breakout rate, long/short, per-target hit-rate + avg minutes, stop rate, avg range / MFE / MAE in R), a weekday hit-rate table, and a per-day table (date · day · range · size · dir[+imm] · break time · per-target minutes-to-hit / "stop" · stop time · MFE · MAE). Table only; labelled "descriptive backtest — not a signal, not advice". |
| `/instruments` | Instrument Manager — browse all; toggle `is_tracked`; set `profile_bin_size`. |
| `/runs` | Runs — cycles with phase status; trigger a manual run. |
| `/runs/:id` | Run Detail — `phase_status[]`, per-instrument outcome grid, `config_snapshot`. |
| `/config` | Configuration — schema-driven form. |
| `/calendar` | Trading days / session status. |
| `/astro` | Astro × market (`docs/13` §5). Seven views via a segmented control. **Patterns** — descriptive cross-tabs of daily index return by weekday / Moon nakshatra / lagna / tithi vs a pooled baseline (`/astro/study`); diverging mean-return bars, sortable; every bucket name is a link into the Day log. **Planet transit** (owner-authorised 2026-09-19 — "new screen need to add in astro want to analze Planet select then place rasi select or natchatiram select ... if select Planet saturn and select place meenam and Revathi that period market ?", `docs/07` §4.9, `docs/13` §5.1a): a planet selector (all nine grahas) + rasi/nakshatra selectors (each "any" or one of the 12/27) + a **motion** selector (any / retrograde / direct — added same day, owner: "add another one filtration or check box is retrograde or not"), reusing the Patterns tab's own `BucketTable`/`MeanBar` components. Shows the all-days baseline, a highlighted **"`<planet>` in `<rasi> · <nakshatra> · <Retrograde\|Direct>`"** panel (only once at least one filter is picked — the AND of whichever were given, e.g. Saturn in Meena *and* Revati at once narrows from 87 to 39 historical days when retrograde-only is also applied) with its own stat grid, then the full by-rasi (12 rows), by-nakshatra (27 rows) and **retrograde-vs-direct (2 rows)** breakdowns for that planet so the picked combination can be read in context rather than in isolation. A "no matching days" read (not an error) when that graha never sat in the chosen combination during the ~26-year sample. A top-level **aggregate / day log** switch (added 2026-09-20, owner: "i m not able to seen i need day log like planet transit" — a first "day wise" pass gated the individual days behind picking a filter first, which is why it wasn't visible on the default unfiltered view) sits below the planet/rasi/nakshatra/motion selectors, always shown regardless of whether a filter is picked. "Aggregate" is the baseline/selected/breakdown view above; "day log" swaps in a `TransitDayLog` — its own optional from/to date range, a summary panel ("All days" when unfiltered, "This combination" once a rasi/nakshatra/motion is picked), and a sortable (date / chg % / range %, click-to-sort headers), paginated (25/50/100/200, prev/next) table of every matching day — date · rasi · nakshatra · motion · **open** (that day's session open, added 2026-09-20, owner: "add one column market price that day open") · chg % · range % — each date linking to the day screen — functionally the Day log tab below, scoped to this graha's own rasi/nakshatra/motion instead of the Moon's. A third **periods** mode (added same day, owner: "planet transit day log one small change need i need aggregate the continuos period like select planet natchatram example planet if select natcharam group by day1 to day70 low high needed group by natchatram their low and high if retrogate is there add also that period low and high needed"; refined same day to "natchatraim Period Retro oPEN HIGH LOW CLOSE OPEN-CLOSE") collapses the day log into one **contiguous nakshatra-stay** group per row-pair instead of one row per day — the shared "Pick a planet…" panel (moved to render first for every mode, owner-flagged 2026-09-20 — "Pick a planet NEED TO BE TOP") shows planet, nakshatra, rasi **and pada** selectors for this mode (motion hidden — nakshatra optionally narrows the period list to just that one nakshatra's own separate historical stays, added same day, owner: "ANOTHER FILTER NATCHARAM"; rasi/pada added same day, owner: "Pick a planet and/or a nakshatra add rasi and padam filter" — narrow to periods that held that rasi/pada on **any** of their days, since periods are grouped by nakshatra not rashi/pada) — plus a **group by** `nakshatra` / `pada` toggle (added 2026-09-21, owner: "period also pada wise") switching whether a period breaks only on a nakshatra change (default) or also on a pada change within it, so a long nakshatra stay splits into one row per pada; the panel's own description text and the Rasi/Pada column's cardinality (always exactly one value under `pada` grouping, since a pada never straddles a rashi) update to match. A bespoke `TransitPeriods` table (rowSpan-merged on Nakshatra/Days/**Rasi-Pada** only, not the generic `DataTable`) shows nakshatra/days/**a Rasi/Pada column** (the period's distinct rashi/pada values, comma-joined — more than one when a nakshatra straddles a rashi boundary, e.g. Krittika: pada 1 Mesha, padas 2-4 Vrishabha; **rasi** and **pada** are each independently clickable to sort — added same day, owner: "Padam and rasi als o in group by" — by the period's first rashi/pada value; caught and fixed an event-bubbling bug during build where the "rasi" click handler sat on the shared `<th>` and fired alongside the nested "pada" span's own handler, fixed by moving both handlers to independent leaf `<span>`s) spanning 1-2 sub-rows — a **Motion: Retrograde** row (the period's retrograde days' OHLC) above a **Motion: Direct** row (its direct days', relabelled from an earlier "Retro: Yes/No" same day to match the wording `TransitDayLog`/`MultiPlanetTransit` already use), each with its own Period (start→end, un-merged since 2026-09-20, owner: "two row there but i need second row date period need" — each row shows *its own* bucket's date range, which can genuinely differ from and overlap with the other row's, e.g. a mid-stay retrograde loop leaves the direct days spanning both before and after it), Open (sortable), High, Low, a **High-Low** column (added same day, owner: "hIGH-LOW COLUMN ADD"; sortable since owner: "open→close and high-low need order by") plus a **High-Low %** column (added same day, owner: "add % because 1000 25000 value so many differnce so order by price and % also need" — NIFTY has spanned ~1,000 to ~25,000+ across this dataset, so a flat point range from 2003 isn't comparable to one from 2025; computed client-side per row as `range / that row's own open`), Close (sortable), a computed **Open→Close** delta (signed, colour-coded; sortable) and an **Open→Close %** column (same-day addition, same normalise-by-own-open logic) — all six numeric sorts resolve on whichever of direct/retro is present, preferring direct; a row is omitted when the period never held that state. A fourth **multi-planet** mode (owner: "planet rasi naksathiram retrogate like need to add more filter default any anny like .. example saturn meenam rahu kumbam like") replaces the single planet/rasi/nakshatra/motion picker with a dynamic list of leg rows (planet + rasi + nakshatra + motion each, "+ add planet" / "remove", starting with Saturn + Rahu), AND-intersecting every leg's condition — the day log table gains one column per leg (planet name header, "rasi · nakshatra (D/R)" cell) instead of the fixed rasi/nakshatra/motion columns, plus the same open/chg %/range % and date-range/sort/pagination as the single-graha day log. **Moon nakshatra lord** (added 2026-09-25, owner — "new astro screen Moon ,Moon Nakatram ,Moon natchatiram lord ,moon natchiran lord current pace and market that day value in that moon natchiram retro also need and power like neesam utcham", `docs/07` §4.9, `docs/13` §5.1b): a day log joining `astro_positions` to itself — the Moon's own rashi/nakshatra that day plus its nakshatra's ruling graha's *own* placement the same day. Four selectors — **lord** (any of the 9 grahas), **power** (dignity — any / exalted / debilitated / moolatrikona / own / friend / neutral / enemy, the owner's own word for the classical *uccha*/*neecha* strength reading), **motion** (any / Retrograde / Direct) and **relation** (any / 1-12 — added same day, owner: "add relation moon is 1 moon lor place no in that"; the lord's house counted with the Moon's own rashi as house 1, e.g. relation 1 means the lord shares the Moon's own rashi that day) — plus an optional from/to date range, reusing the same summary-panel + sortable + paginated (25/50/100/200) table pattern every other day log in this app already uses. Columns: Date · Moon (rashi) · Moon nakshatra · **Pada** (added 2026-09-28, owner: "in the naksathiram need to know one column and house lord place one column" — the field was already returned by the API, just not previously shown) · Lord · Lord's place (its own current rashi) · **House lord** (added same day — a different classical concept from Lord: the ruler of the Moon's own *rashi*/sign that day, not the ruler of its *nakshatra*/lunar mansion, e.g. Moon in Kumbha has house lord Saturn; shown as "`<graha>` → `<its own current rashi>`") · Relation (sortable) · **Lord's nakshatra** / **Nakshatra's lord** / **Sub relation** (added 2026-09-29, owner — "add lord naksathira and naksathira lord place and house": the same nakshatra-lord idea one level deeper, rebased onto the lord instead of the Moon — the lord's own current nakshatra, that nakshatra's own ruling graha with its own place ("`<graha>` → `<its rashi>`"), and that graha's house counted with the *lord's* own rashi as house 1) · **Lagna** / **Relation (Lagna)** (added same day, owner — "add lagna/lagna releation on green color/Moon relation black color": the day's ascendant rashi at 09:00 IST from `astro_days`, and the lord's house counted with the *Lagna's* own rashi as house 1 — a third reference point alongside Moon and the lord itself; the original "Relation" column is now labelled **Relation (Moon)** and explicitly coloured black, with the new **Relation (Lagna)** coloured green right beside it, so the two house counts never blend together at a glance) · Motion · Power (a colour-coded chip — exalted emerald, debilitated rose, own/moolatrikona sky, friend teal, enemy amber, neutral slate, an em-dash for Rahu/Ketu, which carry no classical dignity in this system) · Open · Chg % · Range %. No filter shows every day since 2000, the same "All days" default this session's other day logs already settled on. **KP lords** (added 2026-09-29, owner — "another tab need to in that like KP astrology lord start sub lord with lagna and naksathiram based two this", `docs/07` §4.9, `docs/13` §5.6.1): the existing day-detail "KP lords — Lagna & Moon" panel (`KpLordsPanel.tsx`, extracted into its own module so both places share it, not duplicated), now reachable directly from the Astro page instead of only inside one day's drill-down — a **date picker** (defaults to today IST) sits above the same bracket table: KP lord chain (sign ⊃ star ⊃ sub ⊃ sub-sub) **change brackets** across the session for both the Lagna and the Moon (whose current nakshatra already carries the KP "star lord" concept) — "two this" in the owner's own framing. No backend change for the tab itself; no H1-bars table on this tab (day-detail-specific, the panel already omits it when none are supplied). **Session-start selector added same day** (owner — "need opening time 09:00 & 09:15 enough"): the panel's single `09:00 →` label became a second real dropdown (`09:00`/`09:15`, mirroring `MoonDashaPanel`'s own session-open convention exactly), threaded through to a new `start` query param on the underlying endpoint — this one genuinely did need a backend change (`kp_session_timeline` was hardcoded to 09:00). **Session / day log toggle added 2026-09-29** (owner — "in kp lord day wise needed not need time ? like day log"): a small `session`/`day log` switch above the date picker — "session" is the existing minute-by-minute bracket sweep above; "day log" swaps in `KpLordDayLog` (`GET /astro/kp-lords/days`, `docs/07` §4.9), a genuinely different shape from the session view rather than a filtered slice of it — one row per trading day at the fixed 09:00 IST snapshot (no start/end/level picker, since there's exactly one reading per day), reusing `TransitDayLog`'s own from/to-date + sortable (date/chg %/range %) + paginated table pattern, with **Moon** and **Lagna** columns each rendering that day's four-lord KP chain as one abbreviated string (e.g. `Sa·Ra·Bu·Bu` = sign·star·sub·sub-sub lord) rather than the session view's per-bracket table, plus **relation (Moon)** / **relation (Lagna)** columns (added same day, owner: "add kp lord day log put releation lagna and moon based"; **widened same day**, owner: "Lagna Sign star sub syb relation needed ... i need moon based all the ... lagna based all the relation") — each cell reads **all four** chain lords' relations in the same sign·star·sub·sub-sub order as the chain above it (e.g. `7·12·4·4`), not just the sub lord: that lord's own current rashi counted with the chain's own reference point's rashi as house 1, coloured black (Moon) / green (Lagna) exactly like the Moon nakshatra-lord day log's own relation columns — a footnote under the table spells out the reading order. Every date links to the day screen. No filter shows every trading day since 2000, the same "All days" default every other day log in this app already uses. **Day log** — the individual days (`/astro/days`): a filter bar (**from / to date**, weekday, month, tithi, paksha, Moon nakshatra, Moon rashi, lagna rashi, **lagna nakshatra**) whose selections combine, a `summary` strip for the filtered set, and a paged (25/50/100/200) sortable table of date · day · tithi · paksha · nakshatra · Moon · lagna · **lagna nakshatra** · **dasha @open** (Moon-anchored mahadasha–antardasha lord at session open, balance in the tooltip) · chg % · range %, default sorted by chg % descending. **Lagna nakshatra** (added 2026-10-01, owner — "in Astro daylog need to add lagna natchiram also need"): the day's ascendant nakshatra at 09:00 IST, alongside the existing lagna rashi — a different classical reading, same distinction the Moon already has between its own rashi and nakshatra; already a stored `astro_days` column, no new computation. Every date links to the day screen. **All planets** (added 2026-10-01, owner, pasting a worked example — "Lagna (Tula) (Venus) (sevai)(Chitra 6.25) ... Sun (Kanya)(Mercury)(Uthira Phalguni 1.02) ... open low hig close Gapup Range ... like this need all planet"): an eighth tab, `AllPlanetsDayLog` (`/astro/planets/days`, `docs/13` §5.2a) — the same from/to-date + sortable + paginated day-log shape as the plain Day log, but one column per point instead of a fixed handful: **Lagna**, then the 9 grahas in their standard order (Sun, Moon, Mars, Mercury, Jupiter, Venus, Saturn, Rahu, Ketu), each cell reading `rashi · rashi-lord · nakshatra-lord · nakshatra degree°` (e.g. `Tula · Venus · Mars · Chitra 6.25°`, ℞ appended when retrograde — not applicable to the Lagna) sandwiched between two house-position lines (added same day, owner: "lagna based position top row orange and bottom row moon based position") — an orange **L-H`<n>`** on top (that point's whole-sign house counted from the Lagna) and a grey **M-H`<n>`** on the bottom (the same counted from the Moon); the Lagna's own `L-H1` and the Moon's own `M-H1` are the expected trivial self-reference, visible as a quick sanity check in the live table. **Tithi Shunya Rashi highlighting** (added 2026-10-03, owner: "add thithi soonya rasi bold black and planet bold like some color" — confirmed via `AskUserQuestion` before building, since "rasi bold black / planet bold colored" had several plausible readings): when a point's own rashi is today's Tithi Shunya Rashi (a classical void-for-this-tithi concept, distinct from the Day-detail screen's Masa Shunya Tithi, already computed in `vedic.tithi_shoonya_rashis` for `day_detail`'s `bodies_in_shoonya` but never surfaced here), that cell's rashi word goes **bold black** and a **bold rose "`<planet>` shoonya"** flag is added — naming the specific graha "blunted" that day, not just a generic highlight. **KP sub lord added 2026-10-03** (owner: "EACH PLANET SUB LORD NEED TO ADD ON PURPLE COLOR") — a new **purple "Sub: `<lord>`"** line in every planet cell, the KP sub lord of that point's own longitude (one level more decisive than the nakshatra-lord already shown, from the same `kp_chain()` the KP-lords tab uses). **Tithi shown under the date** (added same day, owner: "ADD TIDHI BEWLO THE DATE") — each date cell gains a second line, the day's classical tithi name + paksha initial (e.g. `Navami (K)`, `Chaturdashi (S)`). **Future dates added 2026-10-03** (owner: "ALL PLANET ADD NEXT FUTURE DATE ATLEAST 2 OR 3 DATES WITH OUT ohlc gAP") — the table now also includes the handful of days the astro forward buffer has already computed ahead of today (same days the Almanac tab already shows), with the **O / H / L / C** column, **gap %**, **chg %** and **range %** all reading a plain dash (no candle yet) while the rashi/nakshatra/relation/shoonya cells render exactly as normal, since none of that depends on market data. Confirmed against the live DB before building that the trailing number in the owner's own example is degree **within the sign** (0-30), not within the nakshatra. Followed by a single **O / H / L / C** column (merged same day, owner: "open high low close make it single column" — was four separate columns; each value stacked on its own line same day, owner: "wrap it one by one") then gap %/chg %/range %. **Each planet cell wraps onto 3-4 short lines** (added same day, owner: "All planets wrap this columns" — the first cut forced each cell onto one `whitespace-nowrap` line, making the table far wider than any screen) rather than running wide, so the full 10-planet table fits a normal desktop width with no horizontal scroll needed. No filter (not asked for) — every trading day by default. **Shoonya rashi(s) always shown + two Badhakadhipathi alerts, added 2026-10-12** (owner: "need to add all planets in below tidi need to add shoonya sign both here its show if planet available only / and add bathagathibathi sign & lord alert / and add badhagathi bathi based moon sign"): the date cell's tithi line now also shows today's Tithi Shunya Rashi(s) outright (`Shoonya: <sign>[, <sign>]`, rose, shown whenever any exist) rather than only being inferable from which planet cell happens to be flagged, plus two new amber alert lines — **Badhaka (Lagna): `<sign>` → `<lord>`** and **Badhaka (Moon): `<sign>` → `<lord>`** — the Baadhagaadhipathi (obstruction house + its lord) reckoned from the Lagna and the Moon respectively, the same classical reading the Day-detail screen's "Badhaka & Tithi Shoonyam" panel already computes for its own three references, here surfaced as a plain sign+lord alert for just the two the owner named. `docs/13` §5.2a has the full detail. **Per-planet badhaka highlighting added same day** (owner: "IN THE COLIMNS PLANET ALSO NEED HIGH LIGHT DIFFERNT COLOR") — two more tags beside the existing rose "`<planet>` shoonya" one, placed in every planet column (not just the date cell): indigo **"`<planet>` badhaka (L)"** when that point's own rashi is the Lagna-based badhaka sign, cyan **"`<planet>` badhaka (M)"** for the Moon-based one — deliberately different colours from each other and from the shoonya tag, since a cell can in principle carry more than one at once. **Compacted same day** (owner: "(L),(M) ENOUGH AND COLOR BOLD IN THE PLANET") — the two tags dropped their "`<planet>` badhaka" prefix for a bare bold `(L)`/`(M)` suffix set right beside the rashi word, same indigo/cyan. The date cell's own `Shoonya:`/`Badhaka (Lagna):`/`Badhaka (Moon):` labels were shortened the same way right after (owner, pasting a before/after example) to `(S):`/`Badhaka (L):`/`Badhaka (M):`, then `Badhaka` itself abbreviated to `(B)` (owner: "Badhaka -> (B)") giving `(B) L:`/`(B) M:`. **Shoonya rashi lord added same day** (owner: "badaga lord /shoonya lord little symbol") — each void rashi now also shows its own classical ruling lord, paired with the same `→` ("little symbol") the badhaka lines already use: `(S): Tula → Venus, Makara → Saturn`. **Renamed (SP)/(SS) same day** (owner: "Shoonya planet (SP)and Shoonya sign(SS)") — the per-planet "`<planet>` shoonya" line compacted to an inline bold rose `(SP)` suffix right beside the rashi (matching the `(L)`/`(M)` badhaka suffixes already there), and the date cell's own `(S):` label renamed `(SS):` to disambiguate the two. **Stacked one per line same day** (owner, pasting a comma-joined example — "/one by one below") — each `rashi → lord` pair under `(SS):` now renders on its own line instead of comma-joined on one row. **Default sort changed to date descending same day** (owner: "default order by need date desc") — was `-ret` (biggest up-day first, the convention most other day logs here default to); this screen's own default only. **Shoonya lord flag added same day** (owner: "shoonya lord note in planet columns (S) or some color bold") — a new fuchsia bold `(SL)` suffix beside `(SP)`/`(L)`/`(M)`, flagging the graha that classically rules one of today's void rashi(s) (not the one sitting in it — that's `(SP)`); a distinct code/colour rather than the bare `(S)` the owner floated, which would have collided with `(SS)`/`(SP)`. **`Relation (Moon)` line added 2026-10-17** (owner, pasting an All-planets row and asking for "another one" — "here its Moon naksatra based another one add moon based also add", disambiguated via `AskUserQuestion`) — a new black bold line in every planet cell, between the purple Sub-lord line and the grey M-H line: that point's own nakshatra-lord's house (1-12) counted with the Moon's own rashi as house 1, the same "relation" concept the Moon nakshatra-lord tab already built. Rendered through the shared `PlanetCell` as an optional field — the Day-detail screen's own planet cells (which reuse the same component) don't show this line yet, since that screen wasn't the one asked about this time. **Almanac** — every computed day, today onward by default (`/astro/almanac`, left-joined so **future / untraded days appear**): from / to date, a paged table of date · day · tithi · paksha · nakshatra · Moon · lagna · Sun · chg % (or "no candle"). Each date opens the day screen, which shows the full panchang + planets + Shadbala even with no market data. **Dasha** — the Vimshottari 9×9 mahadasha × antardasha grid (`/astro/dasha`): a session-length input (default 390 min, quick 390/400/375 buttons) and a start-lord selector; a scrollable table of MD rows × AD columns where each cell shows the scaled `H:MM:SS` over its year value, the diagonal (period lord's own sub-period) tinted, with a period-total column and a 120-year total row. Pure arithmetic — no chart, no underlying. Table only; labelled "descriptive, not predictive"; no forecast, no execution language. **Underlying** (top-right dropdown; `?underlying=<contract_key>&view=<patterns|transit|moonlord|kp|daylog|almanac|dasha>` opens the screen on a series): NIFTY / BANKNIFTY / SENSEX **and, since 2026-09-21, the gold reference series** (owner — "front ui and astro also need mainly need to astro planet transit also") — Gold USD/oz (LBMA), Gold ₹/10g (parity), Gold BeES ETF, MCX Gold, USD/INR — so the Planet-transit study, Patterns, Day log, periods and multi-planet views all run on gold. For the single-price series (Gold USD, Gold ₹ parity, USD/INR) an amber note says there is no intraday High–Low (range % reads 0, "gap" equals the whole move) and that the Dasha / intraday panels stay empty. |
| `/gold` | **Gold — day wise, USD & INR** (owner-authorised 2026-09-21, `docs/07` §4.28; nav link "Gold"). A strip of the five loaded series (label · days · first → last; an amber *not loaded* when the loader has not run, with the two commands to run), a **"Study gold against the planets"** panel of links that open the Astro Planet-transit screen on Gold USD / Gold ₹ (parity) / Gold BeES / USD-INR, from/to date filters (`clear dates`), page size 25–500 with prev/next, and one sortable, paginated table — date · **gold USD/oz** · chg % · **USD/INR** · **gold ₹/10g (parity)** · chg % · **Gold BeES ₹** · chg % · **MCX gold ₹/10g** · chg % (green/red; blank where a series has no value that day; INR figures in Indian digit grouping). A footnote states what each column is — above all that the ₹/10g parity value is the *international-parity* price and **not** the Indian price (no import duty, GST or local premium; MCX and the ETF sit above/below it). Reference data — descriptive only, table only (decision 11). |
| `/astro/day/:date` | One trading day on one screen (`/astro/days/{d}`, `?underlying=`). **Previous / Next** links beside the date heading step the calendar date ±1 day (added 2026-10-13, owner — "in that screen next previous in link button to move dates"), `underlying` carried over. Panels: **Market — daily candle** (O/H/L/C, prev close, change %, range %, volume); **Market — intraday** (a **1 hour / 15 min** timeframe dropdown; session bars O/H/L/C + per-bar %, preceded by `SessionDashaPlot` — a rough inline-SVG **open-price line** of the same bars over the Moon-anchored mahadasha bands, antardasha + pratyantar lanes, each mahadasha tagged `H<by-degree>/<whole-sign>` (that lord's house from the lagna) + its approx % move, and a bottom **planet-places lane** (09:00 IST sky as a 0–360° zodiac strip with each graha + the Lagna at its longitude, retrograde flagged, and the running mahadasha lord picked out in amber with a dashed link to the Lagna showing its house count; each flagged planet also gets small coloured dots on its own tick line — rose/fuchsia/indigo/cyan for sitting-in / ruling a void rashi, Lagna-/Moon-based badhaka sign respectively, added 2026-10-13 (owner, pasting an All-planets row for a future date — "need to show this row in the chart below"; asked via `AskUserQuestion` whether to add a new table or enrich this lane, owner picked the lane) — same four colours and concepts as the Astro page's All-planets day log, `docs/13` §5.2a; directly below this chart, a wrapping **all-planets row** (10 cells, one per position, each the exact same cell as the All-planets day log's own columns via a shared `PlanetCell` component extracted out of `AstroStudy.tsx` the same way `KpLordsPanel` was earlier) sits right after the chart and before the hourly-bars table, inside this same panel — added same day as its own separate panel (owner — "Market — intraday below need to add that all planet particular date row here"), then moved inside right after (owner — "good before the time one div ahead move up"), then changed from a horizontal-scroll strip to `flex-wrap` same day (owner — "remove scroll wrap it row"); made price-independent same day (owner — "price there or not need to show planet details") — it had silently stopped rendering on any date with no intraday bars until extracted into its own small component rendered in both branches of the bars-exist check, since astro positions exist for every date regardless of market data); the one chart in V1, `docs/13` §5.6.1); **Panchang** (weekday + lord, tithi + paksha, Moon rashi/nakshatra/pada, lagna, Sun, sunrise/sunset, ayanamsha); **Dasha — Moon-anchored** (`docs/13` §5.6.1; fetches `/astro/dasha/moon`): an **open-time picker (09:00 / 09:15)** and a **session-length picker (390 / 400 min)** that refetch, then a headline (Moon nakshatra/pada, ruling mahadasha, **that lord's house from the lagna — by exact degree and whole-sign**, % of nakshatra elapsed, balance at open in H:MM:SS + years) and a period table — clock IST · period · **lagna °/w** (each period lord's house from the ascendant, by degree then whole-sign) · duration · = years · **% chg** (owner-authorised 2026-09-16 — "the table its self showing the % changes": the index's open→close move over that period's own window, from the day's M5 bars re-based to this panel's own selected session-open, `▲`/`▼` signed, blank when no bar falls inside a short period) — with an MD / +AD / +PD depth toggle and the balance period tagged; the pickers shift only the wall-clock labels, not the sky or any duration; labelled "not the 120-year cycle"; **Planets** (sidereal positions — rashi, °, nakshatra + pada + lord, retro, dignity, speed; its "state" column gained the same SP/SL/L/M flags as the chart's planet lane same day, owner — "Market — daily candle below need to show all planet position on the particular day but not showing previous command also same", resolved via `AskUserQuestion` to mean this existing panel, not a new or relocated one); **Shadbala** (rank, total rupa, ×required, the six balas, ishta/kashta). Empty panels degrade to a note. Descriptive only. |

Global header: market open/closed (`/calendar/status`), `worker_running`
indicator, `last_successful_cycle_age`, `calendar_seeded_until` warning when
< 30 days, active `algo_version`/`scoring_version`, a `stale_results` badge
linking to `/runs` when `/meta/versions.stale_results` is true, and the global
**timeframe selector** (persisted in URL + localStorage).

**Polling is session-gated.** The dashboard board / health and the header status
refetch on their intervals only while the NSE session is live — server
`/calendar/status.is_open` **and** the IST clock (09:15–15:40, weekdays;
`src/lib/marketClock.ts`) both agree. Off-hours those stop after one fetch; a
5-minute `/calendar/status` heartbeat stays on to resume at the next open. The
OI-pulse page refetches on the same 15:40 cutoff (matching its fixed trace).

**Share mode** (`VITE_SHARE_MODE=1` at dev/build time; off by default). Wraps the
app in a passcode gate (`src/features/auth/ShareGate.tsx`) — only the SHA-256 of
the passcode is in the bundle (`src/lib/sha256.ts` + `src/lib/share.ts`), a match
sets a `sessionStorage` flag. Once unlocked, **only `/dashboard` is routable**
(every other path redirects there) and the header nav collapses to *Dashboard* +
a *lock* button. For handing a read-only dashboard to someone on the LAN; not an
auth boundary (a client gate is defeatable — the API itself stays open, decision
7). Change the passcode by replacing `PASS_HASH` with a new `sha256hex(...)`.

## 4. Key screens

### 4.1 Dashboard — Market board
- **Data-first landing view.** Data: `GET /board` — one row per tracked
  **INDEX / FUTURE** (options are not here; they're reached via the chain).
- Columns: Instrument (`contract_key`, links to detail), **Last** (newest M1
  price), **Chg** (% vs prev daily close, green/red + arrow), **Range** (today's
  high−low %), **OI** (futures), **History** (span of stored D1 bars `→last`,
  green/amber dot from `history_ok`; hover shows the full D1 + M1 spans and D1
  bar count), **5m** / **H1** / **D1** label chips (from `current_signal_scores`,
  analytical only, secondary — `5m` is the fastest read and moves through the
  session), **Updated** (relative; amber when stale *and* the market is open).
- **Health strip** above the table: instrument count, market open/closed, `N
  stale` (last bar older than ~3 cycles, only while open), `N behind on D1`
  (`history_ok == false`).
- `history_ok` heuristic: D1's last bar is within 4 days of today (covers a
  weekend). `d1_from/through`, `d1_bars`, `m1_from/through` come from `/board`.
- Per-row links: `chain` (INDEX only), `series`.
- Poll interval = `cycle_interval_seconds` from `/config`. Header shows last
  successful cycle age + cycle #, a `streaming` badge when `stream_enabled`, a
  `worker idle` badge, and a red banner when `provider_auth != OK` (token needs
  `analytical-provider login`).
- States: skeleton / empty ("no tracked INDEX or FUTURE") / `<ProblemError>`.
- The per-timeframe scored **watchlist** (`GET /scores`) is a secondary view;
  it stays reachable but is not the landing page while analysis is being reworked.

### 4.2 Instrument Detail
- Data: `GET /instruments/:id`, `GET /instruments/:id/analyses?timeframe=<tf>`,
  `GET /instruments/:id/score?timeframe=<tf>`,
  `GET /instruments/:id/market-profile` (when a SESSION profile exists).
- Header: instrument meta + capabilities (`has_volume`, `has_intraday_oi`,
  applicable analyses). A **frozen top bar** (`position: sticky`, full-width
  over the content) stays pinned while the long panel stack scrolls — it carries
  `contract_key` · **latest price** (+ today's % vs the last daily close, from
  the shared `/pivots` `last_price`) · type · the **timeframe `<select>`**
  (same `useTimeframe` URL/localStorage state as the global header, so it can be
  changed from anywhere on the page) · the effective-label chip · composite
  score. The badges + cross-links sit in a normal (non-sticky) row just under it.
- **Score summary card:** composite, effective label (+ "clamped from
  `raw_label`" note when `low_confidence`), confidence, `warnings[]` list, and
  the `explanation` text block.
- **Score breakdown table:** analysis_key · raw values · sub-score · confidence ·
  weight · contribution · reason. Contributions visibly sum to the composite.
- **Analysis panels**, each showing `status`, `as_of_ts`, `scope`,
  `coverage_ratio`, and a `carried` badge when the result was carried:
  - RSI: rsi, state, slope, divergence.
  - Bollinger: basis/upper/lower, %B, bandwidth, bandwidth percentile, squeeze,
    position.
  - 7 EMA: ema, price vs ema, above/below, slope state, atr14.
  - Golden Cross (50 / 200 SMA, D1 default): fast, slow, **regime** (50 above /
    below 200, tinted emerald / rose), **cross type** (golden / death / none,
    tinted), bars since cross, separation, `recent`, `provisional` badge. **The
    alert:** when `recent` is true and a cross is present the panel takes an
    emerald (GOLDEN) / rose (DEATH) accent border + ring and a "Golden cross —
    50 crossed above 200, N bars ago" (or death-cross) call-out. Collapsed
    `NOT_APPLICABLE` for FUTURE/OPTION.
  - Volume: volume, vol MA, RVOL, spike, up/down ratio, trend — or collapsed
    `NOT_APPLICABLE` ("no volume").
  - Open Interest (FUTURE/OPTION): oi, Δoi, %Δoi, price Δ, price/oi direction,
    behavior; option panels show the "positioning in this contract, not the
    underlying" note.
  - Market Profile (SESSION): POC, VAH, VAL, IB high/low, session hi/lo, range,
    close vs POC/VAH/VAL, in-value-area, shape, `is_session_complete`. **One
    merged price-row table** (owner-authorised 2026-09-17 — "VOLUME & tpo TWO
    COLUMN MERGE IT ONE WITH SMALL BAR", replacing the earlier TPO/VOLUME tab
    switcher): price | IB | one column per period letter | TPO count | a small
    horizontal **Volume bar** (CSS `<div>` width against the session's busiest
    price — no chart library, no SVG, still table-only per decision 11), one
    row per price across the union of both profiles' bins (joined on
    `price_low` — the two normally share the same grid; a borrowed-FUTURE
    volume profile, below, can differ by a bin or two). Volume column omitted
    entirely when `profiles.VOLUME` is absent (rare — see the borrow note
    below). **Not a chart**.
    **TPO letter grid** (owner-authorised 2026-09-15 — "print pattern like
    abcdefg… dont remove text" → "classic column layout"): each period that
    printed this session (A, B, C…, derived from the bins already on hand, no
    extra field) gets its own narrow column; a letter shows in the row it
    traded at, blank otherwise — the busiest (POC) row amber-highlighted. This
    is the original hand-plotted TPO chart, rendered as monospace text —
    horizontally scrollable, still table-only, still no chart library or SVG.
    **Initial Balance column** (owner-authorised 2026-09-15, "IB TPO need
    like need" then revised same day — "Price TPO need to column wise IB
    then A B C D E F like need basic market profile" — then reordered
    2026-09-16, "IB second column A Third colum B like profile structure?",
    moving **TPO count to the last column** so the period letters sit right
    after IB): the TPO table is column-wise **Price | IB | A | B | C … | TPO
    count**, matching the classic market-profile layout. The dedicated **IB**
    column is sky-tinted with a left bar on every price row whose
    `[price_low, price_low+bin_size)` band overlaps `[ib_low, ib_high]` (a
    value-based overlap test — `ib_periods` isn't exposed by the API, so this
    reads against the IB price range already shown in the stat grid, not
    specific period letters); the top/bottom such row reads **`hi`** / **`lo`**
    (or **`IB`** when the range is one bin), interior rows a **`│`** mark.
    Frontend-only — no new API field.
    **Session date navigator** (owner-authorised 2026-09-15 — "like this last 3
    day value or 7 days"): a ◀ / date-input / ▶ control in the panel header
    (max = today) pages back through past sessions — `GET .../market-profile`
    already took a `session_date` query param (unused by the frontend until
    now); `MarketProfilePanel` now owns its own `useMarketProfile(instrumentId,
    selectedDate)` query alongside the parent's "latest" one, a `latest` reset
    link, and a friendly "no session that date" read for weekends/holidays
    (never a raw error). **Known gap:** the `letters` field is only populated
    for the session a cycle actually computes (today's forming/closed session);
    already-closed historical days keep their `tpo_count` numbers but show no
    letter columns until/unless that day's profile is recomputed — there is no
    backfill job for it yet.
    **Volume borrowed from the linked FUTURE on an INDEX** (owner-authorised
    2026-09-17 — "FOR MARKET PROFILE ADD WITH FUTURE VOLUME"): an index has no
    genuine traded volume, so its own Volume Profile was previously just
    absent (no volume bars at all) — `GET .../market-profile` now borrows the
    nearest linked future contract's own already-persisted Volume Profile for
    the same session when the index has none of its own (`docs/07` §4.4,
    `docs/05` §10.6). When the merged table's Volume bars are borrowed, an
    amber **`Volume from <FUTURE-contract-key>`** badge sits above the table
    (hover for the full disclosure — a disclosed approximation, not the
    index's own data); absent when `VOLUME` is the instrument's own (e.g. on
    a FUTURE/OPTION screen, which already have real volume and never needed
    this).
    Below the tables, an **"Auction events"**
    section (`docs/14`) when `events` is present: a day-type + silhouette badge
    line, then a compact table of `MP-nnn` events sorted by strength — id +
    strength chip, state chip (+ `@bracket`), and a plain-language "Read (not a
    signal)" one-liner; conflicting-evidence tensions listed below. Labelled
    "descriptive, not trade signals".
  - Order Block (INDEX/FUTURE PER_TIMEFRAME, `docs/05` §9a): bias, zone state,
    price, ATR, active block counts, nearest demand/supply zone, and a table of
    recent zones (side · zone · age · dist % · state). Descriptive — no
    entry/target/stop.
  - Candles (INDEX/FUTURE PER_TIMEFRAME, `docs/05` §9b): bias, last pattern
    (name · bias · strength), when (on the last bar / N bars ago), the window
    tally (`n_bullish` · `n_bearish` · bars scanned), and a table of recent hits
    (pattern · bias · strength · bars ago · close). **The "alert":** when
    `on_last_bar` is true the whole panel takes an emerald / rose accent border
    + ring and shows a one-line "<Pattern> on the just-closed bar" call-out.
    Descriptive labels only — no entry/target/stop.
- **Candlestick patterns — multi-timeframe grid** (`CandlesGridPanel`, below the
  per-analysis grid; INDEX + FUTURE only, `docs/07` §4.17): a 4-column table
  **5m / 15m / 30m / 1h**, rows = the last 5 pattern hits per timeframe (newest
  first: name · bias colour · strength · bars-ago · trend context · the bar's
  own clock time, IST `HH:MM` from `bar_ts`). Each column header shows that
  timeframe's most recent pattern (+ its `HH:MM`) and is tinted emerald / rose
  when it sits on the just-closed bar (`on_last_bar`). **Reversal-pattern alert**
  (owner-authorised 2026-09-15 — "recheck if reversal pattern need alert"): a
  column also tints when a **`STRONG`**-strength reversal-type pattern
  (`BULLISH_/BEARISH_ENGULFING`, `BULLISH_/BEARISH_HARAMI`, the hammer / star
  family, `PIERCING_LINE`/`DARK_CLOUD_COVER`, `MORNING_/EVENING_STAR` — not the
  doji family or `MARUBOZU`) shows up **anywhere in the scanned window**, not
  only the just-closed bar; the header gets an extra `● Pattern (strong, Nb
  ago · HH:MM)` line when that hit isn't already the one shown for
  `on_last_bar`, and the matching row in the table is amber-marked.
  **Timeline values** (owner-authorised 2026-09-15 — "near by pattern give
  the time line value"): every bars-ago reference in the panel (header line,
  reversal-alert line, table rows) is followed by that bar's own IST clock
  time, so a hit found "2b ago" can be matched straight against an external
  chart. Purely a frontend read of the existing `patterns[].bar_ts` field — no
  API/schema change. 30m is folded on read from 5m (footnote says so). Read
  view — not scored; descriptive, no BUY/SELL.
- **Golden Cross — 5m / 15m / 1h / 1D** (`GoldenCrossGridPanel`, below the
  candles grid; non-OPTION, `docs/07` §4.19): a table (regime · last price ·
  fast 50 (+ distance %) · slow 200 (+ distance %) · separation · last cross ·
  bars since · cross date), each column header showing `50 › 200` / `50 ‹ 200`
  tinted emerald / rose and a `● golden Nb` / `● death Nb` badge when the
  cross is recent; the whole column header tints when so. **MA proximity
  alert** (owner-authorised 2026-09-15): reads the 50/200 MAs as dynamic
  support (price above) / resistance (below) — a column not already tinted by
  a recent cross takes an **amber** tint + a `● near {50/200} (support|
  resistance)` line under the regime when the last price sits within
  `near_ma_pct` (default 0.3%) of a MA; the Fast/Slow distance cells
  themselves turn amber-bold when that specific MA is the near one. **EMA row**
  (owner-authorised 2026-09-16 — "DMA 50 200 like need EMA one box"): one extra
  row, **EMA (50/200)**, showing the same two periods as an exponential
  average — `fast_ema / slow_ema` — alongside the DMA (SMA) rows; a reference
  read only, it doesn't drive the regime/cross/near-MA tints, which stay tied
  to the configured `ma_type` (default SMA). Dated
  contracts render a single "runs on the INDEX series" note. Read view — not
  scored.
  **Also added to Smart View 2026-09-24** (owner — "Golden Cross —
  5m / 15m / 1h / 1D add in smart view") — unlike the same-day Key Levels
  move, no "not instrument" qualifier was given here, so this is an *add*:
  `GoldenCrossGridPanel` stays on instrument-detail and is also rendered on
  `/instruments/:id/smart-view` (same ‘!== "OPTION"’ gate).
- **ICT Fair Value Gaps — 5m / 15m / 30m / 1h** (`FvgGridPanel`, below the
  golden-cross grid; non-OPTION, `docs/07` §4.21): a 4-column table with a
  **nearest above** / **nearest below** / **last** row — each gap cell shows the
  zone (`bottom–top`), CE, `state` chip (primed / tested / respected /
  breached), signed distance %, and `hit CE` / `wick-only` flags, coloured by
  its **inversion polarity** (rose = bearish array overhead, green = bullish
  array below). The column header shows the `bias` lean + active-gap count and
  tints when price sits inside a gap. 30m folded from 5m. Read view — not scored,
  no BUY/SELL.
- **Candle Range Theory — 5m / 15m / 30m / 1h** (`CrtGridPanel`, below the
  FVG grid; non-OPTION, owner-authorised 2026-09-16, `docs/07` §4.24): a
  4-column table — **reference range** (`low–high`, midpoint, range, an
  `inside (mother)` tag when the reference candle was a compression candle),
  **current position** (above high / below low / at midpoint / inside, +
  last close), **breakout** (▲/▼ high/low break, `close outside` /
  `closed back inside` / `retested` / `holds` / `vol-confirmed` flags), and
  **expansion** (points + ×range multiple). The column header tints and
  labels the plain-language `signal` (bullish/bearish continuation, high/low
  rejection, range expansion ↑/↓, compression, neutral). 30m folded from 5m.
  Read view — not scored, no BUY/SELL; explicitly not "green candle =
  bullish" — the range boundaries and what happens *after* a break are what's
  shown.
- **Market structure — 5m / 15m / 30m / 1h / 4h / 1D** (`StructureGridPanel`,
  below the CRT panel; non-OPTION, owner-pasted algorithm 2026-10-07,
  `docs/07` §4.29): a 6-column table — **pending COC** (an unconfirmed break,
  "COC → bullish/bearish" + "awaiting COS" + when), **last event** (COC or
  COS, direction, the level broken, the triggering close, when — green
  bullish / rose bearish), **tracked levels** (the four running HH/HL/LH/LL
  prices, colour-coded), and **recent swings** (the last few classified
  swings as small chips, e.g. `HL 22,623`, green for HH/HL, rose for LH/LL).
  The column header tints green/rose on the confirmed `bias` and labels it
  (bullish / bearish / "neutral (too early)" before any structure has
  formed). 30m folded from 5m, **4h folded from 1h** (a new fold — this app
  has no native H4 timeframe). Read view — not scored, no BUY/SELL;
  close-based (not wick-based), and a COC is explicitly only a *warning* —
  the panel's own copy spells out that the tracked `bias` doesn't flip until
  the matching COS confirms it.
- **Gann time cycles** (`GannCyclesPanel`, below the Market structure panel;
  non-OPTION,
  owner-authorised 2026-09-16 — "Gann Days / Gann Time Cycles can we
  implement in our logic?", clarified as "previous low day and high [day],
  then low high based on period with gann ideas", `docs/07` §4.25): a
  **previous swing low** / **previous swing high** card pair (price + date,
  green/rose), a **confluence clusters** section (amber cards when upcoming
  — cluster date, days-from-today, contributing cycle count and labels) shown
  only when 2+ projections converge, and an **all projections** table (date ·
  cycle e.g. `low + 90d` · anchor date/price · **actual** · days ago/in).
  **Actual column** (owner-flagged 2026-09-16 — "past data need fill the
  value"): once a projected date has passed, shows that day's real close +
  high–low range (a dash while it's still upcoming) — a `· as of {date}`
  note when the exact date fell on a weekend/holiday and resolved to the
  next session — so a past Gann date can be checked against what price
  actually did there. Classic Gann
  day-count cycles (45/90/120/144/180/270/360 calendar days), not a fixed
  timeframe grid — one read per instrument off ~1y of daily bars. Read view —
  not scored, no BUY/SELL; a calendar-date study, not a signal — no entry, no
  target, no stop.
- **Gap-fade streak study** (`GapFadeStudyPanel`, below the Gann cycles
  panel; non-OPTION, owner-authorised 2026-09-16 — "i need to find gapup day
  and close much lower like days continuos down howmany days when its
  streak end shortterm consolidation and breakout need find" — explicitly
  "its not backe test i need to analysis", `docs/07` §4.26): **not a
  backtest** — a historical study over the full D1 series. **Both reversal
  directions side by side** (owner-extended 2026-09-17 — "like open low
  close/open high close actually it represent the reversal"): a
  **`Gap-up fade — bearish reversal`** box and a **`Gap-down fade — bullish
  reversal`** box, each with its own 4-stat summary strip (occurrences,
  median streak, median consolidation, breakout split `N↑/N↓ (X% up)`), a
  **streak length — how often** histogram (chips, `Nd × count`), and an
  **every occurrence** table (event date · gap%/close% · streak days · box
  range · days in box · outcome, colour-coded broke-up/broke-down/still-
  consolidating/too-recent, breakout date shown inline) — filtered to that
  direction. Header carries one **± magnitude pair** of threshold inputs
  (`gap ≥ __%` / `close ≥ __%, either way`) applied symmetrically to both
  directions, rather than four separate inputs. Owner picked the
  **simple box** consolidation method (a fixed high/low band from the days
  right after the streak ends) over an ATR-squeeze alternative, and
  **close-breaks-the-box-by-a-buffer** for the breakout trigger over a bare
  box-touch — both apply the same way regardless of which direction
  triggered the occurrence. Read view — not scored; descriptive only, no
  entry, no target, no stop, no hit-rate against a simulated trade.
- **Economic event calendar** (`EventCalendarPanel`, below the Gap-fade
  panel; non-OPTION, owner-authorised 2026-09-16 — "news driven i need
  basic news like fed powell and Auto sale and indian Gst... predefined
  news... calander based on the calander view... previous close - today
  close", clarified across follow-ups to **not live news** (recurring-date
  rules only) and confirmed the price read is against the NSE instrument on
  screen, not gold/silver/bonds, `docs/07` §4.27): an actual **month-grid
  calendar** (Mon-Sun columns, prev/next/today navigation) — the one other
  grid-shaped, non-tabular read view in the app besides the Market Profile
  TPO letter grid, still not a chart. An **11-card** summary strip (one per
  event type: occurrences with data, median move, notable-move % + up/down
  split, or "no historical data available" for `FNO_EXPIRY`). Each calendar
  day carries a small colour-coded badge per event on it (**Jobs** sky,
  **Claims** cyan, **GST** violet, **Fed** rose, **ECB** indigo, **RBI**
  fuchsia, **F&O Exp** amber, **MCX Gold** yellow, **MCX Silver** slate,
  **COMEX Gold** orange, **COMEX Silver** stone) with the day's `change_pct` inline once resolved,
  a dash while still upcoming; today's cell is tinted. Event types: **US
  jobs report** (1st Friday/month), **US jobless claims** (owner-authorised
  2026-09-17 — cross-checked against investing.com's own economic calendar
  as a genuine high-impact weekly release; every Thursday, no approximation
  needed), **India GST collection** (~1st/month, from 2017-07-01),
  **MCX gold/silver expiry** (5th-of-month rule, approximated against NSE
  trading days — no MCX holiday calendar, but MCX/NSE share Indian
  holidays), and **COMEX gold/silver expiry** (owner-authorised 2026-09-17
  — "US gold expiry?"; a cruder 27th-of-month rule-of-thumb, since COMEX
  and NSE share no holiday calendar at all — disclosed and accepted before
  building) are fully backfilled across all available history.
  **Fed/ECB/RBI rate decisions** (owner-authorised 2026-09-16/17 — "fed rate
  decision not coming" / following the owner's investing.com reference /
  RBI flagged 🔴 very high priority in the owner's events-priority list) are
  small hand-maintained seed lists — 2023-2025 from training knowledge at
  moderate confidence (Fed additionally has owner-confirmed 2026 entries,
  e.g. 2026-09-16 after the owner reported "Fed rate decision yesterday but
  its not showing"; RBI is bi-monthly, 6/year vs. Fed/ECB's 8) — never
  guessed for 2026+ on any of the three lists, disclosed in the panel's own
  intro paragraph, since these are committee-set dates and no formula can
  generate them. **Monthly F&O expiry** shows on the calendar
  (current + next contract, exact dates) but carries no historical stats —
  the instruments table doesn't retain expired contracts and NSE's expiry
  weekday has changed over the years, disclosed the same way rather than
  silently shown as a thin/misleading sample. Read view — not scored;
  anticipatory context from real history, no entry, no target, no stop.
- **Key levels — price ladder** (`KeyLevelsPanel`, `docs/05` §10.12,
  owner-authorised 2026-09-24 — pasted a rough spreadsheet mock of a
  price-sorted ladder with `D1`/`D2` colour-coded and `Current Price`
  inserted at its own spot): above the panel's existing detail table, a
  compact price-sorted table with one **real column per session** —
  `price | D-1 | D-2` — each cell holding only that session's
  `HIGH`/`VAH`/`POC`/`VAL`/`LOW` kind(s) at that price row (refined same day
  from an initial single merged-tags-column design, per a follow-up mock —
  "Low-D0 LowD1 like this" — asking for genuine per-session columns), blank
  where the other session has nothing at that row, both cells filled when
  the two sessions coincide at the exact same price. Current price is
  inserted as its own amber-highlighted row (or that row amber-highlighted
  when it sits exactly on a level). Table-only (decision 11), no backend
  change — a client-side re-render of the same `levels` array. **Moved off
  instrument-detail onto Smart View the same day** (owner — "Key levels —
  last 2 sessions need to be in smart view not instrument") — see the
  `/instruments/:id/smart-view` row above; no longer rendered on the
  instrument-detail screen, so its reach narrows to INDEX (where Smart View
  itself is currently linked from). **1H/1D 50/200 MA values plotted same
  day** (owner — "Key levels — last 2
  sessions area need plot values of 50 200 1h / 1D enough only that
  values"): two more columns, **1H MA** / **1D MA** (teal / orange),
  appended after D-1/D-2 — each a plain read of the Golden Cross grid’s
  (docs/08 row above, `docs/07` §4.19) 1H/1D `fast`/`slow` values, plotted
  as their own row at their own price on the same scale — values only, no
  cross-state/regime (that stays in the Golden Cross panel itself). A slow/
  failed Golden Cross fetch, or a dated contract where it is
  `NOT_APPLICABLE`, just means no MA rows — never blocks the ladder itself. **M15 EMA column added same day** (owner — "7EMA 15 min add"): a fifth column, fuchsia, a plain 7-period EMA on the 15-minute series (`docs/07` §4.16 has the backend detail) — read straight off the key-levels response itself, no second fetch (unlike the 1H/1D columns, which do need the separate Golden Cross grid fetch).
  **CPR D1/W1 + Bollinger D1 + VWAP columns added same day** (owner — "add
  cpr daily and weekly/and bollinger upper lower middle /vwap"): three more
  columns — `CPR D1` (lime), `CPR W1` (cyan), each `TC`/`P`/`BC` from the
  existing Pivots feature's `current` daily/weekly period (`docs/07` §4.18,
  same reuse pattern as the MA columns, no backend change); `BB D1` (pink),
  the daily Bollinger `UPPER`/`MIDDLE`/`LOWER` read from the existing
  `GET /instruments/{id}/analyses?timeframe=D1` hot read, also no backend
  change; and `VWAP` (indigo), today's running session VWAP — the one
  genuinely new backend value (`docs/07` §4.16 has the full detail),
  absent from the table entirely while it's `null` (no live "today" session
  bars yet), rather than showing an empty column. The footnote paragraph
  below the ladder was extended to describe all of these in one line;
  `MaLevel`/`MA_SESSION_ORDER` were renamed to `ExtraLevel`/
  `EXTRA_SESSION_ORDER` in the same change, since the ladder now plots more
  than moving averages.
- **CPR & pivots** (`PivotsPanel`; **all instrument types**,
  `docs/07` §4.18): three columns **Daily / Weekly / Monthly**, each with a
  **Now** and a **Next** R3→S3 level ladder (price · signed distance vs last
  price · AT/NEAR tint) with the **CPR band rows** (TC / P / BC) shaded, a
  `NARROW/AVERAGE/WIDE` CPR-width chip and a `higher/lower/overlapping value vs
  prev` note. **Next** is the upcoming period's levels ("tomorrow" for daily,
  next week / month otherwise) with a `provisional` badge while the source
  period is still open and the resolved next-session date in its label. Plus the
  source period's H/L/C and a collapsible **history** table (P · TC/BC · CPR % ·
  R1/S1 · vs-prev, ~3 months). A **"Daily history: on <month> <day> · <N> yr"**
  control switches the daily history to a *same-calendar-date* table — one row
  per year (year · session · P · R1/S1 · close · ret % · close-vs-pivot ·
  R1·S1-hit), i.e. "what has 1 September done, 20 years back". A "next level up /
  down" strip picks the nearest current level across all three timeframes. Read view — computed on read from
  D1 bars, not scored; descriptive, no BUY/SELL, no target/stop.
- `INSUFFICIENT_DATA` panels show `coverage_ratio` / periods-elapsed and the
  reason.

### 4.3 Configuration
- Rendered from `GET /config/schema`.
- Sections: **Cadence**; **Market Profile** (`tpo_minutes`, `ib_periods`,
  `value_area_pct`, `partial_period_policy`, `va_expansion`, bin-size rules,
  shape thresholds; the NSE session assumption shown read-only with a note);
  **Scoring** (weights table, label bands, `min_confidence`,
  `per_analysis_params`); **Universe selection** (`max_expiries`,
  `strike_window`, `strike_step` per underlying, `rebuild_trigger`,
  `futures_rollover`); **Retention** (read-only display).
- `PATCH /config` → shows `effective_from` and the new `config_params_hash`.
- 422 `errors` mapped to fields.

### 4.4 Runs
- `GET /runs` table: `cycle_seq`, trigger, status (`SUCCEEDED/PARTIAL/FAILED`),
  timings, phase counts.
- "Trigger run" → modal (phases subset, scope). `POST /runs`; on `409` show
  "a cycle is already running" with the `Retry-After`.
- Run Detail: phase-status cards; per-instrument outcome grid; `config_snapshot`
  viewer.

### 4.5 Instrument Manager — browse / track / add / delete
- List with `q` + `instrument_type` + `is_tracked` filters; per-row
  **track / untrack** (`PATCH`).
- **Add** (collapsible form): `type` → `provider_symbol` (Upstox key) → `symbol`;
  for a derivative also `underlying` (dropdown of existing INDEX rows) + `expiry`
  + `kind`, and `strike` + `CE/PE` for an option. Quick-fill buttons for the
  known indices. `POST /instruments`.
- **`provider_symbol` autosuggest:** the field is a debounced combobox
  (200 ms) backed by `GET /instruments/catalog?q=`. The dropdown lists matching
  master rows (key · name · type · expiry · `CE/PE`, plus an "in DB" tag);
  picking one fills `provider_symbol` and every field it can derive
  (`instrument_type`, `segment`, `symbol`, `display_name`, `exchange`,
  `underlying_symbol`, `underlying_contract_key` when the underlying is an
  existing INDEX row, `expiry_date`, `expiry_kind`, `strike_price`,
  `option_type`). When the catalog reports `available: false` the field stays a
  plain text input.
- **Delete** per row → `window.confirm` (names the contract, warns it's
  irreversible) → `DELETE /instruments/{id}`. On `409` (it's an underlying) a
  second confirm offers `?force=true`.

## 5. Cross-cutting conventions

- **Number formatting:** fixed decimals per field type (prices 2, RSI 1, ratios
  2, scores 1); `en-IN` grouping; nulls render as "—".
- **Labels:** always text + icon (never colour alone); effective label is the
  primary; raw label shown only in the "clamped" note.
- **Loading / empty / error:** skeletons for tables, inline spinners for panels,
  explicit empty states with the next action, shared `<ProblemError>` for RFC
  7807.
- **Staleness:** `as_of_ts` + "updated Xs ago" everywhere. Every screen renders a
  shared **`<LastUpdated>`** (`components/LastUpdated.tsx`) beside its `<h1>`,
  wired to that screen's primary TanStack Query result(s): a live-ticking
  "updated Xs ago" from the oldest `dataUpdatedAt` on screen, a manual **↻**
  refresh, "refreshing…" while a fetch is in flight, and — where the payload
  carries its own stamp (`as_of` on OI pulse / OI movers) — a `· data HH:MM IST`
  suffix. The global `Header` keeps its separate worker-cycle age badge
  (`last_successful_cycle` — backend freshness, distinct from browser fetch age).

## 6. Project structure (planned)

```
frontend/src/
  api/  generated/        # openapi-typescript output (do not edit)
        client.ts         # typed fetch wrapper, base URL, auth header
        queries/          # TanStack Query hooks per resource
  components/ primitives/ layout/
  features/ dashboard/ instrument-detail/ series/ runs/ config/ calendar/ instruments/
  routes/
  lib/ format.ts timeframe.ts scoreBands.ts scope.ts
  charts/  # RESERVED — empty in V1
  main.tsx app.tsx
frontend/tests/  # Vitest + RTL + MSW
```

## 7. Build / run

- Dev: Vite dev server, proxy `/api` → `backend`.
- Prod (Compose): `vite build` → nginx in the `frontend` image.
- Env: `VITE_API_BASE_URL`, optional `VITE_LOCAL_API_TOKEN`.

## 8. Reserved for later (no work in V1)

Charts module; alerts UI; auth/login screens; multi-timeframe consensus view;
mobile-specific layouts (components stay responsive, no separate app).
