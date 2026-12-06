/** Strategy builder — a hand-built position's payoff with booked legs and flat
 * per-trade charges (docs/05 §11.7, docs/07 §4.13, docs/08).
 *
 * Owner-authorised 2026-09-21, an extension of the bounded BUY/SELL exception to
 * decision 15 (like StrategyBook). Each row is one ledger entry: an opening trade,
 * plus a closing ("booked") trade once an exit price is set. Adjusting = book the
 * old leg, open a new one; re-opening a strike you booked is a new trade and a new
 * charge. Table only (decision 11) — the payoff is a ladder with CSS bars.
 *
 * The working legs auto-save to this browser's localStorage; named strategies live in the
 * SavedStrategies panel (also browser-only, with export / import). The API is stateless.
 * Illustrative analytical output — not advice, not an order. */
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useInstrument, useOptionChain, useStrategyPayoff } from "@/api/queries";
import { Badge, Panel, ProblemError, Skeleton, StatGrid } from "@/components/primitives";
import type { BuilderLegIn, PayoffLadderRow, PayoffRequest } from "@/api/generated/schema";
import { DASH, int, num } from "@/lib/format";
import { newId, SavedStrategies, type Row, type Snapshot } from "./SavedStrategies";
import { SwapCompare } from "./SwapCompare";
import { PaperLegs } from "./PaperLegs";

/** The auto-saved working draft: the snapshot plus which saved strategy it came from. */
interface Saved extends Snapshot {
  activeId?: string | null;
}

const storeKey = (id: number) => `strategy-builder:v1:${id}`;

function load(id: number): Saved {
  try {
    const raw = localStorage.getItem(storeKey(id));
    if (raw) {
      const s = JSON.parse(raw) as Saved;
      if (Array.isArray(s.rows)) return { ...s, charge: Number.isFinite(s.charge) ? s.charge : 50 };
    }
  } catch {
    /* private window / blocked storage — start empty */
  }
  return { rows: [], charge: 50 };
}

/** ₹ with an explicit sign, whole rupees. */
const rs = (v: number | null | undefined, signed = true) => {
  if (v == null) return DASH;
  const r = Math.round(v);
  return `${signed && r > 0 ? "+" : r < 0 ? "−" : ""}₹${int(Math.abs(r))}`;
};
const tone = (v: number | null | undefined) =>
  v == null || Math.round(v) === 0 ? "text-slate-600" : v > 0 ? "text-emerald-600" : "text-rose-600";

const inputCls =
  "rounded border border-slate-300 bg-white px-1.5 py-0.5 text-right font-mono text-xs tabular-nums";

function PayoffBar({ pnl, maxAbs }: { pnl: number; maxAbs: number }) {
  const w = `${Math.min(50, (Math.abs(pnl) / maxAbs) * 50)}%`;
  return (
    <div className="relative h-3 w-56">
      <div className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
      {pnl >= 0 ? (
        <div className="absolute inset-y-0 left-1/2 bg-emerald-400" style={{ width: w }} />
      ) : (
        <div className="absolute inset-y-0 right-1/2 bg-rose-400" style={{ width: w }} />
      )}
    </div>
  );
}

function Ladder({ rows }: { rows: PayoffLadderRow[] }) {
  const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.pnl)));
  // highest spot first — the same top-down convention as the option-chain ladder
  const ordered = [...rows].reverse();
  return (
    <div className="max-h-[32rem] overflow-auto">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-white text-slate-400">
          <tr className="border-b border-slate-200">
            <th className="px-2 py-1 text-right">NIFTY at expiry</th>
            <th className="px-2 py-1 text-right">vs spot</th>
            <th className="px-2 py-1 text-right">net P&amp;L</th>
            <th className="px-2 py-1 text-center">loss ◂ ▸ profit</th>
            <th className="px-2 py-1 text-left" />
          </tr>
        </thead>
        <tbody>
          {ordered.map((r) => {
            const isSpot = r.tags.includes("spot");
            const isBe = r.tags.includes("breakeven");
            const bg = isSpot ? "bg-amber-50" : isBe ? "bg-sky-50" : "";
            return (
              <tr key={r.spot} className={`border-b border-slate-100 ${bg}`}>
                <td
                  className={`px-2 py-0.5 text-right font-mono tabular-nums ${
                    r.tags.includes("strike") ? "font-semibold text-slate-800" : "text-slate-600"
                  }`}
                >
                  {num(r.spot, isBe ? 2 : 0)}
                </td>
                <td className="px-2 py-0.5 text-right font-mono tabular-nums text-slate-400">
                  {r.pct_from_spot == null
                    ? DASH
                    : `${r.pct_from_spot > 0 ? "+" : ""}${num(r.pct_from_spot, 2)}%`}
                </td>
                <td className={`px-2 py-0.5 text-right font-mono tabular-nums ${tone(r.pnl)}`}>
                  {rs(r.pnl)}
                </td>
                <td className="px-2 py-0.5">
                  <PayoffBar pnl={r.pnl} maxAbs={maxAbs} />
                </td>
                <td className="px-2 py-0.5 text-[10px] uppercase tracking-wide text-slate-500">
                  {isSpot && <span className="mr-1 rounded bg-amber-200 px-1 text-amber-900">spot</span>}
                  {isBe && <span className="mr-1 rounded bg-sky-200 px-1 text-sky-900">breakeven</span>}
                  {r.tags.includes("strike") && <span className="rounded bg-slate-200 px-1">strike</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Builder({ uid }: { uid: number }) {
  const inst = useInstrument(uid);
  const saved = useMemo(() => load(uid), [uid]);
  const [rows, setRows] = useState<Row[]>(saved.rows);
  const [expiry, setExpiry] = useState<string | undefined>(saved.expiry);
  const [charge, setCharge] = useState<number>(saved.charge);
  const [lotText, setLotText] = useState<string>(saved.lot ? String(saved.lot) : "");
  const [activeId, setActiveId] = useState<string | null>(saved.activeId ?? null);
  const lotN = lotText.trim() !== "" && Number(lotText) > 0 ? Math.round(Number(lotText)) : undefined;

  useEffect(() => {
    try {
      localStorage.setItem(
        storeKey(uid),
        JSON.stringify({ rows, expiry, charge, lot: lotN, activeId } satisfies Saved),
      );
    } catch {
      /* storage unavailable — the builder still works, it just won't remember */
    }
  }, [uid, rows, expiry, charge, lotN, activeId]);

  const current: Snapshot = { rows, expiry, charge, lot: lotN };
  const loadSnapshot = (snap: Snapshot, id: string | null) => {
    setRows(snap.rows);
    setExpiry(snap.expiry);
    setCharge(snap.charge);
    setLotText(snap.lot ? String(snap.lot) : "");
    setBooking(null);
    setActiveId(id);
  };

  const chainQ = useOptionChain(uid, expiry);
  const ch = chainQ.data;
  const ltpMap = useMemo(() => {
    const m = new Map<string, number | null>();
    for (const r of ch?.rows ?? []) {
      m.set(`${r.strike}|CE`, r.call?.ltp ?? null);
      m.set(`${r.strike}|PE`, r.put?.ltp ?? null);
    }
    return m;
  }, [ch]);
  const ltpOf = (strike: number, t: "CE" | "PE") => ltpMap.get(`${strike}|${t}`) ?? null;

  // add-leg form
  const [side, setSide] = useState<"BUY" | "SELL">("SELL");
  const [otype, setOtype] = useState<"CE" | "PE">("CE");
  const [strikePick, setStrikePick] = useState<number | null>(null);
  const [lots, setLots] = useState(1);
  const [entryText, setEntryText] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);
  const strike = strikePick ?? ch?.atm_strike ?? ch?.rows[0]?.strike ?? null;
  const liveLtp = strike == null ? null : ltpOf(strike, otype);

  const [booking, setBooking] = useState<{ cid: string; text: string; lots: number } | null>(null);

  const addRow = (leg: Omit<BuilderLegIn, "entry_price"> & { entry_price: number }) =>
    setRows((rs0) => [...rs0, { ...leg, cid: newId() }]);

  const onAdd = () => {
    if (strike == null) return;
    const typed = entryText.trim() === "" ? null : Number(entryText);
    const entry = typed ?? liveLtp;
    if (entry == null || !Number.isFinite(entry) || entry < 0) {
      setFormErr(`No live LTP for ${int(strike)} ${otype} — type the entry price.`);
      return;
    }
    setFormErr(null);
    addRow({ option_type: otype, strike, side, lots, entry_price: entry });
    setEntryText("");
  };

  const patch = (cid: string, p: Partial<Row>) =>
    setRows((r) => r.map((x) => (x.cid === cid ? { ...x, ...p } : x)));
  const remove = (cid: string) => setRows((r) => r.filter((x) => x.cid !== cid));

  /** Record the closing trade for `booking`. Exiting fewer lots than the row holds splits
   * it: the exited lots become a booked row, the rest stays open at the same entry and —
   * being part of the same opening order — carries no second opening charge. */
  const confirmBook = (r: Row) => {
    if (!booking || booking.text.trim() === "") return;
    const v = Number(booking.text);
    if (!Number.isFinite(v) || v < 0) return;
    const n = Math.min(r.lots, Math.max(1, Math.round(booking.lots || r.lots)));
    if (n >= r.lots) {
      patch(r.cid, { exit_price: v });
    } else {
      setRows((all) =>
        all.flatMap((x) =>
          x.cid !== r.cid
            ? [x]
            : [
                { ...x, lots: n, exit_price: v },
                { ...x, cid: newId(), lots: x.lots - n, exit_price: null, opening_charge: false },
              ],
        ),
      );
    }
    setBooking(null);
  };

  const req: PayoffRequest | null = rows.length
    ? {
        expiry: expiry ?? null,
        charge_per_trade: charge,
        lot_size: lotN ?? null,
        legs: rows.map((r) => ({
          option_type: r.option_type,
          strike: r.strike,
          side: r.side,
          lots: r.lots,
          entry_price: r.entry_price,
          exit_price: r.exit_price,
          opening_charge: r.opening_charge ?? true,
        })),
      }
    : null;
  const q = useStrategyPayoff(uid, req);
  const p = q.data;

  const strikes = ch?.rows.map((r) => r.strike) ?? [];
  const symbol = inst.data?.symbol ?? p?.underlying_symbol ?? "";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">Strategy builder{symbol ? ` — ${symbol}` : ""}</h2>
        <Badge tone="bad">not advice · not an order</Badge>
        <Link className="text-sm text-blue-700 underline" to={`/instruments/${uid}/option-chain`}>
          option chain
        </Link>
        <Link className="text-sm text-blue-700 underline" to={`/instruments/${uid}`}>
          instrument
        </Link>
      </div>

      <SavedStrategies
        uid={uid}
        symbol={inst.data?.symbol ?? ""}
        current={current}
        activeId={activeId}
        onActiveId={setActiveId}
        onLoad={loadSnapshot}
      />

      <Panel title="Legs">
        <div className="mb-3 flex flex-wrap items-end gap-x-4 gap-y-2 text-xs">
          <label className="flex flex-col gap-0.5 text-slate-500">
            expiry (open legs)
            <select
              className="rounded border border-slate-300 bg-white px-1.5 py-0.5 text-slate-800"
              value={expiry ?? ch?.expiry ?? ""}
              onChange={(e) => setExpiry(e.target.value)}
            >
              {(ch?.expiries ?? []).map((e) => (
                <option key={e} value={e}>
                  {e}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-0.5 text-slate-500">
            charge per trade ₹
            <input
              type="number"
              min={0}
              className={`${inputCls} w-20`}
              value={charge}
              onChange={(e) => setCharge(Math.max(0, Number(e.target.value) || 0))}
            />
          </label>
          <label className="flex flex-col gap-0.5 text-slate-500">
            lot size
            <input
              type="number"
              min={1}
              placeholder={p ? String(p.lot_size) : "auto"}
              className={`${inputCls} w-20`}
              value={lotText}
              onChange={(e) => setLotText(e.target.value)}
            />
          </label>
          <span className="pb-1 text-slate-400">
            {ch ? `spot ${num(ch.spot, 2)} · ATM ${ch.atm_strike ?? DASH} · ${ch.days_to_expiry}d` : ""}
          </span>
        </div>

        <div className="mb-3 flex flex-wrap items-end gap-2 rounded border border-slate-200 bg-slate-50 p-2 text-xs">
          <div className="flex overflow-hidden rounded border border-slate-300">
            {(["BUY", "SELL"] as const).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setSide(s)}
                className={`px-2 py-1 font-semibold ${
                  side === s
                    ? s === "BUY"
                      ? "bg-emerald-600 text-white"
                      : "bg-rose-600 text-white"
                    : "bg-white text-slate-600 hover:bg-slate-100"
                }`}
              >
                {s}
              </button>
            ))}
          </div>
          <div className="flex overflow-hidden rounded border border-slate-300">
            {(["CE", "PE"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setOtype(t)}
                className={`px-2 py-1 font-semibold ${
                  otype === t ? "bg-slate-700 text-white" : "bg-white text-slate-600 hover:bg-slate-100"
                }`}
              >
                {t}
              </button>
            ))}
          </div>
          <label className="flex flex-col gap-0.5 text-slate-500">
            strike
            <select
              className="rounded border border-slate-300 bg-white px-1.5 py-1 font-mono text-slate-800"
              value={strike ?? ""}
              onChange={(e) => setStrikePick(Number(e.target.value))}
            >
              {strikes.map((k) => (
                <option key={k} value={k}>
                  {int(k)}
                  {k === ch?.atm_strike ? " (ATM)" : ""}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-0.5 text-slate-500">
            lots
            <input
              type="number"
              min={1}
              className={`${inputCls} w-14`}
              value={lots}
              onChange={(e) => setLots(Math.max(1, Math.round(Number(e.target.value) || 1)))}
            />
          </label>
          <label className="flex flex-col gap-0.5 text-slate-500">
            entry price
            <input
              type="number"
              min={0}
              step="0.05"
              placeholder={liveLtp == null ? "LTP n/a" : `LTP ${num(liveLtp, 2)}`}
              className={`${inputCls} w-24`}
              value={entryText}
              onChange={(e) => setEntryText(e.target.value)}
            />
          </label>
          <button
            type="button"
            onClick={onAdd}
            disabled={strike == null}
            className="rounded bg-blue-700 px-3 py-1 font-semibold text-white hover:bg-blue-800 disabled:opacity-40"
          >
            + add leg
          </button>
          {rows.length > 0 && (
            <button
              type="button"
              onClick={() => {
                if (window.confirm("Remove every leg from this builder?")) setRows([]);
              }}
              className="ml-auto rounded border border-slate-300 px-2 py-1 text-slate-500 hover:bg-white"
            >
              clear all
            </button>
          )}
          {formErr && <span className="basis-full text-rose-600">{formErr}</span>}
          <span className="basis-full text-[11px] text-slate-400">
            Leave the entry price empty to open at the live LTP (it is frozen into the row when you add
            it). Legs are saved in this browser only.
          </span>
        </div>

        {rows.length === 0 ? (
          <p className="text-sm text-slate-400">
            {DASH} no legs yet — add one above. Book a leg (exit price) to lock in its P&amp;L, then open
            the adjustment as a new leg; every trade carries the flat charge.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-slate-400">
                <tr className="border-b border-slate-200">
                  {["#", "status", "side", "type", "strike", "lots", "entry", "LTP now", "exit", "P&L ₹", "charges", ""].map(
                    (h, i) => (
                      <th key={`${h}-${i}`} className={`px-2 py-1 ${i > 3 && i < 11 ? "text-right" : "text-left"}`}>
                        {h}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const pl = p?.legs[i];
                  const booked = r.exit_price != null;
                  const pnl = booked ? pl?.realized_pnl : pl?.unrealized_pnl;
                  const ltpNow = booked ? null : (pl?.ltp_now ?? ltpOf(r.strike, r.option_type));
                  const isBooking = booking?.cid === r.cid;
                  return (
                    <tr key={r.cid} className={`border-b border-slate-100 ${booked ? "bg-slate-50 text-slate-500" : ""}`}>
                      <td className="px-2 py-1 text-slate-400">{i + 1}</td>
                      <td className="px-2 py-1">
                        <span
                          className={`rounded px-1 py-0.5 text-[10px] font-semibold ${
                            booked ? "bg-slate-200 text-slate-600" : "bg-blue-100 text-blue-800"
                          }`}
                        >
                          {booked ? "BOOKED" : "OPEN"}
                        </span>
                      </td>
                      <td className={`px-2 py-1 font-semibold ${r.side === "BUY" ? "text-emerald-600" : "text-rose-600"}`}>
                        {r.side}
                      </td>
                      <td className="px-2 py-1">{r.option_type}</td>
                      <td className="px-2 py-1 text-right font-mono tabular-nums">{int(r.strike)}</td>
                      <td className="px-2 py-1 text-right font-mono tabular-nums">
                        {r.lots}
                        {pl && <span className="ml-1 text-[10px] text-slate-400">×{pl.qty / r.lots}</span>}
                      </td>
                      <td className="px-2 py-1 text-right">
                        <input
                          type="number"
                          min={0}
                          step="0.05"
                          className={`${inputCls} w-20`}
                          value={r.entry_price ?? ""}
                          onChange={(e) =>
                            patch(r.cid, { entry_price: e.target.value === "" ? 0 : Number(e.target.value) })
                          }
                        />
                      </td>
                      <td className="px-2 py-1 text-right font-mono tabular-nums">
                        {ltpNow == null ? DASH : num(ltpNow, 2)}
                      </td>
                      <td className="px-2 py-1 text-right">
                        {booked ? (
                          <input
                            type="number"
                            min={0}
                            step="0.05"
                            className={`${inputCls} w-20`}
                            value={r.exit_price ?? ""}
                            onChange={(e) =>
                              patch(r.cid, {
                                exit_price: e.target.value === "" ? r.exit_price : Number(e.target.value),
                              })
                            }
                          />
                        ) : isBooking ? (
                          <>
                          <input
                            autoFocus
                            type="number"
                            min={0}
                            step="0.05"
                            className={`${inputCls} w-20 border-blue-400`}
                            value={booking?.text ?? ""}
                            onChange={(e) =>
                              setBooking({ cid: r.cid, text: e.target.value, lots: booking?.lots ?? r.lots })
                            }
                            onKeyDown={(e) => {
                              if (e.key === "Enter") confirmBook(r);
                              if (e.key === "Escape") setBooking(null);
                            }}
                          />
                          {r.lots > 1 && (
                            <label className="mt-1 flex items-center justify-end gap-1 text-[10px] text-slate-500">
                              lots to exit
                              <input
                                type="number"
                                min={1}
                                max={r.lots}
                                className={`${inputCls} w-12 border-blue-400`}
                                value={booking?.lots ?? r.lots}
                                onChange={(e) =>
                                  setBooking({
                                    cid: r.cid,
                                    text: booking?.text ?? "",
                                    lots: Number(e.target.value),
                                  })
                                }
                                onKeyDown={(e) => {
                                  if (e.key === "Enter") confirmBook(r);
                                  if (e.key === "Escape") setBooking(null);
                                }}
                              />
                              / {r.lots}
                            </label>
                          )}
                          </>
                        ) : (
                          DASH
                        )}
                      </td>
                      <td className={`px-2 py-1 text-right font-mono tabular-nums ${tone(pnl)}`}>
                        {rs(pnl)}
                        <span className="ml-1 text-[10px] font-normal text-slate-400">
                          {booked ? "realized" : "live"}
                        </span>
                      </td>
                      <td className="px-2 py-1 text-right font-mono tabular-nums text-slate-500">
                        {rs(pl?.charges ?? charge * (booked ? 2 : 1), false)}
                      </td>
                      <td className="whitespace-nowrap px-2 py-1 text-right">
                        {booked ? (
                          <>
                            <button
                              type="button"
                              title="open the same strike again — a new opening trade, a new charge"
                              className="mr-2 text-blue-700 underline"
                              onClick={() =>
                                addRow({
                                  option_type: r.option_type,
                                  strike: r.strike,
                                  side: r.side,
                                  lots: r.lots,
                                  entry_price: ltpOf(r.strike, r.option_type) ?? r.entry_price ?? 0,
                                })
                              }
                            >
                              re-open
                            </button>
                            <button
                              type="button"
                              className="mr-2 text-slate-500 underline"
                              onClick={() => patch(r.cid, { exit_price: null })}
                            >
                              undo book
                            </button>
                          </>
                        ) : isBooking ? (
                          <>
                            <button
                              type="button"
                              className="mr-2 font-semibold text-emerald-700 underline"
                              onClick={() => confirmBook(r)}
                            >
                              confirm
                            </button>
                            <button type="button" className="mr-2 text-slate-500 underline" onClick={() => setBooking(null)}>
                              cancel
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            title="close this leg (or some of its lots) — records a closing trade at the exit price"
                            className="mr-2 text-blue-700 underline"
                            onClick={() =>
                              setBooking({
                                cid: r.cid,
                                text: ltpNow == null ? "" : String(ltpNow),
                                lots: r.lots,
                              })
                            }
                          >
                            book
                          </button>
                        )}
                        <button type="button" className="text-slate-400 hover:text-rose-600" onClick={() => remove(r.cid)} aria-label="remove leg">
                          ✕
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {rows.length > 0 && (
        <SwapCompare
          uid={uid}
          rows={rows}
          ch={ch}
          expiry={expiry}
          charge={charge}
          lotN={lotN}
          current={p}
          strikes={strikes}
          ltpOf={ltpOf}
          onApply={setRows}
        />
      )}

      <PaperLegs
        rows={rows}
        underlying={inst.data?.symbol}
        expiry={expiry ?? ch?.expiry ?? undefined}
        lotSize={lotN ?? p?.lot_size ?? undefined}
        ltpOf={ltpOf}
      />

      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}
      {q.isLoading && rows.length > 0 && !p && <Skeleton rows={6} />}

      {p && (
        <>
          <div className="rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-800">
            {p.disclaimer}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Position P&L">
              <StatGrid
                rows={[
                  [
                    "Net P&L now",
                    <span key="n" className={tone(p.net_now)}>
                      {rs(p.net_now)} <span className="text-[11px] text-slate-400">realized + live, after charges</span>
                    </span>,
                  ],
                  [
                    "If closed now",
                    <span key="c" className={tone(p.net_if_closed_now)}>
                      {rs(p.net_if_closed_now)}{" "}
                      <span className="text-[11px] text-slate-400">
                        incl. {rs(p.exit_charges_if_closed_now, false)} to close {p.open_legs} open leg
                        {p.open_legs === 1 ? "" : "s"}
                      </span>
                    </span>,
                  ],
                  ["Realized (booked)", <span key="r" className={tone(p.realized_pnl)}>{rs(p.realized_pnl)}</span>],
                  ["Unrealized (open, at LTP)", <span key="u" className={tone(p.unrealized_pnl)}>{rs(p.unrealized_pnl)}</span>],
                  [
                    "Charges paid",
                    <span key="ch">
                      {rs(p.charges_paid, false)}{" "}
                      <span className="text-[11px] text-slate-400">
                        {p.open_trades} opening + {p.close_trades} closing × {rs(p.charge_per_trade, false)}
                      </span>
                    </span>,
                  ],
                  [
                    "Premium, open legs",
                    <span key="pr">
                      {rs(Math.abs(p.net_premium_open), false)}{" "}
                      <span className="text-[11px] text-slate-400">
                        {p.net_premium_open > 0 ? "credit" : p.net_premium_open < 0 ? "debit" : ""}
                      </span>
                    </span>,
                  ],
                ]}
              />
            </Panel>

            <Panel title={`At expiry ${p.expiry} (${p.days_to_expiry}d)`}>
              <StatGrid
                rows={[
                  [
                    "Max profit",
                    <span key="mp" className="text-emerald-600">
                      {p.unbounded_profit ? "unbounded" : rs(p.max_profit)}
                    </span>,
                  ],
                  [
                    "Max loss",
                    <span key="ml" className="text-rose-600">
                      {p.unbounded_loss ? "unbounded" : rs(p.max_loss)}
                    </span>,
                  ],
                  [
                    "Breakevens",
                    p.breakevens.length ? p.breakevens.map((b) => num(b, 0)).join(" · ") : DASH,
                  ],
                  [
                    "Probability of profit",
                    p.pop == null ? DASH : `${num(p.pop * 100, 0)}% (lognormal, ATM IV ${num((p.atm_iv ?? 0) * 100, 1)}%)`,
                  ],
                  ["Spot", num(p.spot, 2)],
                  ["Lot size", `${p.lot_size}`],
                ]}
              />
              {p.caveats.length > 0 && (
                <ul className="mt-2 list-disc pl-4 text-[11px] text-amber-700">
                  {p.caveats.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>

          {p.ladder.length > 0 ? (
            <Panel title="Payoff at expiry — net of every charge paid">
              <Ladder rows={p.ladder} />
            </Panel>
          ) : (
            <Panel title="Payoff at expiry">
              <p className="text-sm text-slate-500">
                Every leg is booked — the position is flat, so the P&amp;L is fixed at{" "}
                <b className={tone(p.net_now)}>{rs(p.net_now)}</b> (after {rs(p.charges_paid, false)} of
                charges) whatever the market does.
              </p>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}

export function StrategyBuilder() {
  const { id } = useParams();
  const uid = Number(id);
  if (!Number.isFinite(uid)) return null;
  return <Builder key={uid} uid={uid} />;
}
