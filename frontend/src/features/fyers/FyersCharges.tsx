/** Fyers — charges, MTF interest & P&L (docs/17, owner 2026-10-24 — "i have
 * fyers login i need to analysis my trade book and Charges and MTF charges
 * only", then same day "add P/L and daya wise and stock wise" — a
 * deliberate reversal of the original "only" scope, recorded as such).
 * The owner's own Fyers account: brokerage/STT/GST/exchange/stamp-duty/
 * SEBI charges per day (or rolled up by month); MTF (Margin Trade Funding)
 * interest from the Ledger Report; realised P&L (Fyers' own already-
 * computed figure, not re-derived from raw trades) by day or by stock.
 * Synced manually via `analytical-fyers sync` — the worker never touches
 * this. Charges-by-symbol is an explicit *estimate* (Fyers' own Charges
 * Report has no symbol field) — P&L-by-symbol is not, since Fyers' own
 * Realised P&L Report is already per-symbol. Table only (decision 11); no
 * order placement, no trading signal of any kind — reporting only. */
import { Fragment, useEffect, useState } from "react";
import {
  estimateFyersOrderCharge,
  useFyersCharges,
  useFyersChargeRateModel,
  useFyersChargesBySymbol,
  useFyersClosedPositions,
  useFyersMtfFundingLedger,
  useFyersMtfInterest,
  useFyersOrderPnlLadder,
  useFyersPnl,
  useFyersPositionDetail,
  useFyersPositions,
  useFyersTradeLog,
} from "@/api/queries";
import { Badge, DataTable, Panel, ProblemError, Skeleton, type Col } from "@/components/primitives";
import { LastUpdated } from "@/components/LastUpdated";
import type {
  FyersChargeComponents,
  FyersChargeRow,
  FyersClosedPositionRow,
  FyersLotInterestDayRow,
  FyersManualPair,
  FyersManualTradeLeg,
  FyersMtfFundingDayRow,
  FyersMtfLadderStep,
  FyersMtfLedgerRow,
  FyersOrderPnlRow,
  FyersPayoffLadderRow,
  FyersPnlRow,
  FyersPositionDetailResponse,
  FyersPositionRow,
  FyersSymbolCharge,
  FyersTradeLogRow,
} from "@/api/generated/schema";
import { DASH, num } from "@/lib/format";

const CHARGE_COMPONENT_ROWS: [keyof FyersChargeComponents, string][] = [
  ["brokerage", "Brokerage"],
  ["transaction_charges", "Exchange"],
  ["gst", "GST"],
  ["stt", "STT"],
  ["stamp_duty", "Stamp duty"],
  ["sebi_toc", "SEBI"],
  ["ipft", "IPFT"],
];

// owner — "Today sold tata stell not reflecting" then "yes then only
// average will work out": Fyers' own Trade History report lags real
// fills by up to a day. Lets the owner enter a trade Fyers hasn't
// posted yet, per symbol, so it still participates in FIFO matching.
// Nothing is synced/persisted server-side — browser-local only, same
// precedent as the Strategy Builder's own saved-legs storage — so each
// entry has to be re-supplied on every read until the real sync catches
// up and it's removed.
const MANUAL_TRADES_KEY = "fyers-manual-trades";

function loadManualTrades(): Record<string, FyersManualTradeLeg[]> {
  try {
    const raw = localStorage.getItem(MANUAL_TRADES_KEY);
    return raw ? (JSON.parse(raw) as Record<string, FyersManualTradeLeg[]>) : {};
  } catch {
    return {};
  }
}

function saveManualTrades(all: Record<string, FyersManualTradeLeg[]>): void {
  try {
    localStorage.setItem(MANUAL_TRADES_KEY, JSON.stringify(all));
  } catch {
    // private browsing / storage disabled — the entry just won't persist
  }
}

// owner 2026-10-26, pasting the ladder's own real output — "i want to pair
// this 71.07-72.02 to match": an explicit override pinning one sell order
// to a specific buy order's lot, instead of the default oldest-lot-first
// FIFO. Same browser-local-only precedent as manual trades above.
const MANUAL_PAIRS_KEY = "fyers-manual-pairs";

function loadManualPairs(): Record<string, FyersManualPair[]> {
  try {
    const raw = localStorage.getItem(MANUAL_PAIRS_KEY);
    return raw ? (JSON.parse(raw) as Record<string, FyersManualPair[]>) : {};
  } catch {
    return {};
  }
}

function saveManualPairs(all: Record<string, FyersManualPair[]>): void {
  try {
    localStorage.setItem(MANUAL_PAIRS_KEY, JSON.stringify(all));
  } catch {
    // private browsing / storage disabled — the entry just won't persist
  }
}

// Owner — "i want to pair this 69.3 to 72.65 to match manual or also ok",
// disambiguated via AskUserQuestion: a hypothetical what-if shown
// separately, never applied to the real ladder above it. Pure client-side
// arithmetic on whatever rows are already on screen — no API call, no
// real-history constraint (the chosen buy/sell don't have to be
// chronologically compatible, since this never changes a real match).
function WhatIfPairing({
  rows,
  onApply,
}: {
  rows: FyersOrderPnlRow[];
  onApply: (pair: FyersManualPair) => void;
}) {
  const buys = rows.filter((r) => r.side === "BUY");
  const sells = rows.filter((r) => r.side === "SELL");
  const [buyOrder, setBuyOrder] = useState("");
  const [sellOrder, setSellOrder] = useState("");
  const [qtyOverride, setQtyOverride] = useState("");
  const [justApplied, setJustApplied] = useState(false);
  useEffect(() => setJustApplied(false), [buyOrder, sellOrder, qtyOverride]);
  if (buys.length === 0 || sells.length === 0) return null;
  const buy = buys.find((r) => r.order_number === buyOrder);
  const sell = sells.find((r) => r.order_number === sellOrder);
  const qty = qtyOverride ? Number(qtyOverride) : buy && sell ? Math.min(buy.qty, sell.qty) : 0;
  const pnl = buy && sell && qty > 0 ? (sell.price - buy.price) * qty : null;
  // owner, pasting a real rendered row — "REVERSE ORDER CANT BE PAIRED":
  // the backend already silently no-ops a pairing where the buy happened
  // after the sell it would close (the ladder's own FIFO walk has no way
  // to apply it), but nothing stopped the UI from adding it to state in
  // the first place — so it sat there, technically pending, until the
  // next response's `qty_matched: 0` triggered the stale-pair cleanup.
  // Catch it here instead, before it's ever added.
  const isReverse = !!buy && !!sell && buy.traded_at > sell.traded_at;
  return (
    <div className="mt-3 rounded border border-sky-200 bg-sky-50 p-2">
      <div className="mb-1 text-xs font-semibold text-sky-800">
        What-if pairing — hypothetical, not applied to the ladder above
      </div>
      <p className="mb-2 text-xs text-sky-700">
        Pick any buy and any sell from this symbol's own orders (any order — the P&amp;L preview
        here works even when it isn't chronologically possible) to see what the P&amp;L would
        have been if that buy had closed against that sell. Purely illustrative on its own — use{" "}
        <b>add to ladder</b> below to turn this exact pairing into a real override on the Order
        P/L ladder above — only enabled when the sell genuinely happened on/after the buy, since
        the ladder's own FIFO walk can't apply one that isn't chronologically real.
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          buy order
          <select
            className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
            value={buyOrder}
            onChange={(e) => setBuyOrder(e.target.value)}
          >
            <option value="">— select —</option>
            {buys.map((r) => (
              <option key={r.order_number} value={r.order_number}>
                {r.traded_at} · qty {r.qty} · {num(r.price, 2)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          sell order
          <select
            className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
            value={sellOrder}
            onChange={(e) => setSellOrder(e.target.value)}
          >
            <option value="">— select —</option>
            {sells.map((r) => (
              <option key={r.order_number} value={r.order_number}>
                {r.traded_at} · qty {r.qty} · {num(r.price, 2)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          qty (optional override)
          <input
            type="number"
            min={1}
            placeholder={buy && sell ? String(Math.min(buy.qty, sell.qty)) : ""}
            className="w-28 rounded border border-slate-300 px-1.5 py-1 text-slate-800"
            value={qtyOverride}
            onChange={(e) => setQtyOverride(e.target.value)}
          />
        </label>
        {(buyOrder || sellOrder || qtyOverride) && (
          <button
            type="button"
            className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
            onClick={() => {
              setBuyOrder("");
              setSellOrder("");
              setQtyOverride("");
            }}
          >
            reset
          </button>
        )}
      </div>
      {buy && sell && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-slate-800">
          <span>
            Hypothetical P&amp;L: ({num(sell.price, 2)} − {num(buy.price, 2)}) × {qty} ={" "}
            {pnl !== null ? (
              <b className={pnl >= 0 ? "text-emerald-600" : "text-rose-600"}>
                {pnl > 0 ? "+" : ""}
                {num(pnl, 2)}
              </b>
            ) : (
              <span className="text-slate-400">—</span>
            )}
          </span>
          <button
            type="button"
            disabled={qty <= 0 || isReverse}
            title={isReverse ? "reverse order — can't be paired, the buy happened after the sell" : undefined}
            className="rounded border border-sky-400 bg-sky-100 px-2 py-0.5 text-xs text-sky-900 hover:bg-sky-200 disabled:cursor-not-allowed disabled:opacity-50"
            onClick={() => {
              if (isReverse) return;
              onApply({
                buy_order_number: buy.order_number,
                sell_order_number: sell.order_number,
                qty: qtyOverride ? Number(qtyOverride) : null,
              });
              setJustApplied(true);
            }}
          >
            add to ladder as a real pairing
          </button>
          {isReverse && (
            <span className="text-xs font-semibold text-rose-700">
              reverse order — can't be paired: this buy ({buy.traded_at}) happened after this
              sell ({sell.traded_at}), so it can never actually close against it.
            </span>
          )}
          {!isReverse && justApplied && (
            <span className="text-xs text-sky-700">added — check the "paired" rows in the Order P/L ladder above.</span>
          )}
        </div>
      )}
    </div>
  );
}

type FyersOrderEstimate = ReturnType<typeof estimateFyersOrderCharge>;

const CHARGE_LINE_ROWS: [keyof FyersOrderEstimate, string][] = [
  ["brokerage", "Brokerage"],
  ["dpCharge", "DP charges"],
  ["transactionCharges", "Exchange"],
  ["gst", "GST"],
  ["stt", "STT"],
  ["stampDuty", "Stamp duty"],
  ["sebiToc", "SEBI"],
  ["ipft", "IPFT"],
];

// owner — "price for buy order for 250,500,750,1000 and Price for Sell
// order 250,500,750 amount 25k,50k,75k,1L,2L3 Charges based on quantity
// and amount no of times then will plan for how to execute": three
// reference ladders to plan an execution strategy around, all computed
// client-side off the one rate model.
const QTY_TIERS = [250, 500, 750, 1000];
const AMOUNT_TIERS = [25000, 50000, 75000, 100000, 200000, 300000];
const SPLIT_COUNTS = [1, 2, 3, 4, 5];

// owner 2026-10-30 — "no need to set one stock its common Buy Sell Partly
// if i sell 100 quantity 1 rupee means 20 20 Chages Dp charges 14 and STT
// will be dybnamic like i need a break up": standalone, not tied to one
// stock (the fee structure is the same for every equity symbol in a
// segment) — qty + buy price + optional sell price, broken into every real
// named charge line (brokerage per order, DP charges on the sell,
// transaction/GST/STT/stamp duty/SEBI/IPFT each their own %-of-value
// rate), plus a qty ladder and a split-vs-single-order compare box.
function ChargeRateModelPanel() {
  const [segment, setSegment] = useState<"equity" | "fno">("equity");
  const q = useFyersChargeRateModel({ segment });
  const model = q.data;
  const [qty, setQty] = useState("100");
  const [buyPrice, setBuyPrice] = useState("1");
  const [sellPrice, setSellPrice] = useState("");
  const [dpCharge, setDpCharge] = useState("14.75");
  const [qtyA, setQtyA] = useState("250");
  const [priceA, setPriceA] = useState("");
  const [qtyB, setQtyB] = useState("250");
  const [priceB, setPriceB] = useState("");
  const [daysHeld, setDaysHeld] = useState("1");
  const [virtualMtfRate, setVirtualMtfRate] = useState(16.49);
  const [virtualFundedPct, setVirtualFundedPct] = useState(72.5);
  // owner — "Buy / sell charges — break up / collapse": same "collapse, not
  // delete" treatment every other heavy table on this screen already has —
  // the intro text + input row stay visible, the breakdown/ladders/compare/
  // virtual P&L collapse behind this one toggle.
  const [showBreakup, setShowBreakup] = useState(false);

  const segmentPicker = (
    <div className="mb-3 flex gap-1 text-xs">
      {(["equity", "fno"] as const).map((s) => (
        <button
          key={s}
          type="button"
          onClick={() => setSegment(s)}
          className={`rounded border px-2 py-0.5 ${
            segment === s
              ? "border-violet-400 bg-violet-600 text-white"
              : "border-slate-300 bg-white text-slate-600 hover:bg-slate-50"
          }`}
        >
          {s}
        </button>
      ))}
    </div>
  );

  if (q.isLoading && !model) {
    return (
      <Panel title="Buy / sell charges — break up">
        {segmentPicker}
        <Skeleton rows={3} />
      </Panel>
    );
  }
  if (q.error) {
    return (
      <Panel title="Buy / sell charges — break up">
        {segmentPicker}
        <ProblemError error={q.error} onRetry={() => q.refetch()} />
      </Panel>
    );
  }
  if (!model) return null;

  const n = Number(qty);
  const bP = Number(buyPrice);
  const sP = Number(sellPrice);
  const dp = Number(dpCharge) || 0;
  const buy = n > 0 && bP > 0 ? estimateFyersOrderCharge(n, bP, "BUY", model) : null;
  const sell = n > 0 && sP > 0 ? estimateFyersOrderCharge(n, sP, "SELL", model, dp) : null;
  const roundTripTotal = buy && sell ? buy.totalCharge + sell.totalCharge : null;

  const qtyLadder = QTY_TIERS.map((q2) => ({
    qty: q2,
    buy: bP > 0 ? estimateFyersOrderCharge(q2, bP, "BUY", model) : null,
    sell: sP > 0 ? estimateFyersOrderCharge(q2, sP, "SELL", model, dp) : null,
  }));

  const amountLadder = AMOUNT_TIERS.map((amt) => {
    const buyQty = bP > 0 ? Math.floor(amt / bP) : 0;
    const sellQty = sP > 0 ? Math.floor(amt / sP) : 0;
    return {
      amount: amt,
      buyQty,
      buy: buyQty > 0 ? estimateFyersOrderCharge(buyQty, bP, "BUY", model) : null,
      sellQty,
      sell: sellQty > 0 ? estimateFyersOrderCharge(sellQty, sP, "SELL", model, dp) : null,
    };
  });

  const splitRefPrice = sP > 0 ? sP : bP;
  const splitLadder =
    n > 0 && splitRefPrice > 0
      ? SPLIT_COUNTS.map((times) => {
          const perOrderQty = Math.floor(n / times);
          const remainder = n - perOrderQty * times;
          const legs = Array.from({ length: times }, (_, i) =>
            i === times - 1 ? perOrderQty + remainder : perOrderQty,
          ).filter((q3) => q3 > 0);
          const total = legs.reduce(
            (sum, q3) => sum + estimateFyersOrderCharge(q3, splitRefPrice, "SELL", model, dp).totalCharge,
            0,
          );
          return { times, orders: legs.length, total };
        })
      : [];
  const splitBase = splitLadder[0]?.total ?? null;

  // owner 2026-10-30 — "1000 qty going 166250 rupees so percentage 0.4%
  // will be loss [from] part booking charges ... so MTF 0.042% every day
  // so we need to show virtual P&L also": one BUY (the qty/price above,
  // as a single order) netted against the SELL side split N ways (the
  // same splitLadder rows above), plus a simple daily MTF interest charge
  // on the funded share of the buy value for the days held — a
  // hypothetical, not-yet-placed round trip, so purely client-side (no
  // real position exists to read interest/charges off).
  const virtualDays = Number(daysHeld) || 0;
  const virtualPnlLadder =
    buy && sP > 0 && n > 0 && splitLadder.length > 0
      ? splitLadder.map((r) => {
          const grossValue = n * bP;
          const grossPnl = (sP - bP) * n;
          const totalCharges = buy.totalCharge + r.total;
          const interest =
            grossValue * (virtualFundedPct / 100) * (virtualMtfRate / 100 / 365) * virtualDays;
          const netPnl = grossPnl - totalCharges - interest;
          return {
            times: r.times,
            orders: r.orders,
            grossPnl,
            totalCharges,
            interest,
            netPnl,
            chargesPct: grossValue > 0 ? (totalCharges / grossValue) * 100 : 0,
            interestPct: grossValue > 0 ? (interest / grossValue) * 100 : 0,
            netPct: grossValue > 0 ? (netPnl / grossValue) * 100 : 0,
          };
        })
      : [];

  const nA = Number(qtyA);
  const pA = Number(priceA);
  const nB = Number(qtyB);
  const pB = Number(priceB);
  const legA = nA > 0 && pA > 0 ? estimateFyersOrderCharge(nA, pA, "SELL", model, dp) : null;
  const legB = nB > 0 && pB > 0 ? estimateFyersOrderCharge(nB, pB, "SELL", model, dp) : null;
  const compare =
    legA && legB
      ? (() => {
          const combinedQty = legA.qty + legB.qty;
          const combinedValue = legA.tradeValue + legB.tradeValue;
          const combinedPrice = combinedValue / combinedQty;
          const asOne = estimateFyersOrderCharge(combinedQty, combinedPrice, "SELL", model, dp);
          const asSeparate = legA.totalCharge + legB.totalCharge;
          return { asOne, asSeparate, extra: asSeparate - asOne.totalCharge, combinedPrice };
        })()
      : null;

  return (
    <Panel title="Buy / sell charges — break up">
      {segmentPicker}
      <p className="mb-3 text-xs text-slate-500">
        This account's own observed rate, from {model.sample_orders} real {segment} orders:
        brokerage ≈{num(model.per_order_fee, 2)}/order (buy and sell each charged their own
        brokerage) — exchange {num(model.transaction_charges_rate_pct, 4)}%, STT{" "}
        {num(model.stt_rate_pct, 4)}%, SEBI {num(model.sebi_toc_rate_pct, 5)}% and stamp duty{" "}
        {num(model.stamp_duty_rate_pct, 4)}% (stamp duty on a buy only, by rule) of trade value;
        GST is 18% of (brokerage + exchange charges). DP charges are real but posted on a
        settlement lag Fyers doesn't expose per order — this account's own observed range is{" "}
        {model.dp_observed.count > 0
          ? `${num(model.dp_observed.min, 2)}–${num(model.dp_observed.max, 2)} (${model.dp_observed.count} postings, sell-side only)`
          : "not yet seen in synced data"}
        , so set your own expected figure below.
      </p>

      <div className="mb-3 flex flex-wrap items-end gap-2 rounded border border-violet-200 bg-violet-50 p-2">
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          qty
          <input
            type="number"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={qty}
            onChange={(e) => setQty(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          buy price
          <input
            type="number"
            step="0.01"
            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={buyPrice}
            onChange={(e) => setBuyPrice(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          sell price (optional)
          <input
            type="number"
            step="0.01"
            placeholder="e.g. same or higher"
            className="w-32 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={sellPrice}
            onChange={(e) => setSellPrice(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          DP charge (sell only)
          <input
            type="number"
            step="0.01"
            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={dpCharge}
            onChange={(e) => setDpCharge(e.target.value)}
          />
        </label>
      </div>

      <button
        type="button"
        className="mb-3 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
        onClick={() => setShowBreakup((v) => !v)}
      >
        {showBreakup ? "hide" : "show"} charges break up
      </button>

      {showBreakup && (
        <>
          {(buy || sell) && (
        <div className="mb-3 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-violet-600">
              <tr className="border-b border-violet-200">
                <th className="px-2 py-1 text-left">component</th>
                <th className="px-2 py-1 text-right">buy{buy ? ` (${buy.qty} @ ${num(buy.price, 2)})` : ""}</th>
                <th className="px-2 py-1 text-right">
                  sell{sell ? ` (${sell.qty} @ ${num(sell.price, 2)})` : ""}
                </th>
              </tr>
            </thead>
            <tbody>
              {CHARGE_LINE_ROWS.map(([key, label]) => (
                <tr key={key} className="border-b border-violet-100">
                  <td className="px-2 py-0.5 text-slate-600">{label}</td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {buy ? num(buy[key] as number, 2) : DASH}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {sell ? num(sell[key] as number, 2) : DASH}
                  </td>
                </tr>
              ))}
              <tr className="border-b border-violet-200 font-semibold">
                <td className="px-2 py-0.5 text-slate-800">Total</td>
                <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                  {buy ? num(buy.totalCharge, 2) : DASH}
                </td>
                <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                  {sell ? num(sell.totalCharge, 2) : DASH}
                </td>
              </tr>
              {roundTripTotal !== null && (
                <tr className="font-semibold text-violet-800">
                  <td className="px-2 py-1" colSpan={2}>
                    Round trip total (buy + sell)
                  </td>
                  <td className="px-2 py-1 text-right font-mono tabular-nums">
                    {num(roundTripTotal, 2)}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {(bP > 0 || sP > 0) && (
        <div className="mb-3">
          <div className="mb-1 text-xs font-semibold text-violet-800">
            Charges by quantity — buy @ {bP > 0 ? num(bP, 2) : DASH}, sell @{" "}
            {sP > 0 ? num(sP, 2) : DASH}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-violet-600">
                <tr className="border-b border-violet-200">
                  <th className="px-2 py-1 text-right">qty</th>
                  <th className="px-2 py-1 text-right">buy charge</th>
                  <th className="px-2 py-1 text-right">sell charge</th>
                </tr>
              </thead>
              <tbody>
                {qtyLadder.map((r) => (
                  <tr key={r.qty} className="border-b border-violet-100">
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.qty}</td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {r.buy ? num(r.buy.totalCharge, 2) : DASH}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {r.sell ? num(r.sell.totalCharge, 2) : DASH}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {(bP > 0 || sP > 0) && (
        <div className="mb-3">
          <div className="mb-1 text-xs font-semibold text-violet-800">
            Charges by amount — qty worked out from the prices above
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-violet-600">
                <tr className="border-b border-violet-200">
                  <th className="px-2 py-1 text-right">amount</th>
                  <th className="px-2 py-1 text-right">buy qty</th>
                  <th className="px-2 py-1 text-right">buy charge</th>
                  <th className="px-2 py-1 text-right">sell qty</th>
                  <th className="px-2 py-1 text-right">sell charge</th>
                </tr>
              </thead>
              <tbody>
                {amountLadder.map((r) => (
                  <tr key={r.amount} className="border-b border-violet-100">
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {num(r.amount, 0)}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {r.buyQty > 0 ? r.buyQty : DASH}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {r.buy ? num(r.buy.totalCharge, 2) : DASH}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {r.sellQty > 0 ? r.sellQty : DASH}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {r.sell ? num(r.sell.totalCharge, 2) : DASH}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="mb-1 text-xs font-semibold text-violet-800">
        Compare — sell in two pieces vs. one order
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          leg A qty
          <input
            type="number"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={qtyA}
            onChange={(e) => setQtyA(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          leg A price
          <input
            type="number"
            step="0.01"
            placeholder="72.65"
            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={priceA}
            onChange={(e) => setPriceA(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          leg B qty
          <input
            type="number"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={qtyB}
            onChange={(e) => setQtyB(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          leg B price
          <input
            type="number"
            step="0.01"
            placeholder="72.92"
            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={priceB}
            onChange={(e) => setPriceB(e.target.value)}
          />
        </label>
      </div>
      {compare && (
        <div className="mt-2 rounded border border-violet-300 bg-white p-2 text-xs">
          <div className="grid grid-cols-2 gap-x-4 gap-y-0.5">
            <span className="text-slate-500">as two separate orders</span>
            <span className="text-right font-mono tabular-nums font-semibold text-rose-700">
              {num(compare.asSeparate, 2)}
            </span>
            <span className="text-slate-500">
              as one order ({legA!.qty + legB!.qty} @ {num(compare.combinedPrice, 4)})
            </span>
            <span className="text-right font-mono tabular-nums font-semibold text-emerald-700">
              {num(compare.asOne.totalCharge, 2)}
            </span>
            <span className="font-semibold text-violet-800">extra cost of splitting</span>
            <span className="text-right font-mono tabular-nums font-semibold text-violet-800">
              {num(compare.extra, 2)}
            </span>
          </div>
          <p className="mt-1.5 text-slate-500">
            Brokerage and the DP charge you set above both apply per order, so they double when
            split; GST on that extra brokerage adds a little more. Every %-of-value line is
            identical either way — combine into one order when you can, splitting never costs less.
          </p>
        </div>
      )}

      {splitLadder.length > 0 && (
        <div className="mt-3">
          <div className="mb-1 text-xs font-semibold text-violet-800">
            No. of times — splitting the qty above ({n}) into equal orders at{" "}
            {num(splitRefPrice, 2)}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-violet-600">
                <tr className="border-b border-violet-200">
                  <th className="px-2 py-1 text-right">times</th>
                  <th className="px-2 py-1 text-right">orders placed</th>
                  <th className="px-2 py-1 text-right">total charge</th>
                  <th className="px-2 py-1 text-right">extra vs. one order</th>
                </tr>
              </thead>
              <tbody>
                {splitLadder.map((r) => (
                  <tr key={r.times} className="border-b border-violet-100">
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.times}</td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.orders}</td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums font-semibold">
                      {num(r.total, 2)}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {splitBase !== null ? num(r.total - splitBase, 2) : DASH}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            Uses the <b>qty</b> and <b>DP charge</b> fields from the breakdown form above, priced
            at the sell price (or buy price, if no sell price is set) — not the split-compare
            legs below, which can each carry their own price.
          </p>
        </div>
      )}

      {virtualPnlLadder.length > 0 && (
        <div className="mt-4 rounded border border-amber-200 bg-amber-50 p-2">
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-amber-900">
              Virtual P&amp;L — buy {n} @ {num(bP, 2)}, sell in 1–5 pieces @ {num(sP, 2)}
            </div>
            <div className="flex items-center gap-2 text-xs text-amber-800">
              <label className="flex items-center gap-1">
                days held
                <input
                  type="number"
                  step="1"
                  min={0}
                  className="w-12 rounded border border-amber-300 px-1 py-0.5 text-right"
                  value={daysHeld}
                  onChange={(e) => setDaysHeld(e.target.value)}
                />
              </label>
              <label className="flex items-center gap-1">
                MTF rate (% p.a.)
                <input
                  type="number"
                  step="0.01"
                  min={0}
                  max={100}
                  className="w-16 rounded border border-amber-300 px-1 py-0.5 text-right"
                  value={virtualMtfRate}
                  onChange={(e) => setVirtualMtfRate(Number(e.target.value) || 0)}
                />
              </label>
              <label className="flex items-center gap-1">
                MTF funded %
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={100}
                  className="w-16 rounded border border-amber-300 px-1 py-0.5 text-right"
                  value={virtualFundedPct}
                  onChange={(e) => setVirtualFundedPct(Number(e.target.value) || 0)}
                />
              </label>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-amber-700">
                <tr className="border-b border-amber-200">
                  <th className="px-2 py-1 text-right">times</th>
                  <th className="px-2 py-1 text-right">gross P&amp;L</th>
                  <th className="px-2 py-1 text-right">charges</th>
                  <th className="px-2 py-1 text-right">charges %</th>
                  <th className="px-2 py-1 text-right">MTF interest</th>
                  <th className="px-2 py-1 text-right">interest %/day</th>
                  <th className="px-2 py-1 text-right">net P&amp;L</th>
                  <th className="px-2 py-1 text-right">net P&amp;L %</th>
                </tr>
              </thead>
              <tbody>
                {virtualPnlLadder.map((r) => (
                  <tr key={r.times} className="border-b border-amber-100">
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.times}</td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {num(r.grossPnl, 2)}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {num(r.totalCharges, 2)}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {num(r.chargesPct, 3)}%
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {num(r.interest, 2)}
                    </td>
                    <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                      {virtualDays > 0 ? num(r.interestPct / virtualDays, 4) : DASH}%
                    </td>
                    <td
                      className={`px-2 py-0.5 text-right font-mono tabular-nums font-semibold ${
                        r.netPnl >= 0 ? "text-emerald-700" : "text-rose-700"
                      }`}
                    >
                      {num(r.netPnl, 2)}
                    </td>
                    <td
                      className={`px-2 py-0.5 text-right font-mono tabular-nums font-semibold ${
                        r.netPct >= 0 ? "text-emerald-700" : "text-rose-700"
                      }`}
                    >
                      {num(r.netPct, 3)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-1.5 text-xs text-amber-800">
            Hypothetical — nothing here is a real order. <b>Gross P&amp;L</b> is the price move
            alone (sell price − buy price) × qty; <b>charges</b> is one BUY order plus the SELL
            side split into that row's own number of pieces (the table above); <b>MTF interest</b>{" "}
            is simple daily interest on the MTF-funded share of the buy value for the days held
            you set, at the rate you set — not Fyers' own real slab rate (see the MTF funding
            ledger screen for that). <b>net P&amp;L</b> = gross − charges − interest. Splitting the
            sell into more pieces only ever increases charges, so it only ever lowers net P&amp;L.
          </p>
        </div>
      )}
        </>
      )}
    </Panel>
  );
}

const LEVERAGE_PRESETS = [2, 3.4, 3.7, 5];

// Shared by the standalone calculator below and the real-position
// embedded grid (owner — "WHEN I CLICK OPEN POSITION NEED Breakeven
// calculator — day wise") so the day-wise math/rendering lives in
// exactly one place.
//
// owner — "DONT SHOW THE PRICE LEFT REPLACE THEIR IN BREAK EVEN TEXT
// TO PRICE": the original Price × Day matrix (one row per price level,
// a "BREAK EVEN" badge marking which day reached it) is gone — there is
// no price axis any more. Just one row, Day 0..N across the top, each
// cell holding the actual breakeven price for that day directly (in
// place of the old generic "break even" label).
function computeBreakevenGrid(inp: {
  qty: number;
  buyVal: number;
  entryCharges: number;
  exitCharges: number;
  dailyInterest: number;
  targetPrice: number;
  nDays: number;
}) {
  const { qty: n, buyVal, entryCharges, exitCharges, dailyInterest, targetPrice: tP, nDays } = inp;
  const breakevenAt = (d: number) =>
    n > 0 ? (buyVal + entryCharges + dailyInterest * d + exitCharges) / n : 0;
  const ceiling = tP > 0 ? tP : 0;
  const dayCols = Array.from({ length: Math.max(0, nDays) + 1 }, (_, d) => d);

  const dayReachesCeiling = (() => {
    if (n <= 0 || ceiling <= 0) return null;
    if (dailyInterest <= 0) return breakevenAt(0) >= ceiling - 1e-9 ? 0 : null;
    const need = (ceiling * n - buyVal - entryCharges - exitCharges) / dailyInterest;
    return need <= 0 ? 0 : Math.ceil(need);
  })();

  return { breakevenAt, ceiling, dayCols, dayReachesCeiling };
}

function BreakevenGridTable({
  dayCols,
  breakevenAt,
}: {
  dayCols: number[];
  breakevenAt: (day: number) => number;
}) {
  if (dayCols.length === 0) {
    return <p className="text-xs text-slate-500">Set a buy price and qty to build the grid.</p>;
  }
  return (
    <div className="max-h-96 overflow-x-auto overflow-y-auto rounded border border-slate-200">
      {/* owner — "GIVE A HORIZONTAL SCROLL FOR DAYS": `w-max min-w-full` +
          a fixed min-width per day column stops the table shrinking to fit
          the container — past a handful of days the table now genuinely
          exceeds the container width and this div's own `overflow-x-auto`
          scrolls, with the row label pinned via `sticky left-0`. */}
      <table className="w-max min-w-full text-xs">
        <thead className="sticky top-0 bg-slate-50 text-slate-500">
          <tr className="border-b border-slate-200">
            <th className="sticky left-0 z-10 min-w-[140px] whitespace-nowrap border-r border-slate-200 bg-slate-50 px-2 py-1 text-left">
              exit price to break even
            </th>
            {dayCols.map((d) => (
              <th
                key={d}
                className={`min-w-[72px] whitespace-nowrap px-2 py-1 text-right ${
                  d === 0 ? "font-bold text-amber-600" : ""
                }`}
              >
                Day {d}
                {d === 0 ? " (today)" : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td className="sticky left-0 z-10 min-w-[140px] whitespace-nowrap border-r border-slate-200 bg-white px-2 py-0.5 text-left text-slate-500">
              breakeven price
            </td>
            {dayCols.map((d) => (
              <td
                key={d}
                className={`min-w-[72px] whitespace-nowrap px-2 py-0.5 text-right font-mono tabular-nums font-semibold ${
                  d === 0 ? "bg-amber-50 text-amber-700" : "text-sky-700"
                }`}
              >
                {num(breakevenAt(d), 2)}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

// owner 2026-11-07 — pasted a worked spreadsheet example (buy 1000, qty
// 100, 2x/3.4x/3.7x/5x leverage tiers, 16.49% MTF rate) then a second
// paste showing the desired output: a Price (rows, ₹1 steps) × Day
// (columns) grid with "BREAK EVEN" marked in one cell per day, stepping
// diagonally as MTF interest accrues — confirmed via AskUserQuestion as
// a brand-new standalone calculator (no real synced position needed),
// in that exact matrix shape, not the day-list format the real
// per-position breakeven ladder already uses above.
//
// Leverage preset buttons mirror the owner's own "U Pay / Fyer Pays"
// table exactly: at leverage L, total exposure = L × your own margin, so
// funded_pct (the share Fyers lends) = (L-1)/L — e.g. 3.7x → 72.97%,
// matching Fyers' own published MTF worked example almost exactly
// (confirmed earlier this session). Daily interest = funded amount ×
// rate/365, a flat simple-interest model (the owner's own 16.49% input,
// not the real slab-rate table the MTF funding ledger screen uses — that
// table needs a real account-wide borrowed balance history, which a
// hypothetical trade doesn't have).
//
// Entry/exit charges reuse this account's own observed rate model
// (estimateFyersOrderCharge, same as the panel above) rather than a
// typed-in flat number, for consistency with the rest of this screen.
// Exit charges are necessarily approximated at the target/ceiling price
// (not solved self-consistently against each row's own price) — the
// same disclosed limitation the real per-position breakeven/payoff
// ladder already carries.
function BreakevenCalculator() {
  const [segment, setSegment] = useState<"equity" | "fno">("equity");
  const q = useFyersChargeRateModel({ segment });
  const model = q.data;

  // owner — "THEASE VALUE NEED TO FILLE ON OPEN POSITIONS ITS DEFAULT
  // SHOWING NOW": the panel was always defaulting to the hypothetical
  // worked example (buy 1000, qty 100, target 1010) even when real open
  // positions exist. Pulls the real list and, as soon as it loads,
  // auto-fills qty/buy price/target price from the first real open
  // position — leverage/rate/step/days/DP stay user-set assumptions
  // (Fyers exposes no real per-position borrowed amount to derive them
  // from), same as the "load from open position" dropdown lets you
  // switch among several, or fall back to manual entry.
  const posQ = useFyersPositions({});
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [autoFilled, setAutoFilled] = useState(false);

  const [qty, setQty] = useState("100");
  const [buyPrice, setBuyPrice] = useState("1000");
  const [leverage, setLeverage] = useState("2");
  const [rate, setRate] = useState("16.49");
  const [targetPrice, setTargetPrice] = useState("1010");
  const [daysToShow, setDaysToShow] = useState("50");
  const [dpCharge, setDpCharge] = useState("14.75");

  useEffect(() => {
    if (autoFilled) return;
    const first = posQ.data?.items?.[0];
    if (!first) return;
    setSelectedSymbol(first.symbol);
    setQty(String(first.qty));
    setBuyPrice(String(first.buy_avg));
    setTargetPrice(String(first.ltp));
    setAutoFilled(true);
  }, [posQ.data, autoFilled]);

  const loadFromSymbol = (symbol: string) => {
    setSelectedSymbol(symbol || null);
    const item = posQ.data?.items?.find((it) => it.symbol === symbol);
    if (item) {
      setQty(String(item.qty));
      setBuyPrice(String(item.buy_avg));
      setTargetPrice(String(item.ltp));
    }
  };

  if (q.isLoading && !model) {
    return (
      <Panel title="Breakeven calculator — day wise">
        <Skeleton rows={3} />
      </Panel>
    );
  }
  if (q.error) {
    return (
      <Panel title="Breakeven calculator — day wise">
        <ProblemError error={q.error} onRetry={() => q.refetch()} />
      </Panel>
    );
  }
  if (!model) return null;

  const n = Number(qty) || 0;
  const bP = Number(buyPrice) || 0;
  const lev = Number(leverage) || 1;
  const ratePct = Number(rate) || 0;
  const tP = Number(targetPrice) || 0;
  const nDays = Math.max(0, Math.min(90, Number(daysToShow) || 0));
  const dp = Number(dpCharge) || 0;

  const fundedPct = lev > 1 ? ((lev - 1) / lev) * 100 : 0;
  const buyVal = n * bP;
  const fundedAmt = buyVal * (fundedPct / 100);
  const ourPay = buyVal - fundedAmt;
  const dailyInterest = fundedAmt * (ratePct / 100) / 365;

  const entry = n > 0 && bP > 0 ? estimateFyersOrderCharge(n, bP, "BUY", model) : null;
  const exitEst = n > 0 && tP > 0 ? estimateFyersOrderCharge(n, tP, "SELL", model, dp) : null;
  const entryCharges = entry?.totalCharge ?? 0;
  const exitCharges = exitEst?.totalCharge ?? 0;

  const { breakevenAt, ceiling, dayCols, dayReachesCeiling } = computeBreakevenGrid({
    qty: n,
    buyVal,
    entryCharges,
    exitCharges,
    dailyInterest,
    targetPrice: tP,
    nDays,
  });

  return (
    <Panel title="Breakeven calculator — day wise">
      <p className="mb-2 text-xs text-slate-500">
        Qty, buy price and target price below auto-fill from your real open positions as soon
        as they load (switch between them, or pick "— manual entry —" for a hypothetical, like
        the owner's own original worked example: buy 1000, qty 100, 2x/3.4x/3.7x/5x leverage,
        16.49% MTF). One row below, Day 0 across to the right, each cell the actual exit price
        that would break even if held exactly that many days. Leverage/rate/days/DP charge are
        always your own assumptions — Fyers exposes no real per-position borrowed amount to
        derive them from. Entry/exit charges use this account's own observed rate model (same
        as the panel above), with <b>exit charges approximated at the target price</b> for
        every day, not solved separately per day.
      </p>

      <div className="mb-2 flex gap-1 text-xs">
        {(["equity", "fno"] as const).map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => setSegment(s)}
            className={`rounded border px-2 py-0.5 ${
              segment === s
                ? "border-violet-400 bg-violet-600 text-white"
                : "border-slate-300 bg-white text-slate-600 hover:bg-slate-50"
            }`}
          >
            {s}
          </button>
        ))}
      </div>

      {(posQ.data?.items?.length ?? 0) > 0 && (
        <div className="mb-2">
          <label className="flex flex-col gap-0.5 text-xs text-slate-500">
            load from open position
            <select
              className="w-56 rounded border border-slate-300 px-1.5 py-1"
              value={selectedSymbol ?? ""}
              onChange={(e) => loadFromSymbol(e.target.value)}
            >
              <option value="">— manual entry —</option>
              {(posQ.data?.items ?? []).map((it) => (
                <option key={it.symbol} value={it.symbol}>
                  {it.symbol} ({it.qty} @ {num(it.buy_avg, 2)})
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      <div className="mb-3 flex flex-wrap items-end gap-2 rounded border border-violet-200 bg-violet-50 p-2">
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          qty
          <input
            type="number"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={qty}
            onChange={(e) => setQty(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          buy price
          <input
            type="number"
            step="0.01"
            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={buyPrice}
            onChange={(e) => setBuyPrice(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          leverage
          <input
            type="number"
            step="0.1"
            min="1"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={leverage}
            onChange={(e) => setLeverage(e.target.value)}
          />
        </label>
        <div className="flex gap-1">
          {LEVERAGE_PRESETS.map((lv) => (
            <button
              key={lv}
              type="button"
              onClick={() => setLeverage(String(lv))}
              className={`rounded border px-1.5 py-1 text-xs ${
                Number(leverage) === lv
                  ? "border-violet-400 bg-violet-600 text-white"
                  : "border-slate-300 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {lv}x
            </button>
          ))}
        </div>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          MTF rate (% p.a.)
          <input
            type="number"
            step="0.01"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={rate}
            onChange={(e) => setRate(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          target/ceiling price
          <input
            type="number"
            step="0.01"
            className="w-28 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={targetPrice}
            onChange={(e) => setTargetPrice(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          days to show
          <input
            type="number"
            step="1"
            min="0"
            max="90"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={daysToShow}
            onChange={(e) => setDaysToShow(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          DP charge (sell)
          <input
            type="number"
            step="0.01"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={dpCharge}
            onChange={(e) => setDpCharge(e.target.value)}
          />
        </label>
      </div>

      {n > 0 && bP > 0 && (
        <>
          <div className="mb-3 grid grid-cols-2 gap-x-6 gap-y-0.5 rounded border border-slate-200 bg-slate-50 p-2 text-xs sm:grid-cols-4">
            <span className="text-slate-500">buy value</span>
            <span className="text-right font-mono tabular-nums">{num(buyVal, 2)}</span>
            <span className="text-slate-500">our pay</span>
            <span className="text-right font-mono tabular-nums">{num(ourPay, 2)}</span>
            <span className="text-slate-500">Fyers pays (funded, {num(fundedPct, 1)}%)</span>
            <span className="text-right font-mono tabular-nums">{num(fundedAmt, 2)}</span>
            <span className="text-slate-500">per-day interest</span>
            <span className="text-right font-mono tabular-nums text-amber-700">
              {num(dailyInterest, 2)}
            </span>
            <span className="text-slate-500">entry charges</span>
            <span className="text-right font-mono tabular-nums">{num(entryCharges, 2)}</span>
            <span className="text-slate-500">exit charges (approx., at target)</span>
            <span className="text-right font-mono tabular-nums">{num(exitCharges, 2)}</span>
            <span className="text-slate-500">breakeven, day 0</span>
            <span className="text-right font-mono tabular-nums font-semibold text-sky-700">
              {num(breakevenAt(0), 4)}
            </span>
            <span className="text-slate-500">breakeven reaches {num(ceiling, 2)} on day</span>
            <span className="text-right font-mono tabular-nums font-semibold text-sky-700">
              {dayReachesCeiling === null ? "never (no leverage/interest)" : dayReachesCeiling}
            </span>
          </div>

          <BreakevenGridTable dayCols={dayCols} breakevenAt={breakevenAt} />
        </>
      )}
    </Panel>
  );
}

// owner — "WHEN I CLICK OPEN POSITION NEED Breakeven calculator — day
// wise": the same day-wise grid as the standalone calculator above,
// but pre-filled from this real open position's own qty/buy avg/
// funded %/MTF rate (the same inputs the "Breakeven breakdown" table
// above already uses) instead of typed-in numbers. Target price, days
// to show and the DP charge are still editable — those have no
// real-position equivalent (you're choosing where to project to).
// `key={symbol}` on the call site resets these to fresh defaults
// whenever a different position is opened.
function PositionBreakevenGrid({
  pd,
  segment,
}: {
  pd: FyersPositionDetailResponse;
  segment: "all" | "equity" | "fno";
}) {
  const modelSegment = segment === "fno" ? "fno" : "equity";
  const rateModel = useFyersChargeRateModel({ segment: modelSegment });
  const model = rateModel.data;

  const [targetPrice, setTargetPrice] = useState(() => String(pd.ltp));
  const [daysToShow, setDaysToShow] = useState("50");
  const [dpCharge, setDpCharge] = useState("14.75");

  const n = pd.qty;
  const bP = pd.buy_avg;
  const buyVal = pd.buy_val;
  const entryCharges = pd.entry_charges.total;
  const dailyInterest = buyVal * (pd.funded_pct / 100) * (pd.interest_rate_pct / 100) / 365;
  const tP = Number(targetPrice) || pd.ltp;
  const nDays = Math.max(0, Math.min(90, Number(daysToShow) || 0));
  const dp = Number(dpCharge) || 0;

  // Fall back to the already-computed exit charges at LTP (same figure
  // the "Breakeven breakdown" table above shows) until the rate model
  // has loaded or when the target price is still exactly the LTP.
  const exitEst = model && n > 0 && tP > 0 ? estimateFyersOrderCharge(n, tP, "SELL", model, dp) : null;
  const exitCharges = exitEst?.totalCharge ?? pd.exit_charges.total;

  const { breakevenAt, ceiling, dayCols, dayReachesCeiling } = computeBreakevenGrid({
    qty: n,
    buyVal,
    entryCharges,
    exitCharges,
    dailyInterest,
    targetPrice: tP,
    nDays,
  });

  return (
    <div>
      <div className="mb-1 text-xs font-semibold text-slate-600">
        Breakeven calculator — day wise (this position)
      </div>
      <p className="mb-2 text-xs text-slate-500">
        Pre-filled from this position's own qty ({n}), buy avg ({num(bP, 2)}), MTF funded %
        ({num(pd.funded_pct, 1)}%) and rate ({num(pd.interest_rate_pct, 2)}% p.a.) — the same
        inputs the breakdown above uses. Target price defaults to the current LTP; exit
        charges are approximated at the target price for every day, not solved separately
        per day.
      </p>

      <div className="mb-3 flex flex-wrap items-end gap-2 rounded border border-violet-200 bg-violet-50 p-2">
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          target/ceiling price
          <input
            type="number"
            step="0.01"
            className="w-28 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={targetPrice}
            onChange={(e) => setTargetPrice(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          days to show
          <input
            type="number"
            step="1"
            min="0"
            max="90"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={daysToShow}
            onChange={(e) => setDaysToShow(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          DP charge (sell)
          <input
            type="number"
            step="0.01"
            className="w-20 rounded border border-slate-300 px-1.5 py-1 text-right"
            value={dpCharge}
            onChange={(e) => setDpCharge(e.target.value)}
          />
        </label>
      </div>

      <div className="mb-3 grid grid-cols-2 gap-x-6 gap-y-0.5 rounded border border-slate-200 bg-slate-50 p-2 text-xs sm:grid-cols-4">
        <span className="text-slate-500">buy value</span>
        <span className="text-right font-mono tabular-nums">{num(buyVal, 2)}</span>
        <span className="text-slate-500">per-day interest</span>
        <span className="text-right font-mono tabular-nums text-amber-700">{num(dailyInterest, 2)}</span>
        <span className="text-slate-500">entry charges</span>
        <span className="text-right font-mono tabular-nums">{num(entryCharges, 2)}</span>
        <span className="text-slate-500">exit charges (approx., at target)</span>
        <span className="text-right font-mono tabular-nums">{num(exitCharges, 2)}</span>
        <span className="text-slate-500">breakeven, day 0</span>
        <span className="text-right font-mono tabular-nums font-semibold text-sky-700">
          {num(breakevenAt(0), 4)}
        </span>
        <span className="text-slate-500">breakeven reaches {num(ceiling, 2)} on day</span>
        <span className="text-right font-mono tabular-nums font-semibold text-sky-700">
          {dayReachesCeiling === null ? "never (no leverage/interest)" : dayReachesCeiling}
        </span>
      </div>

      <BreakevenGridTable dayCols={dayCols} breakevenAt={breakevenAt} />
    </div>
  );
}

// mirrors the option Strategy Builder's own PayoffBar (decision 11 — table
// ladder with CSS diverging bars, not a chart).
function PayoffBar({ pnl, maxAbs }: { pnl: number; maxAbs: number }) {
  const w = `${Math.min(50, (Math.abs(pnl) / maxAbs) * 50)}%`;
  return (
    <div className="relative h-3 w-40">
      <div className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
      {pnl >= 0 ? (
        <div className="absolute inset-y-0 left-1/2 bg-emerald-400" style={{ width: w }} />
      ) : (
        <div className="absolute inset-y-0 right-1/2 bg-rose-400" style={{ width: w }} />
      )}
    </div>
  );
}

// owner — "can u show break even chart rises data": the bars alone made
// every row except the highlighted breakeven one read as nearly flat/
// invisible near the centre (net payoff genuinely is close to zero right
// around breakeven, so a bar scaled to the ladder's extremes looks like a
// hairline there) — two explicit data columns, the price's own distance
// and % move away from breakeven, spell out the "rise" as numbers instead
// of leaving it to be read off bar width alone. Both derived client-side
// from fields already on the row (the breakeven price is just whichever
// row carries `is_breakeven`) — no backend/schema change.
function PayoffLadder({ rows }: { rows: FyersPayoffLadderRow[] }) {
  const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.net_payoff)));
  const ordered = [...rows].sort((a, b) => b.price - a.price); // highest price first
  const bePrice = rows.find((r) => r.is_breakeven)?.price ?? null;
  return (
    <div className="max-h-96 overflow-auto rounded border border-slate-200">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-slate-50 text-slate-500">
          <tr className="border-b border-slate-200">
            <th className="px-2 py-1 text-right">price</th>
            <th className="px-2 py-1 text-right">vs breakeven</th>
            <th className="px-2 py-1 text-right">% move</th>
            <th className="px-2 py-1 text-right">exit charges</th>
            <th className="px-2 py-1 text-right">net payoff</th>
            <th className="px-2 py-1 text-center">loss ◂ ▸ profit</th>
            <th className="px-2 py-1 text-left" />
          </tr>
        </thead>
        <tbody>
          {ordered.map((r, i) => {
            const bg = r.is_current ? "bg-amber-50" : r.is_breakeven ? "bg-sky-50" : "";
            const vsBe = bePrice !== null ? r.price - bePrice : null;
            const pctMove = bePrice !== null && bePrice !== 0 ? (vsBe! / bePrice) * 100 : null;
            return (
              <tr key={`${r.price}-${i}`} className={`border-b border-slate-100 ${bg}`}>
                <td className="px-2 py-0.5 text-right font-mono tabular-nums text-slate-700">
                  {num(r.price, 2)}
                </td>
                <td
                  className={`px-2 py-0.5 text-right font-mono tabular-nums ${
                    vsBe === null || vsBe === 0
                      ? "text-slate-400"
                      : vsBe > 0
                        ? "text-emerald-600"
                        : "text-rose-600"
                  }`}
                >
                  {vsBe === null ? DASH : `${vsBe > 0 ? "+" : ""}${num(vsBe, 2)}`}
                </td>
                <td
                  className={`px-2 py-0.5 text-right font-mono tabular-nums ${
                    pctMove === null || pctMove === 0
                      ? "text-slate-400"
                      : pctMove > 0
                        ? "text-emerald-600"
                        : "text-rose-600"
                  }`}
                >
                  {pctMove === null ? DASH : `${pctMove > 0 ? "+" : ""}${num(pctMove, 2)}%`}
                </td>
                <td className="px-2 py-0.5 text-right font-mono tabular-nums text-amber-700">
                  {num(r.exit_charges, 2)}
                </td>
                <td
                  className={`px-2 py-0.5 text-right font-mono tabular-nums ${
                    r.net_payoff >= 0 ? "text-emerald-600" : "text-rose-600"
                  }`}
                >
                  {r.net_payoff > 0 ? "+" : ""}
                  {num(r.net_payoff, 2)}
                </td>
                <td className="px-2 py-0.5">
                  <PayoffBar pnl={r.net_payoff} maxAbs={maxAbs} />
                </td>
                <td className="px-2 py-0.5 text-[10px] uppercase tracking-wide text-slate-500">
                  {r.is_current && <span className="mr-1 rounded bg-amber-200 px-1 text-amber-900">ltp</span>}
                  {r.is_breakeven && <span className="rounded bg-sky-200 px-1 text-sky-900">breakeven</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// owner — "No buy date would apporx because when i click irctc you need
// to take latest buy date and old buy date average i know its will be
// approx no problem": days_held/interest already use the single date
// that started the current holding streak (held_since) — but when that
// streak itself holds more than one buy order at different dates (bought
// some, then bought more later, without ever going fully flat in
// between), there is no single real "the buy date" to show. A
// qty-weighted average across every buy order in the current streak is
// an explicit, disclosed approximation — not a new real fact from Fyers.
function approxBuyDate(
  ladder: FyersMtfLadderStep[] | undefined
): { ms: number; nBuys: number } | null {
  if (!ladder || ladder.length === 0) return null;
  const streak = ladder[ladder.length - 1]?.held_since;
  if (!streak) return null; // flat — no current buy date
  const buys = ladder.filter((r) => r.side === "BUY" && r.held_since === streak);
  if (buys.length === 0) return null;
  let qty = 0;
  let weighted = 0;
  for (const b of buys) {
    const ms = new Date(b.traded_at).getTime();
    if (Number.isNaN(ms)) continue;
    weighted += ms * b.qty;
    qty += b.qty;
  }
  return qty > 0 ? { ms: weighted / qty, nBuys: buys.length } : null;
}

function fmtApproxDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

// owner — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS
// CALCULATED ?" then "I WANT TO TELL BUYING AND SELLING mtf LADDER": one
// row per trade, chronological, with a running moving-average cost and
// the "current holding streak" start date that actually drives days_held.
function MtfLadder({ rows }: { rows: FyersMtfLadderStep[] }) {
  return (
    <div className="max-h-72 overflow-auto rounded border border-slate-200">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-slate-50 text-slate-500">
          <tr className="border-b border-slate-200">
            <th className="px-2 py-1 text-left">date</th>
            <th className="px-2 py-1 text-left">side</th>
            <th className="px-2 py-1 text-right">qty</th>
            <th className="px-2 py-1 text-right">price (avg)</th>
            <th className="px-2 py-1 text-right">fills</th>
            <th className="px-2 py-1 text-right">running qty</th>
            <th className="px-2 py-1 text-right">running avg cost</th>
            <th className="px-2 py-1 text-left">held since</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={`${r.traded_at}-${r.side}-${r.qty}-${i}`} className="border-b border-slate-100">
              <td className="px-2 py-0.5 font-mono tabular-nums text-slate-700">{r.traded_at}</td>
              <td className="px-2 py-0.5">
                <Badge tone={r.side === "BUY" ? "ok" : "bad"}>{r.side}</Badge>
              </td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.qty}</td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">{num(r.price, 2)}</td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                {r.fill_count > 1 ? (
                  <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[11px] text-slate-700">
                    {r.fill_count}
                  </span>
                ) : (
                  <span className="text-slate-300">1</span>
                )}
              </td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums font-semibold text-slate-800">
                {r.running_qty}
              </td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                {r.running_qty > 0 ? num(r.running_avg_cost, 2) : <span className="text-slate-300">{DASH}</span>}
              </td>
              <td className="px-2 py-0.5 font-mono tabular-nums">
                {r.held_since ?? <span className="text-slate-300">flat</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// owner, pasting a real Order P/L ladder row — "elaborate detail button
// 14 15 16 like MTF brokerage charges ... each day wise mostly MTF only
// days wise and fund borrows": a day-by-day breakdown of one BUY order's
// own lot — the quantity still open that day, the fund actually borrowed
// against it, that day's own interest, and a running total — the exact
// "day 14, day 15, day 16 ..." shape of the owner's own hand-built
// spreadsheet, but for one specific lot rather than the whole account
// pooled together.
// owner — "0th day charges and 10 charges not variant but MTF changes
// like change": `interest_for_day` legitimately stays flat day over day
// whenever the lot's own open qty hasn't changed (same balance, same
// daily rate) — a running "Δ vs prev day" column makes that explicit as
// its own number (reads 0.00 on a flat run, non-zero only the day a
// partial closure actually steps the borrowed amount down) instead of
// leaving the reader to eyeball two far-apart rows. Derived client-side
// from `daily_interest`, already present on every row — no backend change,
// same precedent as this app's other frontend-only derived deltas.
function LotInterestLadderTable({ ladder }: { ladder: FyersLotInterestDayRow[] }) {
  return (
    <table className="w-full text-[11px]">
      <thead className="text-slate-400">
        <tr>
          <th className="px-2 py-0.5 text-left">date</th>
          <th className="px-2 py-0.5 text-right">open qty</th>
          <th className="px-2 py-0.5 text-right">fund borrowed</th>
          <th className="px-2 py-0.5 text-right">interest for day</th>
          <th className="px-2 py-0.5 text-right">Δ vs prev day</th>
          <th className="px-2 py-0.5 text-right">cumulative interest</th>
        </tr>
      </thead>
      <tbody>
        {ladder.map((r, i) => {
          const prev = i > 0 ? ladder[i - 1] : null;
          const delta = prev ? r.daily_interest - prev.daily_interest : 0;
          return (
            <tr key={r.day_date} className="border-t border-slate-100">
              <td className="px-2 py-0.5 font-mono tabular-nums text-slate-600">{r.day_date}</td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.open_qty}</td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                {num(r.borrowed_amount, 2)}
              </td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                {num(r.daily_interest, 2)}
              </td>
              <td
                className={`px-2 py-0.5 text-right font-mono tabular-nums ${
                  delta === 0 ? "text-slate-400" : delta > 0 ? "text-rose-600" : "text-emerald-600"
                }`}
              >
                {prev ? `${delta > 0 ? "+" : ""}${num(delta, 2)}` : DASH}
              </td>
              <td className="px-2 py-0.5 text-right font-mono tabular-nums text-amber-700">
                {num(r.cumulative_interest, 2)}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// owner — pasted a mock table asking for Buy/Sell charges, MTF charges,
// MTF interest, P/L and unrealised attributed per order, resolved via
// AskUserQuestion to a new dedicated view + FIFO lot-matching.
function OrderPnlTable({ rows }: { rows: FyersOrderPnlRow[] }) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const toggle = (orderNumber: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(orderNumber)) next.delete(orderNumber);
      else next.add(orderNumber);
      return next;
    });
  const estCell = (v: number) =>
    v === 0 ? (
      <span className="text-slate-300">{DASH}</span>
    ) : (
      <span className="text-amber-700">{num(v, 2)}</span>
    );
  return (
    <div className="max-h-96 overflow-auto rounded border border-slate-200">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-slate-50 text-slate-500">
          <tr className="border-b border-slate-200">
            <th className="px-2 py-1 text-left">date</th>
            <th className="px-2 py-1 text-left">side</th>
            <th className="px-2 py-1 text-left">product</th>
            <th className="px-2 py-1 text-right">qty</th>
            <th className="px-2 py-1 text-right">price (avg)</th>
            <th className="px-2 py-1 text-right">value</th>
            <th className="px-2 py-1 text-right">fills</th>
            <th className="px-2 py-1 text-right">buy/sell charges</th>
            <th className="px-2 py-1 text-right">mtf charges (exit est.)</th>
            <th className="px-2 py-1 text-right">mtf interest</th>
            <th className="px-2 py-1 text-right">per day interest</th>
            <th className="px-2 py-1 text-right">P/L</th>
            <th className="px-2 py-1 text-right">unrealised</th>
            <th className="px-2 py-1 text-center">day wise</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const hasLadder = (r.interest_ladder ?? []).length > 0;
            const isOpen = expanded.has(r.order_number);
            return (
              <Fragment key={r.order_number}>
                <tr
                  className={`border-b border-slate-100 ${
                    r.is_manual ? "bg-amber-50" : r.manual_pair_applied ? "bg-sky-50" : ""
                  }`}
                >
                  <td className="px-2 py-0.5 font-mono tabular-nums text-slate-700">
                    {r.traded_at}
                    {r.is_manual && (
                      <span className="ml-1 rounded bg-amber-200 px-1 text-[10px] uppercase tracking-wide text-amber-900">
                        unconfirmed
                      </span>
                    )}
                    {!r.is_manual && r.manual_pair_applied && (
                      <span className="ml-1 rounded bg-sky-200 px-1 text-[10px] uppercase tracking-wide text-sky-900">
                        paired
                      </span>
                    )}
                  </td>
                  <td className="px-2 py-0.5">
                    <Badge tone={r.side === "BUY" ? "ok" : "bad"}>{r.side}</Badge>
                  </td>
                  <td className="px-2 py-0.5 text-slate-600">{r.product_type}</td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.qty}</td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {num(r.price, 2)}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {num(r.value, 2)}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {r.fill_count > 1 ? r.fill_count : <span className="text-slate-300">1</span>}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {estCell(r.charges)}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {estCell(r.exit_charges_estimate)}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {estCell(r.interest)}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {estCell(r.per_day_interest)}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {r.side === "SELL" ? (
                      <b>{pnlCell(r.realized_pnl)}</b>
                    ) : (
                      <span className="text-slate-300">{DASH}</span>
                    )}
                  </td>
                  <td className="px-2 py-0.5 text-right font-mono tabular-nums">
                    {r.open_qty > 0 ? (
                      <>
                        {pnlCell(r.unrealized_pnl)}
                        <span className="ml-1 text-[10px] text-slate-400">
                          ({r.open_qty} open)
                        </span>
                      </>
                    ) : (
                      <span className="text-slate-300">{DASH}</span>
                    )}
                  </td>
                  <td className="px-2 py-0.5 text-center">
                    {hasLadder ? (
                      <button
                        type="button"
                        onClick={() => toggle(r.order_number)}
                        className="rounded border border-slate-300 px-1.5 py-0.5 text-[10px] text-slate-600 hover:bg-slate-100"
                      >
                        {isOpen ? "hide" : "elaborate"}
                      </button>
                    ) : (
                      <span className="text-slate-300">{DASH}</span>
                    )}
                  </td>
                </tr>
                {hasLadder && isOpen && (
                  <tr className="border-b border-slate-200 bg-slate-50">
                    <td colSpan={14} className="p-2">
                      <div className="mb-1 text-[11px] text-slate-500">
                        Day-wise MTF interest &amp; fund borrowed for this order&apos;s own lot
                        (qty steps down the day after each sell closed part of it):
                      </div>
                      <div className="max-h-60 overflow-auto rounded border border-slate-200 bg-white">
                        <LotInterestLadderTable ladder={r.interest_ladder ?? []} />
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// owner — "Today sold tata stell not reflecting" / "yes then only
// average will work out": Fyers' own Trade History report can lag a
// real fill by up to a day. Extracted out of the Open positions detail
// block (owner — "NEED TRADES" on a closed NHPC equity still showing a
// leftover open qty from an unsynced fill — exactly this scenario) so
// the Closed positions detail panel can offer the identical workaround
// without duplicating the form's own JSX.
function ManualTradeEntryBox({
  trades,
  onAdd,
  onRemove,
}: {
  trades: FyersManualTradeLeg[];
  onAdd: (leg: FyersManualTradeLeg) => void;
  onRemove: (index: number) => void;
}) {
  const [form, setForm] = useState<{
    traded_at: string;
    side: "BUY" | "SELL";
    qty: string;
    price: string;
  }>(() => ({ traded_at: new Date().toISOString().slice(0, 10), side: "SELL", qty: "", price: "" }));
  return (
    <div className="mb-2 rounded border border-amber-200 bg-amber-50 p-2">
      <div className="mb-1 text-xs font-semibold text-amber-800">
        Add a trade Fyers hasn't posted yet
      </div>
      <p className="mb-2 text-xs text-amber-700">
        Owner — "Today sold tata stell not reflecting" / "yes then only average will work
        out": Fyers' own Trade History report can lag a real fill by up to a day. Enter it here
        so it still participates in FIFO matching and the open-qty/average figures above are
        correct in the meantime — browser-only, nothing is synced; remove it once a real{" "}
        <code>analytical-fyers sync</code> picks it up (it'll then double-count if left in).
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          date
          <input
            type="date"
            className="rounded border border-slate-300 px-1.5 py-1 text-slate-800"
            value={form.traded_at}
            onChange={(e) => setForm((f) => ({ ...f, traded_at: e.target.value }))}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          side
          <select
            className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
            value={form.side}
            onChange={(e) => setForm((f) => ({ ...f, side: e.target.value as "BUY" | "SELL" }))}
          >
            <option value="BUY">BUY</option>
            <option value="SELL">SELL</option>
          </select>
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          qty
          <input
            type="number"
            min={1}
            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-slate-800"
            value={form.qty}
            onChange={(e) => setForm((f) => ({ ...f, qty: e.target.value }))}
          />
        </label>
        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
          price
          <input
            type="number"
            step="0.01"
            min={0}
            className="w-28 rounded border border-slate-300 px-1.5 py-1 text-slate-800"
            value={form.price}
            onChange={(e) => setForm((f) => ({ ...f, price: e.target.value }))}
          />
        </label>
        <button
          type="button"
          disabled={!form.qty || !form.price}
          className="rounded border border-amber-400 bg-amber-100 px-2 py-1 text-xs text-amber-900 hover:bg-amber-200 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={() => {
            const qty = Number(form.qty);
            const price = Number(form.price);
            if (!qty || !price) return;
            onAdd({ traded_at: form.traded_at, side: form.side, qty, price });
            setForm((f) => ({ ...f, qty: "", price: "" }));
          }}
        >
          add
        </button>
      </div>
      {trades.length > 0 && (
        <ul className="mt-2 space-y-1">
          {trades.map((leg, i) => (
            <li
              key={`${leg.traded_at}-${leg.side}-${leg.qty}-${leg.price}-${i}`}
              className="flex items-center gap-2 text-xs text-amber-800"
            >
              <Badge tone={leg.side === "BUY" ? "ok" : "bad"}>{leg.side}</Badge>
              <span>
                {leg.traded_at} · qty {leg.qty} · {num(leg.price, 2)}
              </span>
              <button
                type="button"
                className="rounded border border-amber-300 px-1.5 text-amber-700 hover:bg-amber-100"
                onClick={() => onRemove(i)}
              >
                remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// owner, pasting a real rendered pairing — "PAIRED MISTAKELY HOW CAN I
// CHNAGE?": a manual pair, once applied, had no way to see/remove it
// from the Closed positions detail panel — only the Open positions
// panel's own pinning form carried this list. Extracted so both panels
// can show and undo whatever's currently pinned for that symbol.
function ManualPairsList({
  pairs,
  onRemove,
  removedNote,
}: {
  pairs: FyersManualPair[];
  onRemove: (index: number) => void;
  removedNote?: string | null;
}) {
  if (pairs.length === 0 && !removedNote) return null;
  return (
    <div className="mt-2 rounded border border-sky-200 bg-sky-50 p-2">
      {pairs.length > 0 && (
        <>
          <div className="mb-1 text-xs font-semibold text-sky-800">Pinned pairings</div>
          <ul className="space-y-1">
            {pairs.map((pair, i) => (
              <li
                key={`${pair.buy_order_number}-${pair.sell_order_number}-${i}`}
                className="flex items-center gap-2 text-xs text-sky-800"
              >
                <span>
                  buy <b>{pair.buy_order_number}</b> → sell <b>{pair.sell_order_number}</b>
                  {pair.qty != null && <> · qty {pair.qty}</>}
                </span>
                <button
                  type="button"
                  className="rounded border border-sky-300 px-1.5 text-sky-700 hover:bg-sky-100"
                  onClick={() => onRemove(i)}
                >
                  remove
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {removedNote && <p className={pairs.length > 0 ? "mt-2 text-xs text-sky-700" : "text-xs text-sky-700"}>{removedNote}</p>}
    </div>
  );
}

// owner 2026-10-26 — "remove option data now ... display only, don't
// delete": same equity-only display restriction already applied to the
// shared segment filter, extended here since Closed positions has no
// segment param of its own (it scans every synced symbol regardless).
// Fyers' own equity symbols always end "-EQ"; options/futures don't.
const isEquitySymbol = (symbol: string) => symbol.endsWith("-EQ");

const money = (v: number) => (v === 0 ? <span className="text-slate-300">{DASH}</span> : num(v, 2));
const pnlCell = (v: number) =>
  v === 0 ? (
    <span className="text-slate-300">{DASH}</span>
  ) : (
    <span className={v >= 0 ? "text-emerald-600" : "text-rose-600"}>
      {v > 0 ? "+" : ""}
      {num(v, 2)}
    </span>
  );
// pct_move_to_breakeven: negative = price has already cleared breakeven
// (profitable after mtf/charges); positive = still needs to move up that
// much.
const pctCell = (v: number) => (
  <span className={v <= 0 ? "text-emerald-600" : "text-rose-600"}>
    {v > 0 ? "+" : ""}
    {num(v, 2)}%
  </span>
);

export function FyersCharges() {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [groupBy, setGroupBy] = useState<"day" | "month">("day");
  // owner — "need a filter equity and FNO"; temporarily restricted to
  // equity-only display — owner 2026-10-26: "can u please remove option
  // data now" / "only display dont delelete will come later". Nothing
  // synced/deleted — this is purely a display default; restore "fno"/
  // "all" as selectable options below (and this default back to "all")
  // whenever the owner asks for options display back.
  const [segment, setSegment] = useState<"all" | "equity" | "fno">("equity");
  // owner — "add P/L and daya wise and stock wise"
  const [pnlGroupBy, setPnlGroupBy] = useState<"day" | "symbol">("day");
  // owner — "Let me enter my own rate on the screen" (MTF interest, % p.a.)
  const [interestRatePct, setInterestRatePct] = useState(16.49);
  // owner 2026-10-27, pasting Fyers' own "interest on the amount borrowed,
  // not the total trade value" rule, then confirming the real split —
  // "actual value 70% 30% my own amount": the % of trade value Fyers
  // actually funds (lends); interest is calculated on this, not the full
  // trade value.
  const [fundedPct, setFundedPct] = useState(72.5);
  // owner — "I WANT EACH BUY NEED TO SHOW SELL ALSO"
  const [tradeSymbol, setTradeSymbol] = useState("");
  // owner — "click equity need detail break up buy sell order": clicking a
  // symbol in "Charges by symbol" drills into that symbol's own buy/sell split.
  const [detailSymbol, setDetailSymbol] = useState<string | null>(null);
  // owner — "when i click that need realized and break even mtf charges":
  // clicking an open position unpacks its own breakeven math.
  const [positionDetail, setPositionDetail] = useState<string | null>(null);
  // owner — "like this needed all need to hide": only the new Order P/L
  // ladder shows by default; everything else in this panel collapses
  // behind this toggle.
  const [showPositionDetails, setShowPositionDetails] = useState(false);
  // owner — "Trade log — every buy & sell, in order / collapse": same
  // "collapse, not delete" treatment as the position-detail toggle above.
  const [showTradeLog, setShowTradeLog] = useState(false);
  // owner — "Realised P&L — by day / collapse": same treatment.
  const [showPnl, setShowPnl] = useState(false);
  // owner — "MTF funding & interest — real ledger / MTF interest entries /
  // Charges by day / collapse": same treatment, one toggle per panel.
  const [showChargesByPeriod, setShowChargesByPeriod] = useState(false);
  const [showMtfEntries, setShowMtfEntries] = useState(false);
  const [showMtfFunding, setShowMtfFunding] = useState(false);
  // owner — "Charges by symbol / collapse": same treatment.
  const [showChargesBySymbol, setShowChargesBySymbol] = useState(false);
  // owner — "Closed positions ... WHEN CLICK EQUITY IT NEED TO ELABORATE
  // LIKE OPEN POSITION": a separate symbol slot from `positionDetail`
  // (Open positions' own click target) since the two panels' symbol
  // universes don't overlap — a position can't be in both at once.
  const [closedPositionDetail, setClosedPositionDetail] = useState<string | null>(null);
  // owner — "Today sold tata stell not reflecting" / "yes then only
  // average will work out": not-yet-synced trades, kept in the browser
  // only, keyed by symbol.
  const [manualTradesBySymbol, setManualTradesBySymbol] = useState<
    Record<string, FyersManualTradeLeg[]>
  >(() => loadManualTrades());
  const manualTrades = positionDetail ? (manualTradesBySymbol[positionDetail] ?? []) : [];
  // owner — "NEED TRADES" (closed NHPC equity still showing a 500-qty
  // leftover from an unsynced 2026-10-26 fill, the exact lagging-sync
  // scenario this feature was first built for): generalised to take an
  // explicit symbol so the Closed positions detail panel can use the
  // same not-yet-synced-trade workaround Open positions already has.
  const addManualTrade = (symbol: string, leg: FyersManualTradeLeg) => {
    setManualTradesBySymbol((prev) => {
      const next = { ...prev, [symbol]: [...(prev[symbol] ?? []), leg] };
      saveManualTrades(next);
      return next;
    });
  };
  const removeManualTrade = (symbol: string, index: number) => {
    setManualTradesBySymbol((prev) => {
      const list = [...(prev[symbol] ?? [])];
      list.splice(index, 1);
      const next = { ...prev, [symbol]: list };
      saveManualTrades(next);
      return next;
    });
  };
  const closedManualTrades = closedPositionDetail
    ? (manualTradesBySymbol[closedPositionDetail] ?? [])
    : [];
  // owner — pasting the ladder's own real output — "i want to pair this
  // 71.07-72.02 to match": pins a sell order to a specific buy order's
  // lot, overriding the default oldest-lot-first FIFO. Browser-local only,
  // same precedent as manual trades above.
  const [manualPairsBySymbol, setManualPairsBySymbol] = useState<Record<string, FyersManualPair[]>>(
    () => loadManualPairs()
  );
  const manualPairs = positionDetail ? (manualPairsBySymbol[positionDetail] ?? []) : [];
  // owner — "What-if pairing ... ON CLOSED POSITION ONLY": generalised to
  // an explicit symbol the same way the manual-trade functions were, so
  // the Closed positions panel's own What-if calculator can also turn a
  // what-if into a real pairing override.
  const closedManualPairs = closedPositionDetail
    ? (manualPairsBySymbol[closedPositionDetail] ?? [])
    : [];
  // owner — "paired one if qty balance not available need to remove": a
  // transient note shown when a stale pairing was just auto-removed.
  const [removedPairsNote, setRemovedPairsNote] = useState<string | null>(null);
  const addManualPair = (symbol: string, pair: FyersManualPair) => {
    setRemovedPairsNote(null);
    setManualPairsBySymbol((prev) => {
      const next = { ...prev, [symbol]: [...(prev[symbol] ?? []), pair] };
      saveManualPairs(next);
      return next;
    });
  };
  const removeManualPair = (symbol: string, index: number) => {
    setRemovedPairsNote(null);
    setManualPairsBySymbol((prev) => {
      const list = [...(prev[symbol] ?? [])];
      list.splice(index, 1);
      const next = { ...prev, [symbol]: list };
      saveManualPairs(next);
      return next;
    });
  };
  const [pairForm, setPairForm] = useState<{ buy: string; sell: string; qty: string }>({
    buy: "",
    sell: "",
    qty: "",
  });

  const charges = useFyersCharges({ start, end, groupBy, segment });
  const mtf = useFyersMtfInterest({ start, end });
  // owner — pasted a real day-by-day funding/interest table reconstructed
  // from the account's own MTF ledger (account-wide, not per-symbol)
  const mtfFunding = useFyersMtfFundingLedger({ start, end, fundedPct });
  const bySymbol = useFyersChargesBySymbol({ start, end, segment });
  const pnl = useFyersPnl({ start, end, groupBy: pnlGroupBy, segment });
  const positions = useFyersPositions({ interestRatePct, fundedPct });
  // owner — "Open positions — breakeven after MTF & charges / add closed
  // also": every symbol Fyers' live Positions call no longer reports open.
  const closedPositions = useFyersClosedPositions({ interestRatePct, fundedPct });
  const tradeLog = useFyersTradeLog({ start, end, segment, symbol: tradeSymbol || undefined });
  const symbolDetail = useFyersTradeLog({
    start,
    end,
    segment,
    symbol: detailSymbol || undefined,
    enabled: !!detailSymbol,
  });
  // owner — "when i click that need realized ... break even mtf charges":
  // independent of the pnlGroupBy toggle above, so a position's own realised
  // figure (if any, from an earlier partial close) is always available to
  // look up by symbol, regardless of which pnl grouping the user has picked.
  const pnlBySymbol = useFyersPnl({ start, end, groupBy: "symbol", segment });
  // owner — "pAY OFF GRAph AND EXECUTION CHARGES AND INTEREST BREAKUP NEEDED"
  const positionDetailQuery = useFyersPositionDetail({
    symbol: positionDetail || undefined,
    interestRatePct,
    fundedPct,
    enabled: !!positionDetail,
  });
  // owner — pasted a mock table: Buy/Sell charges / MTF charges / MTF
  // interest / P/L / unrealised, per order
  const orderPnlQuery = useFyersOrderPnlLadder({
    symbol: positionDetail || undefined,
    interestRatePct,
    fundedPct,
    manualTrades,
    manualPairs,
    enabled: !!positionDetail,
  });
  // owner — "WHEN CLICK EQUITY IT NEED TO ELABORATE LIKE OPEN POSITION"
  // then, live on real NHPC, "NEED TRADES" — the same Order P/L ladder
  // read for a closed symbol, now also with the not-yet-synced-trade
  // workaround and the "What-if pairing ... ON CLOSED POSITION ONLY" pin
  // override, both generalised from their Open-positions-only originals.
  const closedOrderPnlQuery = useFyersOrderPnlLadder({
    symbol: closedPositionDetail || undefined,
    interestRatePct,
    fundedPct,
    manualTrades: closedManualTrades,
    manualPairs: closedManualPairs,
    enabled: !!closedPositionDetail,
  });

  const c = charges.data;
  const m = mtf.data;
  const mf = mtfFunding.data;
  const s = bySymbol.data;
  const p = pnl.data;
  const pos = positions.data;
  const cp = closedPositions.data;
  const tl = tradeLog.data;
  const sd = symbolDetail.data;
  const nothingSynced = c !== undefined && c.n === 0;

  const chargeCols: Col<FyersChargeRow>[] = [
    { key: "key", header: groupBy === "month" ? "month" : "date", cell: (r) => <span className="font-mono text-xs">{r.key}</span> },
    { key: "brokerage", header: "brokerage", align: "right", cell: (r) => money(r.brokerage) },
    { key: "transaction_charges", header: "exchange", align: "right", cell: (r) => money(r.transaction_charges) },
    { key: "gst", header: "GST", align: "right", cell: (r) => money(r.gst) },
    { key: "stt", header: "STT", align: "right", cell: (r) => money(r.stt) },
    { key: "stamp_duty", header: "stamp duty", align: "right", cell: (r) => money(r.stamp_duty) },
    { key: "sebi_toc", header: "SEBI", align: "right", cell: (r) => money(r.sebi_toc) },
    { key: "ipft", header: "IPFT", align: "right", cell: (r) => money(r.ipft) },
    { key: "total", header: "total", align: "right", cell: (r) => <b>{money(r.total)}</b> },
    { key: "turnover", header: "turnover", align: "right", cell: (r) => num(r.turnover, 0) },
  ];

  const mtfCols: Col<FyersMtfLedgerRow>[] = [
    { key: "entry_date", header: "date", cell: (r) => <span className="font-mono text-xs">{r.entry_date}</span> },
    { key: "description", header: "description", cell: (r) => r.description },
    { key: "debit_amount", header: "debit", align: "right", cell: (r) => money(r.debit_amount) },
    { key: "credit_amount", header: "credit", align: "right", cell: (r) => money(r.credit_amount) },
    { key: "running_balance", header: "balance", align: "right", cell: (r) => num(r.running_balance, 2) },
  ];

  const mtfFundingCols: Col<FyersMtfFundingDayRow>[] = [
    { key: "entry_date", header: "date", cell: (r) => <span className="font-mono text-xs">{r.entry_date}</span> },
    {
      key: "funding_delta",
      header: "funding added / (reversed)",
      align: "right",
      cell: (r) =>
        r.funding_delta === 0 ? (
          <span className="text-slate-300">{DASH}</span>
        ) : (
          <span className={r.funding_delta > 0 ? "text-emerald-600" : "text-rose-600"}>
            {r.funding_delta > 0 ? num(r.funding_delta, 2) : `(${num(Math.abs(r.funding_delta), 2)})`}
          </span>
        ),
    },
    {
      key: "cumulative_funding",
      header: "cumulative funding (ledger)",
      align: "right",
      cell: (r) => <b>{num(r.cumulative_funding, 2)}</b>,
    },
    {
      key: "borrowed_amount",
      header: "borrowed amount (funded %)",
      align: "right",
      cell: (r) => <span className="text-sky-700">{num(r.borrowed_amount, 2)}</span>,
    },
    {
      key: "slab_rate_pct",
      header: "slab rate",
      align: "right",
      cell: (r) => <span className="text-slate-600">{num(r.slab_rate_pct, 2)}%</span>,
    },
    {
      key: "daily_interest",
      header: "daily interest",
      align: "right",
      cell: (r) => <span className="text-amber-700">{num(r.daily_interest, 2)}</span>,
    },
    {
      key: "cumulative_interest",
      header: "cumulative interest",
      align: "right",
      cell: (r) => <span className="text-amber-700">{num(r.cumulative_interest, 2)}</span>,
    },
  ];

  const symbolCols: Col<FyersSymbolCharge>[] = [
    {
      key: "symbol",
      header: "symbol",
      cell: (r) => (
        <button
          type="button"
          className="text-left text-sky-700 underline-offset-2 hover:underline"
          onClick={() => setDetailSymbol((cur) => (cur === r.symbol ? null : r.symbol))}
        >
          {r.symbol}
        </button>
      ),
    },
    { key: "trade_count", header: "trades", align: "right", cell: (r) => r.trade_count },
    { key: "turnover", header: "turnover", align: "right", cell: (r) => num(r.turnover, 0) },
    { key: "total_charges", header: "charges (est.)", align: "right", cell: (r) => money(r.total_charges) },
  ];

  const buyOrders = (sd?.items ?? []).filter((r) => r.side === "BUY");
  const sellOrders = (sd?.items ?? []).filter((r) => r.side === "SELL");
  const orderCols: Col<FyersTradeLogRow>[] = [
    { key: "traded_at", header: "date", cell: (r) => <span className="font-mono text-xs">{r.traded_at}</span> },
    { key: "product_type", header: "product", cell: (r) => r.product_type },
    { key: "qty", header: "qty", align: "right", cell: (r) => r.qty },
    { key: "price", header: "price (avg)", align: "right", cell: (r) => num(r.price, 2) },
    { key: "value", header: "value", align: "right", cell: (r) => num(r.value, 2) },
    {
      key: "fill_count",
      header: "fills",
      align: "right",
      cell: (r) => (r.fill_count > 1 ? r.fill_count : <span className="text-slate-300">1</span>),
    },
  ];
  const orderKey = (r: FyersTradeLogRow) => `${r.traded_at}-${r.side}-${r.qty}-${r.price}`;
  const sumQty = (rows: FyersTradeLogRow[]) => rows.reduce((t, r) => t + r.qty, 0);
  const sumValue = (rows: FyersTradeLogRow[]) => rows.reduce((t, r) => t + r.value, 0);

  const pnlCols: Col<FyersPnlRow>[] = [
    {
      key: "key",
      header: pnlGroupBy === "symbol" ? "symbol" : "date",
      cell: (r) =>
        pnlGroupBy === "symbol" ? r.key : <span className="font-mono text-xs">{r.key}</span>,
    },
    { key: "n_closures", header: "closures", align: "right", cell: (r) => r.n_closures },
    {
      key: "realized_pnl",
      header: "realised P&L",
      align: "right",
      cell: (r) => <b>{pnlCell(r.realized_pnl)}</b>,
    },
  ];

  const positionCols: Col<FyersPositionRow>[] = [
    {
      key: "symbol",
      header: "symbol",
      cell: (r) => (
        <button
          type="button"
          className="text-left text-sky-700 underline-offset-2 hover:underline"
          onClick={() => setPositionDetail((cur) => (cur === r.symbol ? null : r.symbol))}
        >
          {r.symbol}
        </button>
      ),
    },
    { key: "qty", header: "qty", align: "right", cell: (r) => r.qty },
    { key: "buy_avg", header: "buy avg", align: "right", cell: (r) => num(r.buy_avg, 2) },
    { key: "ltp", header: "LTP", align: "right", cell: (r) => num(r.ltp, 2) },
    {
      key: "unrealized_pnl",
      header: "unrealised P&L",
      align: "right",
      cell: (r) => <b>{pnlCell(r.unrealized_pnl)}</b>,
    },
    {
      key: "days_held",
      header: "days held",
      align: "right",
      cell: (r) => (r.days_held == null ? DASH : r.days_held),
    },
    {
      key: "estimated_interest",
      header: "est. MTF interest",
      align: "right",
      cell: (r) => <span className="text-amber-700">{money(r.estimated_interest)}</span>,
    },
    {
      key: "estimated_entry_charges",
      header: "est. charges (in+out)",
      align: "right",
      cell: (r) => (
        <span className="text-amber-700">
          {num(r.estimated_entry_charges + r.estimated_exit_charges, 2)}
        </span>
      ),
    },
    {
      key: "breakeven_price",
      header: "breakeven (est.)",
      align: "right",
      cell: (r) => <b className="text-amber-700">{num(r.breakeven_price, 2)}</b>,
    },
    {
      key: "pct_move_to_breakeven",
      header: "to breakeven",
      align: "right",
      cell: (r) => pctCell(r.pct_move_to_breakeven),
    },
  ];

  // owner — "need this with aggrgated on value": totals across every open
  // position combined.
  const positionTotals = (pos?.items ?? []).reduce(
    (t, r) => ({
      value: t.value + r.buy_avg * r.qty,
      unrealizedPnl: t.unrealizedPnl + r.unrealized_pnl,
      interest: t.interest + r.estimated_interest,
      charges: t.charges + r.estimated_entry_charges + r.estimated_exit_charges,
    }),
    { value: 0, unrealizedPnl: 0, interest: 0, charges: 0 }
  );
  const pd = positionDetailQuery.data;
  const op = orderPnlQuery.data;
  const cop = closedOrderPnlQuery.data;

  // owner — "paired one if qty balance not available need to remove": a
  // pinned pair that matched nothing (its named buy lot was already fully
  // closed by the time its sell was reached) is stale and auto-removed.
  // Matched by array index against the request's own manual_pairs list —
  // same order, so this only fires once applied_manual_pairs.length lines
  // up with the current pending list (a stale response from an in-flight
  // refetch is simply ignored rather than acted on).
  useEffect(() => {
    if (!positionDetail || !op) return;
    const applied = op.applied_manual_pairs ?? [];
    const current = manualPairsBySymbol[positionDetail] ?? [];
    if (applied.length !== current.length || applied.length === 0) return;
    const staleIdx = new Set(
      applied.map((a, i) => (a.qty_matched === 0 ? i : -1)).filter((i) => i >= 0)
    );
    if (staleIdx.size === 0) return;
    setManualPairsBySymbol((prev) => {
      const list = (prev[positionDetail] ?? []).filter((_, i) => !staleIdx.has(i));
      const next = { ...prev, [positionDetail]: list };
      saveManualPairs(next);
      return next;
    });
    setRemovedPairsNote(
      `removed ${staleIdx.size} pairing${staleIdx.size > 1 ? "s" : ""} — no quantity balance available`
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [op, positionDetail]);

  // owner — "What-if pairing ... ON CLOSED POSITION ONLY": same stale-pair
  // auto-removal, mirrored for the Closed positions detail panel.
  useEffect(() => {
    if (!closedPositionDetail || !cop) return;
    const applied = cop.applied_manual_pairs ?? [];
    const current = manualPairsBySymbol[closedPositionDetail] ?? [];
    if (applied.length !== current.length || applied.length === 0) return;
    const staleIdx = new Set(
      applied.map((a, i) => (a.qty_matched === 0 ? i : -1)).filter((i) => i >= 0)
    );
    if (staleIdx.size === 0) return;
    setManualPairsBySymbol((prev) => {
      const list = (prev[closedPositionDetail] ?? []).filter((_, i) => !staleIdx.has(i));
      const next = { ...prev, [closedPositionDetail]: list };
      saveManualPairs(next);
      return next;
    });
    setRemovedPairsNote(
      `removed ${staleIdx.size} pairing${staleIdx.size > 1 ? "s" : ""} — no quantity balance available`
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cop, closedPositionDetail]);

  // owner — "Open positions — breakeven after MTF & charges / add closed
  // also": a closed position has an outcome, not a breakeven target.
  const closedPositionCols: Col<FyersClosedPositionRow>[] = [
    {
      key: "symbol",
      header: "symbol",
      cell: (r) => (
        <span>
          <button
            type="button"
            className="text-left text-sky-700 underline-offset-2 hover:underline"
            onClick={() =>
              setClosedPositionDetail((cur) => (cur === r.symbol ? null : r.symbol))
            }
          >
            {r.symbol}
          </button>
          {r.pending_sync && (
            <span className="ml-1 rounded bg-amber-200 px-1 text-[10px] uppercase tracking-wide text-amber-900">
              sync pending
            </span>
          )}
        </span>
      ),
    },
    {
      key: "first_traded_at",
      header: "period",
      cell: (r) => (
        <span className="font-mono text-xs">
          {r.first_traded_at}
          {r.first_traded_at !== r.last_traded_at && <> → {r.last_traded_at}</>}
        </span>
      ),
    },
    { key: "n_orders", header: "orders", align: "right", cell: (r) => r.n_orders },
    { key: "n_closures", header: "closures", align: "right", cell: (r) => r.n_closures },
    {
      key: "realized_pnl",
      header: "realised P&L",
      align: "right",
      cell: (r) => <b>{pnlCell(r.realized_pnl)}</b>,
    },
    {
      key: "total_interest",
      header: "MTF interest (est.)",
      align: "right",
      cell: (r) => <span className="text-amber-700">{money(r.total_interest)}</span>,
    },
    {
      key: "total_charges",
      header: "charges (est.)",
      align: "right",
      cell: (r) => <span className="text-amber-700">{money(r.total_charges)}</span>,
    },
    {
      key: "net_pnl",
      header: "net P&L (after all costs)",
      align: "right",
      cell: (r) => <b>{pnlCell(r.net_pnl)}</b>,
    },
  ];
  const closedEquityItems = (cp?.items ?? []).filter((r) => isEquitySymbol(r.symbol));
  const closedPositionTotals = closedEquityItems.reduce(
    (t, r) => ({
      realized: t.realized + r.realized_pnl,
      interest: t.interest + r.total_interest,
      charges: t.charges + r.total_charges,
      net: t.net + r.net_pnl,
    }),
    { realized: 0, interest: 0, charges: 0, net: 0 }
  );

  const tradeLogCols: Col<FyersTradeLogRow>[] = [
    { key: "traded_at", header: "date", cell: (r) => <span className="font-mono text-xs">{r.traded_at}</span> },
    { key: "symbol", header: "symbol", cell: (r) => r.symbol },
    {
      key: "side",
      header: "side",
      cell: (r) => <Badge tone={r.side === "BUY" ? "ok" : "bad"}>{r.side}</Badge>,
    },
    { key: "product_type", header: "product", cell: (r) => r.product_type },
    { key: "qty", header: "qty", align: "right", cell: (r) => r.qty },
    {
      key: "price",
      header: "price (avg)",
      align: "right",
      cell: (r) => num(r.price, 2),
    },
    { key: "value", header: "value", align: "right", cell: (r) => num(r.value, 2) },
    {
      key: "fill_count",
      header: "fills",
      align: "right",
      cell: (r) =>
        r.fill_count > 1 ? (
          <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[11px] text-slate-700">
            {r.fill_count}
          </span>
        ) : (
          <span className="text-slate-300">1</span>
        ),
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-bold">Fyers — charges &amp; MTF interest</h1>
        <Badge tone="muted">your own account · reporting only</Badge>
        <LastUpdated q={charges} />
      </div>

      <Panel
        title="Open positions — breakeven after MTF &amp; charges"
        right={
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-slate-500">
              MTF rate (% p.a.)
              <input
                type="number"
                step="0.01"
                min={0}
                max={100}
                className="w-16 rounded border border-slate-300 px-1.5 py-0.5 text-right text-slate-800"
                value={interestRatePct}
                onChange={(e) => setInterestRatePct(Number(e.target.value) || 0)}
              />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-slate-500">
              MTF funded %
              <input
                type="number"
                step="0.1"
                min={0}
                max={100}
                className="w-16 rounded border border-slate-300 px-1.5 py-0.5 text-right text-slate-800"
                value={fundedPct}
                onChange={(e) => setFundedPct(Number(e.target.value) || 0)}
              />
            </label>
          </div>
        }
      >
        <p className="mb-2 text-xs text-slate-500">
          Owner — "need to show exact break even to get profit after mtf and charges ... every
          day count changes p/l and broker fee". <b>Live</b> — qty / buy avg / LTP / unrealised
          P&amp;L are read fresh from Fyers on every load, never stored. Everything in{" "}
          <span className="text-amber-700">amber</span> is an explicit <b>estimate</b>: Fyers
          exposes neither the exact amount borrowed per MTF position nor real-time unposted
          interest (it posts weekly) — interest here uses the rate you set above, simple daily
          accrual since the start of the symbol's own current continuous holding streak (click
          a symbol below for the full buy/sell ladder this is built from — not just the earliest
          buy ever, so re-entries after a full exit get their own fresh date); charges use this
          account's own observed (charges ÷ turnover) rate. <b>MTF funded %</b> (owner, pasting
          Fyers' own rule — "interest is calculated on the amount borrowed, not the total trade
          value" — then confirming the real split, "actual value 70% 30% my own amount"):
          interest above is calculated on this % of each position's trade value, not the full
          amount, since that's the portion Fyers actually lent you.
        </p>
        {positions.isLoading && !pos && <Skeleton rows={4} />}
        {positions.error && (
          <ProblemError error={positions.error} onRetry={() => positions.refetch()} />
        )}
        {pos && pos.n_positions === 0 && (
          <p className="text-sm text-slate-500">No open positions right now.</p>
        )}
        {pos && pos.n_positions > 0 && (
          <>
            <div className="mb-2 grid gap-3 rounded border border-slate-200 bg-slate-50 p-2 sm:grid-cols-4">
              <div>
                <div className="text-xs text-slate-500">Total value ({pos.n_positions} positions)</div>
                <div className="font-bold text-slate-800">{num(positionTotals.value, 2)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total unrealised P&amp;L</div>
                <div className="font-bold">{pnlCell(positionTotals.unrealizedPnl)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total est. MTF interest</div>
                <div className="font-bold text-amber-700">{num(positionTotals.interest, 2)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total est. charges (in+out)</div>
                <div className="font-bold text-amber-700">{num(positionTotals.charges, 2)}</div>
              </div>
            </div>
            <DataTable cols={positionCols} rows={pos.items ?? []} rowKey={(r) => r.symbol} />
          </>
        )}

        {positionDetail && (
          <div className="mt-3 rounded border border-slate-200 p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-sm font-semibold text-slate-800">
                Breakeven breakdown — {positionDetail}
              </div>
              <button
                type="button"
                className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-50"
                onClick={() => setPositionDetail(null)}
              >
                close
              </button>
            </div>

            {positionDetailQuery.isLoading && !pd && <Skeleton rows={6} />}
            {positionDetailQuery.error && (
              <ProblemError
                error={positionDetailQuery.error}
                onRetry={() => positionDetailQuery.refetch()}
              />
            )}

            {pd && (
              <>
                <button
                  type="button"
                  className="mb-3 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
                  onClick={() => setShowPositionDetails((v) => !v)}
                >
                  {showPositionDetails ? "hide" : "show"} breakeven / charge components / MTF
                  ladder / interest ladder / payoff ladder details
                </button>

                {showPositionDetails && (
                  <>
                    <table className="mb-3 w-full text-sm">
                  <tbody className="divide-y divide-slate-100">
                    <tr>
                      <td className="py-1 text-slate-600">
                        Buy value ({pd.qty} × {num(pd.buy_avg, 2)})
                      </td>
                      <td className="py-1 text-right font-mono tabular-nums">{num(pd.buy_val, 2)}</td>
                    </tr>
                    {(() => {
                      const ab = approxBuyDate(pd.mtf_ladder);
                      return ab ? (
                        <tr>
                          <td className="py-1 text-slate-600">
                            Buy date (approx., qty-weighted avg across {ab.nBuys} buy order
                            {ab.nBuys > 1 ? "s" : ""} this streak)
                          </td>
                          <td className="py-1 text-right font-mono tabular-nums">
                            {fmtApproxDate(ab.ms)}
                          </td>
                        </tr>
                      ) : null;
                    })()}
                    <tr>
                      <td className="py-1 text-slate-600">+ Entry charges (est., real components below)</td>
                      <td className="py-1 text-right font-mono tabular-nums text-amber-700">
                        {num(pd.entry_charges.total, 2)}
                      </td>
                    </tr>
                    <tr>
                      <td className="py-1 text-slate-600">
                        + MTF interest (est., {pd.days_held ?? DASH} days held @ {num(pd.interest_rate_pct, 2)}% p.a.
                        — ladder below)
                      </td>
                      <td className="py-1 text-right font-mono tabular-nums text-amber-700">
                        {num(pd.interest_total, 2)}
                      </td>
                    </tr>
                    <tr>
                      <td className="py-1 text-slate-600">+ Exit charges at current LTP (approx. components below)</td>
                      <td className="py-1 text-right font-mono tabular-nums text-amber-700">
                        {num(pd.exit_charges.total, 2)}
                      </td>
                    </tr>
                    <tr className="border-t-2 border-slate-300">
                      <td className="py-1 font-semibold text-slate-800">= Total cost to break even</td>
                      <td className="py-1 text-right font-mono tabular-nums font-semibold text-slate-800">
                        {num(
                          pd.buy_val + pd.entry_charges.total + pd.interest_total + pd.exit_charges.total,
                          2
                        )}
                      </td>
                    </tr>
                    <tr>
                      <td className="py-1 font-semibold text-slate-800">÷ qty = Breakeven price</td>
                      <td className="py-1 text-right font-mono tabular-nums font-semibold text-amber-700">
                        {num(pd.breakeven_price, 2)}
                      </td>
                    </tr>
                    <tr>
                      <td className="py-1 text-slate-600">LTP now</td>
                      <td className="py-1 text-right font-mono tabular-nums">{num(pd.ltp, 2)}</td>
                    </tr>
                    <tr>
                      <td className="py-1 text-slate-600">
                        Realised P&amp;L on this symbol (selected date range, earlier partial closes)
                      </td>
                      <td className="py-1 text-right">
                        {(() => {
                          const row = pnlBySymbol.data?.items?.find((i) => i.key === pd.symbol);
                          return row ? (
                            pnlCell(row.realized_pnl)
                          ) : (
                            <span className="text-slate-300">{DASH}</span>
                          );
                        })()}
                      </td>
                    </tr>
                    <tr>
                      <td className="py-1 text-slate-600">Unrealised P&amp;L now (exact)</td>
                      <td className="py-1 text-right">{pnlCell(pd.unrealized_pnl)}</td>
                    </tr>
                    <tr>
                      <td className="py-1 text-slate-600">Move still needed to break even</td>
                      <td className="py-1 text-right">{pctCell(pd.pct_move_to_breakeven)}</td>
                    </tr>
                  </tbody>
                </table>

                <div className="mb-3 grid gap-4 md:grid-cols-2">
                  <div>
                    <div className="mb-1 text-xs font-semibold text-slate-600">
                      Entry charges — real components (reallocated, estimated share)
                    </div>
                    <table className="w-full text-xs">
                      <tbody className="divide-y divide-slate-100">
                        {CHARGE_COMPONENT_ROWS.map(([key, label]) => (
                          <tr key={key}>
                            <td className="py-0.5 text-slate-600">{label}</td>
                            <td className="py-0.5 text-right font-mono tabular-nums">
                              {num(pd.entry_charges[key], 2)}
                            </td>
                          </tr>
                        ))}
                        <tr className="border-t border-slate-200">
                          <td className="py-0.5 font-semibold text-slate-800">Total</td>
                          <td className="py-0.5 text-right font-mono tabular-nums font-semibold">
                            {num(pd.entry_charges.total, 2)}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div>
                    <div className="mb-1 text-xs font-semibold text-slate-600">
                      Exit charges at LTP — approx. components (account's own typical mix)
                    </div>
                    <table className="w-full text-xs">
                      <tbody className="divide-y divide-slate-100">
                        {CHARGE_COMPONENT_ROWS.map(([key, label]) => (
                          <tr key={key}>
                            <td className="py-0.5 text-slate-600">{label}</td>
                            <td className="py-0.5 text-right font-mono tabular-nums">
                              {num(pd.exit_charges[key], 2)}
                            </td>
                          </tr>
                        ))}
                        <tr className="border-t border-slate-200">
                          <td className="py-0.5 font-semibold text-slate-800">Total</td>
                          <td className="py-0.5 text-right font-mono tabular-nums font-semibold">
                            {num(pd.exit_charges.total, 2)}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
                <p className="mb-3 text-xs text-slate-500">
                  Entry components reallocate this symbol's own real, already-synced Charges
                  Report rows by trade-value share (same method as "Charges by symbol"). Exit
                  components are a hypothetical future exit's charge split by this account's
                  overall component mix — there is no real Charges Report row yet for a trade
                  that hasn't happened.
                </p>

                {(pd.mtf_ladder ?? []).length > 0 && (
                  <div className="mb-3">
                    <div className="mb-1 text-xs font-semibold text-slate-600">
                      Buying &amp; selling — MTF ladder
                    </div>
                    <p className="mb-1 text-xs text-slate-500">
                      Owner — "I ENTERED DIFFERNT TIME AND UNLOADED DIFFERENT HOW ITS CALCULATED
                      ?": one row per <b>order</b> for this symbol, in order, with a running
                      moving-average cost (weighted by how much was bought at each different
                      time, not just the earliest date) and the "held since" date that started
                      the <i>current</i> continuous holding streak — this, not the single
                      earliest-ever buy, is what <code>days_held</code>/interest above are based
                      on. "flat" means the position was fully closed at that point; a later buy
                      from flat starts a fresh streak. A <b>fills</b> count &gt; 1 means that
                      order was executed in several partial exchange fills — "I EXECUTED ONE BUT
                      ITS SPILITTED 7", confirmed live: one order can match several times at the
                      exchange, so these are collapsed back into the single order you actually
                      placed rather than shown as separate rows.
                    </p>
                    <MtfLadder rows={pd.mtf_ladder ?? []} />
                  </div>
                )}
                  </>
                )}

                <div className="mb-3">
                  <div className="mb-1 text-xs font-semibold text-slate-600">
                    Order P/L ladder — Buy/Sell charges, MTF charges, MTF interest, realised
                    &amp; unrealised, per order
                  </div>
                  <p className="mb-1 text-xs text-slate-500">
                    New dedicated view, per order: <b>Buy/Sell charges</b> is this order's own
                    real reallocated charges (brokerage/STT/GST/etc. combined, on the full trade
                    value — Fyers levies these on the whole executed amount regardless of how
                    much was borrowed); <b>MTF charges</b> is an estimate of what it would cost to
                    exit whatever's still open from a buy order (blank once fully sold) —
                    on the MTF-funded share of that value ("MTF funded %" above), same scoping
                    as <b>MTF interest</b> below, not the full open value; <b>MTF interest</b> is
                    accrued only for as long as each chunk of an order was actually outstanding —
                    a sell row shows the interest cost of the funding it closed out. <b>P/L</b>{" "}
                    (sell rows) and <b>unrealised</b> (buy rows, qty still open shown alongside)
                    come from <b>FIFO-matching</b> this symbol's own order history — our own
                    reconstruction, since Fyers does not expose per-lot FIFO detail.
                  </p>

                  <ManualTradeEntryBox
                    trades={manualTrades}
                    onAdd={(leg) => addManualTrade(positionDetail, leg)}
                    onRemove={(i) => removeManualTrade(positionDetail, i)}
                  />

                  {op && (op.items ?? []).length > 0 && (
                    <div className="mb-2 rounded border border-sky-200 bg-sky-50 p-2">
                      <div className="mb-1 text-xs font-semibold text-sky-800">
                        Pin a sell to a specific buy lot
                      </div>
                      <p className="mb-2 text-xs text-sky-700">
                        Owner, pasting the ladder's own real output — "i want to pair this
                        71.07-72.02 to match": overrides the default oldest-lot-first FIFO match
                        for one sell, pinning it to a buy lot of your choice instead. Whatever
                        quantity (if any) is left on that sell still falls through to ordinary
                        FIFO. Browser-local only, re-applied every read — rows affected are
                        tinted <span className="text-sky-700">blue</span> and marked "paired"
                        above.
                      </p>
                      <div className="flex flex-wrap items-end gap-2">
                        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
                          buy order
                          <select
                            className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
                            value={pairForm.buy}
                            onChange={(e) => setPairForm((f) => ({ ...f, buy: e.target.value }))}
                          >
                            <option value="">— select —</option>
                            {(op.items ?? [])
                              .filter((r) => r.side === "BUY")
                              .map((r) => (
                                <option key={r.order_number} value={r.order_number}>
                                  {r.traded_at} · qty {r.qty} · {num(r.price, 2)}
                                  {r.open_qty > 0 ? ` (${r.open_qty} open)` : " (closed)"}
                                </option>
                              ))}
                          </select>
                        </label>
                        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
                          sell order
                          <select
                            className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
                            value={pairForm.sell}
                            onChange={(e) => setPairForm((f) => ({ ...f, sell: e.target.value }))}
                          >
                            <option value="">— select —</option>
                            {(op.items ?? [])
                              .filter((r) => r.side === "SELL")
                              .map((r) => (
                                <option key={r.order_number} value={r.order_number}>
                                  {r.traded_at} · qty {r.qty} · {num(r.price, 2)}
                                </option>
                              ))}
                          </select>
                        </label>
                        <label className="flex flex-col gap-0.5 text-xs text-slate-500">
                          qty (optional)
                          <input
                            type="number"
                            min={1}
                            placeholder="all"
                            className="w-24 rounded border border-slate-300 px-1.5 py-1 text-slate-800"
                            value={pairForm.qty}
                            onChange={(e) => setPairForm((f) => ({ ...f, qty: e.target.value }))}
                          />
                        </label>
                        {(() => {
                          // owner, pasting a real rendered row — "REVERSE
                          // ORDER CANT BE PAIRED": same guard as the
                          // What-if calculator's own "add to ladder".
                          const pinBuy = (op.items ?? []).find(
                            (r) => r.order_number === pairForm.buy
                          );
                          const pinSell = (op.items ?? []).find(
                            (r) => r.order_number === pairForm.sell
                          );
                          const pinIsReverse =
                            !!pinBuy && !!pinSell && pinBuy.traded_at > pinSell.traded_at;
                          return (
                            <button
                              type="button"
                              disabled={!pairForm.buy || !pairForm.sell || pinIsReverse}
                              title={
                                pinIsReverse
                                  ? "reverse order — can't be paired, the buy happened after the sell"
                                  : undefined
                              }
                              className="rounded border border-sky-400 bg-sky-100 px-2 py-1 text-xs text-sky-900 hover:bg-sky-200 disabled:cursor-not-allowed disabled:opacity-50"
                              onClick={() => {
                                if (pinIsReverse) return;
                                addManualPair(positionDetail, {
                                  buy_order_number: pairForm.buy,
                                  sell_order_number: pairForm.sell,
                                  qty: pairForm.qty ? Number(pairForm.qty) : null,
                                });
                                setPairForm({ buy: "", sell: "", qty: "" });
                              }}
                            >
                              add
                            </button>
                          );
                        })()}
                      </div>
                      {(() => {
                        const pinBuy = (op.items ?? []).find((r) => r.order_number === pairForm.buy);
                        const pinSell = (op.items ?? []).find((r) => r.order_number === pairForm.sell);
                        if (!pinBuy || !pinSell || pinBuy.traded_at <= pinSell.traded_at) return null;
                        return (
                          <p className="mt-1 text-xs font-semibold text-rose-700">
                            reverse order — can't be paired: this buy ({pinBuy.traded_at}) happened
                            after this sell ({pinSell.traded_at}).
                          </p>
                        );
                      })()}
                      <ManualPairsList
                        pairs={manualPairs}
                        onRemove={(i) => removeManualPair(positionDetail, i)}
                        removedNote={removedPairsNote}
                      />
                    </div>
                  )}

                  {orderPnlQuery.isLoading && !op && <Skeleton rows={4} />}
                  {orderPnlQuery.error && (
                    <ProblemError error={orderPnlQuery.error} onRetry={() => orderPnlQuery.refetch()} />
                  )}
                  {op && (op.items ?? []).length > 0 && <OrderPnlTable rows={op.items ?? []} />}
                  {op && (op.items ?? []).length > 0 && (
                    <WhatIfPairing
                      rows={op.items ?? []}
                      onApply={(pair) => addManualPair(positionDetail, pair)}
                    />
                  )}
                </div>

                {showPositionDetails && (pd.interest_ladder ?? []).length > 0 && (
                  <div className="mb-3">
                    <div className="mb-1 text-xs font-semibold text-slate-600">
                      MTF interest — day-by-day accrual, with the breakeven point it drags up
                    </div>
                    <p className="mb-1 text-xs text-slate-500">
                      Owner — "day wise breakeven point": table ladder, not a line chart
                      (decision 11 bars charts outside one narrow exception). Breakeven rises
                      day over day purely because more interest has accrued — entry value,
                      charges and qty stay fixed.
                    </p>
                    <div className="max-h-56 overflow-auto rounded border border-slate-200">
                      <table className="w-full text-xs">
                        <thead className="sticky top-0 bg-slate-50 text-slate-500">
                          <tr className="border-b border-slate-200">
                            <th className="px-2 py-1 text-right">day</th>
                            <th className="px-2 py-1 text-right">interest for day</th>
                            <th className="px-2 py-1 text-right">cumulative</th>
                            <th className="px-2 py-1 text-right">breakeven price</th>
                            <th className="px-2 py-1 text-left" />
                          </tr>
                        </thead>
                        <tbody>
                          {(pd.interest_ladder ?? []).map((r, i) => {
                            const isToday = i === (pd.interest_ladder ?? []).length - 1;
                            const crossed = pd.ltp >= r.breakeven_price;
                            return (
                              <tr
                                key={r.day}
                                className={`border-b border-slate-100 ${isToday ? "bg-sky-50" : ""}`}
                              >
                                <td className="px-2 py-0.5 text-right font-mono tabular-nums">{r.day}</td>
                                <td className="px-2 py-0.5 text-right font-mono tabular-nums text-amber-700">
                                  {num(r.interest_for_day, 2)}
                                </td>
                                <td className="px-2 py-0.5 text-right font-mono tabular-nums font-semibold text-amber-700">
                                  {num(r.cumulative_interest, 2)}
                                </td>
                                <td className="px-2 py-0.5 text-right font-mono tabular-nums font-semibold text-sky-700">
                                  {num(r.breakeven_price, 2)}
                                </td>
                                <td className="px-2 py-0.5 text-[10px] uppercase tracking-wide text-slate-500">
                                  {isToday && (
                                    <span className="mr-1 rounded bg-sky-200 px-1 text-sky-900">today</span>
                                  )}
                                  <span
                                    className={
                                      crossed
                                        ? "rounded bg-emerald-200 px-1 text-emerald-900"
                                        : "rounded bg-rose-200 px-1 text-rose-900"
                                    }
                                  >
                                    ltp {crossed ? "above" : "below"}
                                  </span>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {showPositionDetails && (pd.payoff_ladder ?? []).length > 0 && (
                  <div>
                    <div className="mb-1 text-xs font-semibold text-slate-600">
                      Pay off ladder — net payoff at a range of exit prices
                    </div>
                    <p className="mb-1 text-xs text-slate-500">
                      Table ladder, not a chart (the project bars charts outside one narrow
                      exception). Net payoff = gross P&amp;L − entry charges − MTF interest −
                      exit charges at that price.
                    </p>
                    <PayoffLadder rows={pd.payoff_ladder ?? []} />
                  </div>
                )}

                {showPositionDetails && (
                  <PositionBreakevenGrid key={positionDetail} pd={pd} segment={segment} />
                )}
              </>
            )}
          </div>
        )}
      </Panel>

      <ChargeRateModelPanel />

      <BreakevenCalculator />

      <Panel title="Closed positions — realised outcome after charges &amp; MTF interest">
        <p className="mb-2 text-xs text-slate-500">
          Owner — "add closed also": every symbol with synced trade history that Fyers' live
          Positions call no longer reports as open. <b>Realised P&amp;L</b> is exact (Fyers' own
          Realised P&amp;L Report); everything in <span className="text-amber-700">amber</span>{" "}
          is our own estimate (same per-order FIFO basis as the Order P/L ladder above);{" "}
          <b>net P&amp;L</b> is the actual bottom line after both. A{" "}
          <span className="rounded bg-amber-200 px-1 text-[10px] uppercase tracking-wide text-amber-900">
            sync pending
          </span>{" "}
          tag means our own reconstruction still shows a nonzero open quantity — either a
          closing trade that hasn't synced yet, or an option that expired/was exercised with no
          explicit closing trade at all — so that row's interest/charges are a lower bound, not
          final. Uses the same MTF rate and MTF funded % set above. Equity (
          <span className="font-mono">-EQ</span>) symbols only — options/futures are hidden here
          (display only, nothing deleted from the sync), matching the equity-only restriction set
          on the charges/P&amp;L panels above.
        </p>
        {closedPositions.isLoading && !cp && <Skeleton rows={4} />}
        {closedPositions.error && (
          <ProblemError error={closedPositions.error} onRetry={() => closedPositions.refetch()} />
        )}
        {cp && closedEquityItems.length === 0 && (
          <p className="text-sm text-slate-500">No closed equity positions yet.</p>
        )}
        {cp && closedEquityItems.length > 0 && (
          <>
            <div className="mb-2 grid gap-3 rounded border border-slate-200 bg-slate-50 p-2 sm:grid-cols-4">
              <div>
                <div className="text-xs text-slate-500">Total realised P&amp;L ({closedEquityItems.length} closed)</div>
                <div className="font-bold">{pnlCell(closedPositionTotals.realized)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total est. MTF interest</div>
                <div className="font-bold text-amber-700">{num(closedPositionTotals.interest, 2)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total est. charges</div>
                <div className="font-bold text-amber-700">{num(closedPositionTotals.charges, 2)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total net P&amp;L (after all costs)</div>
                <div className="font-bold">{pnlCell(closedPositionTotals.net)}</div>
              </div>
            </div>
            <DataTable cols={closedPositionCols} rows={closedEquityItems} rowKey={(r) => r.symbol} />
          </>
        )}

        {closedPositionDetail && (
          <div className="mt-3 rounded border border-slate-200 p-3">
            <div className="mb-2 flex items-center justify-between">
              <div className="text-sm font-semibold text-slate-800">
                Order P/L ladder — {closedPositionDetail}
              </div>
              <button
                type="button"
                className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-50"
                onClick={() => setClosedPositionDetail(null)}
              >
                close
              </button>
            </div>
            <p className="mb-2 text-xs text-slate-500">
              Owner — "WHEN CLICK EQUITY IT NEED TO ELABORATE LIKE OPEN POSITION": the same
              per-order breakdown the Open Positions panel's own click-through shows — <b>Buy/Sell
              charges</b> is this order's own real reallocated charges; <b>MTF interest</b> is
              accrued only for as long as each chunk of an order was actually outstanding;{" "}
              <b>P/L</b> comes from FIFO-matching this symbol's own order history. Since the
              position is fully closed, every row's open qty is 0 and unrealised is blank — this
              is purely the realised cost/outcome history, not a live breakeven calculator.
            </p>
            <ManualTradeEntryBox
              trades={closedManualTrades}
              onAdd={(leg) => addManualTrade(closedPositionDetail, leg)}
              onRemove={(i) => removeManualTrade(closedPositionDetail, i)}
            />
            {closedOrderPnlQuery.isLoading && !cop && <Skeleton rows={4} />}
            {closedOrderPnlQuery.error && (
              <ProblemError
                error={closedOrderPnlQuery.error}
                onRetry={() => closedOrderPnlQuery.refetch()}
              />
            )}
            {cop && (cop.items ?? []).length > 0 && <OrderPnlTable rows={cop.items ?? []} />}
            <ManualPairsList
              pairs={closedManualPairs}
              onRemove={(i) => removeManualPair(closedPositionDetail, i)}
              removedNote={removedPairsNote}
            />
            {cop && (cop.items ?? []).length > 0 && (
              <WhatIfPairing
                rows={cop.items ?? []}
                onApply={(pair) => addManualPair(closedPositionDetail, pair)}
              />
            )}
          </div>
        )}
      </Panel>

      {charges.isLoading && !c && <Skeleton rows={6} />}
      {charges.error && <ProblemError error={charges.error} onRetry={() => charges.refetch()} />}

      {nothingSynced && (
        <Panel title="Nothing synced yet">
          <p className="text-sm text-slate-600">
            No charges found for this range. From <code>backend/</code>, run{" "}
            <code>analytical-fyers login</code> once (daily — the token expires at 06:30 IST),
            then <code>analytical-fyers sync --start YYYY-MM-DD --end YYYY-MM-DD</code>.
          </p>
        </Panel>
      )}

      {c && !nothingSynced && (
        <>
          <div className="flex flex-wrap items-end gap-3 text-xs">
            <label className="flex flex-col gap-0.5 text-slate-500">
              from
              <input
                type="date"
                className="rounded border border-slate-300 px-1.5 py-1 text-slate-800"
                value={start}
                onChange={(e) => setStart(e.target.value)}
              />
            </label>
            <label className="flex flex-col gap-0.5 text-slate-500">
              to
              <input
                type="date"
                className="rounded border border-slate-300 px-1.5 py-1 text-slate-800"
                value={end}
                onChange={(e) => setEnd(e.target.value)}
              />
            </label>
            <label className="flex flex-col gap-0.5 text-slate-500">
              group by
              <select
                className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
                value={groupBy}
                onChange={(e) => setGroupBy(e.target.value as "day" | "month")}
              >
                <option value="day">day</option>
                <option value="month">month</option>
              </select>
            </label>
            <label className="flex flex-col gap-0.5 text-slate-500">
              segment
              {/* owner 2026-10-26 — "remove option data now ... only display
                  dont delelete will come later": FNO/"all" temporarily
                  removed from this selector (display-only; nothing synced
                  or deleted) — restore the two commented-out options below
                  whenever options display is wanted back. */}
              <select
                className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
                value={segment}
                onChange={(e) => setSegment(e.target.value as "all" | "equity" | "fno")}
              >
                {/* <option value="all">all</option> */}
                <option value="equity">equity</option>
                {/* <option value="fno">FNO</option> */}
              </select>
            </label>
          </div>

          <Panel title="Charges summary">
            <div className="grid gap-3 sm:grid-cols-4">
              <div>
                <div className="text-xs text-slate-500">Total charges</div>
                <div className="text-lg font-bold text-slate-800">{num(c.total_charges, 2)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Total turnover</div>
                <div className="text-lg font-bold text-slate-800">{num(c.total_turnover, 0)}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">
                  MTF interest{" "}
                  <span className="text-slate-400">
                    (real, posted — whole account, every symbol
                    {segment !== "all" && ", not segment-filtered"})
                  </span>
                </div>
                <div className="text-lg font-bold text-rose-700">
                  {m ? num(m.total_interest, 2) : <Skeleton rows={1} />}
                </div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Realised P&amp;L</div>
                <div className="text-lg font-bold">
                  {p ? pnlCell(p.total_realized_pnl) : <Skeleton rows={1} />}
                </div>
              </div>
            </div>
          </Panel>

          <Panel
            title={groupBy === "month" ? "Charges by month" : "Charges by day"}
            right={segment !== "all" && <Badge tone="muted">{segment}</Badge>}
          >
            <button
              type="button"
              className="mb-2 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
              onClick={() => setShowChargesByPeriod((v) => !v)}
            >
              {showChargesByPeriod ? "hide" : "show"} {groupBy === "month" ? "charges by month" : "charges by day"}
            </button>
            {showChargesByPeriod && (
              <DataTable cols={chargeCols} rows={c.items ?? []} rowKey={(r) => r.key} />
            )}
          </Panel>

          {s && (s.items ?? []).length > 0 && (
            <Panel
              title="Charges by symbol"
              right={<span className="text-xs text-amber-600">estimated — not Fyers' own exact figure</span>}
            >
              <p className="mb-2 text-xs text-slate-500">
                Fyers' own Charges Report has no per-symbol field (it's day-level only). Each
                day's total is allocated across that day's trades in proportion to each symbol's
                share of that day's traded value.
              </p>
              <button
                type="button"
                className="mb-2 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
                onClick={() => setShowChargesBySymbol((v) => !v)}
              >
                {showChargesBySymbol ? "hide" : "show"} charges by symbol
              </button>
              {showChargesBySymbol && (
                <DataTable cols={symbolCols} rows={s.items ?? []} rowKey={(r) => r.symbol} />
              )}
            </Panel>
          )}

          {detailSymbol && (
            <Panel
              title={`Buy / sell orders — ${detailSymbol}`}
              right={
                <button
                  type="button"
                  className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-600 hover:bg-slate-50"
                  onClick={() => setDetailSymbol(null)}
                >
                  close
                </button>
              }
            >
              <p className="mb-2 text-xs text-slate-500">
                Owner — "click equity need detail break up buy sell order": every buy order and
                every sell order for this symbol in the selected date range, split into two
                tables. Raw trade log, not Fyers' own FIFO lot-matching.
              </p>
              {symbolDetail.isLoading && !sd && <Skeleton rows={4} />}
              {symbolDetail.error && (
                <ProblemError error={symbolDetail.error} onRetry={() => symbolDetail.refetch()} />
              )}
              {sd && (sd.items ?? []).length === 0 && (
                <p className="text-sm text-slate-500">No trades for this symbol in this range.</p>
              )}
              {sd && (sd.items ?? []).length > 0 && (
                <div className="grid gap-4 md:grid-cols-2">
                  <div>
                    <div className="mb-1 flex items-center justify-between">
                      <Badge tone="ok">BUY orders</Badge>
                      <span className="text-xs text-slate-500">
                        {buyOrders.length} orders · qty {num(sumQty(buyOrders), 0)} · value{" "}
                        {num(sumValue(buyOrders), 2)}
                      </span>
                    </div>
                    {buyOrders.length === 0 ? (
                      <p className="text-sm text-slate-500">No buy orders.</p>
                    ) : (
                      <DataTable cols={orderCols} rows={buyOrders} rowKey={orderKey} />
                    )}
                  </div>
                  <div>
                    <div className="mb-1 flex items-center justify-between">
                      <Badge tone="bad">SELL orders</Badge>
                      <span className="text-xs text-slate-500">
                        {sellOrders.length} orders · qty {num(sumQty(sellOrders), 0)} · value{" "}
                        {num(sumValue(sellOrders), 2)}
                      </span>
                    </div>
                    {sellOrders.length === 0 ? (
                      <p className="text-sm text-slate-500">No sell orders.</p>
                    ) : (
                      <DataTable cols={orderCols} rows={sellOrders} rowKey={orderKey} />
                    )}
                  </div>
                </div>
              )}
            </Panel>
          )}

          {m && (m.entries ?? []).length > 0 && (
            <Panel
              title="MTF interest entries"
              right={<span className="text-xs text-slate-500">from the Ledger Report, MTF rows only</span>}
            >
              <button
                type="button"
                className="mb-2 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
                onClick={() => setShowMtfEntries((v) => !v)}
              >
                {showMtfEntries ? "hide" : "show"} MTF interest entries
              </button>
              {showMtfEntries && (
                <DataTable
                  cols={mtfCols}
                  rows={m.entries ?? []}
                  rowKey={(r) => `${r.entry_date}-${r.running_balance}`}
                />
              )}
            </Panel>
          )}

          <Panel
            title="MTF funding &amp; interest — real ledger"
            right={<span className="text-xs text-slate-500">account-wide, not per-symbol</span>}
          >
            <p className="mb-2 text-xs text-slate-500">
              Owner, pasting a real day-by-day table, then Fyers' own published MTF interest
              slab-rate article: built from Fyers' own already-posted "MTF funding amount for
              ..." / "MTF funding amount reversed" ledger rows — the real, already-happened
              funding events, not a FIFO-per-order estimate (see the Order P/L ladder above for
              that). Fyers' ledger carries no symbol field, so this covers the{" "}
              <b>whole account</b>, every MTF position combined.{" "}
              <b>Cumulative funding (ledger)</b> is the real running balance; since interest is
              charged on the amount actually <i>borrowed</i>, not the full ledger-funded amount,{" "}
              <span className="text-sky-700">borrowed amount</span> scales that down by the "MTF
              funded %" set above (owner-confirmed ~72.5%, averaging two real examples — not
              100%, not the original 70% guess). <span className="text-slate-600">Slab
              rate</span> is Fyers' own real published tier for that day's borrowed amount
              (no flat rate input any more) — <b>daily</b>/<b>cumulative interest</b> apply that
              real rate to that real-grounded basis. Still not an exact match to Fyers' own
              posted interest even with both real inputs applied — a residual gap remains,
              most likely a settlement-timing effect, disclosed rather than hidden.
              {mf && (
                <>
                  {" "}
                  Fyers' own already-posted interest for this range:{" "}
                  <b>{num(mf.real_posted_interest_total, 2)}</b> (see "MTF interest entries"
                  above).
                </>
              )}
            </p>
            <button
              type="button"
              className="mb-2 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
              onClick={() => setShowMtfFunding((v) => !v)}
            >
              {showMtfFunding ? "hide" : "show"} MTF funding &amp; interest ledger
            </button>
            {showMtfFunding && mtfFunding.isLoading && !mf && <Skeleton rows={4} />}
            {showMtfFunding && mtfFunding.error && (
              <ProblemError error={mtfFunding.error} onRetry={() => mtfFunding.refetch()} />
            )}
            {showMtfFunding && mf && (mf.items ?? []).length > 0 && (
              <DataTable cols={mtfFundingCols} rows={mf.items ?? []} rowKey={(r) => r.entry_date} />
            )}
          </Panel>

          <Panel
            title={pnlGroupBy === "symbol" ? "Realised P&L — by stock" : "Realised P&L — by day"}
            right={
              <div className="flex items-center gap-2">
                {segment !== "all" && <Badge tone="muted">{segment}</Badge>}
                <select
                  className="rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs text-slate-800"
                  value={pnlGroupBy}
                  onChange={(e) => setPnlGroupBy(e.target.value as "day" | "symbol")}
                >
                  <option value="day">day wise</option>
                  <option value="symbol">stock wise</option>
                </select>
              </div>
            }
          >
            <p className="mb-2 text-xs text-slate-500">
              Fyers' own already-computed realised P&amp;L for fully-closed positions only — not
              re-derived from raw trades. An open (not yet closed) position carries no realised
              P&amp;L here.
            </p>
            <button
              type="button"
              className="mb-2 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
              onClick={() => setShowPnl((v) => !v)}
            >
              {showPnl ? "hide" : "show"} realised P&amp;L
            </button>
            {showPnl && (
              <>
                {pnl.isLoading && !p && <Skeleton rows={4} />}
                {pnl.error && <ProblemError error={pnl.error} onRetry={() => pnl.refetch()} />}
                {p && (p.items ?? []).length === 0 && (
                  <p className="text-sm text-slate-500">No closed positions in this range.</p>
                )}
                {p && (p.items ?? []).length > 0 && (
                  <DataTable cols={pnlCols} rows={p.items ?? []} rowKey={(r) => r.key} />
                )}
              </>
            )}
          </Panel>

          <Panel
            title="Trade log — every buy &amp; sell, in order"
            right={
              <div className="flex items-center gap-2">
                {segment !== "all" && <Badge tone="muted">{segment}</Badge>}
                <input
                  type="text"
                  placeholder="filter symbol, e.g. NSE:TATASTEEL-EQ"
                  className="w-56 rounded border border-slate-300 px-1.5 py-0.5 text-xs text-slate-800"
                  value={tradeSymbol}
                  onChange={(e) => setTradeSymbol(e.target.value)}
                />
              </div>
            }
          >
            <p className="mb-2 text-xs text-slate-500">
              Owner — "I WANT EACH BUY NEED TO SHOW SELL ALSO NEED TO SHOW WHEN DRAG DOP ITS
              MATCH WITH THAT": every trade in chronological order, so a buy and its later
              sell(s) for the same symbol can be read side by side. This is the raw log, not
              Fyers' own FIFO lot-matching (they don't expose that detail per trade) — filter by
              symbol above to follow one position's own buys and sells.
            </p>
            <button
              type="button"
              className="mb-2 rounded border border-slate-300 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
              onClick={() => setShowTradeLog((v) => !v)}
            >
              {showTradeLog ? "hide" : "show"} trade log
            </button>
            {showTradeLog && (
              <>
                {tradeLog.isLoading && !tl && <Skeleton rows={4} />}
                {tradeLog.error && (
                  <ProblemError error={tradeLog.error} onRetry={() => tradeLog.refetch()} />
                )}
                {tl && (tl.items ?? []).length === 0 && (
                  <p className="text-sm text-slate-500">No trades in this range.</p>
                )}
                {tl && (tl.items ?? []).length > 0 && (
                  <DataTable
                    cols={tradeLogCols}
                    rows={tl.items ?? []}
                    rowKey={(r) => `${r.traded_at}-${r.symbol}-${r.side}-${r.qty}-${r.price}`}
                  />
                )}
              </>
            )}
          </Panel>

          <p className="max-w-4xl text-xs text-slate-500">
            Charges come from Fyers' own Charges Report (brokerage / exchange transaction
            charges / GST / STT / stamp duty / SEBI turnover charge / IPFT). MTF interest is read
            from the Ledger Report's MTF-flagged rows. Realised P&amp;L is Fyers' own Realised
            P&amp;L Report figure. Reporting only — no order placement, no trading signal of any
            kind.
          </p>
        </>
      )}
    </div>
  );
}
