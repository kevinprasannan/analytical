# 18 — Paper trading

Owner-authorised 2026-12-06 ("Plan a paper trading small level we will plan rule and
restriction" → "confirm go.. now paper trading, future will plan live").

## 1. What it is

A simulated trading account inside Analytical. **No order is ever sent to any broker.**
The user enters every trade; the app checks the user's own rules before accepting it,
prices open positions from data the app already has, and **auto-closes** a position only
on the user's own stop-loss / target / square-off-time rules. It never opens a trade.

This is a narrow extension of decision 15 (CLAUDE.md §3b, 2026-12-06). Live trading is a
**future** plan and needs its own authorisation; nothing here places, routes or prepares
a real order.

## 2. Scope (v1)

| | |
|---|---|
| Instruments | NIFTY / BANKNIFTY / SENSEX options and index futures (tracked universe); NSE stocks — delivery, intraday, MTF |
| Capital | ₹1,00,000 starting (editable) |
| Charges | Fyers-style real charges per fill (§4) |
| Entry | Manual only (form, or "paper-trade these legs" from the strategy builder) |
| Exit | Manual, or auto: stop-loss / target / square-off time (§6) |

## 3. Rules (defaults — all editable)

Checked by `app.paper.rules.check_order` before an order is accepted. A rejected order
is stored with the rules it broke. **An order that only reduces/closes an existing
position is never blocked** — the user can always exit.

| Rule | Default |
|---|---|
| `max_daily_loss` | ₹2,000 — day P&L (realised + unrealised, net of today's charges) at or below −limit ⇒ no new entries today |
| `count_open_risk` | true — an entry is blocked if day P&L − risk already open (each open position from its current price to its stop; no stop = its whole value) − this trade's risk would go below −`max_daily_loss` |
| `daily_loss_autoclose` | true — kill switch: once day P&L (incl. open positions) reaches −`max_daily_loss`, the worker closes every open position (`DAILY_LOSS`; a position whose own stop / target / square-off fired at the same time keeps that reason) |
| `max_risk_per_trade` | ₹1,000 = \|entry − stop\| × qty |
| `require_stop_loss` | true (stop and target must be on the correct side of entry) |
| `max_open_positions` | 3 |
| `max_capital_used_pct` | 50% of starting capital (§5) |
| `entry_start` / `entry_end` | 09:20 – 15:00 IST, weekdays |
| `square_off` | 15:15 IST — options, futures, equity intraday |
| `max_trades_per_day` | 5 entries (orders that open or add; exits don't count) |
| `slippage_pct` | 0.05% — buys fill at LTP·(1+s), sells at LTP·(1−s), on the ₹0.05 tick |
| Options | nearest 2 expiries; within ±10 strikes of ATM; buy only (`option_allow_short=false`) |
| Futures | 1 lot max |
| Equity | ₹50,000 max per stock; short only as intraday; MTF allowed |

## 4. Charges (`app.paper.charges`)

Per fill, per product, each component rounded to paise:
brokerage (₹20 flat, or min(₹20, pct·value) for equity), STT (product-dependent side),
exchange transaction, SEBI (₹10/crore), stamp duty (buy only), GST = 18% ×
(brokerage + exchange + SEBI), DP ₹14.75 per delivery/MTF sell. **No IPFT** — Fyers' charge
rows never show one.

Default rates (% of trade value; options on premium):

| Product | STT buy / sell | Exchange | Stamp (buy) |
|---|---|---|---|
| OPTION | 0 / 0.15 | 0.03503 NSE · **0.0415 BSE (SENSEX)** | 0.003 |
| FUTURE | 0 / 0.05 | 0.00173 | 0.002 |
| EQ_INTRADAY | 0 / 0.025 | 0.00297 | 0.003 |
| EQ_DELIVERY, EQ_MTF | 0.1 / 0.1 | 0.00297 | 0.015 |

**Same-day round trips on delivery / MTF are charged as intraday** (as Fyers does): the
squared-off quantity gets intraday STT / stamp (and no DP); an order wholly squared off gets
intraday brokerage, and when it squares off *all* of an earlier opposite order, that order's
brokerage is re-charged at the intraday rule too (`fill_charges_same_day`). An earlier order
only partly squared keeps its own brokerage.

**Checked 2026-12-06 against the owner's 23 real Fyers charge days** (`fyers_charges` vs the
same days' `fyers_trades` re-priced with this model; expiry-settlement rows at price 0
excluded): F&O within ₹0.80 every day (brokerage exact); equity within ₹0.82 on 15 of 17
days. Known residuals: ETFs such as GOLDBEES pay no STT (not modelled, ~₹5 on 20-Nov), one
mixed MTF + delivery day (5-Nov, −₹7.65); Fyers rounds STT / stamp to whole rupees per day,
paper keeps paise. NSE option exchange rate rests on tiny samples (BSE rate is solid).
MTF interest: funded 72.5% of position value at Fyers' real slab rate
(`app.fyers.charges.mtf_slab_rate`), simple daily, charged per calendar day held.

## 5. Positions, P&L, capital (`app.paper.ledger`)

Fills are the source of truth; positions are derived by replaying them (average cost per
symbol; reducing realises `(fill − avg) × qty × direction`; crossing zero opens the
remainder at the fill price). Charges are tracked separately, never folded into the
average. Capital in use (paper approximation): option buy = premium; future = 15% of
notional; equity intraday = 20% (5×); MTF = unfunded 27.5%; delivery = full value.

## 6. Auto-close (`app.paper.autoclose`)

A worker job every minute in session reads each open position's latest price (options /
futures: latest stored M1 close; stocks: Upstox LTP) and closes it at that price when the
stop is hit, the target is hit, or — intraday products — the square-off time is reached.
Stop wins if both trigger. Simulated: a real stop can fill worse.

## 7. Storage / API / worker / UI

- **Tables** (migration `0013`, applied 2026-12-06) — `docs/03` §5.10.
- **Symbols / prices** (`app.paper.market`): options / futures by tracked `contract_key`;
  stocks by NSE trading symbol → `NSE_EQ|<ISIN>` from the local Upstox master. Fill price
  from the active provider's LTP (F&O fall back to the latest stored M1 close). Option
  `expiry_rank` = position among the tracked expiries ≥ today; `strikes_from_atm` from the
  underlying's live price and the expiry's strike step.
- **Limit orders:** accepted only if marketable now (buy limit ≥ LTP / sell ≤ LTP), filled
  no worse than the limit; there are no pending orders in v1.
- **API** (`app.api.routers.paper`) — `docs/07` §4.29.
- **Worker:** `analytical-paper-autoclose` job every `paper_autoclose_interval_seconds`
  (60) while `paper_autoclose` is on; in session only; a no-op until migration 0013 exists.
- **Screen** `/paper` (step 3): order form, open positions with live P&L, today's rule
  usage, history, blocked orders, stats. Tables only (decision 11).

## 8. Build status

- Step 1 — pure core + tests: **done** (`app/paper/`, `tests/test_paper_core.py`, 21 pass).
- Step 2 — tables + API + auto-close worker job: **done** (`app/paper/market.py`, `service.py`, `app/api/routers/paper.py`, migration `0013`; `tests/test_paper_service_db.py` 7 DB-marked — not run locally, no test DB). Migration applied to the live DB 2026-12-06 (after a `pg_dump` backup).
- Step 3 — screen + strategy-builder button: **done** (`frontend/src/features/paper/PaperTrading.tsx` at `/paper`, nav link "Paper": account + rule usage, order form with expiry/strike pickers from the tracked universe or an NSE stock symbol, open positions with inline stop/target edit and close, stats, order history incl. blocked orders, fill charge breakdown, editable rules; `frontend/src/features/option-strategy/PaperLegs.tsx` — "Paper-trade these legs" panel in the strategy builder, one simulated order per open leg). `vite build` clean, no new type errors; not screenshot-verified (no Playwright on this machine). 
- Step 4 — checks:
  - **Charges vs real Fyers rows: done** (§4).
  - **Session replay: done** — Fri 2026-12-04 replayed from stored M1 with a fake clock, in a
    rolled-back transaction (nothing persisted). Every rule blocked as expected (entry
    window, stop required / wrong side, max risk, option short, strike distance, expiry
    rank, max open positions, daily loss, entry after 15:00); a stop auto-closed 2 min after
    entry; three stops closed together at 13:04; a 15:15 square-off fired at 15:15; a manual
    close after 15:00 with the loss limit exceeded was accepted. **Gap found:** three
    positions each within `max_risk_per_trade` (₹975 each) lost ₹4,462 in one day against a
    ₹2,000 `max_daily_loss` — the daily-loss rule only blocked *new* entries. Fixed the same
    day (owner chose both): `count_open_risk` + `daily_loss_autoclose` (§3). Re-run: the
    second 10:30 entry is blocked and the day ends at −₹2,085 (the ₹85 over is charges and
    slippage past the stop).
  - **Live session: pending** — a real-time order through the screen, the worker closing
    within a minute.
