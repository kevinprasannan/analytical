/** Market structure — swing HH/HL/LH/LL + Change of Character (COC) /
 * Change of Structure (COS) (docs/05 §9h, docs/07 §4.25).
 *
 * Bullish structure tracks the last Higher Low (HL); a candle **close**
 * below it is a bearish COC — a warning, not yet a confirmed reversal. If a
 * Lower High (LH) and then a Lower Low (LL) follow, that's a bearish COS —
 * the tracked bias flips. The bearish case mirrors it (close above the last
 * Lower High = bullish COC; HL then HH = bullish COS). Close-based, not
 * wick-based. 5m / 15m / 30m / 1h / 4h / 1D — 30m folded from 5m, 4h folded
 * from 1h (neither is a native timeframe in this app). Computed on read;
 * descriptive — not a signal, no BUY/SELL. */
import { useStructureGrid } from "@/api/queries";
import { Panel, ProblemError, Skeleton } from "@/components/primitives";
import type { StructureColumn, StructureRead } from "@/api/generated/schema";
import { DASH, num, price } from "@/lib/format";

const BIAS_TONE: Record<string, string> = {
  BULLISH: "text-emerald-600",
  BEARISH: "text-rose-600",
  NEUTRAL: "text-slate-400",
};

const BIAS_LABEL: Record<string, string> = {
  BULLISH: "bullish",
  BEARISH: "bearish",
  NEUTRAL: "neutral (too early)",
};

const HEAD_TINT: Record<string, string> = {
  BULLISH: "bg-emerald-50 border-emerald-300",
  BEARISH: "bg-rose-50 border-rose-300",
};

function istTime(ts: string | null): string {
  if (!ts) return DASH;
  return new Date(ts).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function Head({ c }: { c: StructureColumn }) {
  const r = c.read;
  const tint = (r && HEAD_TINT[r.bias]) || "border-slate-200";
  return (
    <th className={`border-b-2 px-2 py-1.5 text-left align-bottom ${tint}`}>
      <div className="font-semibold text-slate-700">{c.timeframe}</div>
      {c.status === "OK" && r ? (
        <div className={`font-normal text-[11px] ${BIAS_TONE[r.bias] ?? "text-slate-400"}`}>
          {BIAS_LABEL[r.bias] ?? r.bias.toLowerCase()}
        </div>
      ) : (
        <div className="font-normal text-[11px] text-slate-400">
          {c.status === "NOT_APPLICABLE" ? "n/a" : "insufficient"}
        </div>
      )}
    </th>
  );
}

function PendingCell({ r }: { r: StructureRead | null }) {
  if (!r) return <td className="px-2 py-1 text-slate-300">{DASH}</td>;
  if (!r.pending_coc) return <td className="px-2 py-1 text-slate-300">{DASH}</td>;
  const up = r.pending_coc === "BULLISH";
  return (
    <td className="px-2 py-1 align-top">
      <div className={`font-medium ${up ? "text-emerald-600" : "text-rose-600"}`}>
        COC → {r.pending_coc.toLowerCase()}
      </div>
      <div className="text-[11px] text-slate-400">awaiting COS · {istTime(r.pending_coc_ts)}</div>
    </td>
  );
}

function LastEventCell({ r }: { r: StructureRead | null }) {
  if (!r || !r.last_event) return <td className="px-2 py-1 text-slate-300">{DASH}</td>;
  const e = r.last_event;
  const up = e.direction === "BULLISH";
  const tone = up ? "text-emerald-600" : "text-rose-600";
  return (
    <td className="px-2 py-1 align-top">
      <div className={`font-medium ${tone}`}>
        {e.kind} · {e.direction.toLowerCase()}
      </div>
      <div className="text-[11px] text-slate-400">
        level {price(e.level)} · close {price(e.price)} · {istTime(e.ts)}
      </div>
    </td>
  );
}

function LevelsCell({ r }: { r: StructureRead | null }) {
  if (!r) return <td className="px-2 py-1 text-slate-300">{DASH}</td>;
  return (
    <td className="px-2 py-1 align-top font-mono text-[11px]">
      <div>
        <span className="text-emerald-600">HH</span> {r.last_hh != null ? price(r.last_hh) : DASH}
        {"  "}
        <span className="text-emerald-700">HL</span> {r.last_hl != null ? price(r.last_hl) : DASH}
      </div>
      <div>
        <span className="text-rose-600">LH</span> {r.last_lh != null ? price(r.last_lh) : DASH}
        {"  "}
        <span className="text-rose-700">LL</span> {r.last_ll != null ? price(r.last_ll) : DASH}
      </div>
    </td>
  );
}

function SwingsCell({ r }: { r: StructureRead | null }) {
  if (!r || r.swings.length === 0) return <td className="px-2 py-1 text-slate-300">{DASH}</td>;
  return (
    <td className="px-2 py-1 align-top">
      <div className="flex flex-wrap gap-1">
        {r.swings.slice(0, 6).map((s, i) => (
          <span
            key={i}
            className={`rounded px-1 text-[11px] ${
              s.label === "HH" || s.label === "HL"
                ? "bg-emerald-50 text-emerald-700"
                : s.label === "LH" || s.label === "LL"
                  ? "bg-rose-50 text-rose-700"
                  : "bg-slate-50 text-slate-500"
            }`}
          >
            {s.label ?? "·"} {num(s.price, 0)}
          </span>
        ))}
      </div>
    </td>
  );
}

export function StructureGridPanel({ instrumentId }: { instrumentId: number }) {
  const q = useStructureGrid(instrumentId);
  const d = q.data;
  const applicable = d?.columns.some((c) => c.status !== "NOT_APPLICABLE");

  return (
    <Panel
      title="Market structure — 5m / 15m / 30m / 1h / 4h / 1D"
      right={
        d && <span className="font-mono text-xs text-slate-500">module {d.structure_version}</span>
      }
    >
      <p className="mb-2 max-w-3xl text-sm text-slate-500">
        Swing highs/lows classified <b>HH</b> / <b>HL</b> / <b>LH</b> / <b>LL</b> against the prior
        swing of the same side. A bullish structure tracks the last <b>HL</b> — a candle{" "}
        <b>close</b> below it is a <b>Change of Character (COC)</b>, a warning, not yet a confirmed
        reversal; a <b>Lower High</b> then <b>Lower Low</b> that follow confirm the{" "}
        <b>Change of Structure (COS)</b> and flip the tracked bias. The bearish case mirrors it.
        Close-based, not wick-based. Descriptive — not a signal, no BUY/SELL.
      </p>

      {q.isLoading && !d && <Skeleton rows={6} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {d && !applicable && (
        <p className="text-sm text-slate-500">{DASH} Market structure runs on the INDEX / FUTURE series.</p>
      )}

      {d && applicable && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs tabular-nums">
            <thead>
              <tr>
                <th className="border-b-2 border-slate-200 px-2 py-1.5 text-left" />
                {d.columns.map((c) => (
                  <Head key={c.timeframe} c={c} />
                ))}
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-slate-50">
                <td className="px-2 py-1 text-slate-500">pending COC</td>
                {d.columns.map((c) => (
                  <PendingCell key={c.timeframe} r={c.status === "OK" ? c.read : null} />
                ))}
              </tr>
              <tr className="border-b border-slate-50">
                <td className="px-2 py-1 text-slate-500">last event</td>
                {d.columns.map((c) => (
                  <LastEventCell key={c.timeframe} r={c.status === "OK" ? c.read : null} />
                ))}
              </tr>
              <tr className="border-b border-slate-50">
                <td className="px-2 py-1 text-slate-500">tracked levels</td>
                {d.columns.map((c) => (
                  <LevelsCell key={c.timeframe} r={c.status === "OK" ? c.read : null} />
                ))}
              </tr>
              <tr>
                <td className="px-2 py-1 text-slate-500">recent swings</td>
                {d.columns.map((c) => (
                  <SwingsCell key={c.timeframe} r={c.status === "OK" ? c.read : null} />
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
