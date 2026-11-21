# 17 — Fyers Charges, MTF Interest & P&L Reporting

Owner-authorized 2026-10-24 — "i have fyers login i need to analysis my
trade book and Charges and MTF charges only". A new, isolated capability:
the owner's own Fyers trading account, read-only, reporting.

## Scope boundary

**In scope**: per-trade/day charge breakdown (brokerage, exchange
transaction charges, GST, STT, stamp duty, SEBI turnover charge, IPFT),
MTF interest tracking (from the Ledger Report), aggregated totals
(daily / monthly / by-instrument), equity/FNO segment filtering, and
**realised P&L** (day-wise and stock-wise).

**Scope revision, same day** — the module originally shipped with P&L
*explicitly excluded* ("Charges and MTF charges **only**"); the owner
then asked directly to "add P/L and daya wise and stock wise", a genuine
reversal of that boundary, recorded here rather than silently expanded.

**Still out of scope**: no order placement, no live positions, nothing
that suggests or recommends a trade. This is a cost/P&L *reporting*
screen, not a trading surface — nothing here conflicts with decision 15
(analytical decision-support only) because nothing here is even
analytical in the market-decision sense; it's the owner's own account
bookkeeping and historical performance, read-only throughout.

## Why a new, isolated module

Fyers is a different broker from the one already integrated (Upstox) and a
fundamentally different kind of data — the owner's own account history, not
market data for any tracked instrument. `app/fyers/` is a standalone
top-level module, a sibling to `app/gold/` and `app/astro/`, **not** under
`app/providers/` and **not** a `MarketDataProvider` implementation — it
skips the whole provider-validation-gate/capabilities/registry/factory
apparatus (decision 22) entirely, since that machinery exists specifically
for the market-data provider protocol this isn't using.

## Auth

An Individual App on Fyers' developer portal (`client_id` / `app_secret` /
`redirect_uri`) plus a daily OAuth login — same shape as the existing
Upstox integration (`app/providers/upstox/`), just a different documented
expiry: Fyers' access token expires **every day at 06:30 IST**, versus
Upstox's 03:30 IST. `analytical-fyers login` / `set-token` / `show` /
`clear` mirror `analytical-provider`'s own commands exactly. The token is
stored at `.secrets/fyers_token.json` (git-ignored), never logged.

## Data source — the Reports API

Fyers exposes three relevant reports, each date-range filterable:

- **Charges Report** — day-wise: `brokerage`, `transaction_charges`,
  `gst`, `ipft`, `sebi_toc`, `stamp_duty`, `stt`, `total`, `turnover`.
  **No symbol field** — it's day-level, not per-trade.
- **Ledger Report** — every money movement (deposits, withdrawals,
  trading charges, MTF). `transaction_type=5` is documented as "MTF
  (Margin Trading Facility)".
- **Trade History** — per-trade rows with `symbol`, `product_type`
  (`"MTF"` identifies a margin-funded trade), `trade_value`, etc.

Fyers' own docs expose these three only as SDK method calls
(`fyers.charges_history(...)`, `fyers.ledger_history(...)`,
`fyers.tradehistory(...)`), not as documented raw REST paths — unlike the
auth endpoints, which are directly documented
(`GET /api/v3/generate-authcode`, `POST /api/v3/validate-authcode`).
Owner sign-off 2026-10-24: `app/fyers/client.py` uses Fyers' own official
`fyers-apiv3` SDK for just these three calls rather than guessing at
unconfirmed paths.

**Packaging note**: `fyers-apiv3`'s own `install_requires` hard-pins
several transitive dependencies (`aiohttp==3.9.3`,
`aws_lambda_powertools==1.25.5`, `websocket-client==1.6.1`,
`setuptools==68.0.0`, and a defunct `asyncio==3.4.3` PyPI package that
predates the stdlib module and should never be installed on Python 3.12+)
that have no Python 3.13 wheel. Verified working install path: `pip
install fyers-apiv3==3.2.0 --no-deps`, then install current versions of
`requests`, `aiohttp`, `aws_lambda_powertools`, `websocket-client` (no
`asyncio` package, ever) — the synchronous (`is_async=False`) path this
project uses only needs those four at import time.

## Data handling — defensive parsing

Fyers' own documentation disagrees with its own samples in two places,
handled defensively in `app/fyers/charges.py` rather than trusted blindly:

- dates sometimes come back as an epoch-millisecond int, sometimes a
  formatted string (`"13-Jun-2025 20:05:38"` for Trade History);
- `transaction_type` is documented as an int code for the Ledger Report,
  but the docs' own sample response returns the string `"Trading"`.

`is_mtf_ledger_row()` / `is_mtf_interest_row()` / `is_mtf_trade()` are the
best reading of the docs available without a live account, and are
explicitly flagged in code for a real spot-check once credentials exist
(see Verification below) — `analytical-fyers inspect --report charges|
ledger|trades` dumps raw rows for exactly this check.

## Persistence

Three new tables (migration `0009_fyers_tables`, chained off `0008`),
entirely separate from the instrument/engine schema — no FK to
`instruments`, since Fyers' own symbol strings don't map to this app's
`contract_key` convention:

- `fyers_trades` — one row per execution (`trade_number` unique).
- `fyers_charges` — one row per `(trade_date, segment_type)`.
- `fyers_ledger_entries` — one row per ledger line; no row ID from the
  API, so `(entry_date, running_balance)` is the practical identity key
  (a monotonic running balance should differ per entry even when
  `description`/amounts repeat on the same day — a real assumption,
  flagged for a live spot-check). `is_mtf`/`is_mtf_interest` are derived
  once at sync time.

`analytical-fyers sync --start --end` pulls all three reports and upserts
(`ON CONFLICT` on each table's identity constraint, the same idiom
`app/gold/loader.py` uses). **Manual only** — the worker never touches
this, same isolation as the Gold reference series.

## Reads

Pure aggregation (`app/fyers/charges.py`, no DB/HTTP) + a DB read layer
(`app/fyers/reports.py`, mirroring `app/gold/daily.py`'s split):

- `GET /api/v1/fyers/charges?start=&end=&group_by=day|month`
- `GET /api/v1/fyers/mtf-interest?start=&end=`
- `GET /api/v1/fyers/charges/by-symbol?start=&end=` — **estimated**,
  since the Charges Report has no symbol field: each day's total is
  allocated across that day's trades in proportion to each symbol's
  share of that day's traded value. Always returned with `estimated:
  true`, never presented as Fyers' own exact per-symbol figure.

Frontend: `/fyers` (`FyersCharges.tsx`) — table only (decision 11), an
empty-state panel when nothing's synced yet, a day/month toggle, and a
charges-by-symbol panel labeled as an estimate.

## Verification

**Done without live credentials**: unit tests for every pure parsing/
aggregation function in `charges.py` (`tests/test_fyers_charges.py`,
synthetic rows matching the documented — and inconsistent — field shapes),
the OAuth helper and daily-expiry auth state machine
(`tests/test_fyers_oauth.py`, `tests/test_fyers_auth.py`, mirroring the
existing Upstox provider's own test structure); `ruff`/`black` clean;
backend suite green (825 pass); `vite build` / `vitest` clean (39/40, the
one failure the same pre-existing `dashboard.test.tsx` baseline); the API
boots with all three routes registered and fails cleanly (not a crash)
against the live DB before the migration is applied.

**Live-verified end-to-end 2026-10-24** (owner's own Fyers Individual App
+ real account): `analytical-fyers login` — the owner's first attempt
exposed a real bug in `oauth.exchange_code`'s caller, not the function
itself: the pasted App Secret had a leading `/` left over from how it was
copied alongside the App ID (`APPID/SECRET`), which silently produced the
wrong `appIdHash` and a `-5 invalid app id hash` error from Fyers — found
by asking the owner to re-confirm the secret rather than guessing further.
Also found: our own frontend (`vite preview` on the same port, `:5173`,
as the registered redirect URI) swallowed the `auth_code` via its own
router before it could be copied — worked around by stopping the
frontend for the one redirect round-trip so the browser's "can't connect"
page left the full URL, code intact, in the address bar.

`analytical-fyers inspect` against real data **confirmed every parsing
assumption without needing a fix**: `product_type == "MTF"` matches
exactly on real MTF trades; `transaction_type` *is* a free-text category
(`"Trading"`/`"Non-trading"`/`"MTF"`/`"Funds added"`), never the
documented int code 5, confirming the `is_mtf_ledger_row` text-fallback
path is the one that actually fires in practice; `is_mtf_interest_row`
correctly isolated the exact 2 real `"MTF interest for period : ..."`
rows out of 20 MTF-tagged rows (margin transfers/funding/reversals
correctly excluded) — total interest ₹487.25 (₹245.02 + ₹242.23),
hand-matched against the raw rows.

**One real bug found and fixed from live data**: `fyers_ledger_entries`'
original identity key, `(entry_date, running_balance)`, collided —
`sync` failed with `CardinalityViolation` on two genuinely different
same-day entries ("Inter Exchange Fund Transfer" credit 47.20, "Funds
added to your trading account" credit 200000) that landed on the
identical running balance by coincidence. Widened the unique constraint
to the full row content (`entry_date, transaction_type, description,
credit_amount, debit_amount, running_balance`) in the model, the
migration file, and `sync.py`'s upsert — applied directly to the live
(still-empty, since the failed sync had rolled back) table rather than a
follow-up migration, since `0009` had only ever been applied once, in
this same session, by this same change. Re-ran `sync` successfully after
the fix; a second `sync` of the identical range confirmed idempotent
(same row counts, no errors).

**Another real finding, not a bug**: the Reports API silently returns
**zero rows**, with no error, for a date range that crosses an Indian
financial-year boundary (April–March) — `2025-01-01..2026-10-24`
returned nothing, while `2026-04-01..2026-10-24` (within the current FY)
returned real data. Anyone pulling more than one FY of history needs to
call per-FY and concatenate; `app/fyers/sync.py` does not currently do
this automatically — a future enhancement, not built, since the owner's
own account only has activity within the current FY so far.

**Live result**: 119 trades, 10 charge-days (₹3,024.61 total, ₹266,765
turnover), 58 ledger entries synced for 2026-04-01..2026-10-24; `GET
/fyers/charges` and `/fyers/mtf-interest` both confirmed returning this
real data correctly through the API.

**Still pending**: a real cross-check of the above totals against Fyers'
own account statement/UI for the same period (not yet done); the
`charges/by-symbol` estimate has not yet been spot-checked against real
multi-symbol trading days.

## Equity / FNO filter (owner — "need a filter equity and FNO")

Fyers' own `segment_type` request param (1 equity, 2 equity-derivatives
"FNO") is the basis — confirmed live that the Charges Report *merges*
both segments into one row per day under the combined `segment_type=0`,
with no way to split it back apart afterwards, and that Trade History's
own response-side `segment` field uses a *different* code scheme (`10`/
`11` seen live) from the request-side filter, so it can't be decoded
after the fact either. `app/fyers/sync.py` therefore calls both reports
**twice per sync** — once per segment — tagging each stored row with the
real segment it came from, rather than trying to infer it afterwards.

This needed a new `fyers_trades.segment_type` column (migration `0010`,
chained off `0009`) and a cleanup step in `sync.py` that deletes any
stale combined `segment_type=0` charge rows left over from before this
change. `GET /fyers/charges` and `/fyers/charges/by-symbol` both gained a
`segment=all|equity|fno` query param (422 on anything else); the MTF
interest endpoint stays unfiltered (MTF funding is inherently an equity-
only facility in practice, confirmed by every live MTF row seen so far).

**A second real bug found from live data, in the same change**: an
unfiltered ("all") read can now carry *two* rows sharing one
`trade_date` (one per segment) — `charges_report`'s "day" view would
show two rows with the identical `key`, and `aggregate_by_symbol`'s
`{c.trade_date: c.total for c in charges}` dict comprehension would
silently keep only the last one seen, dropping the other segment's
charges for that date. Fixed with a new pure `merge_same_date()` in
`charges.py` (sums every charge field for same-date rows, no-op
otherwise), applied in both places. Live-verified: the real
`2026-10-08` double row (equity ₹229.05 + FNO ₹340.90) now merges to one
₹569.95 row under "all", matching the sum of the two segment-filtered
reads exactly (₹973.53 equity + ₹2,051.08 FNO = ₹3,024.61 "all" total,
cross-checked against the API directly). 3 new unit tests
(`test_merge_same_date_*`, 828 backend pass total).

## Realised P&L (owner — "add P/L and daya wise and stock wise")

A fourth table, `fyers_realized_pnl` (migration `0011`), fed from Fyers'
**Realised P&L Report** rather than re-derived from raw trade/charge
data — getting buy/sell cost-matching (FIFO or otherwise) right ourselves
would risk a wrong real-money figure, so this reads Fyers' own already-
computed `realized_pnl` per closed position directly.

**A real design problem found before writing any code**: this report's
response carries **no date field at all** — confirmed live it's one row
per fully-closed position for whatever `from_date`/`to_date` window was
queried, with same-symbol closures inside that window already aggregated
into one row (confirmed with a real two-closure day returning exactly
one row). "Day-wise" P&L is therefore only obtainable by querying **one
calendar day at a time** and treating the queried day as the close date
— there is no way to get it from a single wide-range call. `sync.py`
narrows this to one call per *(day that actually had a trade, segment)*
— reusing the Trade History data already fetched in the same sync call
to know which days need a lookup at all, since a day with zero
executions cannot have a closed position — rather than one call per
calendar day across the whole range.

Mirrors the equity/FNO split's own two-calls-per-segment pattern:
`realised_pnl(from_date, to_date, segment_type)` is called once per
(trade day, segment). New `GET /fyers/pnl?start=&end=&group_by=day|
symbol&segment=all|equity|fno`; `app/fyers/charges.py` gained
`RealizedPnl`/`parse_realized_pnl`/`aggregate_pnl_by_day`/
`aggregate_pnl_by_symbol` (pure, 7 new unit tests). Frontend: a new
"Realised P&L" panel on `/fyers` with its own day-wise/stock-wise toggle,
plus a 4th summary tile.

**Live-verified end-to-end**: `sync` fetched 19 real closed-position
rows for 2026-04-01..2026-10-24 (119 trades, 72 of them FNO, confirm
only a fraction ever actually closed out). Day-wise total
(-₹12,351.50) and stock-wise total (-₹12,351.50) cross-check to the
identical figure from two independently-aggregated views of the same 19
rows. Segment-filtered to `equity` alone: ₹1,265.00 — matching **exactly**
the `gross_pnl` Fyers' own API returned in the pre-build research probe,
an independent confirmation the parsing is correct. Backend 828 → (+7
tests) pass; `vite build`/`vitest` clean (39/40, same baseline); API and
frontend both confirmed live with the real numbers above.

## Open positions + breakeven, trade log (owner — "P&L need equity wise
some time buy at 177 qty 1000 by @ 176 500 when its goest 176.95 500
sell means i think to sell last quanty 176 dont touch new one" →
clarified: "I WANT EACH BUY NEED TO SHOW SELL ALSO NEED TO SHOW WHEN
DRAG DOP ITS MATCH WITH THAT AND NEED TO SHOW EXACT BREAK EVEN TO GET
PROFIT AFTER mtf AND CHARGES BECAUSE I M USING mtf SO EVERY DAY COUNT
CHANGES p/l AND BROKER FEE")

Two genuinely different reads, both new:

1. **Open positions, live** — `FyersReportsClient.positions()` calls
   Fyers' **Trading API** (`netPositions`), not a Reports endpoint — the
   only live (non-historical, non-paginated) call this module makes.
   Confirmed fields: `symbol`/`buyAvg`/`buyQty`/`buyVal`/`qty`/
   `productType`/`ltp`/`unrealized_profit`. Nothing is persisted —
   fetched fresh on every request, same "quote-on-read" treatment as the
   Index Constituents live quotes (`docs/15`).

2. **Trade log** — the raw buy/sell rows in chronological order, already
   synced into `fyers_trades`, with an optional `symbol=`/`segment=`
   filter so one position's own buys and sells line up for reading side
   by side. **Not** Fyers' own FIFO lot-matching — they don't expose
   per-lot closure detail, only the aggregate Realised P&L Report
   already used above — so this is deliberately just the ordered log,
   leaving which buy a given sell closed to the reader's own judgement
   (exactly what the owner's garbled worked example was asking after).

**The "exact breakeven" ask needed an explicit scoping conversation**
(`AskUserQuestion`) before writing any code: Fyers exposes neither the
*exact amount actually borrowed* per MTF position (margin vs. own-funds
split isn't a field anywhere in the API) nor *real-time unposted*
interest (it accrues daily but posts to the ledger weekly, confirmed
against real Funds/Holdings/Positions responses — there is no "accrued
so far" figure). So the breakeven **cannot** be made exactly right from
the API alone; the owner chose to enter their own MTF rate on the
screen (default 16.49% p.a., the top slab) rather than have one guessed
or hardcoded.

`app/fyers/charges.py` gained `OpenPosition`/`parse_open_position` and
`PositionBreakeven`/`estimate_position_breakeven(position, *,
days_held, interest_rate_pct, charge_rate)`:
- `days_held` comes from `reports._earliest_buy_date` — the earliest
  synced **BUY** trade for that symbol — an approximation of "when this
  lot was opened" (partial sells/re-buys mean this isn't always the
  exact lot still open; `None` when no synced buy trade is found, and
  interest is then `0` rather than guessed).
- interest is **simple** (not compounding) daily accrual on `buy_val`,
  matching Fyers' own documented convention, and is `0` outright for a
  non-MTF (`CNC`) position.
- `charge_rate` is this account's own **observed** overall
  `total_charges / total_turnover` (`reports._observed_charge_rate`) —
  not a guessed constant — applied to both the entry (already paid)
  and a hypothetical exit at the current LTP.
- `breakeven_price = (buy_val + entry_charges + interest +
  exit_charges) / qty`; `pct_move_to_breakeven` is signed — negative
  means the LTP has *already* cleared breakeven (profitable after mtf
  and charges), positive means it still needs to move up that much.

New `app/fyers/reports.py`: `_earliest_buy_date`, `_observed_charge_rate`,
`open_positions_report(session, client, *, interest_rate_pct)` (the live
glue — filters out any flat/closed leg Fyers' own snapshot might still
list at `qty=0`), `trade_log_report(session, *, start, end, symbol,
segment)`. New `GET /fyers/positions?interest_rate_pct=16.49` and `GET
/fyers/trades?start=&end=&symbol=&segment=`.

Every estimated figure is disclosed as such everywhere it appears — the
API response, the schema docstrings, and the UI (amber text + an
explanatory paragraph) — never presented as Fyers' own exact number;
`qty`/`buy_avg`/`ltp`/`unrealized_pnl` are the exception, read straight
through from Fyers.

Tests: 5 new pure (`parse_open_position`; MTF-with-interest, non-MTF
(zero interest), MTF-with-no-days-held (zero interest), zero-qty
(no divide-by-zero) for `estimate_position_breakeven`) in
`test_fyers_charges.py`; 6 new DB-marked in a new
`test_fyers_reports_db.py` (`_earliest_buy_date` / `_observed_charge_rate`
unit checks, `open_positions_report` end-to-end against seeded trades
with a fake positions client, no-matching-trade → `days_held: None`,
`trade_log_report` chronological + symbol/segment filtering) — DB-marked
tests could not be run locally this session (no `CREATEDB` on the dev
role, same standing limitation as every other DB-marked Fyers/astro test
this session; see auto-memory `astro-crosscheck.md`). Backend **837
pass**, 214 skipped (DB-marked); ruff/black clean. `tsc -p`/`vite build`
clean (zero new errors in any touched file — the pre-existing baseline
is unchanged); `vitest` 39/40 (same pre-existing `dashboard.test.tsx`
baseline failure, unrelated).

Frontend: a new always-visible "Open positions — breakeven after MTF &
charges" panel (independent of the sync-gated date-range panels below
it, since it's live, not synced) with the editable MTF-rate input; a new
"Trade log" panel inside the synced-data section, with a free-text
symbol filter, reusing the already-selected date range/segment. No
Playwright available in this session (a standing limitation, not new) —
verified instead via: `vite build`/`tsc -p` clean, the built bundle
confirmed to contain the new panel strings, the running `vite preview`
confirmed (by asset hash) to be serving that exact build, and the two
new endpoints live-curled against the real account.

**Live-verified against the real account**: `GET /fyers/positions`
returned the account's real 4 open MTF positions (NSE:NHPC-EQ,
NSE:TATASTEEL-EQ, NSE:IRCTC-EQ, NSE:HDFCBANK-EQ) with plausible
breakeven figures — hand-cross-checked NHPC's `estimated_entry_charges`
(₹801.72) against `buy_val (₹70,710) × observed_charge_rate (1.1338%)`
by hand, exact match. `GET /fyers/trades?symbol=NSE:TATASTEEL-EQ`
returned exactly the "each buy, then its sells" shape the owner asked
for: 7 BUY lots on 2026-10-08 at ₹172.51, then SELLs on 2026-10-09
(₹173.90) and 2026-10-15 (₹176.15) — directly answering the original
garbled worked example. `segment=equity` (47) + `segment=fno` (69) trade
counts sum correctly against the unfiltered range; `interest_rate_pct=150`
and `segment=bogus` both correctly `422`.

## Charges-by-symbol drill-down (owner — "CLICK EQUITY NEED DETAIL BREAK UP
BUY SELL ORDER")

Disambiguated via `AskUserQuestion` into three candidate readings (a
segment-badge jump to the Trade log, a dedicated side-by-side Equity panel,
or a click on a "Charges by symbol" row) — owner picked the row click.
Pure frontend, no backend/schema change: each symbol in "Charges by
symbol" is now a button; clicking it opens a "Buy / sell orders —
`<symbol>`" panel directly below the table, reusing the existing
`GET /fyers/trades?symbol=` endpoint (via `useFyersTradeLog`, now with an
`enabled` option so the query only fires once a symbol is actually
clicked) and splitting the returned rows client-side into two tables —
BUY orders and SELL orders — each with its own order count / total qty /
total value summary. A second click on the same symbol, or the panel's own
"close" button, collapses it. Honours whatever date range/segment is
currently selected on the rest of the screen (same query, just with
`symbol` added), so switching segment while a symbol is open re-fetches
that symbol's own orders under the new filter rather than going stale.
`tsc -p`/`vite build` clean (zero new errors); `vitest` 39/40 (same
pre-existing baseline). Confirmed the built bundle contains the new
panel's strings and the running `vite preview` serves that exact build
(asset hash matched). No Playwright available this session (a standing
limitation, disclosed rather than claiming an unmade browser check) — the
underlying data path was verified instead: `GET /fyers/trades?
symbol=NSE:TATASTEEL-EQ` (the same call the new panel makes) already
confirmed earlier this session to return the real buy-then-sell rows
(7 BUY lots @172.51 on 2026-10-08, SELLs @173.90/176.15 on 2026-10-09/
2026-10-15) that the drill-down's BUY/SELL split would correctly separate
into two tables of 7 and 2 rows respectively.

## Open positions — value totals + per-position breakeven breakdown (owner —
"NEED THIS WITH AGGRGATED ON VALUE AND WHEN I CLICK THAT NEED REALIZED AND
BREAK EVEN mtf CHARGES AND VIRUTUAL PAY OFF THIS DAYA THIS AMOUNT")

Disambiguated via two `AskUserQuestion` rounds before building, since this
message packed at least two ambiguous asks: (1) "aggregated on value" —
owner picked a **totals row across every open position** over sorting by
value or value-banding; (2) the click-detail — owner picked a **breakeven
math breakdown only**, not a what-if date/price calculator (the "virtual
payoff this day this amount" phrasing read most plausibly as a what-if
calculator, but the owner's own pick ruled that reading out — not built).

**Totals row**: a small strip above the Open Positions table sums, across
every currently-open position, total value (`Σ buy_avg × qty`), total
unrealised P&L (exact), total estimated MTF interest, and total estimated
charges (entry + exit) — all computed client-side from the same
`FyersPositionRow` fields the table already renders, no new API call.

**Per-position breakeven breakdown**: clicking a position's symbol (same
button-cell pattern as the Charges-by-symbol drill-down) opens a plain
formula table directly in the panel — buy value → + entry charges → +
MTF interest (with the days-held and the rate used) → + exit charges at
current LTP → = total cost to break even → ÷ qty = breakeven price —
unpacking numbers already returned by `open_positions_report`, no new
backend endpoint. The owner's "NEED REALIZED" was read as wanting this
position's own realised P&L too, in case it had earlier partial closes
within the selected date range while the net position stayed open — not
obtainable from the live positions call itself, so a second, independent
`useFyersPnl({ groupBy: "symbol" })` call (deliberately decoupled from the
page's own day/stock toggle, so it's always available regardless of what
that toggle is set to) looks the symbol up by its own `key`. Live-verified
this is a real, not hypothetical, case: `NSE:TATASTEEL-EQ` is simultaneously
an open position (qty 500) **and** carries a real realised P&L of
₹1,605.00 from 2 earlier partial closures in the account's actual data —
confirmed via two direct curls (`/fyers/positions`, `/fyers/pnl?
group_by=symbol`) before touching the frontend, and by hand-summing the
totals-row math against the same 4 real positions (value ₹3,15,117,
unrealised P&L −₹3,882.00, interest ₹1,076.90, charges ₹7,101.65 — all
matching the reduce logic exactly). `tsc -p`/`vite build` clean (zero new
errors); `vitest` 39/40 (same baseline). No backend/schema change at all —
pure frontend composition of data the API already returns. No Playwright
this session (standing limitation) — verified via the bundle/asset-hash
match plus the live curl cross-checks above rather than a screenshot.

## Position payoff ladder, real charge components, interest accrual ladder
(owner — "pAY OFF GRAph AND EXECUTION CHARGES AND INTEREST BREAKUP
NEEDED")

Disambiguated via three `AskUserQuestion` rounds, since this packed three
separate asks each with a real design fork: (1) the "payoff graph" is a
**table ladder**, not a rendered chart — decision 11 bars charts
everywhere outside one narrow astro-screen exception, and the owner
confirmed the table-ladder reading over asking for a new exception; (2)
"execution charges breakup" means the real charge **components**
(brokerage/exchange/GST/STT/stamp duty/SEBI/IPFT), not a per-execution
list; (3) "interest breakup" means a **day-by-day accrual ladder**, not
just restating the lump formula.

New pure functions in `app/fyers/charges.py`:
- `symbol_charge_components(charges, trades, symbol)` — generalises
  `aggregate_by_symbol`'s own day-level proportional allocation from one
  `total` figure to every real component, for one symbol's own trades.
  Still an estimate (no symbol field in the Charges Report) but every
  component is a real, already-synced number, just reallocated.
- `component_mix(charges)` + `split_lump_charge(mix, lump)` — the
  account's own overall proportion of each component, used only to
  approximate a **hypothetical future exit's** charge split (there is no
  real Charges Report row for a trade that hasn't happened yet) —
  deliberately kept distinct from the entry side's real reallocation, and
  disclosed as such in both the API response and the UI.
- `interest_accrual_ladder(buy_val, days_held, interest_rate_pct)` —
  day-by-day simple MTF interest, one row per day with a running
  cumulative total. **Caught and fixed a real precision bug while
  writing its own test**: the first cut accumulated the cumulative total
  via repeated `+=`, which re-rounds Decimal's 28-significant-digit
  context at every step and drifted from the single-shot lump formula
  (`buy_val × rate × days / 365`) by a tiny amount at the 28th digit —
  financially meaningless but needlessly inexact. Fixed by computing
  `cumulative = daily × day` directly instead of accumulating, which is
  both exact and simpler.
- `build_payoff_ladder(position, days_held, interest_rate_pct,
  charge_rate, steps, price_range_pct)` — mirrors the option Strategy
  Builder's own payoff-ladder shape (decision 11): net payoff (gross P&L
  minus entry charges, MTF interest accrued so far, and a hypothetical
  exit's own charges) across a price range centred on the current LTP,
  with the exact current-LTP and breakeven-price rows always included as
  their own explicit rows (not merely approximated by the nearest
  evenly-spaced one). **A known, disclosed residual, not a bug**: the
  `is_breakeven` row's `net_payoff` is not exactly zero — live-verified
  on real NIFTY data it came out to −₹40.03, not ₹0 — because
  `estimate_position_breakeven`'s own breakeven-price formula (shipped
  earlier the same day) fixes the hypothetical exit charges at the
  *current LTP* rather than solving self-consistently for the exact price
  where profit is zero; reusing that already-shipped formula rather than
  silently changing its behaviour. Tests deliberately checked row-internal
  consistency and the presence of exactly one current/breakeven row each,
  not a "net payoff ≈ 0" assertion that would have been wrong.

New `app/fyers/reports.py::position_detail_report(session, client, *,
symbol, interest_rate_pct)` ties all three together for one open
position (`None` when the symbol isn't currently open, mapped to a
`404`); new `GET /fyers/positions/detail?symbol=&interest_rate_pct=`.
Tests: 16 new pure (`test_fyers_charges.py`, covering every new function
including the precision-bug regression) + 2 new DB-marked
(`test_fyers_reports_db.py`) — backend **848 pass** (was 837, +11 net —
some of the 16 new pure tests landed in the pass count, DB-marked ones
in the skip count); ruff/black clean.

Frontend: the existing per-position click-through ("Breakeven breakdown")
now fetches this new endpoint instead of only reading fields already on
the Open Positions row, adding: a side-by-side entry/exit charge
components table, a scrollable day-by-day interest accrual table, and a
`PayoffLadder` table component (mirrors the Strategy Builder's own
`Ladder`/`PayoffBar` CSS-diverging-bar pattern exactly — same colours,
same "loss ◂ ▸ profit" bar, current-LTP and breakeven rows tinted and
tagged) rather than a chart. `tsc -p`/`vite build` clean (zero new
errors); `vitest` 39/40 (same baseline). Live-verified against the real
account: `GET /fyers/positions/detail?symbol=NSE:TATASTEEL-EQ` returned
a full breakdown (entry charges ₹724.29 reallocated across this
symbol's own real multi-day buy history, exit charges ₹950.53
approximated from the account's own component mix, a 16-row interest
ladder summing exactly to the ₹613.27 lump figure, and a 12-row payoff
ladder with exactly one `is_current` and one `is_breakeven` row); `404`
confirmed for a symbol that isn't an open position, `422` confirmed for
a missing `symbol` param and an out-of-range interest rate. No
Playwright this session (standing limitation) — verified via the live
curls above plus the built bundle/asset-hash match.

## MTF buy/sell ladder replaces "earliest buy ever" as the days-held basis
(owner — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS
CALCULATED ?" then, after an `AskUserQuestion` on how to fix it, "I WANT
TO TELL BUYING AND SELLING mtf LADDER")

The owner's question exposed a real, previously undisclosed gap: `days_held`
(and therefore interest) was based on `reports._earliest_buy_date` — a plain
`MIN(traded_at)` over every BUY trade **ever synced** for that symbol. Two
concrete problems: (1) it ignored quantity entirely, so one share bought on
day 1 and 999 bought on day 15 both counted as "day 1"; (2) it never reset,
so a symbol that was fully exited and later re-entered would still date its
interest from the original, long-closed round-trip.

Offered three fix directions via `AskUserQuestion`; the owner's own
follow-up reframed it into a fourth, better one: don't just fix the hidden
number, **show the ladder it should be built from**. New pure
`app/fyers/charges.py::build_mtf_ladder(trades, symbol)` walks a symbol's
full trade history chronologically as a **moving-average-cost ledger** —
each buy updates the running average weighted by that trade's own quantity
(correctly handling genuinely different entry times/prices); a sell reduces
the running qty without touching the average (standard moving-average-cost
convention); `held_since` is the trade date that most recently brought the
qty up from flat, reset to `None` the instant a sell brings it back to
flat — so a later re-entry gets its own fresh date rather than inheriting
one from an earlier, fully-closed cycle. `current_holding_since(ladder)`
reads this off the ladder's last row and is now the sole days-held basis
in both `open_positions_report` and `position_detail_report`, replacing
`_earliest_buy_date` (removed outright — not kept as a parallel path).

New `GET /fyers/positions/detail` field `mtf_ladder: list[{traded_at,
side, qty, price, value, running_qty, running_avg_cost, running_value,
held_since}]` — the full reconstruction, not just the final number, so
the owner can see exactly how `days_held` was derived.

Tests: 6 new pure (`test_fyers_charges.py`) covering multi-tranche
weighting, sell-doesn't-change-average, the full-exit/re-entry reset
(the exact bug), symbol filtering, and `current_holding_since`'s
flat/empty cases; 1 DB-marked test removed (`_earliest_buy_date`, now
gone) and 1 new DB-marked end-to-end test
(`test_days_held_uses_the_current_holding_streak_not_the_earliest_ever_buy`)
seeding a genuine round-trip-then-re-entry and asserting `days_held` comes
out to ~3 days (since the re-entry), not ~200 (since the original,
long-closed entry) — through both `open_positions_report` and
`position_detail_report`. Backend **854 pass** (was 848); ruff/black clean.

**Live-verified against the real account, and a real sync gap was caught
and fixed in the process**: `GET /fyers/positions/detail?
symbol=NSE:TATASTEEL-EQ` initially reconstructed a ladder ending at qty 250
@ ₹172.51 — inconsistent with the live Positions call's qty 500 @ ₹169.68.
Investigated via `analytical-fyers inspect --report trades` straight
against Fyers' own API (bypassing our DB) rather than assuming a bug in
the new code, and found an 11th trade (2026-10-23, BUY 250 @ ₹166.85) that
simply hadn't been synced yet — algebraically predicted first
(`250×172.51 + 250×X = 500×169.68 → X ≈ 166.85`) then confirmed exactly
against the raw API response. Ran `analytical-fyers sync --start
2026-10-01 --end 2026-10-24` to pick it up; the ladder's final row then
came out to **running_qty 500, running_avg_cost 169.68 — matching Fyers'
own live `buy_avg` to the cent**, a strong independent cross-check that the
moving-average reconstruction is mathematically correct. `held_since`
correctly stayed `2026-10-08` through the 2026-10-23 buy (the qty never
hit zero in between, so it's one continuous streak, not a reset case) —
the reset behaviour itself was validated separately via the synthetic
DB test above, since this real account's own trade history doesn't happen
to contain a full exit/re-entry cycle. This also means the ladder (and
`days_held`) are only as fresh as the last `analytical-fyers sync` —
flagged as a standing caveat, not fixed with an auto-sync (sync stays
manual/on-demand per this module's existing scope).

Frontend: a new "Buying & selling — MTF ladder" table in the position
breakdown panel (between the charge-components tables and the interest
accrual ladder, since it's what the interest ladder's own `days_held`
is now based on) — one row per trade with the running qty/avg
cost/held-since, a BUY/SELL badge, "flat" shown in place of the running
average once qty hits zero. `tsc -p`/`vite build` clean (zero new
errors); `vitest` 39/40 (same baseline). No Playwright this session
(standing limitation) — verified via the bundle/asset-hash match plus
the live curls above.

## Split-fill orders collapsed into one row (owner — "I EXECUTED ONE BUT
ITS SPILITTED 7")

Pasted a real brokerage figure from the entry-charges breakdown
(₹345.62) asking how it was computed — answered by reconstructing it
live from the real per-day brokerage totals and TATASTEEL's own
trade-value share of each contributing day (284.86 + 20.00 + 20.00 +
20.76 = 345.62, cross-checked against the actual Charges Report rows
and Trade History, not just trusted from the function's own output).
That investigation surfaced the real question here: the 2026-10-08 buy
showed as **7 separate trade rows**, all at the identical price
₹172.51, moments apart.

Checked this directly against Fyers' own raw API (`analytical-fyers
inspect --report trades`) rather than assuming a parsing bug: all 7
rows share the **identical `orderNumber`** (`26100800311564`) but 7
distinct `tradeNumber`s — Fyers' Trade History reports one row per
**exchange fill**, not per order; a single order can be matched against
several counter-orders in the order book, each becoming its own trade
record even though it is economically one action. `trade_number`
(the sync upsert's own identity key) is correctly unique per fill —
this was never a sync bug, just a reporting granularity the UI hadn't
accounted for.

New pure `group_fills_by_order(trades) -> list[GroupedOrder]`
(`app/fyers/charges.py`) collapses every fill sharing one
`order_number` into a single logical order: total qty, a
quantity-weighted average fill price (exact even when fills land at
different prices, not just when they happen to match like the live
7-fill example), and a `fill_count` disclosing how many fills it took.
`build_mtf_ladder` now groups fills into orders **before** walking the
moving-average state machine — a weighted average is associative, so
this changes nothing about the final running qty/cost, only removes the
clutter of several same-moment, same-price fills appearing as separate
ladder steps. `trade_log_report` does the same for the Trade Log /
buy-sell-order drill-down. `_earliest_buy_date`-era concerns don't
apply here — this is purely a display/aggregation layer on top of
already-correct underlying data.

New `fill_count` field on `GET /fyers/trades`' items and `GET
/fyers/positions/detail`'s `mtf_ladder` rows. Tests: 6 new pure
(`group_fills_by_order` weighting/collapsing/pass-through,
`build_mtf_ladder`'s own use of it) — **also caught and fixed a latent
bug in the existing MTF-ladder test helper while adding these**: `_t()`
hard-coded the same literal `order_number="O"` for every synthetic
trade it built, so the *existing* multi-tranche/reset-on-exit tests had
been silently grouping every one of their own trades into a single
fake "order" the moment `build_mtf_ladder` started grouping by order —
fixed by giving `_t()` a distinct default order number per call unless
a test explicitly passes one to simulate shared fills. Plus 1 new
DB-marked end-to-end test seeding the exact live shape (one order, two
fills, same day/price) through both `trade_log_report` and
`position_detail_report`. Backend **860 pass** (was 854); ruff/black
clean. `tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline).

**Live-verified against the real account**: re-fetching
`NSE:TATASTEEL-EQ`'s detail after the fix collapsed the 11 raw fills
down to exactly **4 real orders** — 2026-10-08 BUY 1000 @172.51
(`fill_count: 7`), 2026-10-09 SELL 500 @173.90 (`fill_count: 2`),
2026-10-15 SELL 250 @176.15 (1 fill), 2026-10-23 BUY 250 @166.85 (1
fill) — with the final running average cost still coming out to
169.68, exactly matching Fyers' own live `buy_avg` as before (grouping
fills didn't change the math, only the row count, exactly as the
associativity reasoning predicted). `GET /fyers/trades?
symbol=NSE:TATASTEEL-EQ` confirmed the same 4-row collapse. Frontend: a
new **fills** column on the Trade Log table, the buy/sell-orders
drill-down tables, and the MTF ladder table — a plain "1" in muted grey
when unsplit, a highlighted badge with the real count when an order was
split; column headers relabelled "price" → "price (avg)" throughout to
make clear it's now a weighted average, not one fill's own price.

## Order P/L ladder — Buy/Sell charges, MTF charges, MTF interest, FIFO
P/L, per order (owner, pasting a mock table)

Resolved via a three-part `AskUserQuestion`: a **new dedicated view**
(not merged into the MTF ladder's own columns); "Buy/Sell Charges" =
this order's own **real** reallocated charges (not a flat guess); P/L
attributed via **FIFO** matching against the symbol's own order history
(our own reconstruction — Fyers does not expose per-lot FIFO detail).
The exact column meanings beyond the owner's literal labels were worked
out from the mock's own pattern — "MTF Charges" populated only on BUY
rows, blank on SELL rows — and confirmed empirically against the real
ledger first: `GET /fyers/mtf-interest` showed no distinct real "MTF
charges" ledger line item at all, only interest (posted weekly,
confirmed real) and pure fund-transfer bookkeeping rows (margin
extended/reversed/released — not charges). So "MTF Charges" reads as a
**forward-looking exit-charge estimate** for whatever's still open from
that buy order, mirroring the already-existing `exit_charges` concept
on `position_detail_report` but at per-order/per-lot granularity.

New pure `build_order_pnl_ladder(all_charges, all_trades, symbol, *, ltp,
interest_rate_pct, charge_rate, today)` in `app/fyers/charges.py`:
walks this symbol's own orders (via `group_fills_by_order`) in
chronological order, maintaining a FIFO queue of open buy lots — a sell
consumes the oldest lot(s) first, one chunk at a time. For each chunk
matched:
- `realized_pnl` (on the **sell** row) sums `(sell_price - lot_buy_price)
  * qty_matched` across every chunk that sell closed.
- `interest` is accrued **per chunk**, only for as long as that specific
  chunk was actually outstanding — a chunk closed early by a later sell
  stops accruing at that sell's own date, not the buy order's whole
  lifetime; shown on **both** the buy row (the chunk's origin) and the
  sell row (as the interest cost of the funding it closed out,
  deliberately an informational duplicate, not double-counted into any
  account total).
- Whatever remains **unmatched** at the end of the walk is this buy
  order's own still-open qty: `unrealized_pnl` = `(ltp - lot_buy_price) *
  remaining_qty`, `exit_charges_estimate` = `remaining_qty * ltp *
  charge_rate`, both `0`/blank once a buy order is fully closed.
- `charges` (both sides) reallocates that order's own day's real,
  already-posted Charges Report total by **that order's own** trade-value
  share of the day — the same method `symbol_charge_components` already
  uses for a whole symbol-day, now at order granularity (so two orders of
  the same symbol on the same day correctly split that day's real charge
  between them, rather than both claiming the symbol's full day share).
- Non-`MTF` orders (e.g. `CNC`) accrue no interest.

New `app/fyers/reports.py::order_pnl_ladder_report` (same "requires an
open position, for its live LTP" precondition as `position_detail_report`
— `None`/404 otherwise) and `GET /fyers/positions/order-pnl?symbol=&
interest_rate_pct=`.

Tests: 5 new pure (`test_fyers_charges.py`) — a **golden hand-computed
FIFO scenario** (two buy lots at different prices/dates, one sell
partially closing the first lot and fully the second, every
realized/unrealized/interest figure independently recomputed by formula
in the test, not just trusted from the function's own output), the
per-order day-value-share charge split, non-MTF zero-interest, a sell
exceeding known buy history not crashing, and the exit-charge-estimate
formula — plus 2 new DB-marked end-to-end tests. Backend **865 pass**
(was 860); ruff/black clean.

**Live-verified against the real account, fully hand-cross-checked**:
`GET /fyers/positions/order-pnl?symbol=NSE:TATASTEEL-EQ` against the
same real 4-order history (08-Oct BUY 1000 @172.51, 09-Oct SELL 500
@173.90, 15-Oct SELL 250 @176.15, 23-Oct BUY 250 @166.85, LTP 167.55) —
every figure hand-recomputed independently and matched exactly:
realized P/L ₹695.00 and ₹910.00 on the two sells
(`(173.90-172.51)×500` / `(176.15-172.51)×250`); the 08-Oct buy's open
qty correctly down to 250 (1000 − 500 − 250) after FIFO, unrealised
−₹1,240.00 (`(167.55-172.51)×250`); the 23-Oct buy's open qty 250,
unrealised +₹175.00; both buys' remaining 250+250=500 summing exactly
to the live position's own qty; the 08-Oct buy's interest (₹526.07)
decomposing into three independently-verified pieces — the 500-share
chunk's 1-day interest (₹38.97, matching the 09-Oct sell row's own
displayed interest exactly), the 250-share chunk's 7-day interest
(₹136.39, matching the 15-Oct sell row), and the still-open 250 shares'
18-day-and-counting interest (₹350.72) — summing to ₹526.08 (rounding);
charges per order cross-checked against the day-level Charges Report
totals × each order's own trade-value share. `404`/`422` confirmed live
for a non-open symbol and a missing `symbol` param. `tsc -p`/`vite
build` clean; `vitest` 39/40 (same baseline). No Playwright this
session (standing limitation) — verified via the bundle/asset-hash
match plus the exhaustive live hand-cross-check above.

## Per-day interest column + the Order P/L ladder becomes the default view
(owner, pasting a refined mock table with a new "Per day intetest"
column — "like this needed all need to hide")

Two changes, the second resolved via `AskUserQuestion`:

1. **`per_day_interest`** — a new field on `OrderPnlRow`/
   `GET /fyers/positions/order-pnl`: for a BUY order with qty still
   open, today's own **going-forward daily** interest rate on that open
   qty (`open_qty × buy_price × rate% / 365` — a one-day slice, distinct
   from the cumulative `interest` total already on the row); `0`/blank
   on sell rows, fully-closed buy rows, and non-MTF orders.
2. **"all need to hide"** — owner picked **collapse, not delete**: the
   breakeven breakdown table, the entry/exit charge-components tables,
   the MTF ladder, the interest accrual ladder, and the payoff ladder
   all now sit behind a single "show ... details" toggle (default
   collapsed); the **Order P/L ladder stays always visible** — it's the
   one view that now carries charges, MTF charges, interest, P/L and
   unrealised all in one place, making the other sections redundant for
   routine use while keeping them one click away rather than deleting
   working, already-cross-verified code.

Tests: 3 new pure (`test_fyers_charges.py`) — the per-day formula on an
open lot, zero on a fully-closed buy and on sell rows, zero for a
non-MTF order. Backend **867 pass** (was 865); ruff/black clean.
`tsc -p`/`vite build` clean (confirmed the JSX restructuring — wrapping
five existing sections behind one toggle state while leaving the Order
P/L ladder unwrapped — compiles correctly, since a build failure would
have surfaced any mismatched fragment/tag immediately); `vitest` 39/40
(same baseline).

**Live-verified against the real account**: `per_day_interest` for
`NSE:TATASTEEL-EQ`'s two open lots came out to ₹19.48 (08-Oct, 250
shares @172.51) and ₹18.84 (23-Oct, 250 shares @166.85) — both
hand-recomputed independently and matched exactly
(`250×172.51×0.1649/365` / `250×166.85×0.1649/365`). Confirmed in the
built bundle and the running preview serves that exact build (asset
hash matched). No Playwright this session — the collapse/toggle's
actual rendered behaviour (default-collapsed, Order P/L ladder visible
underneath, toggle reveals the rest) was not screenshot-verified in a
browser, only confirmed to compile and build cleanly; flagged rather
than claimed as visually checked.

## Options (FNO) cross-check + display temporarily restricted to equity
(owner — "hope check all the charges once equity and options?" then
"will plan can u please remove option data now")

First, a real-data cross-check the owner asked for: pasted a real
day-wise equity charges table (8 days) straight from Fyers; every field
matched our own synced `GET /fyers/charges?segment=equity` exactly. Also
independently confirmed a consistent **GST = 18% × (brokerage +
transaction charges)** across all 8 rows (the real Indian regulatory
formula, not something to reverse-engineer further) — answering the
owner's own "3.67 ratio" question (no such ratio found; the real,
confirmed one is 18% GST). Separately confirmed the FNO segment's own 3
synced days are internally consistent at the same ~18% GST ratio (no
owner-supplied FNO source table to cross-check field-by-field against,
unlike equity).

"Remove option data now" was disambiguated via `AskUserQuestion` — real
stakes ranged from a UI change to a DB deletion to (worst case) a live
trading action, so this was not guessed at. Owner picked: **display
only, don't delete, will revisit later**. Pure frontend change, no
backend/schema/sync touched: the shared `segment` filter that drives
Charges by day/month, Charges by symbol, Realised P&L, and Trade Log
now defaults to, and can only be set to, `"equity"` — the `"all"`/
`"fno"` `<option>`s are commented out (not deleted) in the `<select>`,
with an inline comment on exactly how to restore them when the owner
wants options display back. Already-synced FNO rows are untouched in
the database. Open Positions wasn't touched — the owner currently has
no open option positions (all four live positions are `-EQ` symbols),
so there was nothing to hide there; flagged as a gap to close later if
an option position is ever opened while this restriction is in effect.
`tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline); confirmed
in the built bundle and the running preview serves that exact build
(asset hash matched). No backend restart needed (display-only change).

## Manual trade entry for not-yet-synced fills, and a real FIFO-sequencing
bug fixed along the way (owner — "Today sold tata stell not reflecting"
→ confirmed as a Fyers Trade-History reporting lag → "yes then only
average will work out")

**The reporting-lag finding**: a real sold position's qty had already
dropped on the live Positions call, but `analytical-fyers inspect
--report trades` against Fyers' own raw API returned **zero rows** for
that date — not a sync bug, Fyers' own Trade History report simply
hadn't posted the fill yet (confirmed again days later for a second
symbol). The owner's own fix: let them enter a trade Fyers hasn't
posted so it still FIFO-matches for averages/open-qty in the meantime.

New pure `parse_manual_trade_leg(leg, *, symbol, segment_type, index)`
in `app/fyers/charges.py` builds a synthetic `Trade` (`is_manual=True`,
a `MANUAL-...` synthetic trade/order number) from a plain
`{traded_at, side, qty, price}` dict. `Trade` and `GroupedOrder` both
gained an `is_manual` field; `build_order_pnl_ladder` merges manual legs
into the real synced trades for the FIFO walk (so they close real open
lots exactly like a real fill) but **excludes** them from
`value_by_date` (so they can't dilute a *real* order's own day-value
charge share) and always reports `charges: 0` for them (no real Charges
Report row exists for a trade Fyers hasn't posted). New
`order_pnl_ladder_report(..., manual_trades: list[dict] | None)` parses
and merges them per-request — **nothing is persisted**; the caller has
to keep re-supplying a manual leg until the real sync catches up.

**A genuine, pre-existing correctness bug found and fixed while building
this** (not introduced by the manual-trade feature — the manual trade
only perturbed an already-fragile ordering and exposed it): inserting
the manual leg changed the **relative order of two unrelated, already-
synced real sells**, and their realised P/L figures changed with it.
Root cause: `Trade.traded_at` is date-only (the `fyers_trades.traded_at`
DB column is `Date`, never `DateTime` — the real fill time was never
persisted in the first place), so whenever a symbol has two of its own
orders on the identical calendar date, nothing determined which one was
actually first; `group_fills_by_order`'s final sort silently depended on
the DB's own row-return order, which is not a documented guarantee.
Confirmed live on real NHPC data: two real sells both landed on
2026-10-21, 09:22 and 09:28. Fixed with a new `_order_sort_key(order_
number)` tiebreaker — Fyers' own order numbers are observed to be
chronologically increasing within a day (confirmed: `26102100024603` at
09:22 < `26102100025828` at 09:28) — applied as a secondary sort key in
`group_fills_by_order` (`(date, order_number)`) and in `build_mtf_ladder`'s
own re-sort; unparseable order numbers (manual legs' synthetic ids) sort
last within their date, consistent with "most recent information for
that date." A real schema fix (persisting the actual fill timestamp)
would be more robust than relying on an undocumented ID-ordering
convention, but needs a migration the owner would have to apply — this
tiebreaker ships now, a schema-level fix is a candidate for later.

New `GET` → **`POST /fyers/positions/order-pnl`** (symbol/
interest_rate_pct moved into the body alongside `manual_trades`, mirroring
the option Strategy Builder's own "stateless POST because of a body"
precedent exactly) — `FyersManualTradeLeg`/`FyersOrderPnlLadderRequest`
schemas; `FyersOrderPnlRow` gains `is_manual`.

Tests: 7 new pure (`test_fyers_charges.py`) — `parse_manual_trade_leg`
shape + case-insensitive side parsing, a manual leg FIFO-closing a real
lot with `charges: 0`, a manual leg *not* diluting a real order's own
charge share, and — the regression test for the sequencing bug itself —
`group_fills_by_order` breaking a same-date tie by order number (fed the
two real inputs in reverse to prove it isn't relying on input order), a
manual order sorting last within its date, and a full
`build_order_pnl_ladder` same-date-FIFO regression shaped exactly like
the real NHPC data. Plus 2 new DB-marked end-to-end tests. Backend
**874 pass** (was 871); ruff/black clean.

**Live-verified against the real account, multiple ways**: re-ran the
same NHPC read three times (with and without the manual leg) and got
**identical, correct** figures every time post-fix — the 10-21 sells'
realised P/L (−₹1,130.00 closing the 73.15 lot, +₹790.00 closing part of
the 71.07 lot) stayed stable across all three calls, where before the fix
they had silently swapped and changed value between calls. The manual
leg (SELL 500 @70.62) correctly FIFO-matched against the right remaining
lot (the 71.07 lot's own leftover 500, not the newer 69.3 lot) —
realised exactly `(70.62−71.07)×500 = −₹225.00`; its `charges` came back
`0`, as designed. `404`/`422` confirmed live on the new POST endpoint
for a non-open symbol and an out-of-range interest rate. `tsc -p`/
`vite build` clean; `vitest` 39/40 (same baseline); confirmed in the
built bundle and the running preview serves that exact build. Frontend:
an amber "add a trade Fyers hasn't posted yet" form above the Order P/L
ladder (date/side/qty/price + add), a removable pending-legs list
persisted to `localStorage` per symbol (same precedent as the Strategy
Builder's own saved-legs storage — nothing server-side), and `is_manual`
rows in the ladder itself tinted amber with an "unconfirmed" tag.

## MTF funding & interest — real ledger (owner, pasting a real day-by-day
"Funding added / (reversed) / Estimated cumulative funding / Daily
interest / Cumulative interest" table — "like this needed")

A genuinely different, more real-ledger-grounded interest model than the
per-order FIFO reconstruction used in the Order P/L ladder above. Every
value in the owner's pasted table was traced back to real, already-
synced ledger rows: new `is_mtf_funding_row(description)` matches
**only** "MTF funding amount for ..." (credit, new margin extended) /
"MTF funding amount reversed" (debit, margin released back) — a
deliberately **narrower** match than the existing `is_mtf_ledger_row`,
which also catches internal "Margin Transfer Dr/Cr ... Mrg And M2m" /
"... Excess Mrg Released" bookkeeping rows that are **not** changes to
the account's own funded balance (confirmed by checking every funding-
delta value in the pasted table against the real ledger — they matched
the narrower set exactly, not the broader one).

New pure `build_mtf_funding_ledger(entries, *, interest_rate_pct, start,
end)` in `app/fyers/charges.py`: one row per **calendar day** across the
whole range (every day, not just funding days — matching the owner's
own table), each with that day's real funding delta, the running real
**cumulative funded balance**, and simple daily interest on that
balance accumulated into a running cumulative total. Fyers' own ledger
carries **no symbol field at all** — this is necessarily **account-
wide**, covering every MTF position combined, not one symbol; a
genuinely different scope from the Order P/L ladder's own per-symbol
FIFO reconstruction, which is why it's a new supplementary panel rather
than replacing anything (owner confirmed via `AskUserQuestion`).

New `app/fyers/reports.py::mtf_funding_ledger_report` (reuses
`_load_ledger_entries` + the existing `mtf_interest_total` for a
`real_posted_interest_total` figure shown alongside, for context — the
two are **not** expected to match exactly: Fyers' own real interest uses
its own slab-based rate and exact intraday balances this reconstruction
can't see). New `GET /fyers/mtf-funding-ledger?start=&end=&
interest_rate_pct=`, `FyersMtfFundingDayRow`/`FyersMtfFundingLedgerResponse`
schemas.

Tests: 4 new pure (`test_fyers_charges.py`) — `is_mtf_funding_row`'s
narrower match (including the two documented false-positive cases from
the broader `is_mtf_ledger_row` it's deliberately distinct from), a
golden cross-check against the owner's own real pasted table (every real
funding entry from 08-Oct through 26-Oct, `cumulative_funding` matched
**exactly** — it's a sum of real numbers, no ambiguity — `daily_interest`/
`cumulative_interest` matched within a tolerance hand-derived by
independently recomputing the whole series and measuring the actual gap,
not guessed: the owner's own spreadsheet evidently rounds each day's
interest to 2dp *before* summing into the cumulative total, the exact
rounding-accumulation error this module's own `interest_accrual_ladder`
fix earlier the same day deliberately avoids by keeping full Decimal
precision throughout and only rounding for display — the drift compounds
from ~1 cent on day one to ~24 cents by day 19 of this real range, both
confirmed by hand before picking the test's tolerance), and a no-entries
edge case. Backend **877 pass** (was 874); ruff/black clean.

**Live-verified against the real account**: `GET /fyers/mtf-funding-
ledger?start=2026-10-08&end=2026-10-26&interest_rate_pct=16.49` returned
all 19 real days, `cumulative_funding` matching the owner's own pasted
figures exactly at every spot-checked date (₹1,72,510.00 → ₹86,255.00 →
₹1,16,277.50 → ₹1,94,548.75 → ₹3,15,111.25), and
`real_posted_interest_total: 487.25` — exactly the sum of the two real
MTF interest postings already confirmed earlier this session (₹245.02 +
₹242.23). `422` confirmed live for an out-of-range interest rate.
`tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline); confirmed in
the built bundle and the running preview serves that exact build.
Frontend: a new "MTF funding & interest — real ledger" panel (explicitly
labelled account-wide, not per-symbol) alongside the existing "MTF
interest entries" panel, reusing the page's own shared date range and
interest-rate input; funding deltas shown signed/coloured
(green = added, red = `(reversed)` in parens matching the owner's own
table convention), the real posted-interest total disclosed inline for
cross-reference.

## Manual lot-pairing override + a separate what-if calculator (owner,
pasting the Order P/L ladder's own real NHPC output — "i want to pair
this 71.07-72.02 to match" / "i want to pair this 69.3 to 72.65 to match
manual or also ok")

Two different requests disambiguated via `AskUserQuestion` before
building either: the owner's own pasted ladder had FIFO closing the
10-21 sell @72.02 against the *older* 73.15 lot, and the owner wanted it
closed against the *newer* 71.07 lot instead — asked whether that meant
"switch the whole ladder to LIFO" or "let me manually pick each pair
myself"; owner picked **manual**. Separately, the owner's second line
pinned a buy that happened *after* the sell it was meant to close
(10-23 BUY @69.30 against the 10-21 SELL @72.65) — chronologically
impossible under any real accounting method, so asked whether that was a
typo or a genuine want; owner confirmed it's a **hypothetical "what if"**,
to be shown separately, never applied to the real ladder.

**1. Manual pairing override** — `build_order_pnl_ladder` gains an
optional `manual_pairs: list[ManualPair] | None` parameter (`ManualPair`
= `{buy_order_number, sell_order_number, qty}`, `qty=None` meaning "as
much of that lot as this sell needs/has"). Grouped by sell order
(`manual_by_sell`); when the chronological FIFO walk reaches a pinned
sell, its pin(s) are applied first — searching `lots` by
`buy_order_number` rather than assuming it's the head of the list, since
the whole point is to target a lot that *isn't* necessarily the oldest
open one — and only whatever quantity (if any) is left over on that sell
then falls through to the regular oldest-lot-first FIFO, so a sell can be
partially pinned and partially auto-matched. A pin naming a buy lot
that's already fully closed by that point is silently skipped, same
defensive convention as a sell exceeding all known buy history. This
never fabricates a pairing between orders that didn't both really
happen — both the sell and the buy must already be real (or manual-leg)
orders; it only re-targets *which* open lot a real sell's own realised
P&L is attributed to. New `OrderPnlRow.manual_pair_applied: bool` flags
every order (buy or sell) whose own match came, at least partly, from a
pin — separate from `is_manual` (an owner-entered not-yet-posted trade),
since a pin can apply to two entirely real, already-synced orders.

New `parse_manual_pair(dict) -> ManualPair` (coerces order numbers to
strings, `qty` to `int | None`). `order_pnl_ladder_report` gains
`manual_pairs: list[dict] | None`, parsed and threaded into
`build_order_pnl_ladder` alongside the existing `manual_trades`. Schema:
new `FyersManualPair` (`buy_order_number`, `sell_order_number`,
`qty: int | None`), `FyersOrderPnlLadderRequest.manual_pairs`,
`FyersOrderPnlRow.manual_pair_applied`. The POST stays stateless — pins
are re-supplied on every request from browser `localStorage`
(`fyers-manual-pairs`, keyed by symbol), same precedent as
`manual_trades`.

Tests: 6 new pure (`test_fyers_charges.py`) — `parse_manual_pair`
coercion; the owner's own exact NHPC shape with the pin applied (sell
72.02 fully closes the newer 71.07 lot instead of the older 73.15 lot,
and the *other* sell, 72.65, correctly falls through to ordinary FIFO
against whatever's left — proving a pin on one sell doesn't silently
affect a sell with no pin of its own); a partial-`qty` pin leaving the
remainder to FIFO; an unknown/already-closed buy order name silently
skipped (not an error); `manual_pair_applied` defaulting `False` when no
`manual_pairs` are given at all. Backend **881 pass** (was 877, +4 net —
a mapping/import test and a default-ladder structural test don't add
new logic paths but round out the suite); ruff/black clean (one B023
"function defined in loop references loop variable" catch — the
original draft's inner `_apply_match` closed over the outer `for o in
orders` loop variable `o`; even though it was always called synchronously
within the same iteration (safe in practice), fixed properly by passing
`sell_order` as an explicit parameter instead of relying on the closure,
removing the lint warning and the `nonlocal` it also needed).

Frontend: a new sky-blue "Pin a sell to a specific buy lot" box above the
Order P/L ladder (buy-order / sell-order selects populated from the
ladder's own current rows, optional qty, add/remove list — same
`localStorage`-per-symbol pattern as the manual-trade-entry box above
it, just a distinct key and colour so the two kinds of override read
apart); rows in the ladder itself affected by a pin are tinted sky-blue
with a "paired" tag (`is_manual`'s amber tint still wins when both would
apply, since that's the rarer, more surprising state).

**2. What-if calculator** — a new `WhatIfPairing` component, entirely
client-side arithmetic on the rows already on screen, no API call and no
backend change at all: pick any buy and any sell from the symbol's own
orders (no chronological constraint — the whole point is that this
*doesn't* have to be real), an optional qty override, and it computes
`(sell.price − buy.price) × qty` directly, clearly labelled "hypothetical
— not applied to the ladder above." This directly answers the owner's
second, impossible-as-a-real-pairing request (69.30 → 72.65) without
corrupting the real FIFO/manual-pair ladder above it.

`tsc -p` (temp config without `references`)/`vite build` clean — zero
errors in any Fyers-related file (confirmed by grepping the full tsc
output for "Fyers": no matches); `vitest` 39/40 (same pre-existing
`dashboard.test.tsx` baseline, unrelated). Not live-verified against a
real Fyers session this turn (no running backend/token in this
environment) — the owner's own exact real NHPC figures from the earlier
"same-date FIFO" investigation were used as the golden test case
instead, so the matching logic is verified against real account shapes
even without a live call.

**"Add to ladder" button added to the what-if calculator, same day**
(owner, pasting the what-if panel's own rendered output for exactly the
71.07/72.02 pairing it was built to explore — "this one i need to add"):
read as wanting a one-click way to turn a what-if result into a real
manual-pair override, rather than re-entering the same buy/sell
selection a second time in the separate "pin a sell to a specific buy
lot" box above it. `WhatIfPairing` gained an `onApply: (pair:
FyersManualPair) => void` prop, wired at the call site to the same
`addManualPair` function the pinning box already uses — one underlying
mechanism, two entry points into it. A new "add to ladder as a real
pairing" button sits beside the hypothetical P&L figure; clicking it
calls `onApply({buy_order_number, sell_order_number, qty})` (`qty` from
the override input if set, else `null` — "as much as that lot
needs/has," same convention as the pinning box) and shows a transient
confirmation that resets whenever any of the three selections change.
The confirmation text is explicit about the one real limit this
button can't paper over: the pairing only actually lands on the ladder
if the buy genuinely happened on/before the sell (the FIFO walk's own
chronological order means a buy that hasn't been processed yet simply
isn't in that sell's candidate lots) — a non-chronological what-if
(like 69.30 → 72.65) stays a what-if no matter how many times "add" is
clicked, by construction, not by a special-cased rejection. Pure
frontend, no backend/schema change — the manual-pairs mechanism itself
was already built for the earlier "pin a sell" request. `tsc -p`/`vite
build` clean (zero Fyers-file errors); `vitest` 39/40 (same baseline).

**"Added but ladder not displaying" — root cause found and fixed same
day**: the owner clicked "add to ladder" for the real 71.07/72.02
pairing and the ladder showed no change. Checked the running backend
directly via curl before suspecting the new frontend code — a baseline
request and one with `manual_pairs` set returned byte-for-byte
identical results, and the response had no `manual_pair_applied` field
at all, which only makes sense if the server were still running the
code from before this feature existed. The backend API process has no
`--reload` and hadn't been restarted since the pairing override was
added earlier the same day, so it was silently serving the old
`build_order_pnl_ladder` (extra/unknown request fields are ignored by
Pydantic by default, not rejected, so the stale server never errored —
it just had nothing to do with the new field). Restarted the API
process; the frontend `vite preview` bundle at :5173 needed no rebuild
(confirmed its served asset hash, `index-C3HdNz74.js`, matched the
latest `vite build` output exactly). **Live-verified post-restart
against the real account**: `POST /fyers/positions/order-pnl` for
`NSE:NHPC-EQ` with `manual_pairs: [{buy_order_number:
"26101900134264", sell_order_number: "26102100024603", qty: 1000}]`
now returns sell 72.02's `realized_pnl: 950.0` with
`manual_pair_applied: true` on both it and the 71.07 buy row, and the
other sell (72.65) correctly falls through to ordinary FIFO against
the 73.15 lot (`realized_pnl: -250.0`, also `manual_pair_applied:
false`) — matching the owner's original request exactly.

## Closed positions panel (owner — "Open positions — breakeven after MTF &
charges / add closed also")

The existing Open Positions panel only ever shows what Fyers' live
Positions call currently reports as open — the moment a symbol fully
closes it drops off that list, taking its own charges/interest/outcome
out of reach from that screen. New `closed_positions_report`
(`app/fyers/reports.py`): "closed" = every symbol with *any* synced
trade history that is **not** in Fyers' own live open-positions list
right now — deliberately the live call, not our own net-qty
reconstruction, as the source of truth for open/closed, since our own
synced trade history can lag a real closing fill by up to a day
(the same limitation `manual_trades` exists for on the Order P/L
ladder) — trusting our own FIFO net-qty instead would silently miss a
symbol that's genuinely closed on Fyers' side but whose last trade
hasn't synced yet (confirmed live this exact way with NHPC, below).

Per closed symbol: `realized_pnl`/`n_closures` are exact (Fyers' own
Realised P&L Report, not re-derived); `total_charges`/`total_interest`
sum `build_order_pnl_ladder`'s own per-order FIFO reallocation across
every order (same estimate basis as the Order P/L ladder); `net_pnl` =
`realized_pnl − total_charges − total_interest`, the closed-position
analogue of the open-position breakeven figure — an outcome instead of
a target. `pending_sync: true` flags a symbol whose own FIFO
reconstruction still shows a nonzero open quantity — found to have
**two** real causes, not one, while building this: a closing trade
that hasn't synced yet, *or* an option that expired/was exercised with
no explicit closing SELL trade row at all (expiry settlement isn't a
trade this module can observe) — common for the expired
`SENSEX26O...`/`NIFTY26O...` symbols in the live account; either way
that row's `total_charges`/`total_interest` are a lower bound, not
final, disclosed rather than silently presented as complete. New
`GET /fyers/positions/closed?interest_rate_pct=`
(`FyersClosedPositionRow`/`FyersClosedPositionsResponse` schemas).

Frontend: a new "Closed positions — realised outcome after charges &
MTF interest" panel directly below the existing Open Positions one, same
totals-strip + table shape — realised P&L bold black/green/rose, amber
for the two estimated figures, bold net P&L, a "sync pending" amber tag
on the symbol cell when `pending_sync` is set. `tsc -p`/`vite build`
clean (zero Fyers-file errors); `vitest` 39/40 (same pre-existing
baseline).

**Live-verified against the real account, and a real data gap caught
in the process**: the request itself was prompted by discussing NHPC
moments earlier, where it turned out NHPC had *just* fully closed (a
closing trade from today not yet synced) — exactly the live case this
feature exists for. `GET /fyers/positions/closed` returned 17 closed
symbols including `NSE:NHPC-EQ` (`realized_pnl: -530.0`, Fyers' own
authoritative figure across 2 closures; `total_charges: 548.82`,
`total_interest: 861.50`, `net_pnl: -1940.32`, `pending_sync: true` —
correctly flagged, since our own synced 7 orders still show 500 shares
open); several `SENSEX26O...` option symbols also correctly flagged
`pending_sync: true` for the *other* reason (expired with no closing
trade), e.g. `SENSEX26O0872300CE` (`realized_pnl: 1488.0`,
`total_charges: 11.17`, 5 orders, `pending_sync: true`) alongside
others correctly `pending_sync: false` where a real closing trade does
exist in the synced history (e.g. `SENSEX26O0871000PE`). Both endpoints
(`/fyers/positions` and `/fyers/positions/closed`) confirmed live after
restarting the API process (no `--reload`, same standing operational
note as every other backend change this module has needed); the
frontend bundle rebuilt and the running preview restarted to serve it.

## MTF interest basis corrected to the actual borrowed amount (owner,
pasting Fyers' own published rule — "Interest is calculated strictly on
the amount borrowed from FYERS, not the total trade value", then
confirming the real split — "actual value 70% 30% my own amount")

Checked Fyers' raw Positions API response directly before touching any
code (`buyVal`/`buyQty`/`buyAvg` only — **no separate borrowed/funded-
amount field exists at all**), confirming every MTF interest estimate
in this module had been using the *full* trade value as its basis since
the feature first shipped — a real overestimate, not a cosmetic gap.
New `DEFAULT_MTF_FUNDED_PCT = Decimal("70")` in `app/fyers/charges.py`
(percentage-scaled, 70 meaning 70% — same display/arithmetic convention
as `interest_rate_pct`, divided by 100 at each point of use, so the two
sibling user inputs stay on one consistent scale) — threaded as a new
`funded_pct` parameter through every interest calculation:
`estimate_position_breakeven`, `interest_accrual_ladder`,
`build_payoff_ladder`, and `build_order_pnl_ladder`'s `lot_interest`/
`per_day_interest`. Still an estimate overall — the real Fyers rate is
slab-based on the account's *total* borrowed amount across every MTF
position combined, and the owner doesn't have the published slab
table — but a materially better one than assuming the full trade value
was borrowed. New `funded_pct` query param (`GET /fyers/positions`,
`/fyers/positions/closed`, `/fyers/positions/detail`) and request body
field (`POST /fyers/positions/order-pnl`), default 70, echoed back on
every response alongside `interest_rate_pct`.

**Also completed two pieces of earlier work that had been left
mid-flight**: (1) `build_order_pnl_ladder`'s return signature had
already changed to a `(rows, applied_pairs)` tuple for the manual-
pairing-override feature, but ~18 of its own test call sites still
unpacked it as a single list — fixed by unpacking `rows, _ = ...`
throughout; (2) the `FyersAppliedManualPair` schema and
`FyersOrderPnlLadderResponse.applied_manual_pairs` field (letting the
frontend tell a pin that matched nothing from one that worked) had
never actually been added to the Pydantic schemas despite
`order_pnl_ladder_report` already building the data — added both, plus
new pure tests for the tracking itself (`qty_matched` reported in
input order; zero when a pin's buy lot is already closed/unknown;
capped, not the requested amount, when a pin asks for more than a lot
has).

Tests: 11 new pure (4 for `AppliedManualPair`-style tracking, 7
for `funded_pct` — including a golden check that the default (70)
produces exactly 70% of the interest a `funded_pct=100` call produces,
each cross-checked the same way per function). **Caught and fixed a
real Decimal-precision mismatch while writing these**: comparing
`default_interest == full_interest * Decimal("0.70")` failed by exactly
1 digit at the 28th significant place — the two sides are computed via
different multiplication *orders* (`funded_pct` baked in early vs.
applied afterward), mathematically identical but not bit-for-bit equal
under Decimal's finite precision; fixed by rounding both sides to 8
decimal places before comparing, the same class of fix this module's
own `interest_accrual_ladder` needed earlier in its history. Backend
**95 pure tests pass** in this file (was 88); ruff/black clean.

Frontend: a second **"MTF funded %"** input box (default 70) beside
the existing "MTF rate (% p.a.)" one in the Open Positions panel header,
threaded through all four hooks (`useFyersPositions`,
`useFyersClosedPositions`, `useFyersPositionDetail`,
`useFyersOrderPnlLadder`); the Closed Positions panel shares the same
two inputs (noted in its own description rather than duplicating the
controls). Also finished the frontend half of the "paired one if qty
balance not available need to remove" feature from earlier the same
day: a `useEffect` watches the Order P/L ladder's own
`applied_manual_pairs` and auto-removes any pending pin whose
`qty_matched` comes back `0` (matched by array index against the
request's own `manual_pairs`, so a stale/in-flight response can never
act on a list it doesn't correspond to), with a transient "removed —
no quantity balance available" note. `tsc -p`/`vite build` clean (zero
Fyers-file errors); `vitest` 39/40 (same pre-existing baseline).

**Live-verified end to end**: `GET /fyers/positions` now returns
`funded_pct: 70.0` alongside `interest_rate_pct`; NHPC's own interest
(closed-positions read) dropped from ₹861.50 (the old, full-trade-value
basis, confirmed by re-requesting with `funded_pct=100`) to **₹603.05**
at the new default — exactly 70% of the old figure, hand-verified;
`POST /fyers/positions/order-pnl` against a real open position
(`NSE:IRCTC-EQ`) with a deliberately fake `manual_pairs` entry
correctly round-tripped `applied_manual_pairs: [{"qty_matched": 0, ...}]`
— precisely the signal the new frontend auto-removal effect is built to
act on. Both the API and the frontend preview were restarted and
confirmed serving the new code before calling this done.

## Real MTF interest slab table + refined funded % (owner, pasting Fyers'
own published article:
support.fyers.in/.../what-are-the-interest-rates-charges-and-how-can-
i-track-them-in-fyers-mtf)

The 72.5% `funded_pct` just shipped was immediately tested against two
*real* posted weekly MTF interest entries already in this account's own
ledger (₹245.02 for 07–13 Oct, ₹242.23 for 14–20 Oct) — neither the flat
70%/72.02% discount nor a straight full-trade-value basis reconciled
with either figure, and critically the gap wasn't even the same sign
between the two weeks, ruling out a simple fixed-discount fix. The owner
then pasted Fyers' own support article with the real answer: interest
isn't one flat rate at all — it's a single rate for the *whole day*,
determined by which tier the account's **total borrowed amount** that
day falls into:

| Total borrowed amount | Rate (p.a.) |
|---|---|
| up to ₹1,000 | 0% |
| ₹1,000.01 – ₹1,00,000 | 16.49% |
| ₹1,00,000.01 – ₹10,00,000 | 15.49% |
| ₹10,00,000.01 – ₹25,00,000 | 14.49% |
| ₹25,00,000.01+ | 12.49% |

New `MTF_INTEREST_SLABS` + `mtf_slab_rate(borrowed_amount)` in
`app/fyers/charges.py` (pure, verbatim from the article). Wired into
`build_mtf_funding_ledger` — the one model already grounded in a real,
account-wide, day-by-day borrowed balance (from real ledger funding
entries), exactly what the slab table needs — **replacing** its flat
`interest_rate_pct` parameter entirely (removed, not just defaulted):
each day's rate is now looked up from the real balance, not typed in.

**Separately, the owner provided a second real data point that refined
`funded_pct` itself**, directly contradicting a "revert to 100%"
suggestion made moments earlier (the real ledger's own "MTF funding
amount for..." entry showing the *full* trade value, ₹1,72,510, which
looked like evidence against any discount at all): Fyers' own MTF
calculator worked example — "You Pay ₹10,000" / "FYERS Funding
₹27,000" on a ₹37,000 trade = 72.97% borrowed — closely matching the
owner's own earlier real margin breakup for a synced order (72.02%).
Averaged to **72.5%**, updating `DEFAULT_MTF_FUNDED_PCT` from 70 →
72.5 everywhere it's used (`estimate_position_breakeven`,
`interest_accrual_ladder`, `build_payoff_ladder`,
`build_order_pnl_ladder`, and now `build_mtf_funding_ledger` too, scaling
its real ledger balance down to the actual interest-bearing amount
before the slab lookup).

**Checked the combined model (real slab rate × real-ish funded
fraction) against the same two real posted weeks before calling this
done — and it still doesn't reconcile exactly**: ₹215–220 modelled vs.
₹245.02 real for the first week (model *under*), ₹266–270 modelled vs.
₹242.23 real for the second week (model *over* — the sign of the gap
flips between weeks). This is disclosed explicitly in both
`mtf_slab_rate`'s own docstring and the panel's UI text as a genuine,
unresolved residual — most likely a settlement-timing effect (interest
probably doesn't start accruing the instant a trade posts to the
ledger) that two real weekly data points can't pin down. Both real
inputs (the slab table, the refined funded fraction) are still a
material improvement over the flat-rate/arbitrary-discount guesses
they replace, even though an exact match remains out of reach for now.

New `MtfFundingDayRow.borrowed_amount`/`.slab_rate_pct` fields (the
real ledger balance was kept as `cumulative_funding`, now clearly
distinct from the discounted, slab-rated `borrowed_amount`). `GET
/fyers/mtf-funding-ledger` dropped its `interest_rate_pct` query param
entirely, gained `funded_pct` (default 72.5) — a real breaking change
to this one endpoint's shape, not a default tweak, since the whole
point was removing the flat-rate input that was never grounded in
anything real.

Tests: rewrote `test_build_mtf_funding_ledger_matches_the_owners_real_
pasted_table` into `test_build_mtf_funding_ledger_matches_real_ledger_
rows_with_slabs_and_funded_pct` (same real ledger entries fixture,
new formula's own expected values independently recomputed via a
standalone script first, not guessed — exercises both the 16.49% and
15.49% tiers within the one real date range, since the account's
borrowed balance genuinely crosses ₹1,00,000 partway through it) +
new `test_build_mtf_funding_ledger_default_funded_pct_is_0725` +
new `test_mtf_slab_rate_matches_fyers_published_thresholds` (every
boundary from the article, inclusive on the upper edge) + updated the
five existing `funded_pct` ratio tests from 70%→72.5%. Backend **97
pure tests pass** (was 95); ruff/black clean.

Frontend: the "MTF funding & interest — real ledger" panel no longer
shares the "MTF rate (% p.a.)" input (that panel never used it
correctly to begin with) — it now uses only the shared "MTF funded %"
box (default 72.5, same input the Order P/L ladder and Open/Closed
Positions panels use); two new columns, **borrowed amount (funded %)**
(sky-blue) and **slab rate** (the real per-day tier), inserted between
the existing cumulative-funding and interest columns; description text
rewritten to explain both real inputs and disclose the residual gap
rather than claim an exact match. `tsc -p`/`vite build` clean (zero
Fyers-file errors); `vitest` 39/40 (same pre-existing baseline).

**Live-verified**: `GET /fyers/mtf-funding-ledger?funded_pct=72.5`
against the real account returned `borrowed_amount: 125069.75` /
`slab_rate_pct: 15.49` for 2026-10-09 (the real ₹1,72,510 funding day)
— exactly matching the new test's own independently-computed figures,
confirming the live code path and the test expectations agree. API and
frontend preview both restarted and confirmed serving the new code.

## Closed positions — equity-only display + Order P/L ladder click-through
(owner — "Closed positions — realised outcome after charges & MTF
interest / NEED TO SHOW EQUITY ONLY" then "WHEN CLICK EQUITY IT NEED TO
ELABORATE LIKE OPEN POSITION")

Two changes, same panel, same session. First: the Closed positions list
was built to show **every** symbol with synced trade history that's no
longer open, which includes the account's own expired
`SENSEX26O...`/`NIFTY26O...` option contracts — not equity. Fixed as a
pure frontend display filter (`isEquitySymbol`, checks the symbol ends
`-EQ`, since Fyers' own equity symbols always do and options/futures
never do) applied before computing totals, the empty-state message, and
the row count — nothing synced, deleted, or changed server-side, same
"display only, will revisit later" precedent already set for the
charges/P&L equity-only restriction earlier this module's history.

Second, and the more substantive piece: the owner wanted clicking a
closed symbol to open the same kind of detailed breakdown Open positions
already has on its own click-through. `position_detail_report` (the
breakeven/payoff-ladder/MTF-ladder apparatus) doesn't fit a fully closed
symbol — breakeven and a forward payoff ladder are both concepts for a
position that still has open qty to resolve — but
`order_pnl_ladder_report` (the Order P/L ladder: per-order Buy/Sell
charges, MTF charges, MTF interest, FIFO-matched realised/unrealised
P/L) fits perfectly: for a fully-closed symbol every row's `open_qty` is
simply `0`, which the table already renders as a blank dash. The one
real blocker was `order_pnl_ladder_report`'s hard precondition — it only
ever resolved an `ltp` from Fyers' live Positions call, so it 404'd for
any symbol not currently open. Generalised it: if the symbol isn't in
the live Positions list, fall back to that symbol's own last synced
trade price as `ltp` — the exact same fallback `closed_positions_report`
was already using internally for the identical reason, just not
previously exposed through this endpoint. That `ltp` never actually
prices an open lot for a closed symbol (`open_qty` is 0 everywhere), so
it's purely cosmetic — it only labels the table's own header figure.
`order_pnl_ladder_report` now returns `None` (→ 404) only when the
symbol has **no synced trades at all**, open or closed, not merely "not
currently open."

Frontend: the Closed positions table's symbol cell became a button
(mirroring Open Positions' own `setPositionDetail` pattern exactly), a
new, separate `closedPositionDetail` state (kept independent of
`positionDetail` since the two panels' symbol universes never overlap —
a position can't be open and closed at once), a second
`useFyersOrderPnlLadder` call with no `manualTrades`/`manualPairs` (those
exist for not-yet-synced fills and hypothetical pairings on a position
still being actively traded — not asked for on an already-closed one),
and the existing, already-self-contained `OrderPnlTable` component
reused as-is for the render — no new table markup, no duplicated column
definitions. Tests: `tests/test_fyers_reports_db.py` — renamed
`test_order_pnl_ladder_report_returns_none_when_not_an_open_position` →
`..._returns_none_when_never_traded` (the guard's real meaning changed)
and added
`test_order_pnl_ladder_report_works_for_a_closed_symbol_using_last_trade_price`
(two seeded trades, an empty live Positions call, confirms `ltp` resolves
to the last trade's own price and the FIFO P/L still comes out correct) —
13 tests in the file (was 11), DB-marked, not runnable locally this
session (no `CREATEDB` on the dev role, standing limitation — collection-
verified instead). Backend 97 pure tests pass unchanged; ruff/black
clean. `tsc -p`/`vite build` clean (zero Fyers-file errors); `vitest`
39/40 (same pre-existing baseline). Not live-verified against a real
Fyers session this turn (no running backend/token in this environment) —
verified via the DB-test's own hand-derived FIFO numbers and a clean
build/typecheck instead.

## What-if pairing on closed positions + a reverse-pairing UI guard
(owner — "What-if pairing — hypothetical, not applied to the ladder
above / ON CLOSED POSITION ONLY ON p&l NOT CHARGES AND mtf INTEREST",
then pasting a real rendered row — "REVERSE ORDER CANT BE PAIRED")

`WhatIfPairing` was already P&L-only by construction — it only ever
computes `(sell.price − buy.price) × qty`, never touching charges or
MTF interest — so adding it to the Closed positions detail panel
trivially satisfies "on P&L, not charges and MTF interest." Generalised
`addManualPair`/`removeManualPair` to an explicit `symbol` param (same
pattern the manual-trade functions got the turn before), added a
`closedManualPairs` slot threaded into `closedOrderPnlQuery`, a parallel
stale-pair auto-removal effect for the closed panel, and rendered
`WhatIfPairing` under the closed `OrderPnlTable` with its "add to
ladder" wired to the same generalised `addManualPair` — live-verified
against real closed `NSE:NHPC-EQ` data: pairing buy `26101900134264`
(71.07, 10-19) to sell `26102100024603` (72.02, 10-21) applied correctly
(`qty_matched: 1000`, both rows `manual_pair_applied: true`, realised
P&L recomputed to 950.0 exactly).

The owner's follow-up pasted a real rendered row from their own browser
showing a **different, invalid** pairing — buy `26102300317715.0`
(69.30, 2026-10-23) tagged "paired" against a sell dated 2026-10-21 (the
buy happening *after* the sell it would supposedly close) — annotated
"REVERSE ORDER CANT BE PAIRED." Checked the backend directly first
rather than assuming a bug there: re-ran the exact pairing via curl and
confirmed `build_order_pnl_ladder` already correctly rejects it
(`qty_matched: 0`, `manual_pair_applied: false` on both rows) — a
reverse buy can never appear in the FIFO walk's `lots` list at the
point a chronologically-earlier sell is processed, by construction.
The real gap was upstream of the backend: **nothing in the UI stopped a
reverse pairing from being added to state in the first place** — both
the What-if calculator's "add to ladder" button and the "Pin a sell to
a specific buy lot" form let you pick any buy/sell combination and
submit regardless of date order, relying entirely on the backend's
silent no-op plus the existing stale-pair auto-removal effect to clean
it up *after the fact*, on the next refetch — a real but delayed and
easily-missed correction, not a prevention.

Added an explicit `isReverse` (and the pin form's own `pinIsReverse`)
check — `buy.traded_at > sell.traded_at` — in both places: the "add to
ladder"/"add" button is now `disabled` with a `title` tooltip when the
pairing is reverse, and a rose "reverse order — can't be paired: this
buy (`<date>`) happened after this sell (`<date>`)" message replaces the
old generic "it was silently skipped" wording, naming the two actual
dates rather than making the reader infer why. The already-existing
auto-removal effect (both the Open and Closed variants) still serves as
a defence-in-depth backstop for any pairing that predates this guard —
exactly the one that produced the pasted screenshot, since it was added
to `localStorage` in an earlier session turn before either the closed-
positions wiring or this guard existed; it self-corrects on the next
real load now that `manualPairs` is actually sent for closed positions
too. `tsc -p`/`vite build` clean (zero Fyers-file errors); `vitest`
39/40 (same pre-existing baseline); confirmed the running `vite preview`
serves the exact rebuilt bundle (asset-hash match) — a hard refresh of
any already-open browser tab is still needed to pick it up, since
`vite preview` doesn't push updates to a page already loaded in memory.

**Reset button added same day** (owner — "RESET OPTION FOR HYPOTHETCAL
LADDER"): `WhatIfPairing` gained a plain "reset" button (shown only
once a buy/sell/qty-override selection exists) clearing all three local
fields — `buyOrder`/`sellOrder`/`qtyOverride` — back to blank in one
click, rather than resetting each dropdown/input by hand. Pure local
UI state, no backend/schema change, shared by both the Open and Closed
positions What-if calculators since they're the same component. `tsc
-p`/`vite build` clean (zero Fyers-file errors); `vitest` 39/40 (same
baseline); confirmed the running preview serves the exact rebuilt
bundle (asset-hash match).

**"Charges by symbol" collapsed same day** (owner — "Charges by symboL
/ COLLAPSE"): same "collapse, not delete" toggle already applied to
every other heavy table on this screen — a `showChargesBySymbol` state,
default collapsed, gating only the table (the "estimated" badge and
explanatory text stay visible). The symbol-click drill-down into
buy/sell orders still works once shown.

**Pinned pairings made visible/removable on closed positions too, same
day** (owner, pasting a real rendered row with a legitimate
(non-reverse) pairing applied — "PAIRED MISTAKELY HOW CAN I CHNAGE?"):
a real UI gap, not a backend bug — the "Pending pairs" list with its
own "remove" button had only ever existed inside the Open positions
pinning form, so a pairing that stuck to a symbol while it was still
open became permanently invisible-but-still-applied once that symbol
closed, since the Closed positions panel had no way to see *or* undo
it. Extracted the pending-pairs `<ul>` into a shared `ManualPairsList`
component (`pairs`/`onRemove`/`removedNote` props, self-hides when
there's nothing pinned and no removal note) and rendered it in both
panels — Open positions unchanged in behaviour (same list, now via the
shared component), Closed positions gained it for the first time,
reading `closedManualPairs` and wired to the same generalised
`removeManualPair`. `tsc -p`/`vite build` clean (zero Fyers-file
errors); `vitest` 39/40 (same baseline); confirmed the running preview
serves the exact rebuilt bundle.

## Daily automatic Fyers sync (owner 2026-10-28 — "FYERS LIMIT" [turned
out to be the normal daily token expiry, not a real rate limit] then
"27TH DATA NOT FILLALSO NOT RUNNING" then, after confirming via
`AskUserQuestion`, "FILL ORDER Order P/L ladder — NSE:NHPC-EQ /
EVERYDAY" = auto-sync daily)

Twice in one morning, stale Fyers data went unnoticed purely because
`sync` had always been a manual, on-demand command (the module's
original design, §2's own history) — a whole trading day (2026-10-27)
simply never got pulled until the owner happened to check. Rather than
re-litigate "manual vs. automatic" as a one-off, generalised it the
same way every other side-effecting worker job in this app already is
(`analytical-universe-roll`, `analytical-db-backup`, `analytical-astro-
catchup`): a new `analytical-fyers-sync` APScheduler job,
`app.worker.scheduler.run_fyers_sync`, toggle `fyers_daily_sync`
(default **on**), interval `fyers_sync_interval_seconds` (default 6 h,
also once on start), re-pulling a trailing `fyers_sync_lookback_days`
window (default 7) rather than only "today" — deliberately wide, since
Fyers' own Trade History report is documented to lag a real fill by up
to a day, so a 1-day window could itself leave a gap a tick later.
Skips **quietly**, not as a logged failure, in the two expected daily
cases: no `fyers_client_id` configured (module unused in this
environment) and a currently-expired token (`ProviderAuthState` other
than `OK` — the token expires every day at 06:30 IST by Fyers' own
design, so this is routine, not an error worth alarming on). Still
strictly read-only reporting (docs/17's own scope) — the job only ever
pulls and upserts the same three report types `analytical-fyers sync`
always has; nothing about what gets synced changed, only when.

Tests: 5 new in `tests/test_worker_scheduler.py` — job present/
toggleable (mirrors the existing universe-roll/backup wiring test
exactly), skip-when-unconfigured, skip-when-token-invalid (confirms
`sync_range` is never even called), calls `sync_range` with a window
spanning exactly `fyers_sync_lookback_days` days, never raises on an
unexpected error (e.g. `FyersAuthProvider` itself raising) — all pure,
monkeypatched, no DB. Backend **896 pass** (was 891, +5, all non-DB so
they ran locally); ruff/black clean (one import-sort auto-fix). **Live-
verified**: started `analytical-worker serve` in this dev environment
for the first time this session (previously only the API + frontend
preview were running) — the new job fired on start exactly as designed:
`fyers sync done charges=5 end=2026-10-28 ledger_entries=25
realized_pnl=4 start=2026-10-21 trades=59`; confirmed via the live API
that `NSE:NHPC-EQ` immediately showed `last_traded_at: 2026-10-27`,
`pending_sync: false` — the exact gap this closes. Starting the worker
was confirmed with the owner first (`AskUserQuestion`) since it also
runs the pre-existing main engine cycle / astro catch-up / universe
roll / DB backup jobs, a materially bigger footprint than "just sync
Fyers" — all already-authorised, already-production behaviour, just
not previously active on this particular machine.

**Sync also triggered immediately on every fresh token, not just the
6h timer, 2026-11-04** (owner — "order sync need to done every day
after token create"). The timer job above closes the "nobody checked
for days" gap, but a token is only ever good for one day (06:30 IST
expiry), and the standing interval is a flat 6h — so a token created
mid-session could still sit for hours before that day's orders/charges/
MTF interest actually sync, with no real reason to wait once a valid
token exists. `run_fyers_sync` (already fully defensive — never raises,
now returns the upserted-row counts or `None` on any skip/error, a
backward-compatible widening since no caller checked its return value
before) is now also called directly, not only on the timer, the instant
a token is stored: from `app.fyers.cli._login`/`_set_token` (synchronous
— the CLI already waits on the login dance, and this just extends that
wait slightly), and from `POST /fyers/auth/exchange` (the frontend's
auto-captured OAuth path, `app.api.routers.fyers.fyers_auth_exchange`)
via FastAPI `BackgroundTasks.add_task` — queued after the token is
saved, fired only once the exchange response is already sent, so a
slow or failing Fyers report pull never delays the login confirmation
itself (same `BackgroundTasks` precedent `POST /runs` already uses).
Tests: `tests/test_worker_scheduler.py`'s existing `run_fyers_sync`
tests extended in place to assert the (now meaningful) return value;
`tests/test_fyers_oauth.py` gained 2 new CLI tests (post-login sync
fires with the right settings, prints the counts or "skipped"); new
`tests/test_fyers_auth_exchange.py` (4, non-DB, `TestClient`) covers
the API path — 503/422/502 never schedule a sync, a successful exchange
does (monkeypatched `run_fyers_sync`, no live network/DB call in CI).
Backend **915 non-DB pass** (was 909); ruff/black clean. Restarted both
the API and worker processes to deploy (no `--reload` on either, per
standing convention) — worker's own on-start tick confirmed clean
(`fyers sync done charges=2 end=2026-11-04 ledger_entries=19
realized_pnl=2 start=2026-10-28 trades=3`, plus universe roll/astro
catch-up, no exceptions); `GET /fyers/auth/login-url` confirmed live on
the restarted API. The actual "token created mid-session → syncs
immediately" path still needs a real owner login to see end-to-end
(this environment has no way to trigger Fyers' own browser-based OAuth
consent screen) — covered by the monkeypatched unit tests in the
meantime, consistent with how every other not-yet-credentialed piece
of this module was verified before live credentials existed.

**Charges summary's "MTF interest" tile label clarified same day**
(owner — "I NEED TO RECHECK MTF CHARGES BECAUSE NHPC 636 MTF CHARGE
TOTAL MTF CHARGE 880.98 BUT DONT KNOW WHATS THE ISSUE"). Not a bug —
two genuinely different figures, confirmed by tracing both to their
real source: `636.14` is Closed positions' own per-order FIFO
**estimate** of interest attributable to `NSE:NHPC-EQ` alone; `880.98`
is `GET /fyers/mtf-interest`'s `total_interest` — Fyers' own **real,
already-posted** interest, but summed across the **whole account**
(every MTF position combined: the three real weekly postings,
245.02 + 242.23 + 393.73), since Fyers' ledger carries no symbol field
at all and never can be split by one. The real gap was the label: the
Charges Summary panel's "MTF interest" tile (the account-wide real
figure) said only "(not segment-filtered)" — true but not the actual
source of the confusion, since it never said *account-wide* at all.
Reworded to "(real, posted — whole account, every symbol[, not
segment-filtered])", matching the clarity the MTF funding ledger panel
already has for the same number. No backend/schema change — label
only. `tsc -p`/`vite build` clean (zero Fyers-file errors); `vitest`
39/40 (same baseline); confirmed the running preview serves the exact
rebuilt bundle.

**"MTF charges (exit est.)" scoped to the MTF-funded share, same day**
(owner — "CAN U RECHECK, THERE'S NO NEED TO CALCULATE WHOLE AMOUNT,
CALCULATE 72% OF AMOUNT IN EQUITY ALSO" — disambiguated via
`AskUserQuestion` into the Order P/L ladder's "mtf charges (exit
est.)" column specifically, out of several real candidates). Flagged
the real-world caveat first — Fyers' actual brokerage/STT/GST are
levied on the *whole* executed trade value even on an MTF position,
not the borrowed share, confirmed earlier this session against the
owner's own real pasted statement — so blindly scaling charges down
to 72% would make the *real* "Buy/Sell charges" column wrong. The
owner picked the one column where this doesn't apply: "MTF charges"
is itself a hypothetical *estimate* for a future exit, not a real
posted figure, and is literally named for the MTF-funded portion — so
scoping it to `funded_pct` (the same share `interest`/`per_day_interest`
already use) is internally consistent, not an error, once read that
way. `build_order_pnl_ladder`'s `exit_est` is now `open_qty * ltp *
(funded_pct / 100) * charge_rate` for an MTF order; a non-MTF (e.g.
CNC) order has no borrowed share at all, so it keeps the full-value
basis — there's nothing to scope down to. Tests: 2 new pure (99 total,
was 97) — the MTF case at `funded_pct=72.5` scales exactly by 0.725,
the CNC case stays at full value regardless of `funded_pct`; the one
pre-existing exit-estimate test already used `funded_pct=100` so its
expected value was unaffected (×1). Backend **898 pass** (was 896);
ruff/black clean (one line-length fix on `OrderPnlRow`'s own comment).
Frontend: the Order P/L ladder's description paragraph rewritten to
name both the full-value basis for real charges and the MTF-funded
basis for this one estimate column, rather than leaving the scoping
implicit. `tsc -p`/`vite build` clean; `vitest` 39/40 (same baseline).
**Live-verified** against a real open MTF position
(`NSE:TATASTEEL-EQ`, 250 qty open @166.85, LTP 169.27): exit estimate
came back as `285.12` — exactly `393.27 (the old full-value figure) ×
0.725`, confirming the new scaling is live and arithmetically correct,
not just passing in isolation. API restarted and frontend preview
confirmed serving the exact rebuilt bundle.

## Real bug found: Closed positions' total_interest was ~2x too high
(owner, pasting their own hand-built day-by-day spreadsheet
reconstruction of NHPC's MTF funding — "NHPC 636 MTF charges total MTF
charge 880.98 but dont know whats the issue" was the *previous* turn's
question; this turn's own pasted table was the actual evidence — their
own model landed on **345.00** cumulative interest, ours reported
**636.14** for the same symbol)

Reconstructed the owner's spreadsheet by hand first to understand their
own methodology before touching any code: a single pooled "72%-funded
running balance" (each BUY adds 72% of its trade value, each SELL
subtracts 72% of its trade value, from one running total), with simple
daily interest (`balance × 16.49% / 365`) accrued cumulatively day by
day — confirmed every one of their 18 rows reproduces exactly by hand
(including two deliberately-interesting rows where the running balance
goes briefly *negative*, 2026-10-26 and 2026-10-27, correctly producing
negative daily interest in their own model too). This is a genuinely
different, simpler methodology from our own per-order FIFO lot-matching
(`build_order_pnl_ladder`) — a single pooled balance vs. tracking each
specific lot's own buy price and exact holding period — so some
divergence between the two is expected and not itself a bug.

What **was** a real, confirmed bug: comparing `636.14` against the raw
Order P/L ladder data showed `sum(buy-row interest) == sum(sell-row
interest) == 318.07` — exactly half of the reported total, for a
symbol with zero currently-open quantity. Root cause: `_apply_match`
deliberately adds each closed chunk's interest to **both** the buy
order it came from and the sell order that closed it — correct and
intentional for the *per-row* display (so a reader can see a sell's
own funding cost without cross-referencing its buy), but
`closed_positions_report`'s own aggregate, `sum(r.interest for r in
rows)`, summed *every* row — silently counting every closed chunk
twice. For a symbol with no currently-open lots (like NHPC right now),
this doubles the entire reported total; a partially-open symbol would
be doubled on just its closed portion. Fixed properly rather than
patching the symptom: `OrderPnlRow` gained
`interest_unique_to_this_row` — a sell row's own `interest` in full
(never duplicated elsewhere); a buy row's *only* for its currently-
still-open portion (tracked in a new `open_lot_interest_by_order` dict,
separate from the existing `interest_by_order` which keeps accumulating
both parts for the unchanged per-row display). `closed_positions_report`
now sums this new field instead of `interest`. New `FyersOrderPnlRow`
schema field of the same name, documented with the double-counting
explanation inline so a future reader doesn't rediscover this the hard
way. Tests: extended the existing golden FIFO test (two lots, one
sell closing all of lot 1 and half of lot 2) with the exact invariant
that exposed this — the fully-closed lot's unique share is `0`, the
partially-open lot's unique share is only its open portion, and
summing all three rows' unique shares equals the true, single-counted
total — plus 1 new DB-marked end-to-end test on `closed_positions_report`
itself (not run locally, no `CREATEDB` — collection-verified, 14 tests
in the file, was 13). Backend **898 pass** unchanged (non-DB); ruff/
black clean (one auto-format). Regenerated
`frontend/src/api/generated/schema.ts`; no runtime frontend code change
needed (the new field isn't yet surfaced in any column) — bundle hash
unchanged, confirming this. **Live-verified on real NHPC data**:
`total_interest` dropped from `636.14` to the now-correct `318.07`
(exactly half, as predicted for a fully-closed symbol) and `net_pnl`
flipped from **−49.20 to +268.87** — a materially different, now
*correct*, bottom line; the live Order P/L ladder's own
`interest_unique_to_this_row` values summed to `318.07` exactly,
matching `closed_positions_report`'s new total independently. API
restarted; `curl` re-verified against the live account before writing
this up.

**Day-wise lot interest ladder added same day** (owner, pasting a real
Order P/L ladder row — "this on need elaborate detail button 14 15 16
like MTF brokerage charhs like each dayy wise mostly mtf only days wise
and fund boorows"): each BUY row's `interest` is one lump sum; this
breaks it into one row per **calendar day** that specific order's own
lot was held — the quantity still open that day, the fund actually
borrowed against it (`open_qty * avg_price * funded_pct%`), that day's
own interest, and a running cumulative total — the "day 14, day 15, day
16 ..." shape the owner's own earlier hand-built spreadsheet used, but
for one specific lot rather than the whole account pooled together.

New pure `build_lot_interest_ladder(buy_order, closures, *, today,
interest_rate_pct, funded_pct)` in `charges.py`: `closures` is this buy
order's own list of `(close_date, qty)` events — which sell order(s)
closed how much of it, and when — recorded by a small new
`closures_by_buy_order` dict inside `build_order_pnl_ladder`'s existing
FIFO walk (appended at the exact same point `_apply_match` already
updates `interest_by_order`). A lot's open quantity only ever steps
*down*, on the day **after** each closure — the closure's own day still
counts a full day of interest for the quantity it closed, the identical
day-count convention `lot_interest` itself already uses
(`days = (end_date - buy_order.traded_at).days`, which includes the
closing day).

**Caught and fixed a real rounding-drift bug while writing this, not
just a style concern**: the first draft accumulated each day's
cumulative total via a running `+=`, which re-rounds Decimal's
28-significant-digit result at every single day — over many days this
left the ladder's own final total a hair off the `OrderPnlRow.interest`/
`interest_unique_to_this_row` figure it's supposed to be the breakdown
of (caught by a golden test asserting *exact* equality, not
closeness — the drift was at the 26th decimal place, financially
meaningless but a real "two numbers that should match don't" trap, the
exact category of confusion this module has already hit twice this
week). Fixed by decomposing the lot into the same chunks
`build_order_pnl_ladder`'s own FIFO walk already priced (one per
closure, plus the still-open remainder, if any, treated as one more
chunk whose own "close date" is `today`) and, for each day,
re-deriving that day's cumulative total as a **direct sum of each
chunk's own `lot_interest`-shaped formula** — same operand order
(qty × avg_price × funded_pct% × rate% × days, divided by 365 last) —
never by adding a daily delta onto a running total. `daily_interest` is
then each day's direct cumulative minus the day before's — exact by
construction, not accumulated. Verified bit-exact against `o.interest`
for both a fully-closed lot and a lot with a mix of closed and
still-open chunks.

New `LotInterestDayRow` dataclass (`day_date`/`open_qty`/
`borrowed_amount`/`daily_interest`/`cumulative_interest`); `OrderPnlRow`
gained `interest_ladder: tuple[LotInterestDayRow, ...]` — populated for
BUY rows only, empty for SELL rows (a sell has no lot of its own to
break down day by day). New `FyersLotInterestDayRow` schema;
`FyersOrderPnlRow.interest_ladder` (optional list, default empty — same
`Field(default_factory=list)` pattern as every other optional list on
this schema). Tests: 4 new standalone (`build_lot_interest_ladder`'s
own non-MTF-empty / fully-open-through-today / bought-and-closed-
same-day-empty / multiple-partial-closures-step-down-in-order cases)
plus the existing golden two-lots-one-sell FIFO test extended in place
with exact-equality checks against both lots' own day-by-day shape
(103 tests total, was 99). Backend **902 pass** unchanged (non-DB);
ruff/black clean.

Live-verified against the real NHPC order history end to end: every
BUY order's `interest_ladder[-1].cumulative_interest` matched its own
`interest` field bit-for-bit (not just approximately) — the 2026-10-14
lot (167.72), 2026-10-19 lot (104.75, correctly stepping from 1000 open
down to 500 on 2026-10-26 when a sell closed half of it), 2026-10-23 lot
(34.05), and 2026-10-26 lot (11.55) all exactly matching the owner's own
earlier pasted "mtf interest" column figures for those same rows; every
SELL row's `interest_ladder` came back empty as designed. API restarted
(fresh process — a stale parent/child uvicorn pair left over from an
earlier session was found holding port 8000 and replaced).

Frontend: `OrderPnlTable` gained a 14th column, **day wise**, with an
"elaborate"/"hide" toggle per BUY row (`Fragment`-wrapped so the
optional detail row can sit directly under the order's own row within
the same `<table>`); a new `LotInterestLadderTable` renders the
expanded day-by-day breakdown (date / open qty / fund borrowed /
interest for day / cumulative interest). `interest_ladder` is optional
on the generated type (same `Field(default_factory=list)` →
optional-in-OpenAPI pattern already seen throughout this app) — both
read sites use `?? []`, caught by `tsc` before shipping. `tsc -p`
(temp references-stripped config)/`vite build`/`vitest` all clean
(447 pre-existing baseline errors elsewhere, unchanged; 39/40 vitest,
same pre-existing `dashboard.test.tsx` baseline). Confirmed the already-
running `vite preview` on `:5173` picked up the fresh build with no
restart needed (same asset hash as the one just built).

## Clickable Fyers login link instead of raw error text (owner — "can u
display link fyers url instead of error mssage"), after three real
manual-login failures that led to a server-side auto-capture fix

The token's daily OAuth flow had already been debugged once this session:
three consecutive real browser-redirect copy-paste attempts
(`http://localhost:5173/dashboard?...&auth_code=...`) each failed with
Fyers' generic `-1 invalid auth code` — ruled out a config mismatch first
(decoded the JWTs, confirmed `app_id` was clean, confirmed via
`AskUserQuestion` that the owner's Fyers dashboard App ID/Redirect
URL/Secret all matched `deploy/.env` exactly) before concluding the real
cause: Fyers' one-time auth code is consumed well inside the time a human
needs to copy a URL out of a browser and paste it into chat. Fixed at the
root rather than retried harder: new `POST /fyers/auth/exchange`
(`FyersAuthExchangeRequest`/`Response`, mirrors `cli.py::_login`'s own
exchange-and-save logic) + a new `FyersAuthCapture` component on the
Dashboard (the registered `fyers_redirect_uri`) — on mount, if
`?auth_code=` is present, it strips the param from the URL immediately
(inside `useEffect`, guarded by a `useRef` so it only ever fires once per
code, never in the render body itself) and POSTs the code to the new
endpoint automatically, before a human has to do anything at all.

Separately, every Fyers panel's `ProblemError` (`primitives.tsx`) was
still just printing the raw "Fyers access token is EXPIRED. Supply a
fresh token..." text verbatim whenever the daily token lapsed (06:30
IST) — no way to act on it without going to a terminal. New `GET
/fyers/auth/login-url` (`FyersAuthLoginUrlResponse` — bare `url`, built
from `oauth.authorize_url`; `client_id` is a public identifier already
visible in that very URL, never the app secret, so it's safe to serve).
`ProblemError` now detects the exact message
`FyersAuthProvider.ensure_authenticated` raises
(`/Fyers access token is (EXPIRED|UNKNOWN)/`) and, only then, fetches
that login URL and renders a **"Log in to Fyers"** link in place of the
raw error text — clicking it starts the real Fyers login dialog, and
since the redirect lands back on the Dashboard, `FyersAuthCapture` picks
the code up automatically with no further action needed. One shared
component change covers every Fyers panel in the app at once.

`tsc -p` (temp references-stripped config) — 431 pre-existing baseline
errors elsewhere, unchanged, zero new (investigated the ~15 "no exported
member" errors this surfaced on an unrelated regenerate — all pre-
existing, caused by FastAPI endpoints whose return type is a bare
`dict[str, Any]` rather than a Pydantic model, so `openapi-typescript`
never names a schema for them; confirmed by the total error count
*dropping* rather than rising). `vite build` clean; `vitest` 39/40 (same
pre-existing `dashboard.test.tsx` baseline). Live-verified:
`GET /api/v1/fyers/auth/login-url` returns the real
`https://api-t1.fyers.in/api/v3/generate-authcode?...` URL with the
account's real `client_id`; the running `vite preview` bundle hash
confirmed to match the fresh build.

## Charges by order size + split-vs-single comparator (owner 2026-10-30 —
"Order P/L ladder — NSE:NHPC-EQ / need another one full elaborate needed
each buy is tere now i need over all elaborate per stocks & Buy Sell
Charges 250 500 1000 fixed charges and dynamic charges arrive percentage
so i can sell part or full i can decide because 72.65/72.92 250 250 is it
good? i hope both not getttig any different")

Checked the real question against this account's own synced data before
building anything: queried `fyers_charges`/`fyers_trades` directly for
every real segment-1 (equity) day and its own distinct order count
(`group_fills_by_order`-style grouping on `order_number`). The result was
unambiguous — `brokerage == ~20 × that day's own order count` across
1/1/1/1/1/2/2/3/3 real orders (20/20/20/20/20/40/40/60/60), one near-exact
match out of five, not a coincidence. **Brokerage is charged per executed
order, not per share and not proportional to trade value** — every other
component (STT, transaction charges, GST, SEBI charges, stamp duty)
genuinely is proportional to trade value by rule and doesn't care how many
orders the same total quantity is split across. That is the real,
data-grounded answer to "is it good / i hope both not getting any
different": **no — splitting a sell into two separate orders always costs
one extra order's worth of the fixed brokerage fee, even when the combined
quantity and value are identical.**

New `ChargeRateModel` (`app/fyers/charges.py`) — `per_order_fee` (total
brokerage ÷ total distinct orders, counted only on days that actually have
a synced charge row, so a trade synced ahead of its own charge-report row
never dilutes the figure) and `dynamic_rate_pct` (everything *except*
brokerage, pooled, ÷ total turnover, as a %) — derived from this account's
own history, not a hardcoded published rate table (Fyers' exact brokerage
plan isn't published per-account). `derive_charge_rate_model(charges,
trades)`; `OrderSizeEstimate`/`estimate_order_charge(qty, price, model)` —
one hypothetical order's fixed + dynamic + total charge. New
`charge_rate_model_report(session, *, segment_type, symbol=None,
price=None, qty_tiers=(250,500,1000))` in `reports.py` (segment-scoped,
not per-symbol — the fee structure is the same for every equity symbol in
a segment, and scoping it per-segment gives a larger, more reliable
sample) — resolves `price` from the given `symbol`'s own last synced
trade when not given explicitly, `None` (→ 422) when neither resolves.
New `GET /fyers/charges/rate-model?segment=&symbol=&price=`
(`FyersChargeRateModelResponse`/`FyersOrderSizeEstimate` schemas). No new
POST endpoint for the split comparison — it's just summing this same
per-order estimate across legs, computed **client-side**
(`estimateFyersOrderCharge` in `queries.ts`, mirroring the Python formula
exactly), since every dynamic component is linear in trade value and
needs no round trip.

Tests: 5 new pure in `tests/test_fyers_charges.py` (108 total, was 103) —
`derive_charge_rate_model` reproduces the real per-order rate from
data shaped exactly like the live account's own rows (including the
"ignores a trade synced ahead of its own charge day" edge case and the
all-zero fallback), `estimate_order_charge`'s fixed/dynamic split, and a
golden reproduction of the owner's own literal scenario (250 @ 72.65 +
250 @ 72.92 as two orders vs. one combined 500-share order) asserting the
extra cost of splitting equals `per_order_fee` **exactly**, and that the
two legs' dynamic charges sum to exactly the combined order's dynamic
charge (no hidden difference there). Backend **906 pass** (was 902,
non-DB); ruff/black clean.

Frontend: new `ChargeRateModelPanel` ("Charges by order size — `<symbol>`")
rendered inside both the Open Positions and Closed Positions per-symbol
click-through detail (reused as-is — `charge_rate_model_report` resolves a
last trade price regardless of whether the position is still open), right
after the existing Order P/L ladder / What-if pairing — a 250/500/1000
ladder (fixed / dynamic / total columns) plus a "compare — sell in two
pieces vs. one order" calculator (two qty/price leg inputs, reactive, no
button) showing "as two separate orders" vs. "as one order" totals and the
extra cost of splitting. `useFyersChargeRateModel` hook + regenerated
`schema.ts`. `tsc -p` (temp references-stripped config) — 431
pre-existing baseline errors, unchanged, zero new; `vite build` clean;
`vitest` 39/40 (same pre-existing `dashboard.test.tsx` baseline).

**Live-verified end to end on real NHPC data**, including a real browser
screenshot (a throwaway `VITE_SHARE_MODE=0` dev server on `:5174`, since
the shared `:5173` preview's passcode gate blocks an unauthenticated
Playwright session — the standing convention for this project): direct
DB query confirmed the real per-order brokerage pattern first; the live
`GET /fyers/charges/rate-model?segment=equity&symbol=NSE:NHPC-EQ` returned
`per_order_fee: 19.48`, `dynamic_rate_pct: 0.322%` from 18 real orders,
priced at `72.65` (NHPC's own last synced trade — coincidentally the
owner's own first leg price); the ladder's 250/500/1000 rows matched a
hand-run Python reproduction exactly. In the browser: opened NHPC's
closed-position detail, scrolled to the new panel, filled leg A/B with the
owner's own literal `72.65`/`72.92` — the compare box showed **"as two
separate orders: 156.19 / as one order (500 @ 72.7850): 136.71 / extra
cost of splitting: 19.48"**, matching the Python reproduction to the
cent; zero console errors. Answered the owner directly from this: selling
250 @ 72.65 then 250 @ 72.92 as two separate orders costs about ₹19.48
more than placing one single 500-share sell order at the blended price —
not "different" in the P&L sense (the two prices are whatever they are),
but genuinely more expensive in charges purely because of the extra
per-order brokerage; if both chunks can go out as one order (or as
multiple *fills* of one order — Fyers already splits a single order into
several fills without extra brokerage, confirmed earlier this session),
there's no reason to pay the second fixed fee.

## Redesigned to a standalone, named-component break up (owner, same day
— "no need to set one stock its common Buy Sell Partly if i sell 100
quantity 1 rupee means 20 20 Chages Dp charges 14 and STT will be
dybnamic like i need a break up")

Two real gaps in the panel built an hour earlier: it required a `symbol`
(the owner's point — the fee structure is the same for every equity
symbol in a segment, so gating it behind one stock was the wrong shape),
and it collapsed everything non-brokerage into one "dynamic" number
rather than naming each real charge line the way the owner's own worked
example did (brokerage twice, DP charges once, STT called out on its
own).

Checked DP charges against the real account before modelling anything,
since they had never been surfaced anywhere in this module: confirmed
live in `fyers_ledger_entries` — they are **not** in the Charges Report
at all, only the Ledger Report, as their own `"DP transaction charges"`
row, posted on a real settlement lag (dates didn't line up with the
actual sell day in several cases). Real observed amounts on this account
ranged ₹14.75–₹84.96 across 12 postings and didn't reduce to one clean
per-order or per-scrip-per-day formula from the data available — rather
than assert an unconfirmed formula, the DP charge is an **owner-editable
input** (default ₹14.75, the real observed minimum — also almost exactly
the owner's own "14" guess), with the real observed range/count disclosed
alongside it as context, the same precedent this module already uses for
the MTF rate/funded-% inputs Fyers doesn't expose a clean field for
either.

Also fixed, while rebuilding the rate model to be component-level rather
than one blended rate: **stamp duty is buy-side only by rule** (the
depository only stamps a purchase), so `stamp_duty_rate_pct` is now total
stamp duty ÷ total **buy-side** turnover specifically (not blended
turnover, which would have understated it by roughly half); **GST is
exactly 18% of (brokerage + transaction charges)**, confirmed earlier
this session against 8 real rows, computed directly from those two
instead of approximated as its own %-of-turnover rate. This surfaced a
genuinely more accurate finding for the split-vs-single comparator built
an hour earlier: since GST includes 18% of the *fixed* brokerage, an
extra order costs not just one more brokerage fee but that fee **times
1.18** (brokerage + GST on it) — a real correction to the simpler
"extra cost = brokerage only" claim from the first version, caught by a
test assertion that didn't match the real arithmetic rather than assumed
correct.

New `GST_RATE_PCT` constant; `ChargeRateModel` rebuilt with one rate per
real component (`transaction_charges_rate_pct`/`stt_rate_pct`/
`stamp_duty_rate_pct`/`sebi_toc_rate_pct`/`ipft_rate_pct`) plus
`dp_observed: DpChargeStats` (count/min/max/mean, informational only);
`derive_charge_rate_model` gained an optional `ledger_entries` param and
now also computes buy-side-only turnover from the real trade history (not
from the Charges Report, which has no buy/sell split). New
`is_dp_charge_row`. `OrderSizeEstimate`/`estimate_order_charge` rebuilt to
take a `side` ("BUY"/"SELL") and a caller-supplied `dp_charge`, returning
every named line (brokerage/dp_charge/transaction_charges/gst/stt/
stamp_duty/sebi_toc/ipft/total_charge) — DP only ever applied on a sell,
stamp duty only ever on a buy, both by rule not approximation.
`charge_rate_model_report`/`GET /fyers/charges/rate-model?segment=`
simplified to return the model alone — no `symbol`/`price`/`qty`/`ladder`
params or fields at all; every estimate (named breakdown, qty ladder,
split-vs-single compare) is computed **client-side** from this one model
via a new `estimateFyersOrderCharge(qty, price, side, model, dpCharge)`
in `queries.ts`, mirroring `charges.estimate_order_charge` exactly — no
second endpoint needed since every %-of-value component is linear in
trade value.

Tests: reworked the 5 tests from the first version into 7 (110 pure total,
was 108 after the first version, 103 before this feature started) —
covers each component's own rate (including the buy-turnover-only stamp
duty case), `dp_observed` from real-shaped ledger rows, every named line
on `estimate_order_charge` for both a buy and a sell, and the corrected
split-vs-single golden case (`extra_cost == per_order_fee × 1.18 + dp`,
not `per_order_fee + dp`) — caught the GST-on-brokerage effect exactly
this way, by writing the simpler assertion first, watching it fail by a
clean ₹3.6 (= 18% of ₹20), and tracing that to the real formula rather
than loosening the assertion. Backend **908 pass** (was 906, non-DB);
ruff/black clean.

Frontend: `ChargeRateModelPanel` rebuilt as a standalone top-level
`<Panel>` (no longer nested in, or dependent on, a position's own
detail — removed from both the Open and Closed position click-throughs,
now sits once on the page between them) — segment toggle (equity/fno),
qty + buy price + optional sell price + an editable DP-charge input, a
component-by-component **Brokerage / DP charges / Exchange / GST / STT /
Stamp duty / SEBI / IPFT / Total** table for the buy leg and sell leg
side by side plus a round-trip total, a sell-side 250/500/1000 qty
ladder, and the same split-vs-single-order compare box as before (now
using the corrected, component-level math). `tsc -p` (temp
references-stripped config) — 431 pre-existing baseline errors,
unchanged, zero new; `vite build` clean; `vitest` 39/40 (same
pre-existing `dashboard.test.tsx` baseline).

**Live-verified end to end on the real account**, including a real
browser screenshot (throwaway `VITE_SHARE_MODE=0` dev server on `:5174`,
same standing convention as the login-link feature earlier — the shared
`:5173` preview's passcode gate blocks an unauthenticated Playwright
session): `GET /fyers/charges/rate-model?segment=equity` returned real
`dp_observed: {count: 12, min: 14.75, max: 84.96, mean: 45.23}` — exactly
matching a direct DB query of the real `fyers_ledger_entries` table run
before any code was written, confirming the ledger rows exist and are
correctly classified. In the browser: entering qty 100 / buy 1.00 / sell
1.05 / DP 14.75 rendered **Brokerage 19.48 on both legs, DP charges 0.00
(buy) / 14.75 (sell), STT 0.27/0.28 (genuinely dynamic, varies with
price), round trip total 61.30** — directly matching the owner's own
"20 20 ... Dp charges 14 ... STT dynamic" framing; filling the split
compare with the owner's own earlier real example (72.65/72.92, 250+250)
showed **"as two separate orders: 177.02 / as one order: 139.29 / extra
cost of splitting: 37.73"**, matching `per_order_fee × 1.18 + dp = 19.48
× 1.18 + 14.75 = 37.73` exactly; zero console errors on either
screenshot.

## Three execution-planning ladders — quantity, amount, number of times
(owner, same day — "ok price for buy order for 250,500,750,1000 and
Price for Sell order 250,500,750 amount 25k,50k,75k,1L,2L3 Charges based
on quantity and amount no of times then will plan for how to execute")

Pure frontend, no backend/schema change — every figure was already
reachable from the one rate-model response fetched a turn earlier, just
not laid out as reference ladders yet. Three additions to the "Buy / sell
charges — break up" panel:

- **Charges by quantity** — buy charge / sell charge at qty 250, 500,
  750, 1000, using the buy/sell prices already entered in the form above.
- **Charges by amount** — at ₹25,000 / ₹50,000 / ₹75,000 / ₹1,00,000 /
  ₹2,00,000 / ₹3,00,000, qty worked out as `floor(amount ÷ price)`
  separately for the buy and sell price (they can differ), then charged
  at that qty.
- **No. of times** — splits the form's own `qty` into 1 through 5 equal
  orders at the sell price (or buy price if no sell price is set),
  showing total charge and the extra cost versus placing it as one
  order — a direct execution-planning view of the GST-corrected
  per-order cost found the turn before (each extra order adds
  `per_order_fee × 1.18 + dp_charge`, confirmed linear across 1→5 in the
  live screenshot: 240.89 / 278.62 / 316.35 / 354.09 / 391.82, a constant
  +37.73 step). Kept separate from the existing two-leg "Compare" box
  below it (which still lets each piece carry its own price, e.g. the
  owner's own 72.65/72.92 example) — different question, both useful.

`tsc -p` (temp references-stripped config) — 431 pre-existing baseline
errors, unchanged, zero new; `vite build` clean; `vitest` 39/40 (same
pre-existing `dashboard.test.tsx` baseline). Live-verified with a real
browser screenshot (throwaway `VITE_SHARE_MODE=0` dev server on `:5174`,
same standing convention): qty 1000 / buy 72.00 / sell 72.80 — the
quantity ladder's own 1000-row (234.21 buy / 240.89 sell) matched the
breakdown table's own Buy/Sell totals exactly; the amount ladder's
₹1,00,000 row resolved buy qty 1388 (`floor(100000/72)`) and sell qty
1373 (`floor(100000/72.80)`) correctly; the number-of-times ladder
stepped 240.89 → 278.62 → 316.35 → 354.09 → 391.82, a constant ₹37.73
increment per extra order, matching the formula from the turn before
exactly; zero console errors.
**Real bug found and fixed 2026-10-30** (owner — "when we look fyers 1000
qt 50 buy sell 51 they showing charges 159 around only", pointing at
Fyers' own public calculator, `fyers.in/calculators/brokerage`, as a
reference figure to check our tool against). Fetched Fyers' own published
rate card (`fyers.in/charges-list`) for cross-reference: delivery/MTF
STT is 0.1% on both buy and sell, exchange transaction 0.0030699%, SEBI
₹10/crore. Queried this account's own real `fyers_charges`/`fyers_trades`
rows directly and found the root cause: `derive_charge_rate_model`'s
`total_turnover` (the denominator for `stt_rate_pct`/
`transaction_charges_rate_pct`/`sebi_toc_rate_pct`) was summed from the
Charges Report's own `turnover` column — which is **unreliable on this
account**, reporting a flat `0` on several real trading days
(2026-10-08, -14, -19, -22, -23) even though brokerage/STT/stamp duty on
those same days were genuinely nonzero. Real total turnover from the
Trade History's own `trade_value` for the same date range: ₹10,10,763.75;
the flaky report-field sum: only ₹3,53,555 — a ~2.86x understatement of
the denominator, which **inflated every rate built on it** (`stt_rate_pct`
alone read 0.268%, vs. Fyers' own published 0.1% — a ~2.7x overstatement).
`buy_turnover` (stamp duty's own denominator) already used the reliable
Trade History source — `total_turnover` now matches it. Same bug, same
fix, in `reports._observed_charge_rate` (the per-rupee estimate `open_
positions_report`/`closed_positions_report`/`position_detail_report`/
`order_pnl_ladder_report` all use for a hypothetical exit or an
unattributable entry) — its own `turnover` summed straight off
`FyersCharge.turnover`; now summed off `FyersTrade.trade_value` restricted
to dates with a synced charge row. Tests: 1 new pure (golden case: a
charge row with `turnover="0"` on a real-shaped day, trade value
`172510` — asserts the derived `stt_rate_pct` uses `172510`, not `0`) +
the existing golden fixture test strengthened with a `sample_turnover`
assertion; 1 existing DB-marked test's own expected value corrected (its
fixture already modelled the exact bug — a charge row's `turnover`
deliberately not matching any real trade sum — but the test had
asserted the old, wrong behavior). Backend **909 non-DB pass** (was 908,
+1); ruff/black clean. No schema/response-shape change (same fields,
corrected values) — no frontend rebuild needed. **Live-verified**:
restarted the API, `GET /fyers/charges/rate-model?segment=equity` now
returns `stt_rate_pct: 0.0939%` (was `0.268%`) and
`transaction_charges_rate_pct: 0.00307%` (was `0.00878%`) — both now
within rounding of Fyers' own published delivery/MTF rates
(0.1%/0.0030699%); hand-recomputing the owner's own qty 1000 / buy ₹50 /
sell ₹51 example with the corrected rates gives a round-trip total of
**≈₹166**, down from **≈₹349** before the fix — now within ~5% of the
real Fyers calculator's own ₹159 for the same inputs (the owner's original
reference point), where the old, buggy figure was more than double it.

### Payoff ladder "rises" data + a running interest-delta column (2026-11-06)

Owner — "can u show break even chart rises data and MTF interest 0th day
charges and MTF 10 charges not varient but MTF changes like change",
disambiguated via `AskUserQuestion` into two separate, purely frontend
fixes (no backend/schema change):

1. The Payoff Ladder table's `PayoffBar` CSS bars alone made every row
   except the highlighted breakeven one read as nearly flat/invisible —
   net payoff genuinely is close to zero right around breakeven, so a bar
   scaled against the ladder's own extremes shrinks to a hairline there.
   `PayoffLadder` gained two explicit columns, **vs breakeven** (signed
   price delta) and **% move**, both derived client-side by finding the
   one row already flagged `is_breakeven` — the "rise" now reads as a
   number at every row, not only as bar width.
2. The owner's "day 0 vs day 10 not variant" observation on the per-order
   Lot Interest Ladder (the "elaborate" drill-down under the Order P/L
   ladder, §"Order P/L ladder" above) is correct **by design**: a lot's
   own daily interest is flat while its open qty hasn't changed, and only
   steps when a partial closure changes the borrowed amount. Added a
   **Δ vs prev day** column (the owner's own explicit pick among three
   offered readings) so that's visible as its own number — `0.00` on a
   flat run, non-zero only the day a closure actually moves it.

`tsc -p`/`vite build` clean (zero errors in `FyersCharges.tsx`); not
live-screenshotted (no Playwright this session) — verified via a clean
build and confirming the running `:5173` preview served the exact
rebuilt bundle.

### Day-wise breakeven-point ladder (2026-11-06, same day)

Owner — "horizant day breakeven point day wise line chart" — read as a
**table ladder** (decision 11 bars charts everywhere outside one narrow
astro-screen exception), not a request for a new charting library:
showing how the breakeven price itself drifts upward day by day, purely
because more MTF interest has accrued while entry value, qty and charges
all stay fixed.

`InterestAccrualRow` (in `app/fyers/charges.py`) gained
`breakeven_price`; `interest_accrual_ladder` gained optional `qty`,
`entry_charges`, `exit_charges` params — omitting them (the pre-existing
default, `qty=0`) keeps every other caller's rows at breakeven `0`, so no
existing behaviour changed. Each day's breakeven =
`(buy_val + entry_charges + that day's own cumulative_interest +
exit_charges) / qty` — the exact same formula `estimate_position_
breakeven` already uses for its one lump-sum figure, evaluated at each
day's own cumulative interest instead of only the final total.
`position_detail_report` now threads `position.qty`/
`be.estimated_entry_charges`/`be.estimated_exit_charges` through. New
`FyersInterestAccrualRow.breakeven_price` field.

Tests: 2 new pure in `test_fyers_charges.py` — breakeven rises strictly
day over day and matches the formula exactly at every row; stays `0`
without a `qty`. Backend **917 non-DB pass** in a clean environment (the
live Upstox/Fyers credentials from `deploy/.env`, if sourced into the
test shell, trip 2 unrelated pre-existing tests that expect no real
token present — not a regression, confirmed by re-running those two in
isolation without the env sourced); ruff/black clean.

Frontend: the "MTF interest — day-by-day accrual" panel (under a
position's "elaborate" detail) gained a **breakeven price** column, the
last (today's) row highlighted, and an "ltp above/below" tag per row so
it's legible at a glance whether the current price has already cleared
that day's breakeven. `schema.ts` regenerated against the restarted API.

**Live-verified** on the real open `NSE:IRCTC-EQ` position: the 15-row
ladder's own last-day breakeven (452.647819102756) matched the
position's top-level `breakeven_price` field exactly, climbing
monotonically 450.59 → 452.65 across the 15 days as interest accrued,
with LTP (456.95) correctly tagged "above" on every row. `tsc -p`/`vite
build` clean; the running `:5173` preview confirmed serving the exact
rebuilt bundle.

### Standalone breakeven calculator — Price × Day grid (2026-11-07)

Owner pasted a worked spreadsheet example (buy 1000, qty 100,
2x/3.4x/3.7x/5x leverage tiers each showing "U Pay"/"Fyer Pays"/16.49%/
per-day-interest, then a second paste showing a Price (rows, ₹1 steps)
× Day (columns) grid with "BREAK EVEN" marked in one cell per day,
stepping diagonally as MTF interest accrues) and asked to calculate
breakeven from those inputs. Disambiguated via `AskUserQuestion` into
two questions: (1) a brand-new **standalone** calculator — no real
synced Fyers position needed — rather than just re-checking the
existing per-position ladder's numbers; (2) the **Price × Day matrix**
shape from the mock, not the day-list-with-breakeven-column format the
real per-position ladder above already uses.

Pure frontend, no backend/schema change — every input is manual and the
math is simple arithmetic, reusing pieces already on this screen:
`estimateFyersOrderCharge` (the same account-observed rate model the
"Buy / sell charges" panel already uses) for entry/exit charges, and the
identical breakeven formula `interest_accrual_ladder` already uses,
`(buy_val + entry_charges + cumulative_interest + exit_charges) / qty`,
computed client-side instead of server-side since nothing here is tied
to a real position.

New `BreakevenCalculator` component
(`frontend/src/features/fyers/FyersCharges.tsx`), rendered as its own
top-level panel right after "Buy / sell charges — break up". Leverage
preset buttons (2x / 3.4x / 3.7x / 5x, plus a free-form override) derive
`funded_pct` directly from the owner's own "U Pay / Fyer Pays" framing:
at leverage `L`, total exposure = `L ×` your own margin, so the share
Fyers lends is `(L-1)/L` — e.g. 3.7x → 72.97%, matching Fyers' own
published MTF worked example already confirmed earlier this session.
Daily interest is a flat simple-interest model on the funded amount at
the owner's own entered rate (default 16.49%) — deliberately **not**
the real slab-rate table the MTF funding ledger screen uses, since a
hypothetical trade has no real account-wide borrowed-balance history to
key a slab off.

The grid itself: rows = price in a configurable step (default ₹1) from
the buy price up to a target/ceiling price; columns = day 0 through a
configurable day count (capped at 90); each row is marked "BREAK EVEN"
in the first day-column whose breakeven price reaches or exceeds that
row's price — reproducing the owner's own diagonal-stepping mock
exactly. A summary strip above the grid also states the day the
breakeven reaches the ceiling price directly, so the headline number
doesn't require scanning a wide table. Exit charges are necessarily
approximated at the target/ceiling price for every row (not solved
separately per row's own price) — the same disclosed limitation the
real per-position payoff ladder already carries, stated in the panel's
own intro text.

Defaults reproduce the owner's own pasted example (buy 1000, qty 100,
2x leverage, target 1010, 16.49%) as the first thing rendered, so it
doubles as a live cross-check of their own worked numbers.

`tsc -p` (temp config without `references`) clean, zero errors in the
touched file; `npx vite build` clean; `vitest run` 39/40 (same
pre-existing `dashboard.test.tsx` baseline, unrelated). The running
`:5173` preview confirmed serving the exact rebuilt bundle (same asset
hash as the build output) with no restart needed.

### Breakeven calculator embedded on a real open position (2026-11-07, same day)

Owner — "WHEN I CLICK OPEN POSITION NEED Breakeven calculator — day
wise": the standalone calculator above needed manually re-typing a
position's own qty/buy price/funded %/rate; the ask is to see the same
Price × Day grid directly inside a real open position's own detail
click-through, pre-filled from its own real figures.

Refactored first so the grid isn't duplicated: `computeBreakevenGrid`
(pure function — price rows, day columns, the day-for-each-row marker
lookup, the day-reaches-ceiling figure) and `BreakevenGridTable` (the
shared `<table>` JSX) are now used by both the standalone calculator
and the new embedded view.

New `PositionBreakevenGrid` component, rendered inside the existing
open-position "show breakeven / charge components / MTF ladder /
interest ladder / payoff ladder details" toggle, right after the Payoff
Ladder — so it's reached the same way as every other detail table on
that panel (click a position → expand details). Pre-filled straight
from the position's own `FyersPositionDetailResponse`: `qty`, `buy_avg`,
`buy_val`, `funded_pct`, `interest_rate_pct`, `entry_charges.total` —
the identical inputs the "Breakeven breakdown" table just above it
already uses, so the two stay consistent with each other. Target price
defaults to the position's own current `ltp`; price step defaults to a
small heuristic span around LTP vs. buy price (still editable); exit
charges recompute at the chosen target price via the same observed rate
model once it loads, falling back to the position's own already-
computed `exit_charges.total` (at LTP) before that. `key={symbol}` on
the call site resets the grid's local inputs to fresh defaults whenever
a different position is opened.

Pure frontend, no backend/schema change. `tsc -p` (temp config) clean,
zero errors in the file; `npx vite build` clean; `vitest run` 39/40
(same pre-existing baseline). The running `:5173` preview confirmed
serving the exact rebuilt bundle.

### Standalone calculator now auto-fills from real open positions (2026-11-07, same day)

Owner, quoting the standalone calculator's own intro text back —
"THEASE VALUE NEED TO FILLE ON OPEN POSITIONS ITS DEFAULT SHOWING NOW":
the standalone panel (unlike the embedded one just added above, which
lives behind a position's own detail click-through) always rendered
the hypothetical worked example (buy 1000, qty 100, target 1010) as its
default, even with real open positions available.

`BreakevenCalculator` now also calls `useFyersPositions({})` and, the
first time that list loads, auto-fills `qty`/`buyPrice`/`targetPrice`
from the first real open position via a `useEffect` gated on a one-shot
`autoFilled` flag (so it doesn't keep overwriting the fields on every
refetch). A new **"load from open position"** `<select>` (only shown
when at least one open position exists) lets the owner switch to a
different one, or explicitly pick "— manual entry —" to go back to
typed-in numbers. Deliberately only pulls the three *real* facts a
position actually carries (qty, average buy price, current LTP) —
leverage, MTF rate, price step, days-to-show and the DP charge stay the
owner's own assumptions either way, since Fyers exposes no real
per-position borrowed amount to derive a leverage figure from (same
reasoning already documented for the embedded grid above).

Pure frontend, no backend/schema change. `tsc -p` (temp config) clean,
zero errors in the file; `npx vite build` clean; `vitest run` 39/40
(same pre-existing baseline). The running `:5173` preview confirmed
serving the exact rebuilt bundle.

### Explicit horizontal scroll for the Price × Day grid (2026-11-07, same day)

Owner — "GIVE A HORIZONTAL SCROLL FOR DAYS": the grid's wrapper already
had `overflow-auto`, but the `<table className="w-full ...">` inside it
was letting the browser shrink every "Day N" column to fit the
container instead of actually overflowing, so widening "days to show"
just squeezed columns thinner rather than producing a scrollbar.

Fixed in the shared `BreakevenGridTable` (used by both the standalone
calculator and the embedded per-position grid, so this applies to
both): the table is now `w-max min-w-full` with a fixed `min-w` and
`whitespace-nowrap` on every "Day N" header/cell, so past a handful of
columns the table genuinely exceeds the container's width and the
wrapper's `overflow-x-auto` scrolls — the sticky price column stays
pinned to the left (now with an explicit `z-10` and a right border, so
it visibly separates from the scrolling day columns) while scrolling.

Pure frontend, no backend/schema change. `tsc -p` (temp config) clean,
zero errors in the file; `npx vite build` clean; `vitest run` 39/40
(same pre-existing baseline). The running `:5173` preview confirmed
serving the exact rebuilt bundle.

### Grid simplified — no price column, cell shows the price directly (same day)

Owner — "DONT SHOW THE PRICE LEFT REPLACE THEIR IN BREAK EVEN TEXT TO
PRICE": the Price × Day matrix (one row per price level, a "BREAK
EVEN" badge marking which day's column reached it) is gone — there is
no separate price axis any more. The grid is now a single row, Day 0
across to the right, each cell holding the *actual breakeven price for
that day* directly, in place of the old generic "break even" label.

`computeBreakevenGrid` dropped `buyPrice`/`step`/`priceRows`/
`markerDayForRow` entirely (no price-row stepping left to compute) and
now just returns `breakevenAt`/`ceiling`/`dayCols`/`dayReachesCeiling`;
`BreakevenGridTable` renders one `<tr>` with `breakevenAt(d)` per day
column instead of a matrix. The "price step" input disappeared from
both the standalone calculator and the embedded per-position grid
(nothing left for it to control). The horizontal-scroll fix from
moments earlier still applies unchanged — the single row still scrolls
past a handful of days, with the row's own label ("exit price to break
even" / "breakeven price") pinned to the left instead of a numeric
price column.

Pure frontend, no backend/schema change. `tsc -p` (temp config) clean,
zero errors in the file; `npx vite build` clean; `vitest run` 39/40
(same pre-existing baseline). The running `:5173` preview confirmed
serving the exact rebuilt bundle.

**Default days widened to 50 (same day)** (owner — "NEED FOR NEXT 50
DAYS"): `daysToShow` default changed `15` → `50` in both the standalone
calculator and the embedded per-position grid (still capped at 90,
still editable). `tsc -p`/`vite build` clean; `vitest run` 39/40 (same
baseline); the running `:5173` preview confirmed serving the exact
rebuilt bundle.
