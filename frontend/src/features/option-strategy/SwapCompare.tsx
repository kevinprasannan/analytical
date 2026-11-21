/** Compare a swap — "what if I replace this leg with a different strike" (docs/05 §11.7,
 * docs/07 §4.13, docs/08; owner request 2026-09-22).
 *
 * Not advice: the owner picks the leg and the candidate replacement strike; this only runs the
 * *same* deterministic payoff engine twice — once on the position as it stands, once with that one
 * leg booked out and the candidate opened in its place — and shows the two side by side. No leg is
 * ever picked by the app. A swap is exactly "book the old leg, open the new one" (the same two
 * actions the Legs table already offers individually); this panel is a preview of doing both at
 * once, with an explicit "apply" step before it touches the real position. Two live payoff reads
 * (current, already fetched by the parent; candidate, fetched here) — no new backend endpoint. */
import { useState, type ReactNode } from "react";
import { useStrategyPayoff } from "@/api/queries";
import { Panel } from "@/components/primitives";
import type { OptionChainResponse, PayoffRequest, PayoffResponse } from "@/api/generated/schema";
import { DASH, int, num } from "@/lib/format";
import { newId, type Row } from "./SavedStrategies";

const rs = (v: number | null | undefined, signed = true) => {
  if (v == null) return DASH;
  const r = Math.round(v);
  return `${signed && r > 0 ? "+" : r < 0 ? "−" : ""}₹${int(Math.abs(r))}`;
};
const tone = (v: number | null | undefined) =>
  v == null || Math.round(v) === 0 ? "text-slate-600" : v > 0 ? "text-emerald-600" : "text-rose-600";

const inputCls =
  "rounded border border-slate-300 bg-white px-1.5 py-0.5 text-right font-mono text-xs tabular-nums";

const legLabel = (r: Row) => `${r.side} ${r.option_type} ${int(r.strike)} · ${r.lots} lot${r.lots === 1 ? "" : "s"}`;

/** Points from spot to the nearest breakeven on each side — the "how much room is left" reading
 * the owner's own example used ("breakeven upper side will be 40 points only"). `null` = no
 * breakeven on that side within the payoff's own range (e.g. already profitable everywhere above). */
function room(spot: number, breakevens: number[]): { up: number | null; down: number | null } {
  const above = breakevens.filter((b) => b > spot);
  const below = breakevens.filter((b) => b < spot);
  return {
    up: above.length ? Math.min(...above) - spot : null,
    down: below.length ? spot - Math.max(...below) : null,
  };
}

function CompareRow({
  label,
  cur,
  alt,
}: {
  label: string;
  cur: ReactNode;
  alt: ReactNode;
}) {
  return (
    <tr className="border-b border-slate-100">
      <td className="px-2 py-1 text-slate-500">{label}</td>
      <td className="px-2 py-1 text-right font-mono tabular-nums">{cur}</td>
      <td className="px-2 py-1 text-right font-mono tabular-nums">{alt}</td>
    </tr>
  );
}

export function SwapCompare({
  uid,
  rows,
  ch,
  expiry,
  charge,
  lotN,
  current,
  strikes,
  ltpOf,
  onApply,
}: {
  uid: number;
  rows: Row[];
  ch: OptionChainResponse | undefined;
  expiry: string | undefined;
  charge: number;
  lotN: number | undefined;
  current: PayoffResponse | undefined;
  strikes: number[];
  ltpOf: (strike: number, t: "CE" | "PE") => number | null;
  onApply: (newRows: Row[]) => void;
}) {
  const openRows = rows.filter((r) => r.exit_price == null);
  const [legCid, setLegCid] = useState<string>("");
  const target = openRows.find((r) => r.cid === legCid) ?? null;

  const [newStrike, setNewStrike] = useState<number | null>(null);
  const [newSide, setNewSide] = useState<"BUY" | "SELL" | null>(null);
  const [newType, setNewType] = useState<"CE" | "PE" | null>(null);
  const [exitText, setExitText] = useState<string>("");
  const [entryText, setEntryText] = useState<string>("");
  const [applied, setApplied] = useState(false);

  const side = newSide ?? target?.side ?? "SELL";
  const otype = newType ?? target?.option_type ?? "PE";
  const candidateLtp = newStrike == null ? null : ltpOf(newStrike, otype);
  const targetLtp = target ? ltpOf(target.strike, target.option_type) : null;

  const selectLeg = (cid: string) => {
    setLegCid(cid);
    setNewStrike(null);
    setNewSide(null);
    setNewType(null);
    setExitText("");
    setEntryText("");
    setApplied(false);
  };

  const exitPrice = exitText.trim() !== "" ? Number(exitText) : targetLtp;
  const entryPrice = entryText.trim() !== "" ? Number(entryText) : candidateLtp;
  const ready =
    target != null &&
    newStrike != null &&
    exitPrice != null &&
    Number.isFinite(exitPrice) &&
    entryPrice != null &&
    Number.isFinite(entryPrice);

  const altRows: Row[] | null =
    ready && target
      ? rows.map((r) =>
          r.cid === target.cid
            ? { ...r, exit_price: exitPrice }
            : r,
        )
      : null;
  const previewLeg: Row | null =
    ready && target
      ? {
          cid: `${target.cid}-swap-preview`,
          option_type: otype,
          strike: newStrike as number,
          side,
          lots: target.lots,
          entry_price: entryPrice as number,
          exit_price: null,
          opening_charge: true,
        }
      : null;
  const fullAltRows = altRows && previewLeg ? [...altRows, previewLeg] : null;

  const altReq: PayoffRequest | null = fullAltRows
    ? {
        expiry: expiry ?? null,
        charge_per_trade: charge,
        lot_size: lotN ?? null,
        legs: fullAltRows.map((r) => ({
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
  const altQ = useStrategyPayoff(uid, altReq);
  const alt = altQ.data;

  const curRoom = current ? room(current.spot, current.breakevens) : null;
  const altRoom = alt ? room(alt.spot, alt.breakevens) : null;

  return (
    <Panel
      title="Compare a swap"
      right={<span className="text-xs text-slate-500">preview only — nothing changes until you apply it</span>}
    >
      <p className="mb-3 max-w-3xl text-xs text-slate-500">
        Pick one of your open legs and a candidate replacement strike — this runs the same payoff
        calculation on "book the old leg at its LTP, open the new one" and shows it next to your
        current position. It never picks the strike for you.
      </p>

      {applied ? (
        <div className="rounded border border-emerald-300 bg-emerald-50 p-2 text-xs text-emerald-800">
          Swap applied — the old leg is now booked and the new one is open, in the Legs table above.{" "}
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => selectLeg("")}
          >
            compare another swap
          </button>
        </div>
      ) : openRows.length === 0 ? (
        <p className="text-sm text-slate-400">{DASH} no open legs to swap — add one in Legs above.</p>
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-end gap-2 rounded border border-slate-200 bg-slate-50 p-2 text-xs">
            <label className="flex flex-col gap-0.5 text-slate-500">
              replace
              <select
                className="rounded border border-slate-300 bg-white px-1.5 py-1 text-slate-800"
                value={legCid}
                onChange={(e) => selectLeg(e.target.value)}
              >
                <option value="">— choose a leg —</option>
                {openRows.map((r) => (
                  <option key={r.cid} value={r.cid}>
                    {legLabel(r)}
                  </option>
                ))}
              </select>
            </label>
            {target && (
              <>
                <label className="flex flex-col gap-0.5 text-slate-500">
                  close it at
                  <input
                    type="number"
                    min={0}
                    step="0.05"
                    placeholder={targetLtp == null ? "LTP n/a" : `LTP ${num(targetLtp, 2)}`}
                    className={`${inputCls} w-20`}
                    value={exitText}
                    onChange={(e) => setExitText(e.target.value)}
                  />
                </label>
                <span className="pb-1 text-slate-400">with</span>
                <div className="flex overflow-hidden rounded border border-slate-300">
                  {(["BUY", "SELL"] as const).map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => setNewSide(s)}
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
                      onClick={() => setNewType(t)}
                      className={`px-2 py-1 font-semibold ${
                        otype === t ? "bg-slate-700 text-white" : "bg-white text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
                <label className="flex flex-col gap-0.5 text-slate-500">
                  new strike
                  <select
                    className="rounded border border-slate-300 bg-white px-1.5 py-1 font-mono text-slate-800"
                    value={newStrike ?? ""}
                    onChange={(e) => setNewStrike(Number(e.target.value))}
                  >
                    <option value="">— pick —</option>
                    {strikes.map((k) => (
                      <option key={k} value={k}>
                        {int(k)}
                        {k === ch?.atm_strike ? " (ATM)" : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-0.5 text-slate-500">
                  at
                  <input
                    type="number"
                    min={0}
                    step="0.05"
                    placeholder={candidateLtp == null ? "LTP n/a" : `LTP ${num(candidateLtp, 2)}`}
                    className={`${inputCls} w-20`}
                    value={entryText}
                    onChange={(e) => setEntryText(e.target.value)}
                  />
                </label>
              </>
            )}
          </div>

          {altQ.error && (
            <p className="mb-2 text-xs text-rose-600">Could not compute that swap — check the strike and prices.</p>
          )}
          {ready && altQ.isLoading && !alt && <p className="mb-2 text-xs text-slate-400">computing…</p>}

          {ready && current && alt && (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="text-slate-400">
                    <tr className="border-b border-slate-200">
                      <th className="px-2 py-1 text-left"> </th>
                      <th className="px-2 py-1 text-right">current</th>
                      <th className="px-2 py-1 text-right">after swap</th>
                    </tr>
                  </thead>
                  <tbody>
                    <CompareRow
                      label="Net if closed now"
                      cur={<span className={tone(current.net_if_closed_now)}>{rs(current.net_if_closed_now)}</span>}
                      alt={<span className={tone(alt.net_if_closed_now)}>{rs(alt.net_if_closed_now)}</span>}
                    />
                    <CompareRow
                      label="Max profit"
                      cur={current.unbounded_profit ? "unbounded" : <span className="text-emerald-600">{rs(current.max_profit)}</span>}
                      alt={alt.unbounded_profit ? "unbounded" : <span className="text-emerald-600">{rs(alt.max_profit)}</span>}
                    />
                    <CompareRow
                      label="Max loss"
                      cur={current.unbounded_loss ? "unbounded" : <span className="text-rose-600">{rs(current.max_loss)}</span>}
                      alt={alt.unbounded_loss ? "unbounded" : <span className="text-rose-600">{rs(alt.max_loss)}</span>}
                    />
                    <CompareRow
                      label="Room to breakeven — up"
                      cur={curRoom?.up == null ? DASH : `${num(curRoom.up, 0)} pts`}
                      alt={altRoom?.up == null ? DASH : `${num(altRoom.up, 0)} pts`}
                    />
                    <CompareRow
                      label="Room to breakeven — down"
                      cur={curRoom?.down == null ? DASH : `${num(curRoom.down, 0)} pts`}
                      alt={altRoom?.down == null ? DASH : `${num(altRoom.down, 0)} pts`}
                    />
                    <CompareRow
                      label="Charges paid so far"
                      cur={rs(current.charges_paid, false)}
                      alt={
                        <span title="closing the old leg + opening the new one = 2 more trades">
                          {rs(alt.charges_paid, false)}
                        </span>
                      }
                    />
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-[11px] text-slate-400">
                Swapping costs {rs((alt.charges_paid - current.charges_paid) || 0, false)} extra in charges (1
                closing trade on the old leg + 1 opening trade on the new one), on top of any P&amp;L from
                closing the old leg at {rs(exitPrice ?? null, false)}.
              </p>

              <div className="mt-3">
                <button
                  type="button"
                  onClick={() => {
                    if (!fullAltRows) return;
                    onApply(fullAltRows.map((r) => (r.cid === previewLeg?.cid ? { ...r, cid: newId() } : r)));
                    setApplied(true);
                  }}
                  className="rounded bg-blue-700 px-3 py-1 text-xs font-semibold text-white hover:bg-blue-800"
                >
                  Apply this swap to my position
                </button>
              </div>
            </>
          )}
        </>
      )}
    </Panel>
  );
}
