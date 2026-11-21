/** Key levels from the last two sessions' profiles (docs/05 §10.12).
 *
 * POC / VAH / VAL / IB / session high-low from the previous two completed
 * sessions, price-sorted, each tagged with signed distance from the latest
 * price and a proximity tier (AT / NEAR / APPROACHING / FAR — bands default per
 * instrument). An acceptance / rejection read on the levels price is testing.
 * Descriptive — no bias, no BUY/SELL. */
import { useGoldenCrossGrid, useInstrumentAnalyses, useKeyLevels, usePivots } from "@/api/queries";
import { Panel, Skeleton, StatGrid } from "@/components/primitives";
import type { KeyLevel } from "@/api/generated/schema";
import { DASH, num, price } from "@/lib/format";

const tierCls: Record<string, string> = {
  AT: "bg-rose-100 text-rose-800 font-medium",
  NEAR: "bg-amber-100 text-amber-800",
  APPROACHING: "bg-yellow-50 text-yellow-700",
  FAR: "text-slate-400",
};

const signed = (v: number, dp = 1) => `${v >= 0 ? "+" : ""}${num(v, dp)}`;
const acc = (a: string | null) =>
  a ? a.replace(/_/g, " ").toLowerCase() : "";

// -- price ladder: High/VAH/POC/VAL/Low from both sessions merged into one price-sorted
// column, each tagged by session colour, with Current Price inserted at its own spot
// (owner-authorised 2026-09-24, a compact alternative to the detail table above). --------

const LADDER_KINDS = new Set(["HIGH", "VAH", "POC", "VAL", "LOW"]);
const sessionCls: Record<string, string> = {
  "D-1": "bg-sky-100 text-sky-800",
  "D-2": "bg-violet-100 text-violet-800",
  "1H MA": "bg-teal-100 text-teal-800",
  "1D MA": "bg-orange-100 text-orange-800",
  "M15 EMA": "bg-fuchsia-100 text-fuchsia-800",
  "CPR D1": "bg-lime-100 text-lime-800",
  "CPR W1": "bg-cyan-100 text-cyan-800",
  "BB D1": "bg-pink-100 text-pink-800",
  VWAP: "bg-indigo-100 text-indigo-800",
};
// fixed render order for the extra pseudo-columns — appended after D-1/D-2, only when present
// (owner: "Key levels ... area need plot values of 50 200 1h / 1D enough only that values",
// then "7EMA 15 min add", then "add cpr daily and weekly/and bollinger upper lower middle /vwap")
const EXTRA_SESSION_ORDER = ["1H MA", "1D MA", "M15 EMA", "CPR D1", "CPR W1", "BB D1", "VWAP"];

interface LadderEntry {
  kind: string;
  session: string;
}
interface LadderRow {
  price: number;
  entries: LadderEntry[]; // [] for the Current Price row
  isCurrent: boolean;
}
/** A reference value to plot on the ladder alongside the session levels — not a `KeyLevel`,
 * just a (price, label) pair sourced from elsewhere in the app (Golden Cross, CPR/pivots,
 * Bollinger, session VWAP). */
export interface ExtraLevel {
  price: number;
  kind: string; // e.g. "MA_50" | "TC" | "UPPER" | "VWAP"
  session: string; // the pseudo-column it renders under, e.g. "1H MA" | "CPR D1" | "VWAP"
}

/** Group the two sessions' High/VAH/POC/VAL/Low into one price-sorted list, merging rows
 * that land on the exact same price (e.g. both sessions' Low coinciding) into one row that
 * lists every (kind, session) at that price, and inserting a Current Price marker row.
 * `extraLevels` folds in reference values from elsewhere in the app (owner: "plot values of
 * 50 200 1h / 1D enough only that values", "7EMA 15 min add", "add cpr daily and weekly/and
 * bollinger upper lower middle /vwap") as extra rows on the same price scale — plain values
 * only, no cross-state/regime/signal (that detail lives in each value's own panel). */
export function buildLadder(
  levels: KeyLevel[],
  lastPrice: number,
  extraLevels: ExtraLevel[] = [],
): LadderRow[] {
  const byPrice = new Map<number, LadderRow>();
  const push = (p: number, kind: string, session: string) => {
    const key = Math.round(p * 100) / 100;
    const row = byPrice.get(key) ?? { price: key, entries: [], isCurrent: false };
    row.entries.push({ kind, session });
    byPrice.set(key, row);
  };
  for (const l of levels) {
    if (!LADDER_KINDS.has(l.kind)) continue;
    push(l.price, l.kind, l.session);
  }
  for (const e of extraLevels) {
    push(e.price, e.kind, e.session);
  }
  const rows = [...byPrice.values()];
  const curKey = Math.round(lastPrice * 100) / 100;
  const onLevel = byPrice.get(curKey);
  if (onLevel) {
    onLevel.isCurrent = true; // current price sits exactly on a level — one row, not two
  } else {
    rows.push({ price: curKey, entries: [], isCurrent: true });
  }
  return rows.sort((a, b) => b.price - a.price);
}

/** The kind(s) one session has at one price row, e.g. ["HIGH"] or ["IB HIGH", "HIGH"] when two
 * kinds of the same session happen to coincide. Empty when that session has no level here. */
export function kindsForSession(entries: LadderEntry[], session: string): string[] {
  return entries.filter((e) => e.session === session).map((e) => e.kind.replace(/_/g, " "));
}

/** A real column per session (owner, pasting a mock table then "D1 D0 ... move D1 then D0" /
 * "Low-D0 LowD1 like this" — a genuine two-column D-1 | D-2 layout, not one merged tag column):
 * each row is one price, each session gets its own cell holding just that session's kind(s) at
 * that price — blank where only the other session has a level there, both cells filled on the
 * (rare) row where the two sessions land on the exact same price. */
function PriceLadder({
  levels,
  lastPrice,
  extraLevels = [],
}: {
  levels: KeyLevel[];
  lastPrice: number;
  extraLevels?: ExtraLevel[];
}) {
  const rows = buildLadder(levels, lastPrice, extraLevels);
  const daySessions = [...new Set(levels.map((l) => l.session))].sort();
  const otherSessions = EXTRA_SESSION_ORDER.filter((s) => extraLevels.some((e) => e.session === s));
  const sessions = [...daySessions, ...otherSessions];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs tabular-nums">
        <thead className="text-slate-400">
          <tr className="border-b border-slate-200">
            <th className="w-24 px-2 py-1 text-right">price</th>
            {sessions.map((s) => (
              <th key={s} className="px-2 py-1 text-left">
                <span className={`rounded px-1.5 py-0.5 font-medium ${sessionCls[s] ?? "bg-slate-100 text-slate-700"}`}>
                  {s}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.price} className={`border-b border-slate-100 ${r.isCurrent ? "bg-amber-50" : ""}`}>
              <td className="w-24 px-2 py-1 text-right font-mono font-semibold text-slate-700">
                {price(r.price)}
                {r.isCurrent && (
                  <span className="ml-1 rounded bg-amber-200 px-1 py-0.5 text-[10px] font-semibold text-amber-900">
                    current
                  </span>
                )}
              </td>
              {sessions.map((s) => {
                const kinds = kindsForSession(r.entries, s);
                return (
                  <td key={s} className="px-2 py-1">
                    {kinds.length > 0 && (
                      <span className={`rounded px-1.5 py-0.5 font-medium ${sessionCls[s] ?? "bg-slate-100 text-slate-700"}`}>
                        {kinds.join(", ")}
                      </span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function NearestLine({ dir, lvl }: { dir: "up" | "down"; lvl: KeyLevel | null }) {
  if (!lvl) return <span className="text-slate-400">{DASH}</span>;
  return (
    <span className="whitespace-nowrap">
      {dir === "up" ? "↑ " : "↓ "}
      <b className="font-mono">{price(lvl.price)}</b>{" "}
      <span className="text-slate-500">
        {lvl.session} {lvl.kind.replace(/_/g, " ").toLowerCase()}
      </span>{" "}
      <span className={`rounded px-1 ${tierCls[lvl.tier] ?? ""}`}>
        {signed(lvl.distance, 0)} · {lvl.tier.toLowerCase()}
      </span>
    </span>
  );
}

export function KeyLevelsPanel({ instrumentId }: { instrumentId: number }) {
  const q = useKeyLevels(instrumentId);
  const d = q.data;
  // Every value below is a pure enhancement layered onto the ladder — a slow/failed fetch,
  // or a value that doesn't apply to this instrument type, just means that row is absent;
  // none of them ever block the levels ladder itself from rendering.

  // 1H/1D 50/200 MA values (owner: "plot values of 50 200 1h / 1D enough only that values").
  const gc = useGoldenCrossGrid(instrumentId);
  const extraLevels: ExtraLevel[] = [];
  for (const [tf, label] of [
    ["H1", "1H MA"],
    ["D1", "1D MA"],
  ] as const) {
    const col = gc.data?.columns.find((c) => c.timeframe === tf);
    if (col?.fast != null) extraLevels.push({ price: col.fast, kind: "MA_50", session: label });
    if (col?.slow != null) extraLevels.push({ price: col.slow, kind: "MA_200", session: label });
  }
  // 7-period EMA on M15 (owner: "7EMA 15 min add") — comes straight off the key-levels
  // response itself (services.key_levels computes it), no second fetch needed for this one.
  if (d?.ema7_m15 != null) {
    extraLevels.push({ price: d.ema7_m15, kind: "EMA_7", session: "M15 EMA" });
  }
  // CPR daily/weekly + Bollinger D1 + session VWAP (owner: "add cpr daily and weekly/and
  // bollinger upper lower middle /vwap").
  const pv = usePivots(instrumentId);
  const dailyCpr = pv.data?.timeframes.DAILY?.current;
  const weeklyCpr = pv.data?.timeframes.WEEKLY?.current;
  if (dailyCpr) {
    extraLevels.push(
      { price: dailyCpr.tc, kind: "TC", session: "CPR D1" },
      { price: dailyCpr.pivot, kind: "P", session: "CPR D1" },
      { price: dailyCpr.bc, kind: "BC", session: "CPR D1" },
    );
  }
  if (weeklyCpr) {
    extraLevels.push(
      { price: weeklyCpr.tc, kind: "TC", session: "CPR W1" },
      { price: weeklyCpr.pivot, kind: "P", session: "CPR W1" },
      { price: weeklyCpr.bc, kind: "BC", session: "CPR W1" },
    );
  }
  const an = useInstrumentAnalyses(instrumentId, "D1");
  const bb = an.data?.items.find((i) => i.analysis_key === "bollinger" && i.status === "OK");
  const bbVals = bb?.values as { upper?: number; basis?: number; lower?: number } | undefined;
  if (bbVals?.upper != null) extraLevels.push({ price: bbVals.upper, kind: "UPPER", session: "BB D1" });
  if (bbVals?.basis != null) extraLevels.push({ price: bbVals.basis, kind: "MIDDLE", session: "BB D1" });
  if (bbVals?.lower != null) extraLevels.push({ price: bbVals.lower, kind: "LOWER", session: "BB D1" });
  if (d?.vwap != null) {
    extraLevels.push({ price: d.vwap, kind: "VWAP", session: "VWAP" });
  }

  return (
    <Panel
      title="Key levels — last 2 sessions"
      right={
        d && (
          <span className="font-mono text-xs text-slate-500">
            last {price(d.last_price)} · bands {d.bands.at}/{d.bands.near}/{d.bands.approaching} pt
          </span>
        )
      }
    >
      {q.isLoading && !d && <Skeleton rows={8} />}
      {q.error && (
        <p className="text-sm text-slate-500">
          {DASH} no completed market-profile session yet for this instrument.
        </p>
      )}

      {d && (
        <div className="space-y-4">
          <p className="max-w-3xl text-sm text-slate-500">
            The last two completed sessions' profile levels, sorted by price. Each shows the
            signed distance from the latest print and a <b>proximity tier</b> —{" "}
            <span className={`rounded px-1 ${tierCls.AT}`}>at</span>{" "}
            <span className={`rounded px-1 ${tierCls.NEAR}`}>near</span>{" "}
            <span className={`rounded px-1 ${tierCls.APPROACHING}`}>approaching</span>. Acceptance
            is read from the recent M5 bars. Descriptive — not a signal.
          </p>

          <StatGrid
            rows={[
              ["Next level up", <NearestLine key="u" dir="up" lvl={d.nearest_above} />],
              ["Next level down", <NearestLine key="d" dir="down" lvl={d.nearest_below} />],
              ...d.sessions.map(
                (s) =>
                  [
                    `${s.label} (${s.date})`,
                    `${s.shape ?? "—"} · ${s.day_type ?? "—"} · POC ${price(s.poc)} · VA ${price(
                      s.val,
                    )}–${price(s.vah)} · close ${s.close_vs_value?.toLowerCase() ?? "—"} value`,
                  ] as [string, string],
              ),
            ]}
          />

          <PriceLadder levels={d.levels} lastPrice={d.last_price} extraLevels={extraLevels} />
          {extraLevels.length > 0 && (
            <p className="text-[11px] text-slate-400">
              {DASH} 1H/1D columns are the {gc.data?.fast_period}/{gc.data?.slow_period}-period{" "}
              {gc.data?.ma_type} on that timeframe; M15 EMA is a 7-period EMA on the 15-minute
              series; CPR D1/W1 are the daily/weekly Central Pivot Range (TC/P/BC); BB D1 is the
              daily Bollinger Band (upper/middle/lower);{" "}
              {`VWAP is today's running session VWAP${
                d.vwap_source === "FUTURE"
                  ? ` (borrowed from ${d.vwap_source_contract_key}, the INDEX has no own volume)`
                  : ""
              }.`}{" "}
              Each plotted at its value, not a session level.
            </p>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <thead className="text-slate-400">
                <tr className="border-b border-slate-200">
                  <th className="px-2 py-1 text-left">level</th>
                  <th className="px-2 py-1 text-left">from</th>
                  <th className="px-2 py-1 text-right">price</th>
                  <th className="px-2 py-1 text-right">dist</th>
                  <th className="px-2 py-1 text-left">tier</th>
                  <th className="px-2 py-1 text-left">acceptance</th>
                </tr>
              </thead>
              <tbody>
                {d.levels.map((l, i) => (
                  <tr key={i} className="border-b border-slate-100">
                    <td className="px-2 py-1 font-medium">{l.kind.replace(/_/g, " ")}</td>
                    <td className="px-2 py-1 text-slate-500">
                      {l.session} · {l.session_date.slice(5)}
                    </td>
                    <td className="px-2 py-1 text-right font-mono">{price(l.price)}</td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        l.side === "ABOVE"
                          ? "text-emerald-600"
                          : l.side === "BELOW"
                            ? "text-rose-600"
                            : "text-slate-500"
                      }`}
                    >
                      {signed(l.distance, 1)}
                    </td>
                    <td className="px-2 py-1">
                      <span className={`rounded px-1 py-0.5 ${tierCls[l.tier] ?? ""}`}>
                        {l.tier.toLowerCase()}
                      </span>
                    </td>
                    <td className="px-2 py-1 text-slate-500">{acc(l.acceptance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="text-[11px] text-slate-400">module {d.key_levels_version}</p>
        </div>
      )}
    </Panel>
  );
}
