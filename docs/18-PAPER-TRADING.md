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
exchange transaction, SEBI (₹10/crore), stamp duty (buy only), IPFT, GST = 18% ×
(brokerage + exchange + SEBI + IPFT), DP ₹14.75 per delivery/MTF sell.

Default rates (% of trade value; options on premium):

| Product | STT buy / sell | Exchange | Stamp (buy) |
|---|---|---|---|
| OPTION | 0 / 0.15 | 0.03503 | 0.003 |
| FUTURE | 0 / 0.05 | 0.00173 | 0.002 |
| EQ_INTRADAY | 0 / 0.025 | 0.00297 | 0.003 |
| EQ_DELIVERY, EQ_MTF | 0.1 / 0.1 | 0.00297 | 0.015 |

These are the published rate card as understood on 2026-12-06 (F&O STT at the
post-April-2026 rates). **They are not authoritative** — verify against a real Fyers
contract note and edit. MTF interest: funded 72.5% of position value at Fyers' real slab
rate (`app.fyers.charges.mtf_slab_rate`), simple daily, charged per calendar day held.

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
- Step 4 — live-session check against a real contract note: pending. Needs a trading day. Checklist:
  1. Before 09:20 — an entry is rejected with `entry_window`.
  2. Option buy with no stop-loss → rejected (`stop_loss_required`); with stop and target → filled at LTP ± 0.05% slippage.
  3. A sixth entry, a fourth open position, or a far strike / third expiry → rejected by the matching rule.
  4. Set a stop just under the LTP → the worker closes it within ~1 min (`STOP_LOSS` order, `source` shown in Orders).
  5. Leave one option open → square-off at 15:15 (`SQUARE_OFF`).
  6. Manual close after 15:00 or past the loss limit → always allowed.
  7. Compare one fill's charge breakdown with a real Fyers contract note for the same contract / qty / price; edit `DEFAULT_RATES` in `app/paper/charges.py` if any component differs.
