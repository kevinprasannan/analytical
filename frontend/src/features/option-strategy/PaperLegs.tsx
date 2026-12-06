/** "Paper-trade these legs" — sends the builder's open legs to paper trading (docs/18), one leg
 * at a time, each with its own stop-loss / target (the paper rules require a stop by default
 * and block option selling unless allowed). Simulated only — no broker order. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { usePlacePaperOrder } from "@/api/queries";
import type { PaperOrderResponse } from "@/api/generated/schema";
import { Panel, ProblemError } from "@/components/primitives";
import { num } from "@/lib/format";
import type { Row } from "./SavedStrategies";

const inputCls =
  "w-24 rounded border border-slate-300 px-2 py-1 text-sm focus:border-sky-500 focus:outline-none";

/** The tracked option's contract_key, e.g. NIFTY-OPT-2026-12-08-25700-CE. */
export const optionContractKey = (underlying: string, expiry: string, strike: number, t: string) =>
  `${underlying}-OPT-${expiry}-${Number.isInteger(strike) ? strike : strike.toFixed(2)}-${t}`;

function LegRow({
  leg,
  underlying,
  expiry,
  lotSize,
  ltp,
}: {
  leg: Row;
  underlying: string;
  expiry: string;
  lotSize: number;
  ltp: number | null;
}) {
  const [stop, setStop] = useState("");
  const [target, setTarget] = useState("");
  const [res, setRes] = useState<PaperOrderResponse | null>(null);
  const place = usePlacePaperOrder();
  const symbol = optionContractKey(underlying, expiry, leg.strike, leg.option_type);
  const n = (s: string) => (s.trim() !== "" && Number(s) > 0 ? Number(s) : undefined);
  return (
    <tr className="align-top">
      <td className="px-2 py-1">
        <span className={leg.side === "BUY" ? "text-emerald-700" : "text-rose-700"}>{leg.side}</span>{" "}
        {leg.lots} × {leg.strike} {leg.option_type}
        <div className="font-mono text-[10px] text-slate-400">{symbol}</div>
      </td>
      <td className="px-2 py-1 text-right font-mono tabular-nums">{num(ltp, 2)}</td>
      <td className="px-2 py-1">
        <input className={inputCls} type="number" step="0.05" placeholder="stop" value={stop} onChange={(e) => setStop(e.target.value)} />
      </td>
      <td className="px-2 py-1">
        <input className={inputCls} type="number" step="0.05" placeholder="target" value={target} onChange={(e) => setTarget(e.target.value)} />
      </td>
      <td className="px-2 py-1">
        <button
          type="button"
          disabled={place.isPending}
          className="rounded bg-sky-600 px-3 py-1 text-xs font-semibold text-white disabled:opacity-40"
          onClick={() =>
            place.mutate(
              {
                symbol,
                product: "OPTION",
                side: leg.side,
                qty: leg.lots * lotSize,
                stop_loss: n(stop),
                target: n(target),
                note: "from strategy builder",
              },
              { onSuccess: setRes },
            )
          }
        >
          paper {leg.side.toLowerCase()}
        </button>
      </td>
      <td className="px-2 py-1 text-xs">
        {place.error && <ProblemError error={place.error} />}
        {res &&
          (res.accepted ? (
            <span className="text-emerald-700">filled @ ₹{num(res.order.fill_price, 2)}</span>
          ) : (
            <span className="text-rose-700">{(res.order.violations ?? []).map((v) => v.message).join("; ")}</span>
          ))}
      </td>
    </tr>
  );
}

export function PaperLegs({
  rows,
  underlying,
  expiry,
  lotSize,
  ltpOf,
}: {
  rows: Row[];
  underlying: string | undefined;
  expiry: string | undefined;
  lotSize: number | undefined;
  ltpOf: (strike: number, t: "CE" | "PE") => number | null;
}) {
  const open = rows.filter((r) => r.exit_price == null);
  if (!open.length || !underlying || !expiry || !lotSize) return null;
  return (
    <Panel title="Paper-trade these legs" collapsible defaultCollapsed>
      <p className="mb-2 text-xs text-slate-500">
        Each open leg becomes a separate simulated order checked against your{" "}
        <Link to="/paper" className="text-sky-700 underline">
          paper-trading rules
        </Link>{" "}
        (stop-loss required, no option selling unless you allow it). Nothing is sent to a broker.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-2 py-1">leg</th>
              <th className="px-2 py-1 text-right">ltp</th>
              <th className="px-2 py-1">stop-loss</th>
              <th className="px-2 py-1">target</th>
              <th className="px-2 py-1" />
              <th className="px-2 py-1">result</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {open.map((leg) => (
              <LegRow
                key={leg.cid}
                leg={leg}
                underlying={underlying}
                expiry={expiry}
                lotSize={lotSize}
                ltp={ltpOf(leg.strike, leg.option_type)}
              />
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
