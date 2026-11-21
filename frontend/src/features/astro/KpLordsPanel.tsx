/** KP-chain (sign ⊃ star ⊃ sub ⊃ sub-sub lord) **change brackets** for the
 * Lagna + Moon across a session — shared between the day-detail screen
 * (`AstroDay.tsx`) and the Astro page's own **"KP lords"** tab
 * (`AstroStudy.tsx`, added 2026-09-29, owner — "another tab need to in that
 * like KP astrology lord start sub lord with lagna and naksathiram based two
 * this": the KP lord/star/sub-lord chain, for two things — the Lagna and the
 * Moon (whose current nakshatra already carries the "star lord" the KP
 * system names) — read as wanting this existing day-detail-only capability
 * surfaced as its own top-level tab, not requiring a click into one specific
 * day first). Extracted rather than duplicated so both call sites share one
 * implementation. Fetches its own data. Descriptive — no signal. */
import { useState } from "react";
import { useAstroKpTimeline } from "@/api/queries";
import { Panel, ProblemError, Skeleton } from "@/components/primitives";
import type { DayHourBar, KpTimelineRow } from "@/api/generated/schema";
import { DASH, num } from "@/lib/format";

// owner 2026-09-29 — "need opening time 09:00 & 09:15 enough": the same
// two-option session-open convention `MoonDashaPanel`'s own picker already uses.
const KP_START_OPTS = ["09:00", "09:15"] as const;
const KP_END_OPTS = ["15:30", "15:40"] as const;
const KP_LEVEL_OPTS = [
  { id: "sub", label: "sub-lord" },
  { id: "sub_sub", label: "sub-sub" },
] as const;

const relTone = (r: string) =>
  r === "friend" ? "text-emerald-600" : r === "enemy" ? "text-rose-600" : "text-slate-400";

const numTone = (v: number | null | undefined) =>
  v == null ? "" : v > 0 ? "text-emerald-600" : v < 0 ? "text-rose-600" : "text-slate-500";

const chainKey = (p: KpTimelineRow["lagna"], deep: boolean) =>
  `${p.sign_lord}·${p.star_lord}·${p.sub_lord}${deep ? "·" + p.sub_sub_lord : ""}`;

const signed = (v: number | null | undefined, dp = 2) =>
  v === null || v === undefined ? DASH : (v >= 0 ? "+" : "") + num(v, dp);

const istTime = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleTimeString("en-IN", {
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : DASH;

/** KP-chain **change brackets** for the Lagna + Moon across the session
 *  (start → end, start 09:00 or 09:15) — a new row whenever either chain's lord changes at the chosen
 *  level — with the Parashari star↔sub relation within each and Lagna-sub ↔
 *  Moon-sub across, plus a collapsible session H1 bar table (omitted when
 *  `hourly` is empty). Fetches its own data. */
export function KpLordsPanel({
  date,
  underlying,
  hourly,
}: {
  date: string;
  underlying: string;
  hourly: DayHourBar[];
}) {
  const [start, setStart] = useState<(typeof KP_START_OPTS)[number]>("09:00");
  const [end, setEnd] = useState<(typeof KP_END_OPTS)[number]>("15:40");
  const [level, setLevel] = useState<"sub" | "sub_sub">("sub");
  const [showBars, setShowBars] = useState(false);
  const q = useAstroKpTimeline(date, end, level, underlying, start);
  const rows = q.data?.rows ?? [];
  const deep = level === "sub_sub";
  const hasMkt = rows.some((r) => r.market);

  const chainCells = (p: KpTimelineRow["lagna"], unchanged: boolean) =>
    unchanged ? (
      <span className="text-slate-300">〃</span>
    ) : (
      <span className="whitespace-nowrap font-mono">
        {p.sign_lord_abbr}
        <span className="text-slate-300">·</span>
        {p.star_lord_abbr}
        <span className="text-slate-300">·</span>
        <b className="text-slate-800">{p.sub_lord_abbr}</b>
        {deep && (
          <>
            <span className="text-slate-300">·</span>
            {p.sub_sub_lord_abbr}
          </>
        )}
        <span className={`ml-1 ${relTone(p.star_sub_relation)}`}>
          ({p.star_sub_relation.slice(0, 3)})
        </span>
      </span>
    );

  const seg = `sign·star·sub${deep ? "·sub-sub" : ""}`;

  return (
    <Panel
      title="KP lords — Lagna & Moon"
      right={
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <label className="flex items-center gap-1">
            <select
              className="rounded border border-slate-300 bg-white px-1.5 py-1 text-sm text-slate-800"
              value={start}
              onChange={(e) => setStart(e.target.value as (typeof KP_START_OPTS)[number])}
            >
              {KP_START_OPTS.map((o) => (
                <option key={o} value={o}>
                  {o} IST
                </option>
              ))}
            </select>
            →
            <select
              className="rounded border border-slate-300 bg-white px-1.5 py-1 text-sm text-slate-800"
              value={end}
              onChange={(e) => setEnd(e.target.value as (typeof KP_END_OPTS)[number])}
            >
              {KP_END_OPTS.map((o) => (
                <option key={o} value={o}>
                  {o} IST
                </option>
              ))}
            </select>
          </label>
          <div className="inline-flex overflow-hidden rounded border border-slate-300">
            {KP_LEVEL_OPTS.map((o) => (
              <button
                key={o.id}
                type="button"
                onClick={() => setLevel(o.id)}
                className={`px-2 py-1 ${o.id !== "sub" ? "border-l border-slate-200" : ""} ${
                  level === o.id ? "bg-slate-700 text-white" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {o.label}
              </button>
            ))}
          </div>
        </div>
      }
    >
      <p className="mb-2 max-w-2xl text-sm text-slate-500">
        A <b>change bracket</b> — one row per stretch of the session — starts whenever the KP
        chain <b>{seg}</b> lord (abbreviations) of the <b>Lagna</b> or the <b>Moon</b> changes at
        the chosen level. The Lagna moves ~1° every 4 min so its sub lord turns over through the
        day; the Moon barely moves (〃 = unchanged from the row above).{" "}
        <span className={relTone("friend")}>friend</span> /{" "}
        <span className="text-slate-400">neut</span> /{" "}
        <span className={relTone("enemy")}>enemy</span> is the Parashari natural relation
        (star ↔ sub in each chain). <b>houses (sign·star·sub)</b> is the whole-sign house{" "}
        <b>from the Lagna</b> (ascendant = 1) of the Lagna chain's sign, star and sub lord
        grahas — e.g. <span className="font-mono">11-9-10</span>. <b>mkt O→C</b> is the index's
        open→close move over that bracket and <b>price</b> its close (when M1 bars exist).
        Descriptive — no signal.
      </p>

      {q.isLoading && !q.data && <Skeleton rows={8} />}
      {q.error && <ProblemError error={q.error} onRetry={() => q.refetch()} />}

      {rows.length > 0 && (
        <div className="max-h-[28rem] overflow-auto">
          <table className="w-full text-xs tabular-nums">
            <thead className="sticky top-0 bg-white text-slate-400">
              <tr className="border-b border-slate-200">
                <th className="px-2 py-1 text-left">IST bracket</th>
                <th className="px-2 py-1 text-left">Lagna — {seg} (star↔sub)</th>
                <th className="px-2 py-1 text-left">Moon — {seg} (star↔sub)</th>
                <th
                  className="px-2 py-1 text-left"
                  title="whole-sign house from the Lagna (asc = 1) of the sign / star / sub lord grahas"
                >
                  houses (sign·star·sub)
                </th>
                {hasMkt && <th className="px-2 py-1 text-right">mkt O→C</th>}
                {hasMkt && <th className="px-2 py-1 text-right">price</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => {
                const prev = rows[i - 1];
                const lh = r.lagna_houses;
                return (
                  <tr key={r.start} className="border-b border-slate-100">
                    <td className="px-2 py-1 font-mono text-slate-600">
                      {r.start}–{r.end}
                    </td>
                    <td className="px-2 py-1">
                      {chainCells(
                        r.lagna,
                        !!prev && chainKey(prev.lagna, deep) === chainKey(r.lagna, deep),
                      )}
                    </td>
                    <td className="px-2 py-1">
                      {chainCells(
                        r.moon,
                        !!prev && chainKey(prev.moon, deep) === chainKey(r.moon, deep),
                      )}
                    </td>
                    <td className="whitespace-nowrap px-2 py-1 font-mono text-slate-700">
                      {lh.sign ?? DASH}-{lh.star ?? DASH}-{lh.sub ?? DASH}
                    </td>
                    {hasMkt && (
                      <td className={`px-2 py-1 text-right font-mono ${numTone(r.market?.change)}`}>
                        {r.market
                          ? `${signed(r.market.change, 1)}${
                              r.market.change_pct != null
                                ? ` (${signed(r.market.change_pct, 2)}%)`
                                : ""
                            }`
                          : DASH}
                      </td>
                    )}
                    {hasMkt && (
                      <td className="px-2 py-1 text-right font-mono text-slate-500">
                        {r.market ? num(r.market.close, 1) : DASH}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {hourly.length > 0 && (
        <div className="mt-3">
          <button
            type="button"
            onClick={() => setShowBars((v) => !v)}
            className="flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"
            aria-expanded={showBars}
          >
            <span className={`inline-block text-[10px] text-slate-400 ${showBars ? "rotate-90" : ""}`}>
              ▶
            </span>
            market data — session H1 bars
          </button>
          {showBars && (
            <div className="mt-1 overflow-x-auto">
              <table className="w-full text-xs tabular-nums">
                <thead className="text-slate-400">
                  <tr className="border-b border-slate-200">
                    <th className="px-2 py-1 text-left">IST</th>
                    <th className="px-2 py-1 text-right">open</th>
                    <th className="px-2 py-1 text-right">high</th>
                    <th className="px-2 py-1 text-right">low</th>
                    <th className="px-2 py-1 text-right">close</th>
                  </tr>
                </thead>
                <tbody>
                  {hourly.map((b) => (
                    <tr key={b.ts} className="border-b border-slate-100">
                      <td className="px-2 py-1 font-mono text-slate-600">{istTime(b.ts)}</td>
                      <td className="px-2 py-1 text-right">{num(b.open, 2)}</td>
                      <td className="px-2 py-1 text-right">{num(b.high, 2)}</td>
                      <td className="px-2 py-1 text-right">{num(b.low, 2)}</td>
                      <td className="px-2 py-1 text-right">{num(b.close, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
