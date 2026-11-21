/** Big OI movement — options only (docs/05 §11.4, docs/07 §4.22).
 *
 * The near-expiry option strikes that ADDED / REDUCED the most open interest
 * today, side by side. Each row: session ΔOI, last-15-min ΔOI, and a
 * positioning (buildup) label. Positioning vocabulary only — no BUY/SELL. */
import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import {
  useInstrument,
  useOiMovers,
  useOiMoverLtpTrace,
  useOiLadder,
} from "@/api/queries";
import {
  Badge,
  Panel,
  ProblemError,
  Skeleton,
  StatGrid,
} from "@/components/primitives";
import { LastUpdated } from "@/components/LastUpdated";
import type { OiMover, OiLadderRow } from "@/api/generated/schema";
import { DASH, int, num, price } from "@/lib/format";

const sInt = (v: number) => `${v > 0 ? "+" : ""}${int(v)}`;
const sPrice = (v: number) => `${v > 0 ? "+" : ""}${price(v)}`;
// API timestamps are UTC — show them in IST (the trading day's clock)
const hhmm = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-GB", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
  });
type Selected = { strike: number; option_type: "CE" | "PE" };
const buildupCls: Record<string, string> = {
  LONG_BUILDUP: "bg-emerald-100 text-emerald-800",
  SHORT_BUILDUP: "bg-rose-100 text-rose-800",
  LONG_UNWINDING: "bg-amber-100 text-amber-800",
  SHORT_COVERING: "bg-sky-100 text-sky-800",
  INDETERMINATE: "bg-slate-100 text-slate-500",
  NO_DATA: "bg-slate-100 text-slate-400",
};
const TIME_BANDS = [1, 3, 5, 10, 15];
const MONEYNESS = [
  { id: "DEEP_ITM", label: "deep ITM" },
  { id: "ITM", label: "ITM" },
  { id: "ATM", label: "ATM" },
  { id: "OTM", label: "OTM" },
  { id: "DEEP_OTM", label: "deep OTM" },
];
const mnyShort: Record<string, string> = {
  DEEP_ITM: "d.ITM",
  ITM: "ITM",
  ATM: "ATM",
  OTM: "OTM",
  DEEP_OTM: "d.OTM",
};

function MoversTable({
  rows,
  recentMin,
  onSelect,
}: {
  rows: OiMover[];
  recentMin: number;
  onSelect?: (r: OiMover) => void;
}) {
  const [sortRecent, setSortRecent] = useState(false);
  const sorted = [...rows].sort((a, b) =>
    sortRecent
      ? Math.abs(b.oi_change_recent) - Math.abs(a.oi_change_recent)
      : Math.abs(b.oi_change_session) - Math.abs(a.oi_change_session),
  );
  if (rows.length === 0)
    return (
      <p className="px-2 py-4 text-sm text-slate-400">
        {DASH} nothing yet this session.
      </p>
    );
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs tabular-nums">
        <thead className="text-slate-400">
          <tr className="border-b border-slate-200">
            <th className="px-2 py-1 text-left">strike</th>
            <th className="px-2 py-1 text-right">OI</th>
            <th
              className={`cursor-pointer px-2 py-1 text-right ${sortRecent ? "" : "font-semibold text-slate-700"}`}
              onClick={() => setSortRecent(false)}
            >
              Δ session
            </th>
            <th className="px-2 py-1 text-right">Δ %</th>
            <th
              className={`cursor-pointer px-2 py-1 text-right ${sortRecent ? "font-semibold text-slate-700" : ""}`}
              onClick={() => setSortRecent(true)}
            >
              Δ {recentMin}m
            </th>
            <th className="px-2 py-1 text-right">LTP</th>
            <th
              className="px-2 py-1 text-right"
              title="premium change vs today's open (recent-band change shown small when it diverges)"
            >
              LTP Δ%
            </th>
            <th className="px-2 py-1 text-left">buildup</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr
              key={`${r.strike}-${r.option_type}`}
              className="border-b border-slate-50"
            >
              <td
                className={`px-2 py-1 font-mono ${onSelect ? "cursor-pointer hover:text-sky-600 hover:underline" : ""}`}
                title={onSelect ? "view this strike's LTP trace" : undefined}
                onClick={onSelect ? () => onSelect(r) : undefined}
              >
                {int(r.strike)}
                <span className="ml-1 text-[10px] text-slate-400">
                  {mnyShort[r.moneyness] ?? r.moneyness}
                </span>
                {r.crowded && (
                  <span title="crowded — outsized share of fresh OI"> 🔥</span>
                )}
              </td>
              <td className="px-2 py-1 text-right text-slate-500">
                {int(r.oi)}
              </td>
              <td
                className={`px-2 py-1 text-right font-medium ${
                  r.oi_change_session >= 0
                    ? "text-emerald-600"
                    : "text-rose-600"
                }`}
              >
                {sInt(r.oi_change_session)}
              </td>
              <td className="px-2 py-1 text-right text-slate-400">
                {r.oi_change_session_pct == null
                  ? DASH
                  : `${num(r.oi_change_session_pct * 100, 1)}%`}
              </td>
              <td
                className={`px-2 py-1 text-right ${
                  r.oi_change_recent > 0
                    ? "text-emerald-600"
                    : r.oi_change_recent < 0
                      ? "text-rose-600"
                      : "text-slate-400"
                }`}
              >
                {sInt(r.oi_change_recent)}
              </td>
              <td className="px-2 py-1 text-right font-mono">
                {r.ltp == null ? DASH : price(r.ltp)}
              </td>
              <td className="px-2 py-1 text-right font-mono">
                {r.price_change_session_pct == null ? (
                  <span className="text-slate-400">{DASH}</span>
                ) : (
                  <span
                    className={
                      r.price_change_session_pct >= 0
                        ? "text-emerald-600"
                        : "text-rose-600"
                    }
                  >
                    {r.price_change_session_pct >= 0 ? "+" : ""}
                    {num(r.price_change_session_pct * 100, 1)}%
                  </span>
                )}
                {r.price_change_recent_pct != null &&
                  Math.abs(
                    (r.price_change_recent_pct ?? 0) -
                      (r.price_change_session_pct ?? 0),
                  ) >= 0.002 && (
                    <span
                      className={`ml-1 text-[10px] ${r.price_change_recent_pct >= 0 ? "text-emerald-500" : "text-rose-500"}`}
                      title={`premium change over just the last ${recentMin} min`}
                    >
                      {recentMin}m {r.price_change_recent_pct >= 0 ? "+" : ""}
                      {num(r.price_change_recent_pct * 100, 1)}%
                    </span>
                  )}
              </td>
              <td className="px-2 py-1">
                <span
                  className={`rounded px-1 py-0.5 text-[11px] ${buildupCls[r.buildup] ?? ""}`}
                >
                  {r.buildup.replace(/_/g, " ").toLowerCase()}
                </span>
                {r.buildup_now !== r.buildup &&
                  !["INDETERMINATE", "NO_DATA"].includes(r.buildup_now) && (
                    <span
                      className="ml-1 text-[10px] text-slate-400"
                      title="positioning over just the recent band"
                    >
                      now: {r.buildup_now.replace(/_/g, " ").toLowerCase()}
                    </span>
                  )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CePeBoxes({
  rows,
  recentMin,
  onSelect,
}: {
  rows: OiMover[];
  recentMin: number;
  onSelect?: (r: OiMover) => void;
}) {
  const ce = rows.filter((r) => r.option_type === "CE");
  const pe = rows.filter((r) => r.option_type === "PE");
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <div className="mb-1 text-xs font-semibold text-emerald-700">
          Calls (CE)
        </div>
        <MoversTable rows={ce} recentMin={recentMin} onSelect={onSelect} />
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold text-rose-700">
          Puts (PE)
        </div>
        <MoversTable rows={pe} recentMin={recentMin} onSelect={onSelect} />
      </div>
    </div>
  );
}

type TraceBucketRow = {
  key: string;
  tsStart: string;
  tsEnd: string;
  nTicks: number;
  oi: number | null;
  oiChange: number | null;
  optLow: number;
  optHigh: number;
  optClose: number; // last raw tick in the bucket — drives the up/down colour, not the band
  undLow: number | null;
  undHigh: number | null;
  undClose: number | null;
};

/** Group consecutive 1-min ticks into `bucketMin`-wide windows (session-open
 * anchored, same convention as the app's other M5/M15 aggregation), reporting
 * each window's LTP low/high band instead of every raw tick — owner: "i NEED
 * FILTRATION IN ltp TRACE IF LTP LOW HIGH BAND LIKE IF 5 MIN MULTIPLE PRICE
 * MEANS". OI/OI Δ are read from the bucket's last tick (a running value, not
 * something to band). `bucketMin=1` is a 1:1 passthrough of the raw ticks. */
function bucketTrace(
  series: LtpTracePoint[],
  bucketMin: number,
): TraceBucketRow[] {
  const size = Math.max(1, bucketMin);
  const out: TraceBucketRow[] = [];
  for (let i = 0; i < series.length; i += size) {
    const chunk = series.slice(i, i + size);
    const optVals = chunk.map((p) => p.option_ltp);
    const undVals = chunk
      .map((p) => p.underlying_ltp)
      .filter((v): v is number => v != null);
    const last = chunk[chunk.length - 1];
    out.push({
      key: chunk[0].ts,
      tsStart: chunk[0].ts,
      tsEnd: last.ts,
      nTicks: chunk.length,
      oi: last.oi,
      oiChange: last.oi_change,
      optLow: Math.min(...optVals),
      optHigh: Math.max(...optVals),
      optClose: last.option_ltp,
      undLow: undVals.length ? Math.min(...undVals) : null,
      undHigh: undVals.length ? Math.max(...undVals) : null,
      undClose: last.underlying_ltp,
    });
  }
  return out;
}

/** "163.45" when a bucket saw one price, "162.10–165.80" when it saw a range. */
const band = (lo: number, hi: number, fmt: (v: number) => string) =>
  lo === hi ? fmt(lo) : `${fmt(lo)}–${fmt(hi)}`;

function LtpTracePanel({
  underlyingId,
  candidates,
  sel,
  onSelectChange,
}: {
  underlyingId: number;
  candidates: OiMover[];
  sel: Selected | null;
  onSelectChange: (s: Selected) => void;
}) {
  const t = useOiMoverLtpTrace(
    underlyingId,
    sel?.strike ?? null,
    sel?.option_type ?? null,
  );
  const td = t.data;
  const [bucketMin, setBucketMin] = useState(1);
  const rows = td ? bucketTrace(td.series, bucketMin) : [];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-1">
          <span className="text-slate-500">strike</span>
          <select
            className="rounded border border-slate-300 px-1.5 py-0.5"
            value={sel ? `${sel.strike}-${sel.option_type}` : ""}
            onChange={(e) => {
              const [strike, option_type] = e.target.value.split("-");
              onSelectChange({
                strike: Number(strike),
                option_type: option_type as "CE" | "PE",
              });
            }}
          >
            {candidates.length === 0 && <option value="">{DASH}</option>}
            {candidates.map((c) => (
              <option
                key={`${c.strike}-${c.option_type}`}
                value={`${c.strike}-${c.option_type}`}
              >
                {int(c.strike)} {c.option_type} (
                {c.oi_change_session >= 0 ? "added" : "reduced"})
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-1">
          <span className="text-slate-500">group</span>
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {TIME_BANDS.map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => setBucketMin(b)}
                className={`px-2 py-0.5 ${bucketMin === b ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {b}m
              </button>
            ))}
          </div>
        </div>
        {td && (
          <span className="text-slate-400">
            expiry {td.expiry} · {td.series.length} ticks this session
            {bucketMin > 1 && ` · ${rows.length} rows grouped ${bucketMin}m`}
          </span>
        )}
      </div>

      {t.isLoading && !td && <Skeleton rows={8} />}
      {t.error && <ProblemError error={t.error} onRetry={() => t.refetch()} />}
      {!sel && !t.isLoading && (
        <p className="text-sm text-slate-400">
          {DASH} pick a strike above, or click one in the Movers tab.
        </p>
      )}

      {td && rows.length > 0 && (
        <div className="max-h-[32rem] overflow-y-auto overflow-x-auto">
          <table className="w-full text-xs tabular-nums">
            <thead className="sticky top-0 bg-white text-slate-400">
              <tr className="border-b border-slate-200">
                <th className="px-2 py-1 text-left">time (IST)</th>
                <th className="px-2 py-1 text-right">
                  {td.strike} {td.option_type} OI
                </th>
                <th
                  className="px-2 py-1 text-right"
                  title="OI change vs. the previous row (tick to tick, or bucket to bucket when grouped)"
                >
                  OI Δ (prev)
                </th>
                <th
                  className="px-2 py-1 text-right"
                  title="OI change vs. this trace's first tick (cumulative)"
                >
                  OI Δ (session)
                </th>
                <th className="px-2 py-1 text-right">
                  {td.strike} {td.option_type} LTP
                  {bucketMin > 1 ? " (low–high)" : ""}
                </th>
                <th
                  className="px-2 py-1 text-right"
                  title="LTP change vs. the previous row (close to close)"
                >
                  LTP Δ
                </th>
                <th className="px-2 py-1 text-right">
                  {td.underlying_symbol} LTP{bucketMin > 1 ? " (low–high)" : ""}
                </th>
                <th
                  className="px-2 py-1 text-right"
                  title={`${td.underlying_symbol} LTP change vs. the previous row (close to close)`}
                >
                  {td.underlying_symbol} Δ
                </th>
              </tr>
            </thead>
            <tbody>
              {[...rows].reverse().map((r, i, arr) => {
                const prev = arr[i + 1];
                const oiTickDelta =
                  prev && r.oi != null && prev.oi != null
                    ? r.oi - prev.oi
                    : null;
                const oiUp = oiTickDelta ?? 0;
                const optDelta = prev ? r.optClose - prev.optClose : null;
                const optUp = optDelta ?? 0;
                const undDelta =
                  prev && r.undClose != null && prev.undClose != null
                    ? r.undClose - prev.undClose
                    : null;
                const undUp = undDelta ?? 0;
                const timeLabel =
                  r.tsStart === r.tsEnd
                    ? hhmm(r.tsStart)
                    : `${hhmm(r.tsStart)}–${hhmm(r.tsEnd)}`;
                return (
                  <tr key={r.key} className="border-b border-slate-50">
                    <td className="px-2 py-1 text-slate-500">{timeLabel}</td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        oiUp > 0
                          ? "text-emerald-600"
                          : oiUp < 0
                            ? "text-rose-600"
                            : "text-slate-500"
                      }`}
                    >
                      {r.oi == null ? DASH : int(r.oi)}
                    </td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        oiTickDelta == null
                          ? "text-slate-400"
                          : oiTickDelta > 0
                            ? "text-emerald-600"
                            : oiTickDelta < 0
                              ? "text-rose-600"
                              : "text-slate-400"
                      }`}
                    >
                      {oiTickDelta == null ? DASH : sInt(oiTickDelta)}
                    </td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        r.oiChange == null
                          ? "text-slate-400"
                          : r.oiChange > 0
                            ? "text-emerald-600"
                            : r.oiChange < 0
                              ? "text-rose-600"
                              : "text-slate-400"
                      }`}
                    >
                      {r.oiChange == null ? DASH : sInt(r.oiChange)}
                    </td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        optUp > 0
                          ? "text-emerald-600"
                          : optUp < 0
                            ? "text-rose-600"
                            : ""
                      }`}
                    >
                      {band(r.optLow, r.optHigh, price)}
                    </td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        optDelta == null
                          ? "text-slate-400"
                          : optDelta > 0
                            ? "text-emerald-600"
                            : optDelta < 0
                              ? "text-rose-600"
                              : "text-slate-400"
                      }`}
                    >
                      {optDelta == null ? DASH : sPrice(optDelta)}
                    </td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        undUp > 0
                          ? "text-emerald-600"
                          : undUp < 0
                            ? "text-rose-600"
                            : "text-slate-500"
                      }`}
                    >
                      {r.undLow == null || r.undHigh == null
                        ? DASH
                        : band(r.undLow, r.undHigh, price)}
                    </td>
                    <td
                      className={`px-2 py-1 text-right font-mono ${
                        undDelta == null
                          ? "text-slate-400"
                          : undDelta > 0
                            ? "text-emerald-600"
                            : undDelta < 0
                              ? "text-rose-600"
                              : "text-slate-400"
                      }`}
                    >
                      {undDelta == null ? DASH : sPrice(undDelta)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {td && rows.length === 0 && (
        <p className="text-sm text-slate-400">
          {DASH} no ticks yet this session for this strike.
        </p>
      )}
      <p className="text-[11px] text-slate-500">
        Raw time / OI / OI Δ (prev) / OI Δ (session) / price / price Δ / price /
        price Δ, newest first — no indicator, no label. <b>group</b> buckets
        consecutive 1-min ticks into N-min windows and shows each window's LTP
        as a <b>low–high band</b> when it saw more than one price (a single
        value when it didn't) — <b>OI Δ (prev)</b> is the change versus the row
        right above it (tick to tick, or bucket to bucket when grouped);{" "}
        <b>OI Δ (session)</b> is the cumulative change versus this trace's first
        tick (≈ today's session open). Each <b>LTP Δ</b> /{" "}
        <b>{td?.underlying_symbol ?? "underlying"} Δ</b> is that row's own close
        (its last tick, even when grouped) versus the previous row's close — the
        plain price difference next to each low–high band. Watching where the
        strike's OI build tracks its own premium and{" "}
        {td?.underlying_symbol ?? "the underlying"}'s move, to read where the
        build-up might find liquidity.
      </p>
    </div>
  );
}

// owner — "step 1m 3m 5m 10m 15m need to ad 30 min and 1 hr": widened from [1,3,5,10,15] —
// the ladder's own "step" control specifically (not the Movers tab's identically-valued
// "recent band", which the owner didn't name), matching the backend's split `_LADDER_STEPS`.
const LADDER_STEPS = [1, 3, 5, 10, 15, 30, 60];
const stepLabel = (m: number) => (m === 60 ? "1h" : `${m}m`);
// owner — "Big OI movers ... scroll view 25 columns check": widened from [3,4,5,6] so a 15m
// step can span the whole 375-minute NSE session (375/15 = 25) in one ladder; the table's own
// `overflow-x-auto` wrapper (below) already scrolls horizontally, this just offers the option.
const LADDER_COLUMNS = [3, 4, 5, 6, 10, 15, 20, 25];

type LadderTier = "big" | "second" | null;

/** Per time column and side: the two strikes with the biggest positive OI Δ
 * (big / second green) and the two with the biggest negative OI Δ (big /
 * second red) — owner: "OI ladder Big green and Second Green Big Red and
 * Second Red". `0` and missing deltas never rank. Returns, per column, a
 * strike -> tier lookup so a cell only needs its own strike and delta. */
function ladderTiersPerColumn(
  rows: OiLadderRow[],
  side: "call" | "put",
  nCols: number,
  skip: boolean[],
): Map<number, LadderTier>[] {
  return Array.from({ length: nCols }, (_, col) => {
    if (skip[col]) return new Map<number, LadderTier>();
    const pos: { strike: number; v: number }[] = [];
    const neg: { strike: number; v: number }[] = [];
    for (const r of rows) {
      const v = r[side][col]?.oi_delta;
      if (v == null || v === 0) continue;
      (v > 0 ? pos : neg).push({ strike: r.strike, v });
    }
    pos.sort((x, y) => y.v - x.v);
    neg.sort((x, y) => x.v - y.v);
    const m = new Map<number, LadderTier>();
    for (const list of [pos, neg]) {
      if (list[0]) m.set(list[0].strike, "big");
      if (list[1]) m.set(list[1].strike, "second");
    }
    return m;
  });
}

/** Opening-noise columns (marks at or before 09:25 IST) are left out of every ranking. */
const isOpeningMark = (iso: string) => hhmm(iso) <= "09:25";

/** Overall (whole-table) ranking per strike: each strike's OI Δ summed across
 * the ranked columns on one side; the two biggest positive totals are green
 * 1 / 2, the two biggest negative totals red 1 / 2. */
function overallStrikeRanks(
  rows: OiLadderRow[],
  side: "call" | "put",
  skip: boolean[],
): Map<number, { up: boolean; rank: 1 | 2 }> {
  const pos: { strike: number; v: number }[] = [];
  const neg: { strike: number; v: number }[] = [];
  for (const r of rows) {
    let sum = 0;
    r[side].forEach((c, i) => {
      if (!skip[i] && c.oi_delta != null) sum += c.oi_delta;
    });
    if (sum > 0) pos.push({ strike: r.strike, v: sum });
    else if (sum < 0) neg.push({ strike: r.strike, v: sum });
  }
  pos.sort((x, y) => y.v - x.v);
  neg.sort((x, y) => x.v - y.v);
  const m = new Map<number, { up: boolean; rank: 1 | 2 }>();
  if (pos[0]) m.set(pos[0].strike, { up: true, rank: 1 });
  if (pos[1]) m.set(pos[1].strike, { up: true, rank: 2 });
  if (neg[0]) m.set(neg[0].strike, { up: false, rank: 1 });
  if (neg[1]) m.set(neg[1].strike, { up: false, rank: 2 });
  return m;
}

/** Row-wise ranking: within ONE strike row and side, the two biggest positive
 * and two biggest negative OI Δ across the period columns (09:25 and earlier
 * excluded). Returns column index -> tier. */
function rowTiers(
  cells: { oi_delta: number | null }[],
  skip: boolean[],
): Map<number, LadderTier> {
  const pos: { i: number; v: number }[] = [];
  const neg: { i: number; v: number }[] = [];
  cells.forEach((c, i) => {
    const v = c.oi_delta;
    if (skip[i] || v == null || v === 0) return;
    (v > 0 ? pos : neg).push({ i, v });
  });
  pos.sort((a, b) => b.v - a.v);
  neg.sort((a, b) => a.v - b.v);
  const m = new Map<number, LadderTier>();
  for (const list of [pos, neg]) {
    if (list[0]) m.set(list[0].i, "big");
    if (list[1]) m.set(list[1].i, "second");
  }
  return m;
}

/** Whole-strike total OI Δ across the ranked columns; ★ on the overall #1. */
function TotalCell({
  cells,
  skip,
  rank,
  align,
}: {
  cells: { oi_delta: number | null }[];
  skip: boolean[];
  rank?: { up: boolean; rank: 1 | 2 };
  align: string;
}) {
  let sum = 0;
  let any = false;
  cells.forEach((c, i) => {
    if (!skip[i] && c.oi_delta != null) {
      sum += c.oi_delta;
      any = true;
    }
  });
  const tone =
    !any || sum === 0
      ? "text-slate-400"
      : sum > 0
        ? "text-emerald-700"
        : "text-rose-700";
  const bg = rank
    ? rank.up
      ? rank.rank === 1
        ? "bg-emerald-200 font-bold"
        : "bg-emerald-50 font-semibold"
      : rank.rank === 1
        ? "bg-rose-200 font-bold"
        : "bg-rose-50 font-semibold"
    : "";
  return (
    <td className={`px-2 py-1 ${align} font-mono ${tone} ${bg}`}>
      {any ? sInt(sum) : DASH}
    </td>
  );
}

/** Strike-column badge, e.g. "CE ▲1" (biggest overall OI build on calls). */
function RankBadge({
  side,
  r,
}: {
  side: "CE" | "PE";
  r?: { up: boolean; rank: 1 | 2 };
}) {
  if (!r) return null;
  const cls = r.up
    ? r.rank === 1
      ? "bg-emerald-200 text-emerald-800"
      : "bg-emerald-50 text-emerald-700"
    : r.rank === 1
      ? "bg-rose-200 text-rose-800"
      : "bg-rose-50 text-rose-700";
  return (
    <span className={`ml-1 rounded px-1 text-[10px] font-semibold ${cls}`}>
      {side} {r.up ? "▲" : "▼"}
      {r.rank}
    </span>
  );
}

/** Text colour always; a stronger background for a column's biggest mover in
 * each direction, a lighter one for the second biggest. */
function ladderCellCls(delta: number | null, tier: LadderTier): string {
  if (delta == null) return "text-slate-300";
  if (delta === 0) return "text-slate-400";
  const up = delta > 0;
  const tone = up ? "text-emerald-600" : "text-rose-600";
  if (tier === "big") {
    return `${tone} font-bold ${up ? "bg-emerald-200" : "bg-rose-200"}`;
  }
  if (tier === "second") {
    return `${tone} font-semibold ${up ? "bg-emerald-50" : "bg-rose-50"}`;
  }
  return tone;
}

type LadderCellData = {
  oi: number | null;
  oi_delta: number | null;
  ltp: number | null;
};

/** A ladder OI-Δ cell with a hover tooltip (owner: "tool tip is a good idea
 * if possible add option price also" — the earlier native `title` on the
 * header only showed the underlying's price and relied on the browser's own
 * tooltip, which is what rendered as a bare "?" `cursor-help` icon with no
 * visible text for the owner; this is a real, always-rendering CSS tooltip
 * instead, per-cell, carrying the option's own LTP too). */
function LadderCell({
  cell,
  tier,
  rowTier,
  mark,
  strike,
  side,
  underlyingSymbol,
  underlyingPx,
  openUpward,
}: {
  cell: LadderCellData;
  tier: LadderTier;
  rowTier: LadderTier;
  mark: string;
  strike: number;
  side: "CE" | "PE";
  underlyingSymbol: string;
  underlyingPx: number | null;
  openUpward?: boolean;
}) {
  // anchored to the cell's own edge rather than centred — a centred tooltip
  // clips against the table's scroll container at the far left/right columns
  // (owner: "tool tip ... not working showing symbol '?'" — the earlier
  // native `title` attempt clipped the same way at the table edges). CE
  // (left half of the ladder) grows rightward from the cell's left edge; PE
  // (right half) grows leftward from the cell's right edge. `openUpward` (the
  // last row) avoids the same clipping vertically, against the table's own
  // scroll container bottom edge.
  const align = side === "CE" ? "left-0" : "right-0";
  const vAlign = openUpward ? "bottom-full mb-1" : "top-full mt-1";
  return (
    <td
      className={`group relative px-2 py-1 text-right font-mono ${ladderCellCls(cell.oi_delta, tier)} ${rowTier && cell.oi_delta ? (cell.oi_delta > 0 ? (rowTier === "big" ? "ring-2 ring-inset ring-emerald-600" : "ring-1 ring-inset ring-emerald-400") : rowTier === "big" ? "ring-2 ring-inset ring-rose-600" : "ring-1 ring-inset ring-rose-400") : ""}`}
    >
      {cell.oi_delta == null ? DASH : sInt(cell.oi_delta)}
      {tier && cell.oi_delta ? (
        <sup className="ml-0.5 text-[9px] font-bold">
          {tier === "big" ? 1 : 2}
        </sup>
      ) : null}
      {rowTier && cell.oi_delta ? (
        <sub className="ml-0.5 text-[9px] font-bold">
          r{rowTier === "big" ? 1 : 2}
        </sub>
      ) : null}
      <div
        className={`pointer-events-none absolute ${align} ${vAlign} z-20 hidden w-max rounded bg-slate-900 px-2 py-1.5 text-left text-[11px] font-normal normal-case text-white shadow-lg group-hover:block`}
      >
        <div className="font-semibold">
          {int(strike)} {side} · {hhmm(mark)}
        </div>
        <div>
          OI {cell.oi == null ? DASH : int(cell.oi)}
          {cell.oi_delta != null && ` (${sInt(cell.oi_delta)})`}
          {cell.oi_delta != null &&
            cell.oi != null &&
            cell.oi - cell.oi_delta > 0 &&
            ` · ${cell.oi_delta >= 0 ? "+" : ""}${((cell.oi_delta / (cell.oi - cell.oi_delta)) * 100).toFixed(2)}%`}
        </div>
        <div>LTP {cell.ltp == null ? DASH : price(cell.ltp)}</div>
        <div className="text-slate-300">
          {underlyingSymbol} {underlyingPx == null ? DASH : price(underlyingPx)}
        </div>
      </div>
    </td>
  );
}

/** Classic CE | strike | PE option-chain layout, but each column is a recent
 * time mark and each cell is that strike/side's OI **change since the column
 * beside it** — owner: "OI Delta only that time change only ... like this
 * one more display option in LTP Trace [/ OI] movers", confirmed via a
 * follow-up as a CE/PE-mirrored ladder (calls read oldest→newest toward the
 * strike column, puts newest→oldest away from it). */
function OiLadderPanel({ underlyingId }: { underlyingId: number }) {
  const [stepMin, setStepMin] = useState(3);
  const [marks, setMarks] = useState(6);
  // an explicit from/to window into today's session (owner 2026-09-29 — "need
  // to set from and to time because track old today"): both empty = the
  // default "N recent columns ending now" mode; both filled = that window
  // instead, and `marks`/the columns buttons above are ignored server-side.
  const [fromTime, setFromTime] = useState("");
  const [toTime, setToTime] = useState("");
  const rangeActive = Boolean(fromTime && toTime);
  const q = useOiLadder(underlyingId, {
    marks,
    stepMin,
    windowUp: 10,
    windowDown: 10,
    fromTime: fromTime || undefined,
    toTime: toTime || undefined,
  });
  const d = q.data;
  const topScroll = useRef<HTMLDivElement>(null);
  const mainScroll = useRef<HTMLDivElement>(null);
  const [scrollW, setScrollW] = useState(0);
  useEffect(() => {
    const el = mainScroll.current;
    if (el) setScrollW(el.scrollWidth);
  }, [d, marks]);
  const syncScroll = (from: "top" | "main") => {
    const a = from === "top" ? topScroll.current : mainScroll.current;
    const b = from === "top" ? mainScroll.current : topScroll.current;
    if (a && b && b.scrollLeft !== a.scrollLeft) b.scrollLeft = a.scrollLeft;
  };
  const skip = d ? d.marks.map(isOpeningMark) : [];
  const ceTiers = d
    ? ladderTiersPerColumn(d.rows, "call", d.marks.length, skip)
    : [];
  const peTiers = d
    ? ladderTiersPerColumn(d.rows, "put", d.marks.length, skip)
    : [];
  const ceOverall = d ? overallStrikeRanks(d.rows, "call", skip) : new Map();
  const peOverall = d ? overallStrikeRanks(d.rows, "put", skip) : new Map();

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-1">
          <span className="text-slate-500">step</span>
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {LADDER_STEPS.map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => setStepMin(b)}
                className={`px-2 py-0.5 ${stepMin === b ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {stepLabel(b)}
              </button>
            ))}
          </div>
        </div>
        <div className={`flex items-center gap-1 ${rangeActive ? "opacity-40" : ""}`}>
          <span className="text-slate-500">columns</span>
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {LADDER_COLUMNS.map((n) => (
              <button
                key={n}
                type="button"
                disabled={rangeActive}
                onClick={() => setMarks(n)}
                className={`px-2 py-0.5 ${marks === n ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {n}
              </button>
            ))}
          </div>
          {rangeActive && <span className="text-slate-400">ignored — using from/to</span>}
        </div>
        <div className="flex items-center gap-1">
          <span className="text-slate-500">from</span>
          <input
            type="time"
            value={fromTime}
            onChange={(e) => setFromTime(e.target.value)}
            className="rounded border border-slate-300 px-1 py-0.5 text-xs"
          />
          <span className="text-slate-500">to</span>
          <input
            type="time"
            value={toTime}
            onChange={(e) => setToTime(e.target.value)}
            className="rounded border border-slate-300 px-1 py-0.5 text-xs"
          />
          {rangeActive && (
            <button
              type="button"
              onClick={() => {
                setFromTime("");
                setToTime("");
              }}
              className="rounded border border-slate-300 px-1.5 py-0.5 text-slate-500 hover:bg-slate-100"
              title="back to the default recent-columns view"
            >
              clear
            </button>
          )}
        </div>
        {d && (
          <span className="text-slate-400">
            expiry {d.expiry} · ATM{" "}
            {d.atm_strike != null ? int(d.atm_strike) : DASH}
          </span>
        )}
      </div>

      {q.isLoading && !d && <Skeleton rows={10} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.rows.length > 0 && (
        <>
          <div
            ref={topScroll}
            onScroll={() => syncScroll("top")}
            className="overflow-x-auto"
            aria-hidden="true"
          >
            <div style={{ width: scrollW, height: 1 }} />
          </div>
          <div
            ref={mainScroll}
            onScroll={() => syncScroll("main")}
            className="overflow-x-auto rounded border border-slate-200"
          >
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-slate-50 text-slate-400">
                <tr>
                  <th
                    colSpan={d.marks.length + 1}
                    className="border-b border-slate-200 px-2 py-1 text-center font-semibold text-emerald-700"
                  >
                    Calls (CE) OI Δ
                  </th>
                  <th className="border-b border-slate-200 px-2 py-1" />
                  <th
                    colSpan={d.marks.length + 1}
                    className="border-b border-slate-200 px-2 py-1 text-center font-semibold text-rose-700"
                  >
                    Puts (PE) OI Δ
                  </th>
                </tr>
                <tr>
                  {d.marks.map((mk) => (
                    <th
                      key={`ce-${mk}`}
                      className="px-2 py-1 text-right font-normal"
                    >
                      {hhmm(mk)}
                    </th>
                  ))}
                  <th
                    className="px-2 py-1 text-right font-semibold text-slate-500"
                    title="whole-strike total of the ranked columns (09:25 and earlier excluded)"
                  >
                    Σ
                  </th>
                  <th className="px-2 py-1 text-center font-semibold text-slate-500">
                    strike
                  </th>
                  <th
                    className="px-2 py-1 text-left font-semibold text-slate-500"
                    title="whole-strike total of the ranked columns (09:25 and earlier excluded)"
                  >
                    Σ
                  </th>
                  {[...d.marks].reverse().map((mk) => (
                    <th
                      key={`pe-${mk}`}
                      className="px-2 py-1 text-right font-normal"
                    >
                      {hhmm(mk)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...d.rows].reverse().map((r, rowIdx, rowsArr) => {
                  const isAtm =
                    d.atm_strike != null && r.strike === d.atm_strike;
                  const ceRow = rowTiers(r.call, skip);
                  const peRow = rowTiers(r.put, skip);
                  const openUpward = rowIdx === rowsArr.length - 1; // last row -> avoid clipping below
                  return (
                    <tr key={r.strike} className={isAtm ? "bg-amber-50" : ""}>
                      {r.call.map((c, i) => (
                        <LadderCell
                          key={i}
                          cell={c}
                          rowTier={ceRow.get(i) ?? null}
                          tier={ceTiers[i]?.get(r.strike) ?? null}
                          mark={d.marks[i]}
                          strike={r.strike}
                          side="CE"
                          underlyingSymbol={d.underlying_symbol}
                          underlyingPx={d.underlying_at_marks[i]}
                          openUpward={openUpward}
                        />
                      ))}
                      <TotalCell
                        cells={r.call}
                        skip={skip}
                        rank={ceOverall.get(r.strike)}
                        align="text-right"
                      />
                      <td
                        className={`px-2 py-1 text-center font-semibold ${isAtm ? "text-amber-800" : "text-slate-700"}`}
                      >
                        {int(r.strike)}
                        <RankBadge side="CE" r={ceOverall.get(r.strike)} />
                        <RankBadge side="PE" r={peOverall.get(r.strike)} />
                      </td>
                      <TotalCell
                        cells={r.put}
                        skip={skip}
                        rank={peOverall.get(r.strike)}
                        align="text-left"
                      />
                      {[...r.put].reverse().map((c, i) => {
                        const origCol = r.put.length - 1 - i;
                        return (
                          <LadderCell
                            key={i}
                            cell={c}
                            rowTier={peRow.get(origCol) ?? null}
                            tier={peTiers[origCol]?.get(r.strike) ?? null}
                            mark={d.marks[origCol]}
                            strike={r.strike}
                            side="PE"
                            underlyingSymbol={d.underlying_symbol}
                            underlyingPx={d.underlying_at_marks[origCol]}
                            openUpward={openUpward}
                          />
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
      {d && d.rows.length === 0 && (
        <p className="text-sm text-slate-400">{DASH} no strikes in range.</p>
      )}
      <p className="text-[11px] text-slate-500">
        Each cell is <b>OI Δ</b> — the change from the column beside it, not a
        running total — read left→right on the Calls side (oldest → newest) and
        right→left on the Puts side (mirrored, newest closest to the strike
        column), the classic CE | strike | PE chain layout. Highlighted row =
        ATM; in each column and side the two biggest increases get a strong /
        light green background and the two biggest decreases a strong / light
        red one. The strike column also badges the overall (summed across
        columns) top two build-ups ▲1 / ▲2 and unwinds ▼1 / ▼2 per side. Columns
        at or before 09:25 are ignored in all rankings. Hover any cell for its
        raw OI, that option's own LTP, and{" "}
        {d?.underlying_symbol ?? "the underlying"}'s LTP at that instant.{" "}
        <b>step</b> sets the minutes between columns; <b>columns</b> sets how
        many. Set <b>from</b> / <b>to</b> to look at a specific stretch of
        today's session instead of the default recent columns —{" "}
        <b>columns</b> is then ignored, the range/step decide how many.
        Positioning only, no BUY/SELL.
      </p>
    </div>
  );
}

/** Same CE | strike | PE ladder layout as the OI ladder, but each cell is the
 * option's **intrinsic value** at that time mark instead of an OI change —
 * owner: "Premium of all strikes", refined same day to "i need only
 * intrinic value only" (not the raw premium, which also carries time
 * value). Intrinsic is derived from the strike and the underlying's own LTP
 * at that mark (both already in the `/oi-ladder` response) rather than a
 * second endpoint call; no rank/tier badges here, just the value itself
 * colour-coded against the mark right before it. */
function PremiumLadderPanel({ underlyingId }: { underlyingId: number }) {
  const [stepMin, setStepMin] = useState(3);
  const [marks, setMarks] = useState(6);
  const [fromTime, setFromTime] = useState("");
  const [toTime, setToTime] = useState("");
  // owner — "no need of CE SIDE and PE Side all in merge ... when we click
  // box merge it": one column per mark, CE+PE time value added together,
  // instead of the two mirrored sides — across every mark, not just the
  // latest (the CE+PE column already did latest-only).
  const [merged, setMerged] = useState(false);
  const rangeActive = Boolean(fromTime && toTime);
  const q = useOiLadder(underlyingId, {
    marks,
    stepMin,
    windowUp: 10,
    windowDown: 10,
    fromTime: fromTime || undefined,
    toTime: toTime || undefined,
  });
  const d = q.data;
  const topScroll = useRef<HTMLDivElement>(null);
  const mainScroll = useRef<HTMLDivElement>(null);
  const [scrollW, setScrollW] = useState(0);
  useEffect(() => {
    const el = mainScroll.current;
    if (el) setScrollW(el.scrollWidth);
  }, [d, marks]);
  const syncScroll = (from: "top" | "main") => {
    const a = from === "top" ? topScroll.current : mainScroll.current;
    const b = from === "top" ? mainScroll.current : topScroll.current;
    if (a && b && b.scrollLeft !== a.scrollLeft) b.scrollLeft = a.scrollLeft;
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-1">
          <span className="text-slate-500">step</span>
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {LADDER_STEPS.map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => setStepMin(b)}
                className={`px-2 py-0.5 ${stepMin === b ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {stepLabel(b)}
              </button>
            ))}
          </div>
        </div>
        <div className={`flex items-center gap-1 ${rangeActive ? "opacity-40" : ""}`}>
          <span className="text-slate-500">columns</span>
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {LADDER_COLUMNS.map((n) => (
              <button
                key={n}
                type="button"
                disabled={rangeActive}
                onClick={() => setMarks(n)}
                className={`px-2 py-0.5 ${marks === n ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {n}
              </button>
            ))}
          </div>
          {rangeActive && <span className="text-slate-400">ignored — using from/to</span>}
        </div>
        <div className="flex items-center gap-1">
          <span className="text-slate-500">from</span>
          <input
            type="time"
            value={fromTime}
            onChange={(e) => setFromTime(e.target.value)}
            className="rounded border border-slate-300 px-1 py-0.5 text-xs"
          />
          <span className="text-slate-500">to</span>
          <input
            type="time"
            value={toTime}
            onChange={(e) => setToTime(e.target.value)}
            className="rounded border border-slate-300 px-1 py-0.5 text-xs"
          />
          {rangeActive && (
            <button
              type="button"
              onClick={() => {
                setFromTime("");
                setToTime("");
              }}
              className="rounded border border-slate-300 px-1.5 py-0.5 text-slate-500 hover:bg-slate-100"
              title="back to the default recent-columns view"
            >
              clear
            </button>
          )}
        </div>
        <label className="flex items-center gap-1 text-slate-500">
          <input
            type="checkbox"
            checked={merged}
            onChange={(e) => setMerged(e.target.checked)}
          />
          merge CE+PE
        </label>
        {d && (
          <span className="text-slate-400">
            expiry {d.expiry} · ATM{" "}
            {d.atm_strike != null ? int(d.atm_strike) : DASH}
          </span>
        )}
      </div>

      {q.isLoading && !d && <Skeleton rows={10} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && d.rows.length > 0 && !merged && (
        <>
          <div
            ref={topScroll}
            onScroll={() => syncScroll("top")}
            className="overflow-x-auto"
            aria-hidden="true"
          >
            <div style={{ width: scrollW, height: 1 }} />
          </div>
          <div
            ref={mainScroll}
            onScroll={() => syncScroll("main")}
            className="overflow-x-auto rounded border border-slate-200"
          >
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-slate-50 text-slate-400">
                <tr>
                  <th
                    colSpan={d.marks.length}
                    className="border-b border-slate-200 px-2 py-1 text-center font-semibold text-emerald-700"
                  >
                    Calls (CE) time value
                  </th>
                  <th className="border-b border-slate-200 px-2 py-1" colSpan={2} />
                  <th
                    colSpan={d.marks.length}
                    className="border-b border-slate-200 px-2 py-1 text-center font-semibold text-rose-700"
                  >
                    Puts (PE) time value
                  </th>
                </tr>
                <tr>
                  {d.marks.map((mk) => (
                    <th key={`ce-${mk}`} className="px-2 py-1 text-right font-normal">
                      {hhmm(mk)}
                    </th>
                  ))}
                  <th className="px-2 py-1 text-center font-semibold text-slate-500">
                    strike
                  </th>
                  <th
                    className="px-2 py-1 text-center font-semibold text-slate-500"
                    title="CE time value + PE time value, latest mark only — the same figures shown in the grid, added"
                  >
                    CE+PE (time value)
                  </th>
                  {[...d.marks].reverse().map((mk) => (
                    <th key={`pe-${mk}`} className="px-2 py-1 text-right font-normal">
                      {hhmm(mk)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...d.rows].reverse().map((r, rowIdx, rowsArr) => {
                  const isAtm = d.atm_strike != null && r.strike === d.atm_strike;
                  const openUpward = rowIdx === rowsArr.length - 1;
                  return (
                    <tr key={r.strike} className={isAtm ? "bg-amber-50" : ""}>
                      {r.call.map((c, i) => (
                        <PremiumCell
                          key={i}
                          cell={c}
                          prevCell={i > 0 ? r.call[i - 1] ?? null : null}
                          prevUnderlyingPx={i > 0 ? d.underlying_at_marks[i - 1] ?? null : null}
                          mark={d.marks[i]}
                          strike={r.strike}
                          side="CE"
                          underlyingSymbol={d.underlying_symbol}
                          underlyingPx={d.underlying_at_marks[i]}
                          openUpward={openUpward}
                        />
                      ))}
                      <td
                        className={`px-2 py-1 text-center font-semibold ${isAtm ? "text-amber-800" : "text-slate-700"}`}
                      >
                        {int(r.strike)}
                      </td>
                      <StraddleCell
                        call={r.call}
                        put={r.put}
                        strike={r.strike}
                        latestUnderlyingPx={d.underlying_at_marks[d.underlying_at_marks.length - 1] ?? null}
                        openUpward={openUpward}
                      />
                      {[...r.put].reverse().map((c, i) => {
                        const origCol = r.put.length - 1 - i;
                        return (
                          <PremiumCell
                            key={i}
                            cell={c}
                            prevCell={origCol > 0 ? r.put[origCol - 1] ?? null : null}
                            prevUnderlyingPx={
                              origCol > 0 ? d.underlying_at_marks[origCol - 1] ?? null : null
                            }
                            mark={d.marks[origCol]}
                            strike={r.strike}
                            side="PE"
                            underlyingSymbol={d.underlying_symbol}
                            underlyingPx={d.underlying_at_marks[origCol]}
                            openUpward={openUpward}
                          />
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
      {d && d.rows.length > 0 && merged && (
        <>
          <div
            ref={topScroll}
            onScroll={() => syncScroll("top")}
            className="overflow-x-auto"
            aria-hidden="true"
          >
            <div style={{ width: scrollW, height: 1 }} />
          </div>
          <div
            ref={mainScroll}
            onScroll={() => syncScroll("main")}
            className="overflow-x-auto rounded border border-slate-200"
          >
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-slate-50 text-slate-400">
                <tr>
                  <th className="border-b border-slate-200 px-2 py-1" />
                  <th
                    colSpan={d.marks.length}
                    className="border-b border-slate-200 px-2 py-1 text-center font-semibold text-slate-600"
                  >
                    Time value — CE+PE merged
                  </th>
                </tr>
                <tr>
                  <th className="px-2 py-1 text-center font-semibold text-slate-500">
                    strike
                  </th>
                  {d.marks.map((mk) => (
                    <th key={`m-${mk}`} className="px-2 py-1 text-right font-normal">
                      {hhmm(mk)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {[...d.rows].reverse().map((r, rowIdx, rowsArr) => {
                  const isAtm = d.atm_strike != null && r.strike === d.atm_strike;
                  const openUpward = rowIdx === rowsArr.length - 1;
                  return (
                    <tr key={r.strike} className={isAtm ? "bg-amber-50" : ""}>
                      <td
                        className={`px-2 py-1 text-center font-semibold ${isAtm ? "text-amber-800" : "text-slate-700"}`}
                      >
                        {int(r.strike)}
                      </td>
                      {d.marks.map((mk, i) => (
                        <MergedCell
                          key={i}
                          call={r.call[i] ?? null}
                          put={r.put[i] ?? null}
                          prevCall={i > 0 ? r.call[i - 1] ?? null : null}
                          prevPut={i > 0 ? r.put[i - 1] ?? null : null}
                          mark={mk}
                          strike={r.strike}
                          underlyingSymbol={d.underlying_symbol}
                          underlyingPx={d.underlying_at_marks[i] ?? null}
                          prevUnderlyingPx={i > 0 ? d.underlying_at_marks[i - 1] ?? null : null}
                          openUpward={openUpward}
                        />
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
      {d && d.rows.length === 0 && (
        <p className="text-sm text-slate-400">{DASH} no strikes in range.</p>
      )}
      <p className="text-[11px] text-slate-500">
        Each cell is that option's <b>time value</b> at that time mark —
        premium (LTP) minus intrinsic value (CE max(underlying − strike, 0),
        PE max(strike − underlying, 0)); read left→right on the Calls side
        (oldest → newest) and right→left on the Puts side (mirrored, newest
        closest to the strike column), the classic CE | strike | PE chain
        layout. Colour shows the move from the mark right before it (green
        up, rose down); the first column of a window has nothing to compare
        against. Highlighted row = ATM. Hover any cell for that option's raw
        premium (LTP) and its own intrinsic value, raw OI, and{" "}
        {d?.underlying_symbol ?? "the underlying"}'s LTP at that instant.{" "}
        <b>step</b> sets the minutes between columns; <b>columns</b> sets how
        many. Set <b>from</b> / <b>to</b> to look at a specific stretch of
        today's session instead — <b>columns</b> is then ignored. The{" "}
        <b>CE+PE (time value)</b> column beside the strike adds that
        strike's CE and PE time value — the same figures shown in the grid
        above, the latest mark only, not a ladder, no history. Tick{" "}
        <b>merge CE+PE</b> to drop the separate Calls/Puts sides entirely and
        see that same CE+PE addition across every time mark instead of just
        the latest one. Descriptive only, no signal, no BUY/SELL.
      </p>
    </div>
  );
}

/** Intrinsic value: CE max(spot − strike, 0), PE max(strike − spot, 0), from
 * the underlying's own LTP at that mark (already carried by the ladder
 * response) — no new data needed. Time value (shown in the ladder itself,
 * per the owner — "need time value only LTP and IV in mouse over") is just
 * premium (LTP) minus this. */
function intrinsicValue(
  side: "CE" | "PE",
  strike: number,
  spot: number | null,
): number | null {
  if (spot == null) return null;
  return Math.max(side === "CE" ? spot - strike : strike - spot, 0);
}

/** A time-value ladder cell, coloured by the move since the column before
 * it, with a hover tooltip breaking out the raw premium (LTP) and the
 * intrinsic value it was derived from, plus the same raw-OI /
 * underlying-LTP detail as the OI ladder's own cell. */
function PremiumCell({
  cell,
  prevCell,
  prevUnderlyingPx,
  mark,
  strike,
  side,
  underlyingSymbol,
  underlyingPx,
  openUpward,
}: {
  cell: LadderCellData;
  prevCell: LadderCellData | null;
  prevUnderlyingPx: number | null;
  mark: string;
  strike: number;
  side: "CE" | "PE";
  underlyingSymbol: string;
  underlyingPx: number | null;
  openUpward?: boolean;
}) {
  const iv = intrinsicValue(side, strike, underlyingPx);
  const prevIv = intrinsicValue(side, strike, prevUnderlyingPx);
  const timeValue = iv != null && cell.ltp != null ? cell.ltp - iv : null;
  const prevTimeValue =
    prevIv != null && prevCell?.ltp != null ? prevCell.ltp - prevIv : null;
  const delta =
    timeValue != null && prevTimeValue != null ? timeValue - prevTimeValue : null;
  const tone =
    delta == null || delta === 0
      ? "text-slate-500"
      : delta > 0
        ? "text-emerald-600 font-semibold"
        : "text-rose-600 font-semibold";
  const align = side === "CE" ? "left-0" : "right-0";
  const vAlign = openUpward ? "bottom-full mb-1" : "top-full mt-1";
  return (
    <td className={`group relative px-2 py-1 text-right font-mono ${tone}`}>
      {timeValue == null ? DASH : price(timeValue)}
      <div
        className={`pointer-events-none absolute ${align} ${vAlign} z-20 hidden w-max rounded bg-slate-900 px-2 py-1.5 text-left text-[11px] font-normal normal-case text-white shadow-lg group-hover:block`}
      >
        <div className="font-semibold">
          {int(strike)} {side} · {hhmm(mark)}
        </div>
        <div>
          Time value {timeValue == null ? DASH : price(timeValue)}
          {delta != null && ` (${sPrice(delta)})`}
        </div>
        <div>
          LTP {cell.ltp == null ? DASH : price(cell.ltp)} · IV{" "}
          {iv == null ? DASH : price(iv)}
        </div>
        <div>OI {cell.oi == null ? DASH : int(cell.oi)}</div>
        <div className="text-slate-300">
          {underlyingSymbol} {underlyingPx == null ? DASH : price(underlyingPx)}
        </div>
      </div>
    </td>
  );
}

/** Owner — "Near by strike need to add both the premium latest one enough
 * mean CE+ PE", then corrected same day — "Dont need CE+PE Latest i need
 * only Time value whats whown in grid that addition only": not raw LTP, the
 * same **time value** figures the grid itself shows (each `PremiumCell`),
 * CE + PE, latest mark only — not a ladder, no history. */
function StraddleCell({
  call,
  put,
  strike,
  latestUnderlyingPx,
  openUpward,
}: {
  call: LadderCellData[];
  put: LadderCellData[];
  strike: number;
  latestUnderlyingPx: number | null;
  openUpward?: boolean;
}) {
  const ceLtp = call.length ? call[call.length - 1]?.ltp ?? null : null;
  const peLtp = put.length ? put[put.length - 1]?.ltp ?? null : null;
  const ceIv = intrinsicValue("CE", strike, latestUnderlyingPx);
  const peIv = intrinsicValue("PE", strike, latestUnderlyingPx);
  const ceTv = ceLtp != null && ceIv != null ? ceLtp - ceIv : null;
  const peTv = peLtp != null && peIv != null ? peLtp - peIv : null;
  const sum = ceTv != null && peTv != null ? ceTv + peTv : null;
  const vAlign = openUpward ? "bottom-full mb-1" : "top-full mt-1";
  return (
    <td className="group relative px-2 py-1 text-center font-mono font-semibold text-slate-700">
      {sum == null ? DASH : price(sum)}
      <div
        className={`pointer-events-none absolute left-1/2 -translate-x-1/2 ${vAlign} z-20 hidden w-max rounded bg-slate-900 px-2 py-1.5 text-left text-[11px] font-normal normal-case text-white shadow-lg group-hover:block`}
      >
        <div className="font-semibold">Time value, latest mark only</div>
        <div>CE {ceTv == null ? DASH : price(ceTv)}</div>
        <div>PE {peTv == null ? DASH : price(peTv)}</div>
        <div>Sum {sum == null ? DASH : price(sum)}</div>
      </div>
    </td>
  );
}

/** Time value of this strike's own CE + PE option together, one cell per
 * time mark — owner: "no need of CE SIDE and PE Side ... all in merge ...
 * when we click box merge it". Same time-value math as `PremiumCell`, just
 * added across both sides at each mark instead of shown side by side. */
function MergedCell({
  call,
  put,
  prevCall,
  prevPut,
  mark,
  strike,
  underlyingSymbol,
  underlyingPx,
  prevUnderlyingPx,
  openUpward,
}: {
  call: LadderCellData | null;
  put: LadderCellData | null;
  prevCall: LadderCellData | null;
  prevPut: LadderCellData | null;
  mark: string;
  strike: number;
  underlyingSymbol: string;
  underlyingPx: number | null;
  prevUnderlyingPx: number | null;
  openUpward?: boolean;
}) {
  const ceIv = intrinsicValue("CE", strike, underlyingPx);
  const peIv = intrinsicValue("PE", strike, underlyingPx);
  const ceTv = call?.ltp != null && ceIv != null ? call.ltp - ceIv : null;
  const peTv = put?.ltp != null && peIv != null ? put.ltp - peIv : null;
  const sum = ceTv != null && peTv != null ? ceTv + peTv : null;

  const prevCeIv = intrinsicValue("CE", strike, prevUnderlyingPx);
  const prevPeIv = intrinsicValue("PE", strike, prevUnderlyingPx);
  const prevCeTv = prevCall?.ltp != null && prevCeIv != null ? prevCall.ltp - prevCeIv : null;
  const prevPeTv = prevPut?.ltp != null && prevPeIv != null ? prevPut.ltp - prevPeIv : null;
  const prevSum = prevCeTv != null && prevPeTv != null ? prevCeTv + prevPeTv : null;
  const delta = sum != null && prevSum != null ? sum - prevSum : null;

  const tone =
    delta == null || delta === 0
      ? "text-slate-500"
      : delta > 0
        ? "text-emerald-600 font-semibold"
        : "text-rose-600 font-semibold";
  const vAlign = openUpward ? "bottom-full mb-1" : "top-full mt-1";
  return (
    <td className={`group relative px-2 py-1 text-right font-mono ${tone}`}>
      {sum == null ? DASH : price(sum)}
      <div
        className={`pointer-events-none absolute left-1/2 -translate-x-1/2 ${vAlign} z-20 hidden w-max rounded bg-slate-900 px-2 py-1.5 text-left text-[11px] font-normal normal-case text-white shadow-lg group-hover:block`}
      >
        <div className="font-semibold">
          {int(strike)} CE+PE · {hhmm(mark)}
        </div>
        <div>
          Time value {sum == null ? DASH : price(sum)}
          {delta != null && ` (${sPrice(delta)})`}
        </div>
        <div>CE {ceTv == null ? DASH : price(ceTv)}</div>
        <div>PE {peTv == null ? DASH : price(peTv)}</div>
        <div className="text-slate-300">
          {underlyingSymbol} {underlyingPx == null ? DASH : price(underlyingPx)}
        </div>
      </div>
    </td>
  );
}

export function OiMovers() {
  const { id } = useParams();
  const uid = Number(id);
  const inst = useInstrument(uid);
  const [band, setBand] = useState(15);
  const [mny, setMny] = useState<string[]>([]);
  const [searchParams] = useSearchParams();
  const initialTab = searchParams.get("tab");
  const [tab, setTab] = useState<"movers" | "trace" | "ladder" | "premium">(
    initialTab === "trace" || initialTab === "ladder" || initialTab === "premium"
      ? initialTab
      : "movers",
  );
  const [sel, setSel] = useState<Selected | null>(null);
  const q = useOiMovers(uid, { top: 15, timeBand: band, moneyness: mny });
  const d = q.data;

  const toggleMny = (m: string) =>
    setMny((s) => (s.includes(m) ? s.filter((x) => x !== m) : [...s, m]));

  const candidates: OiMover[] = d
    ? [...d.added, ...d.reduced].filter(
        (r, i, arr) =>
          arr.findIndex(
            (x) => x.strike === r.strike && x.option_type === r.option_type,
          ) === i,
      )
    : [];
  // default the trace tab to today's top OI add until the user picks one explicitly
  const effectiveSel: Selected | null =
    sel ??
    (d && d.added.length > 0
      ? {
          strike: d.added[0].strike,
          option_type: d.added[0].option_type as "CE" | "PE",
        }
      : null);
  const selectMover = (r: OiMover) => {
    setSel({ strike: r.strike, option_type: r.option_type as "CE" | "PE" });
    setTab("trace");
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-lg font-bold">
          Big OI movers —{" "}
          {inst.data?.symbol ?? inst.data?.contract_key ?? `#${uid}`}
          <span className="ml-2 text-xs font-normal text-slate-500">
            options only
          </span>
          <LastUpdated
            q={q}
            asOf={d?.as_of}
            className="ml-2 align-middle font-normal"
          />
        </h1>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {(["movers", "trace", "ladder", "premium"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={`px-2 py-0.5 ${tab === t ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {t === "movers"
                  ? "Movers"
                  : t === "trace"
                    ? "LTP trace"
                    : t === "ladder"
                      ? "OI ladder"
                      : "Time value of all strikes"}
              </button>
            ))}
          </div>
          {tab === "movers" && (
            <>
              <div className="flex items-center gap-1">
                <span className="text-slate-500">recent band</span>
                <div className="inline-flex overflow-hidden rounded border border-slate-300">
                  {TIME_BANDS.map((b) => (
                    <button
                      key={b}
                      type="button"
                      onClick={() => setBand(b)}
                      className={`px-2 py-0.5 ${band === b ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}
                    >
                      {b}m
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-slate-500">moneyness</span>
                {MONEYNESS.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => toggleMny(o.id)}
                    className={`rounded border px-1.5 py-0.5 ${
                      mny.includes(o.id)
                        ? "border-slate-800 bg-slate-800 text-white"
                        : "border-slate-300 text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    {o.label}
                  </button>
                ))}
                {mny.length > 0 && (
                  <button
                    type="button"
                    className="text-slate-400 underline"
                    onClick={() => setMny([])}
                  >
                    all
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      {q.isLoading && !d && <Skeleton rows={10} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && tab === "movers" && (
        <>
          <Panel
            title="Context"
            right={<Badge tone="muted">positioning labels — no BUY/SELL</Badge>}
          >
            <StatGrid
              rows={[
                ["Spot / expiry", `${price(d.spot)} · ${d.expiry}`],
                [
                  "PCR (OI) / max-pain",
                  `${d.pcr_oi_now == null ? DASH : num(d.pcr_oi_now, 2)} · ${d.max_pain_now == null ? DASH : int(d.max_pain_now)}`,
                ],
                [
                  "Support / resistance strike",
                  `${d.support_strike == null ? DASH : int(d.support_strike)} · ${d.resistance_strike == null ? DASH : int(d.resistance_strike)}`,
                ],
                [
                  "Net ΔOI (CE / PE)",
                  <span key="n">
                    <span
                      className={
                        d.net_ce_oi_change >= 0
                          ? "text-emerald-600"
                          : "text-rose-600"
                      }
                    >
                      {sInt(d.net_ce_oi_change)}
                    </span>{" "}
                    /{" "}
                    <span
                      className={
                        d.net_pe_oi_change >= 0
                          ? "text-emerald-600"
                          : "text-rose-600"
                      }
                    >
                      {sInt(d.net_pe_oi_change)}
                    </span>{" "}
                    <span className="text-slate-400">
                      · fresh OI on {d.crowded_side.toLowerCase()}
                    </span>
                  </span>,
                ],
                [
                  "As of",
                  `${d.as_of.slice(11, 16)} · Δ${d.recent_window_min}m = last ${d.recent_window_min} min`,
                ],
              ]}
            />
          </Panel>

          <div className="space-y-4">
            <Panel title={`OI added — top ${d.top}`}>
              <CePeBoxes
                rows={d.added}
                recentMin={d.recent_window_min}
                onSelect={selectMover}
              />
            </Panel>
            <Panel title={`OI reduced — top ${d.top}`}>
              <CePeBoxes
                rows={d.reduced}
                recentMin={d.recent_window_min}
                onSelect={selectMover}
              />
            </Panel>
          </div>
          <p className="text-[11px] text-slate-500">
            Split by <b>session</b> ΔOI (from today's open); click the{" "}
            <b>Δ session</b> / <b>Δ{d.recent_window_min}m</b> headers to
            re-rank, or a <b>strike</b> to open its LTP trace.
            <b> LTP Δ%</b> is the premium change versus today's open, with the
            last-{d.recent_window_min}-min change shown small when it diverges.
            The <b>buildup</b> chip is the
            <i> session</i> read (so "added" rows are always a *buildup*,
            "reduced" a *unwinding / covering*): long/short buildup = OI rising
            with premium up/down; long unwinding / short covering = OI falling
            with premium down/up. A <b>now:</b> tag appears when the last{" "}
            {d.recent_window_min} min diverges — the day's build accelerating or
            reversing. Positioning only, no BUY/SELL.
          </p>
        </>
      )}

      {tab === "trace" && (
        <Panel
          title="Strike LTP trace"
          right={<Badge tone="muted">raw time/price — no signal</Badge>}
        >
          <LtpTracePanel
            underlyingId={uid}
            candidates={candidates}
            sel={effectiveSel}
            onSelectChange={setSel}
          />
        </Panel>
      )}

      {tab === "ladder" && (
        <Panel
          title="OI ladder — CE / PE by time"
          right={<Badge tone="muted">OI change only — no signal</Badge>}
        >
          <OiLadderPanel underlyingId={uid} />
        </Panel>
      )}

      {tab === "premium" && (
        <Panel
          title="Time value of all strikes — CE / PE by time"
          right={<Badge tone="muted">time value only — no signal</Badge>}
        >
          <PremiumLadderPanel underlyingId={uid} />
        </Panel>
      )}
    </div>
  );
}
